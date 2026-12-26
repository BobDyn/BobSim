"""Run an independent, repeat-checked BobDIL flying lap on a local LiteDirect vehicle."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from bobsim.build.lite_build import check_export
from bobsim.vehicle.vehicle_io import load_yaml, repo_root, vehicle_yaml_path
from bobsim.interfaces.equations import cache
from bobsim.analyses.driver import study
from bobsim.analyses.driver.geometry import Course
from bobsim.analyses.driver.line import optimize

COURSES = {"2019": study.MICHIGAN_2019, "2022": study.MICHIGAN_2022}


def resources(year: str) -> tuple[Path, Path]:
    """Resolve only the host's BobDIL host library and known Michigan marker sets."""
    root = Path(os.environ.get("BOBSIM_BOBDIL", repo_root().parent / "BobDIL")).resolve()
    plugin = root / "build/native/libbobdil_fmi.so"
    if year not in COURSES or not plugin.is_file():
        raise ValueError("Choose a Michigan course and build the Linux BobDIL native host first")
    example = repo_root() / "Build/example.json"
    if example.is_file() and cache.digest(plugin) != json.loads(example.read_bytes())["plugin_sha256"]:
        raise ValueError("Driver host differs from the packaged example")
    path = root / f"Assets/BobDIL/Config/Tracks/michigan-{year}-sae.json"
    if not path.is_file() or cache.digest(path) != COURSES[year]:
        raise ValueError("Missing or changed BobDIL Michigan marker course")
    return path, plugin


def _setup(args: argparse.Namespace, saved_vehicle) -> Path:
    from bobsim.analyses.envelope import lite_setup
    from bobsim.analyses.racing_line.racing_line_sim import vehicle_width_m

    if args.study_vehicle:
        if saved_vehicle is None:
            raise ValueError("Saved vehicles require the BobSim app driver entry point")
        vehicle = saved_vehicle(*args.study_vehicle)["vehicle"]
    else:
        vehicle = load_yaml(vehicle_yaml_path())
    # The controller and clearance audit use the practice EV's reference frame,
    # body rectangle and conservative 410 × 214 mm tire footprints.
    for side, x in (("front", 0.), ("rear", -1.5494)):
        axle = vehicle[side]
        if (abs(axle["suspension"]["wheel_center_m"][0] - x) > 1e-6
                or axle["wheel"]["radius_m"] > .205 or vehicle_width_m(vehicle, repo_root()) > 1.448):
            raise ValueError("The Michigan controller requires the practice EV wheelbase and footprint")
    base = args.base.resolve()
    fields = lite_setup.inputs(vehicle)
    if args.match and args.match.startswith("pending-"):
        if args.match != "pending-" + cache.key(fields):
            raise ValueError("Vehicle changed before preparation")
        args.match = None
    lite_setup.ensure_base(base)
    _, report, _ = lite_setup.plan(base, vehicle)
    identity = lite_setup.setup_id(report)
    if args.match and args.match != identity:
        raise ValueError("Selected vehicle changed before driver initialization")
    return lite_setup.resolve(base, args.out, vehicle, report)


def run(args: argparse.Namespace, saved_vehicle=None) -> Path:
    """Publish only complete marker checks with a bitwise-identical first-lap repeat."""
    started = time.perf_counter()
    course, plugin = resources(args.year)
    if args.archive:
        if args.study_vehicle or args.match or os.getenv("BOBSIM_VEHICLE"):
            raise ValueError("An explicit FMU has its own vehicle calibration")
        archive = args.archive.resolve()
        if archive != check_export(archive.parent):
            raise ValueError("Select the checked LiteDirect.fmu inside the driver build")
    else:
        archive = _setup(args, saved_vehicle)
    digest = cache.digest(archive)
    if args.sha256 and digest != args.sha256:
        raise ValueError("Selected driver archive changed")
    plugin_digest = cache.digest(plugin)
    target = args.out.resolve() / f"driver-{uuid4().hex}"
    folder = target.with_name(".pending-" + target.name)
    folder.mkdir(parents=True)
    line = folder / "line.npz"
    settings = {"margin": 1.57, "reg": .00025} if args.year == "2022" else {}
    optimize(Course(course), line, **settings)
    result = folder / "stint"
    study.main([str(course), str(line), str(archive.parent), str(result), "--plugin", str(plugin), "--repeat"])
    info = json.loads((result / "timing.json").read_bytes())
    telemetry = result / "telemetry.csv"
    if (info["clean"] is not True or info["repeat_verified"] is not True
            or info["fmu_sha256"] != digest or cache.digest(archive) != digest
            or info["course_sha256"] != COURSES[args.year] or info["plugin_sha256"] != plugin_digest
            or info["telemetry_sha256"] != cache.digest(telemetry)):
        raise ValueError("Driver verification failed or inputs changed during the lap")
    # Keep the original telemetry path intact for replay tools.
    os.link(telemetry, folder / "driver.csv")
    cache.write_json(folder / "summary.json", dict(
        study="driver", model="BobLib.LiteDirect", validation="repeat", archive_sha256=digest,
        csv_sha256=info["telemetry_sha256"], timing_sha256=cache.digest(result / "timing.json"),
        lap_time_s=info["lap_s"], track=course.name, min_gap_m=info["min_gap_m"], frames=info["frames"],
        wall_s=time.perf_counter() - started, speeds_mps=[]))
    folder.rename(target)
    print(f"Output: {target}", flush=True)
    return target


def main(saved_vehicle=None) -> None:
    """Run the same driver procedure from the desktop and make targets."""
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--base", type=Path)
    source.add_argument("--archive", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--year", choices=COURSES, default="2019")
    parser.add_argument("--study-vehicle", nargs=2)
    parser.add_argument("--match")
    parser.add_argument("--sha256")
    try:
        run(parser.parse_args(), saved_vehicle)
    except (ValueError, OSError, KeyError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
