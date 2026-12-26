"""Build a calibrated LiteDirect FMU from Setup and a trusted local driver build."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from bobsim.build.lite_build import ensure_base
from bobsim.vehicle.vehicle_io import load_yaml, repo_root, vehicle_yaml_path
from bobsim.interfaces.equations import cache

from bobsim.analyses.envelope.lite_setup import build, inputs, plan, resolve, setup_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--vehicle", type=Path, default=vehicle_yaml_path())
    source.add_argument("--study-vehicle", nargs=2, metavar=("STUDY_ID", "VEHICLE_ID"))
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--output", type=Path)
    destination.add_argument("--cache", type=Path)
    parser.add_argument("--match", help="Expected Setup identity from the job request")
    parser.add_argument("--study", nargs=argparse.REMAINDER, help="Compiled study and its options")
    args = parser.parse_args()
    try:
        base = args.base.resolve()
        if args.study_vehicle:
            from app.server.studies import saved_vehicle

            vehicle = saved_vehicle(*args.study_vehicle)["vehicle"]
        else:
            vehicle = load_yaml(args.vehicle)
        fields = inputs(vehicle)
        if args.match and args.match.startswith("pending-"):
            if args.match != "pending-" + cache.key(fields):
                raise ValueError("Vehicle changed before preparation")
            args.match = None
        ensure_base(base)
        if args.output:
            archive = build(base, vehicle, args.output.resolve(), args.match)
        else:
            _, report, _ = plan(base, vehicle)
            identity = setup_id(report)
            if args.match and identity != args.match:
                raise ValueError("The selected Setup has changed")
            root = args.cache.resolve()
            archive = resolve(base, root, vehicle, report)
        print(f"Setup FMU: {archive}", flush=True)
        if args.study:
            kind, *options = args.study
            if kind == "lap" and not any(option.split("=", 1)[0] == "--width" for option in options):
                from bobsim.analyses.racing_line.racing_line_sim import vehicle_width_m

                options.extend(["--width", str(vehicle_width_m(vehicle, repo_root()))])
            env = dict(os.environ, BOBSIM_LITE_SHA256=cache.digest(archive), BOBSIM_VEHICLE="")
            dispatch = "--run-module" if getattr(sys, "frozen", False) else "-m"
            os.execve(sys.executable, [sys.executable, dispatch, "bobsim.interfaces.equations",
                                       kind, str(archive), *options], env)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
