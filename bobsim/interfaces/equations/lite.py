"""Paired operating-point studies for trusted Linux BobLib LiteDirect archives.

Use the equation bridge packaged in the FMU. The FMI Co-Simulation entry point
remains responsible for transient runs. A full assembly from the same build
snapshot provides independent equilibria, including a real yaw fixture.
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
from uuid import uuid4
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from bobsim.build import dae_artifacts
from bobsim.interfaces.equations import cache

RUNTIME = Path(__file__).with_name("scalar_runtime.py")
MEMBERS = ("bridge.so", "model_init.xml", "model_info.json", "model_JacLSJac1.bin", "libSimulationRuntimeC.so")
WRAPPER = "model ScalarReference\n  extends PortVehicle.Reference;\nend ScalarReference;"
# Numerical equivalence limits for matched equations, in SI units.
LIMITS = dict(acceleration=1e-6, load=1e-3, yaw_moment=1e-3, controls=1e-6, lap_time=1e-4)


def torque_rows(info: dict) -> list[int]:
    """Locate M*a + bias - externalLoad in body axes using the translation metadata."""
    rows = []
    for i in (4, 5, 6):
        indices = []
        for eq in info["equations"]:
            if eq.get("section") != "residuals" or eq.get("tag") != "assign":
                continue
            expression = eq["equation"][0]
            if expression.startswith(f"chassis.core.massMatrix[{i},12] * ") and expression.endswith(
                f"+ chassis.core.bias[{i}] - chassis.core.externalLoad[{i}]"
            ):
                match = re.fullmatch(r"\$DAEres([0-9]+)", eq["defines"][0])
                if match:
                    indices.append(int(match[1]))
        if len(indices) != 1:
            raise ValueError("Unrecognized Lite angular momentum equation")
        rows.append(indices[0])
    if len(set(rows)) != 3:
        raise ValueError("Overlapping angular momentum equations")
    return rows


def extract(fmu: Path, package: Path, kind: str) -> dict:
    """Stage only the files required by the native residual runtime."""
    build = package / "_build"
    build.mkdir(parents=True)
    try:
        with ZipFile(fmu) as archive:
            manifest = json.loads(archive.read("resources/boblib-build.json"))
            if manifest["backend"] != "direct-fmu":
                raise ValueError("Expected a BobLib LiteDirect FMU")
            hashes = {}
            packaged = (PurePosixPath(member) for member in manifest["packaged_sha256"])
            libraries = {path.name for path in packaged
                         if path.parent.name == "resources" and cache.shared_library(path.name)}
            for name in sorted({*MEMBERS, *libraries}):
                member = "resources/" + name
                data = archive.read(member)
                hashes[name] = hashlib.sha256(data).hexdigest()
                if hashes[name] != manifest["packaged_sha256"][member]:
                    raise ValueError(f"FMU checksum mismatch for {name}")
                (build / name).write_bytes(data)
    except (BadZipFile, KeyError) as exc:
        raise ValueError(f"Incomplete LiteDirect archive: {exc}") from exc
    recipe = manifest["recipe_calibration"]
    if not isinstance(recipe, dict) or not all(
        k.startswith("pVehicle.") and isinstance(v, (float, int)) and math.isfinite(v) for k, v in recipe.items()
    ):
        raise ValueError("Invalid vehicle calibration")
    rows = torque_rows(json.loads((build / "model_info.json").read_bytes())) if kind == "ymd" else None
    cache.write_json(
        package / "system.json",
        dict(
            model="BobLib.LiteDirect",
            interface="native_dae",
            assembly="LiteDirect",
            recipe=recipe,
            torque_rows=rows,
            sha256=hashes,
            archive_sha256=cache.digest(fmu),
        ),
    )
    shutil.copyfile(RUNTIME, package / "_runtime.py")
    return manifest


def snapshot(source: Path, target: Path, manifest: dict) -> None:
    """Copy only the source files identified by this FMU's build record."""
    for name, digest in manifest["model_sources_sha256"].items():
        if not (name.startswith("BobLib/") or name in ("PortVehicle.mo", "PortActuation.mo")):
            continue
        if ".." in Path(name).parts:
            raise ValueError("Invalid FMU source path")
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, dest)
        if cache.digest(dest) != digest:
            raise ValueError(f"Source snapshot differs from the FMU at {name}")
    if manifest["low_speed_relaxation"]:
        tire = target / "BobLib/Chassis/Suspension/Tires/MF52Tire.mo"
        text = tire.read_text()
        marker = "TransientSlip slipModel(pSlip = pTire.force.relaxation)"
        if text.count(marker) != 1:
            raise ValueError("Cannot match low-speed tire setting")
        tire.write_text(text.replace(marker, marker[:-1] + ", useLowSpeedRelaxation = true)"))


def compile_reference(source: Path, target: Path, kind: str, boblib: Path) -> None:
    """Build the scalar-rotor multibody assembly with the pinned export tools."""
    for name in dae_artifacts.EXPORT_FILES:
        (source / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(boblib / name, source / name)
    name, text = "ScalarReference", WRAPPER
    if kind == "ymd":
        # Reuse the BobLib world-Z holding torque component.
        import importlib.util

        spec = importlib.util.spec_from_file_location("yaw_fixture", boblib / dae_artifacts.yaw_exporter(boblib))
        assert spec and spec.loader
        fixture = importlib.util.module_from_spec(spec)
        # Shipped exporters import their neighbouring DAE module. The older
        # fixture also inserts Tools into sys.path itself.
        search_path = sys.path[:]
        try:
            sys.path.insert(0, str(boblib / "Tools"))
            spec.loader.exec_module(fixture)
        finally:
            sys.path[:] = search_path
        text = fixture.add_yaw_fixture(text, name)
        name = "BobLibYawMomentResearch"
    wrapper = source / "Reference.mo"
    wrapper.write_text(text)
    subprocess.run(
        [
            sys.executable,
            source / "Tools/export_dae_system.py",
            name,
            target,
            "--source",
            wrapper,
            "--load",
            source / "PortActuation.mo",
            "--load",
            source / "PortVehicle.mo",
            "--lto",
        ],
        check=True,
    )


def prepare(fmu: Path, root: Path, kind: str, boblib: Path, source: Path | None = None) -> tuple[Path, Path]:
    """Cache a matched pair by FMU, reference assembly, compiler and adapter."""
    from bobsim.vehicle.vehicle_io import repo_root

    archive = cache.digest(fmu)
    example = repo_root() / "Build/example.json"
    package = json.loads(example.read_bytes()) if example.is_file() else {}
    installed = package.get("archive") == archive
    if installed:
        compiler = package["toolchain"]
        if (compiler["system"], compiler["machine"]) != (platform.system(), platform.machine()):
            raise ValueError("Incompatible example platform")
        for name, expected in compiler["runtime_sha256"].items():
            if name not in cache.LITE_LIBRARIES or cache.digest(example.parent / "runtime" / name) != expected:
                raise ValueError("Changed example shared libraries")
    else:
        compiler = dae_artifacts.toolchain()
    key = dict(
        archive=archive,
        kind=kind,
        adapter=cache.digest(RUNTIME),
        builder=cache.digest(Path(__file__)),
        toolchain=compiler,
        tools={k: cache.digest(boblib / k) for k in (*dae_artifacts.EXPORT_FILES, dae_artifacts.yaw_exporter(boblib))},
    )
    folder = root / "exports" / cache.key(key)
    folder.parent.mkdir(parents=True, exist_ok=True)
    import fcntl

    with (folder.parent / (folder.name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if folder.is_symlink():
            raise ValueError("Invalid export cache directory")
        if folder.exists():
            try:
                return _checked_pair(folder, key, boblib, kind)
            except (ValueError, OSError, KeyError, TypeError):
                if installed:
                    raise ValueError("Packaged study binaries have changed. Restore the example.") from None
        if installed:
            raise ValueError("Missing matching study binary. Restore the packaged example.")
        with TemporaryDirectory(dir=folder.parent) as work:
            stage = Path(work) / "pair"
            manifest = extract(fmu, stage / "lite", kind)
            if cache.digest(fmu) != key["archive"]:
                raise ValueError("FMU changed during preparation")
            src = source or fmu.parent.with_name(fmu.parent.name + ".native") / "model/source"
            if not src.is_dir():
                raise ValueError("First use requires the matching build snapshot. Supply --fmu-source DIR.")
            snapshot(src, stage / "source", manifest)
            print("Compiling the matching full MBD reference", flush=True)
            ref = stage / "reference"
            compile_reference(stage / "source", ref, kind, boblib)
            meta = json.loads((ref / "system.json").read_bytes())
            meta.update(assembly="MBD", recipe=manifest["recipe_calibration"], archive_sha256=key["archive"])
            cache.write_json(ref / "system.json", meta)
            shutil.copyfile(RUNTIME, ref / "_runtime.py")
            cache.write_json(stage / "build.json", key)
            cache.write_json(
                stage / "identities.json",
                [cache.identity(stage / k, boblib, kind)["files"] for k in ("lite", "reference")],
            )
            _checked_pair(stage, key, boblib, kind)
            if folder.exists():
                folder.rename(folder.parent / (".replaced-" + uuid4().hex))
            stage.rename(folder)
        return folder / "lite", folder / "reference"


def _checked_pair(folder: Path, key: dict, boblib: Path, kind: str) -> tuple[Path, Path]:
    pair = folder / "lite", folder / "reference"
    if json.loads((folder / "build.json").read_bytes()) != key or json.loads(
        (folder / "identities.json").read_bytes()
    ) != [cache.identity(p, boblib, kind)["files"] for p in pair]:
        raise ValueError("Compiled pair differs from the requested FMU")
    return pair
