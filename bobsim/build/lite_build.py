"""Build the BobLib driver-controlled FMU and check its BobDIL interface."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from bobsim.vehicle.vehicle_io import VEHICLE_ENV, output_root, repo_root

INPUTS = {"acceleratorPedalCommand", "brakePedalCommand", "steeringAngleCommand"}
OUTPUTS = {"yawVel", "handwheelAngle", "handwheelTorque", "motor.w", "Fz_FL", "Fz_FR", "Fz_RL", "Fz_RR"}
OUTPUTS.update(f"chassis.chassisFrame.r_0[{i}]" for i in range(1, 4))
OUTPUTS.update(f"chassis.core.velocity[{i}]" for i in range(1, 4))


def check_export(directory: Path) -> Path:
    """Verify the archive identity and the driving channels without loading native code."""
    archive = directory / "LiteDirect.fmu"
    report = json.loads((directory / "build.json").read_text())
    if hashlib.sha256(archive.read_bytes()).hexdigest() != report["archive_sha256"] or report["schema_issues"]:
        raise ValueError("Archive differs from the validated BobLib build")
    with ZipFile(archive) as package:
        root = ET.fromstring(package.read("modelDescription.xml"))
        cs = root.find("CoSimulation")
        if root.get("fmiVersion") != "2.0" or cs is None or cs.get("canInterpolateInputs") != "true":
            raise ValueError("Expected FMI 2.0 Co-Simulation with input interpolation")
        if root.get("guid") != report["guid"] or root.get("modelName") != "BobLib.LiteDirect":
            raise ValueError("Unexpected model identity")
        package.getinfo(f"binaries/linux64/{cs.attrib['modelIdentifier']}.so")
        for role, expected in (("input", INPUTS), ("output", OUTPUTS)):
            actual = {
                item.attrib["name"] for item in root.findall("ModelVariables/ScalarVariable")
                if item.get("causality") == role and item.find("Real") is not None
            }
            if missing := expected - actual:
                raise ValueError(f"Missing {role} channels {sorted(missing)}")
    return archive


def command(output: Path, config: Path | None, low_speed: bool, *, study: bool = False) -> list[str]:
    """Resolve an explicit nested record recipe and the pinned direct vehicle builder."""
    if not study and os.environ.get(VEHICLE_ENV, "").strip():
        raise ValueError("BOBSIM_VEHICLE selects the study YAML. Lite requires an explicit LITE_CONFIG record recipe.")
    builder = repo_root() / "external/BobLib/Tools/build_lite.py"
    if not builder.is_file():
        raise ValueError("Initialize the pinned BobLib submodule with make init")
    args = [sys.executable, str(builder), "--direct-fmu", "--output", str(output)]
    if low_speed:
        args.append("--low-speed-relaxation")
    if config is not None:
        if not config.is_file():
            raise ValueError(f"Missing Lite calibration recipe {config}")
        args.extend(["--config", str(config.resolve())])
    return args


def main() -> None:
    """Run the host toolchain in a fresh build directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=(output_root() or repo_root() / "Build") / "driving")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--low-speed-relaxation", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if args.config is None:
            print(ensure_base(output, low_speed=args.low_speed_relaxation))
            return
        subprocess.run(command(output, args.config, args.low_speed_relaxation), check=True)
        print(check_export(output))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


def base_directory() -> Path:
    """Return the conventional driver export for the workspace or output root."""
    return (output_root() or repo_root() / "Build") / "driving"


def _source_id() -> str:
    from bobsim.build import native_artifacts

    lib = repo_root() / "external/BobLib"
    digest = hashlib.sha256(native_artifacts.exporter().source_fingerprint(lib)["sha256"].encode())
    for folder in ("Tools/native", "Tests", "Tools/lite"):
        for path in sorted((lib / folder).glob("*")):
            if path.suffix in (".c", ".h", ".py", ".cpp", ".mo") and path.is_file():
                digest.update(path.name.encode())
                digest.update(path.read_bytes())
    return digest.hexdigest()


def _runtime_files(base: Path) -> dict[str, str]:
    native = base.with_name(base.name + ".native")
    files = ("direct/system.json", "direct/_build/bridge.so", "direct/_build/model_init.xml",
             "direct/_build/model_info.json", "direct/_build/model_JacLSJac1.bin", "launch/stepper_config.h")
    direct = json.loads((native / "direct/system.json").read_bytes())
    screen = json.loads((native / "launch/report.json").read_bytes())
    if not screen["completed"] or screen["system_metadata"] != direct:
        raise ValueError("The solver screen does not match the direct vehicle")
    for name in ("stepper.so", "stepper_config.h"):
        if hashlib.sha256((native / "launch" / name).read_bytes()).hexdigest() != screen["source_hashes"][name]:
            raise ValueError(f"Damaged solver input {name}")
    return {name: hashlib.sha256((native / name).read_bytes()).hexdigest() for name in files}


def current(base: Path, *, low_speed: bool = True) -> bool:
    """Check the managed translation without invoking a compiler or modifying it."""
    try:
        import platform

        info = json.loads((base / "bobsim-build.json").read_bytes())
        request = dict(source=_source_id(), low_speed=low_speed, machine=platform.machine())
        return bool(info["request"] == request and info["runtime"] == _runtime_files(base)
                    and info["archive"] == hashlib.sha256(check_export(base).read_bytes()).hexdigest())
    except (KeyError, TypeError, OSError, ValueError, ET.ParseError, BadZipFile):
        return False


def ensure_base(base: Path, *, low_speed: bool = True) -> Path:
    """## Resolve the reusable direct translation

    Parameters
    ----------
    base : Path
        Local driver export. An existing external build remains caller-owned.
    low_speed : bool
        Low-speed relaxation for a managed base translation.

    Returns
    -------
    Path
        Validated base FMU with an adjacent native translation.
    """
    import platform
    from tempfile import TemporaryDirectory

    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise ValueError("LiteDirect requires a Linux x86-64 host")
    import fcntl
    from bobsim.build import dae_artifacts

    if base.is_symlink() or base.with_name(base.name + ".native").is_symlink():
        raise ValueError("Use a direct build directory")
    base = base.resolve()
    base.parent.mkdir(parents=True, exist_ok=True)
    with (base.parent / ("." + base.name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        native = base.with_name(base.name + ".native")
        record = base / "bobsim-build.json"
        if base.exists() and not record.exists():
            archive = check_export(base)
            _runtime_files(base)
            return archive

        if record.is_file():
            if current(base, low_speed=low_speed):
                return base / "LiteDirect.fmu"
        elif native.exists():
            raise ValueError("Unmanaged native directory already exists. Select a separate LITE_BASE.")

        if (repo_root() / "Build/example.json").is_file() and base == base_directory():
            raise ValueError("The packaged base is incomplete or stale. Restore the example.")
        request = dict(source=_source_id(), low_speed=low_speed, machine=platform.machine())
        compiler = dae_artifacts.toolchain()
        with TemporaryDirectory(dir=base.parent, prefix=".vehicle-") as tmp:
            stage = Path(tmp) / "driving"
            env = dict(os.environ, BOBSIM_VEHICLE="")
            print("Preparing the BobLib LiteDirect translation for this architecture", flush=True)
            subprocess.run(command(stage, None, low_speed, study=True), env=env, check=True)
            archive = check_export(stage)
            if _source_id() != request["source"] or compiler != dae_artifacts.toolchain():
                raise RuntimeError("BobLib or its compiler changed during preparation")
            meta = dict(request=request, compiler=compiler, runtime=_runtime_files(stage),
                        archive=hashlib.sha256(archive.read_bytes()).hexdigest())
            (stage / record.name).write_text(json.dumps(meta, sort_keys=True))
            if base.exists():
                from uuid import uuid4

                backup = base.parent / (".replaced-" + uuid4().hex)
                backup.mkdir()
                base.rename(backup / base.name)
                if native.exists():
                    native.rename(backup / native.name)
            stage.with_name("driving.native").rename(native)
            stage.rename(base)
            return base / "LiteDirect.fmu"


if __name__ == "__main__":
    main()
