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
from zipfile import ZipFile

from common.vehicle_io import VEHICLE_ENV, output_root, repo_root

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


def command(output: Path, config: Path | None, low_speed: bool) -> list[str]:
    """Resolve an explicit nested record recipe and the pinned direct vehicle builder."""
    if os.environ.get(VEHICLE_ENV, "").strip():
        raise ValueError("BOBSIM_VEHICLE selects the study YAML. Lite requires an explicit LITE_CONFIG record recipe.")
    builder = repo_root() / "engines/boblib/Tools/build_lite.py"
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
    parser.add_argument("--low-speed-relaxation", action="store_true")
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        subprocess.run(command(output, args.config, args.low_speed_relaxation), check=True)
        print(check_export(output))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
