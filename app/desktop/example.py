"""Stage the public practice EV and its verified Linux study binaries."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from bobsim.analyses.envelope import lite_setup
from bobsim.interfaces.equations.__main__ import study_identity
from bobsim.build import dae_artifacts, native_artifacts
from bobsim.build.lite_build import ensure_base
from bobsim.vehicle.vehicle_io import load_yaml, repo_root
from bobsim.interfaces.equations import cache, lite, qualification

ROOT = repo_root()
RESULTS = Path("bobsim/analyses/envelope/Build/native")
VEHICLE = Path("vehicle.yml")
TIRE = Path("bobsim/vehicle/tires/16x7p5_10_12psi.tir")


def copy(source: Path, target: Path) -> None:
    """Copy a selected regular file outside the working cache."""
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"Missing or unsafe package input {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def stage(home: Path) -> None:
    """Collect only artifacts bound to the checked-in example calibration."""
    for asset in (VEHICLE, TIRE, Path("bobsim/tracks/endurance_michigan_2019.csv")):
        committed = subprocess.check_output(["git", "show", "HEAD:" + str(asset)], cwd=ROOT)
        if committed != (ROOT / asset).read_bytes():
            raise ValueError(f"The public example has local edits in {asset}")
        copy(ROOT / asset, home / asset)
    copy(ROOT / VEHICLE, home / "bobsim/vehicle/templates/PracticeEV.yml")
    vehicle = load_yaml(ROOT / VEHICLE)
    selection = native_artifacts.architecture(vehicle)
    for kind in native_artifacts.KINDS:
        folder = native_artifacts.build(selection, kind)
        info = native_artifacts.checked_manifest(folder)
        if info["identity"] != native_artifacts.identity(selection, kind):
            raise ValueError(f"Unexpected {kind} configuration")
        for file in ("manifest.json", *info["runtime_file_sha256"]):
            copy(folder / file, home / "app/user_data/cache/native" / folder.name / file)

    base = ROOT / "Build/driving"
    ensure_base(base)
    record = json.loads((base / "bobsim-build.json").read_bytes())
    for name in ("LiteDirect.fmu", "build.json", "bobsim-build.json"):
        copy(base / name, home / "Build/driving" / name)
    native = ROOT / "Build/driving.native"
    for name in (*record["runtime"], "direct/_build/model_16dae.c", "launch/stepper.so", "launch/report.json"):
        copy(native / name, home / "Build/driving.native" / name)
    # Calibrated repackaging needs the same pinned Modelica sources even
    # when the first translation was performed on a different host.
    with ZipFile(base / "LiteDirect.fmu") as archive_data:
        info = json.loads(archive_data.read("resources/boblib-build.json"))
    lite.snapshot(native / "model/source", home / "Build/driving.native/model/source",
                  dict(info, low_speed_relaxation=False))
    _, report, _ = lite_setup.plan(base, vehicle)
    results = ROOT / RESULTS
    archive = lite_setup.resolve(base, results, vehicle, report)
    if archive.parent != base:
        for name in ("LiteDirect.fmu", "build.json", "setup.json", "archive.sha256"):
            copy(archive.parent / name, home / archive.parent.relative_to(ROOT) / name)

    tools = dae_artifacts.toolchain()
    hashes: set[str] = set()
    pairs: dict[str, tuple[Path, Path]] = {}
    for family in ("ggv", "ymd"):
        pair = lite.prepare(archive, results, family, native_artifacts.BOBLIB)
        pairs[family] = pair
        folder = pair[0].parent
        for name in ("build.json", "identities.json"):
            copy(folder / name, home / folder.relative_to(ROOT) / name)
        for package in pair:
            metadata = json.loads((package / "system.json").read_bytes())
            files = cache.identity(package, native_artifacts.BOBLIB, family)["files"]
            for name in set(files) | {"_build/" + key for key in metadata["sha256"]}:
                copy(package / name, home / package.relative_to(ROOT) / name)
    # The pinned BobLib FMU packager recognizes OpenModelica dependencies
    # by /omc/ in ldd output. Expose only the verified OMC libraries there.
    # Keep one copy in runtime/ so the example can check each digest.
    omc = home / "Build/omc"
    omc.mkdir()
    for lib in cache.LITE_LIBRARIES:
        copy(pairs["ggv"][0] / "_build" / lib, home / "Build/runtime" / lib)
        (omc / lib).symlink_to(Path("../runtime") / lib)
    archive_id = cache.digest(archive)
    families = set()
    for index in sorted((results / ".qualifications").glob("*/*")):
        data = json.loads(index.read_bytes())
        request = data["request"]
        if request.get("archive_sha256") != archive_id:
            continue
        result = cache.read_result(index, request)
        if not result:
            continue
        kind = request["study"]
        family = "ymd" if kind == "ymd" else "ggv"
        args = argparse.Namespace(study=kind, directions=result["domain"]["directions"],
                                  ay_max=result["domain"]["ay_max_mps2"])
        keys = [cache.key(study_identity(args, item, family, True)) for item in pairs[family]]
        if request != qualification.contract(args, archive_id, *keys):
            continue
        if not qualification.find(results, request, result["domain"]):
            continue
        run = result["run"]
        proof = results / run / "parity.json"
        if Path(run).name != run or cache.digest(proof) != result["sha256"]:
            raise ValueError("Invalid qualification record")
        for path in (index, proof):
            copy(path, home / path.relative_to(ROOT))
        hashes.update((request["fingerprint"], request["reference_fingerprint"]))
        families.add(request["study"])
    if families != {"ggv", "ymd", "lap"}:
        raise ValueError("The practice EV requires paired GGV, YMD and QSS evidence")
    for fingerprint in hashes:
        for family in (".ggv-cache", ".section-cache"):
            for path in (results / family / fingerprint).glob("*"):
                if path.is_file():
                    copy(path, home / path.relative_to(ROOT))
    # Carry the non-system libraries needed by native executable runs.
    bridge = pairs["ggv"][0] / "_build/bridge.so"
    libraries = {"liblapack.so.3", "libblas.so.3", "libopenblas.so.0", "libgfortran.so.5",
                 "libquadmath.so.0", "libgomp.so.1", "libstdc++.so.6", "libgcc_s.so.1"}
    for line in subprocess.check_output(["ldd", bridge], text=True).splitlines():
        words = line.split()
        if len(words) >= 3 and words[0] in libraries and words[1] == "=>":
            copy(Path(words[2]).resolve(), home / "Build/runtime" / words[0])
    from bobsim.analyses.driver.compiled import resources

    course, plugin = resources("2019")
    copy(course, home / "BobDIL/Assets/BobDIL/Config/Tracks" / course.name)
    copy(plugin, home / "BobDIL/build/native" / plugin.name)
    cache.write_json(home / "Build/example.json", dict(toolchain=tools, archive=archive_id,
                     plugin_sha256=cache.digest(plugin),
                     boblib=subprocess.check_output(["git", "rev-parse", "HEAD"],
                                                    cwd=native_artifacts.BOBLIB, text=True).strip()))


def prepare() -> None:
    """Generate the exact grids needed by the linked and standalone examples."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith("BOBSIM_") or k == "BOBSIM_BOBDIL"}
    for target in ("lap-eval-qss", "envelope-ggv", "envelope-ymd"):
        subprocess.run(["make", "RUN=", f"PYTHON={sys.executable}", "WORKERS=2", "VALIDATION=paired", target],
                       cwd=ROOT, env=clean, check=True)
    subprocess.run([sys.executable, "-m", "bobsim.analyses.ggv.ggv_generation"],
                   cwd=ROOT, env=clean, check=True)


def desktop(root: Path, binary: Path) -> None:
    """Stage the onedir app and run its example through the desktop dispatcher."""
    if not binary.is_file():
        raise ValueError("Build the desktop application in onedir mode first")
    shutil.copytree(binary.parent, root / "desktop", symlinks=True)
    launcher = root / "BobSim"
    launcher.write_text("""#!/bin/sh
set -eu
cd "$(dirname "$0")"
export BOBSIM_HOME="$PWD/workspace"
export BOBSIM_BOBDIL="$BOBSIM_HOME/BobDIL"
export LD_LIBRARY_PATH="$BOBSIM_HOME/Build/omc:$BOBSIM_HOME/Build/runtime${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unset BOBSIM_RUN_ROOT BOBSIM_VEHICLE BOBSIM_OUT BOBSIM_LITE_RESULTS BOBSIM_LITE_BUILDS PYTHONPATH
case "${1:-}" in
  --studies) set -- --run-module app.desktop.example_study ;;
  --driver) set -- --run-module bobsim.analyses.driver.compiled --base "$BOBSIM_HOME/Build/driving" \
                  --out "$BOBSIM_HOME/bobsim/analyses/envelope/Build/native" --year 2019 ;;
  --lap) set -- --run-module app.server.python_simulations lap-qss ;;
  --ggv) set -- --run-module bobsim.analyses.ggv.ggv_generation ;;
  --ymd) set -- --run-module bobsim.analyses.ymd.ymd_generation ;;
esac
exec "$PWD/desktop/BobSim" "$@"
""")
    launcher.chmod(0o755)
    guide = ROOT / "app/desktop/practice-ev.md"
    copy(guide, root / "README.md")
    result = subprocess.run([launcher, "--studies"], cwd=root, check=True, stdout=subprocess.PIPE, text=True)
    (root / "study-results.json").write_text(result.stdout)
    subprocess.run([launcher, "--run-module", "app.server.lite_setup", "--base", "Build/driving",
                    "--cache", str(RESULTS), "--study", "lap", "--out", str(RESULTS),
                    "--speeds", "5", "6", "10", "13", "14", "15", "30", "35", "--directions", "8",
                    "--workers", "2", "--validation", "qualified"], cwd=root, check=True)
    subprocess.run([launcher, "--driver"], cwd=root, check=True)


def main() -> None:
    """Publish a fresh example workspace without modifying existing cars."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--desktop", type=Path, help="Path to the PyInstaller onedir executable")
    parser.add_argument("--prepare", action="store_true", help="Generate missing comparison evidence first")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise ValueError("Choose a new output directory")
    if args.prepare:
        prepare()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as work:
        root = Path(work) / "example"
        if args.desktop:
            stage(root / "workspace")
            desktop(root, args.desktop.resolve())
        else:
            stage(root)
        root.rename(output)


if __name__ == "__main__":
    main()
