"""Run native GGV and YMD studies or compute a QSS lap from native GGV points."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import subprocess
from pathlib import Path
import threading
import time
from uuid import uuid4

from bobsim.studies.compute_budget import GIB, worker_budget
from bobsim.vehicle.vehicle_io import output_path, repo_root
from bobsim.interfaces.equations import cache, ggv, sections, ymd

ROOT = repo_root()
BOBLIB = ROOT / "external/BobLib"


def _lap_line(args: argparse.Namespace, root: Path, track: Path, digest: str):
    """Cache gate offsets independently of the acceleration map and lap solver."""
    import numpy as np
    import scipy
    from bobsim.analyses.lap.core import racing_line, track as geometry

    corridor = geometry.TrackCorridor.from_csv(track)
    lower, upper = corridor.offset_bounds(vehicle_width_m=args.width, safety_margin_m=args.margin)
    if cache.digest(track) != digest:
        raise ValueError("Track changed while loading boundaries")
    if args.line == "centerline":
        return corridor.line_from_offsets(np.zeros(corridor.gate_count), sample_step_m=args.step), False

    request = dict(track=digest, width=args.width, margin=args.margin, mode=args.line, step=args.step,
                   numpy=np.__version__, scipy=scipy.__version__,
                   geometry=cache.digest(Path(geometry.__file__)), solver=cache.digest(Path(racing_line.__file__)))
    path = root / ".line-cache" / cache.key(request)
    entry = None if args.refresh else cache.read_result(path, request)
    if entry:
        offsets = np.asarray(entry["offsets"], dtype=float)
        if offsets.shape == lower.shape and np.all((lower <= offsets) & (offsets <= upper)):
            return corridor.line_from_offsets(offsets, sample_step_m=args.step), True
    solution = racing_line.minimize_curvature(corridor, vehicle_width_m=args.width,
                                              safety_margin_m=args.margin, sample_step_m=args.step)
    if not solution.success:
        raise ValueError(f"Racing line did not converge: {solution.message}")
    line = corridor.line_from_offsets(solution.x, sample_step_m=args.step)
    cache.save_result(path, request, dict(offsets=solution.x.tolist()))
    return line, False


def run_lap(args: argparse.Namespace, directory: Path) -> dict:
    """Keep track and line inputs independent of the reusable vehicle solves."""
    from bobsim.analyses.lap.core import GGVMap, solve_qss_lap, write_qss_lap_csv

    table = GGVMap.from_csv(directory / "ggv.csv")
    track = args.track.resolve()
    started = time.perf_counter()
    digest = cache.digest(track)
    line, hit = _lap_line(args, directory.parent, track, digest)
    ready = time.perf_counter()
    lap = solve_qss_lap(line, table)
    solved = time.perf_counter()
    if not lap.converged:
        raise ValueError("QSS lap did not converge")
    if min(lap.speed_mps) < table.min_speed_mps - 1e-6:
        raise ValueError(f"Extend the native speed grid below {min(lap.speed_mps):.2f} m/s for this track")
    write_qss_lap_csv(directory / "lap.csv", lap)
    return dict(track=track.name, track_sha256=digest, line=args.line, width_m=args.width,
                cached_line=hit, line_s=ready - started, qss_s=solved - ready,
                margin_m=args.margin, step_m=args.step, length_m=lap.line.track_length_m,
                lap_time_s=lap.lap_time_s, min_speed_mps=float(min(lap.speed_mps)),
                max_speed_mps=float(max(lap.speed_mps)),
                grid_limited=bool(max(lap.speed_mps) >= table.max_speed_mps-1e-6))


def run_ymd(args: argparse.Namespace, package: Path, folder: Path, fingerprint: str, workers: int) -> dict:
    """Use the same per-speed worker as the app, without collecting replay frames."""
    source = dict(package=package.as_posix(), boblib=BOBLIB.as_posix(),
                  fingerprint=fingerprint, refresh=args.refresh, published_run=folder.name.removeprefix(".pending-"))
    results = ymd.generate(source, folder, args.speeds, workers, threading.Event(), lambda *_: None)
    failed = [item['speed'] for item in results if item["status"] != "finished"]
    if failed:
        raise ValueError(f"Unresolved native YMD slices at {failed} m/s. See logs under {folder}")
    with (folder / "ymd.csv").open("w", newline="") as stream:
        fields = ["speed", "beta_deg", "steering_deg", "ay", "yaw_moment_Nm", "holding_torque_Nm", "pedal",
                  "yaw_rate", "residual_max", "locked"]
        writer = csv.DictWriter(stream, fields, extrasaction="ignore")
        writer.writeheader()
        for speed in args.speeds:
            report = json.loads((folder / f"v{speed:g}" / "report.json").read_bytes())
            writer.writerows(report["cases"])
    return dict(cached_slices=sum(r["cached"] for r in results), slices=results)


def study_identity(args: argparse.Namespace, package: Path, kind: str, paired: bool) -> dict:
    """Use identical fingerprints for solving, caching and reusing comparison evidence."""
    identity = cache.identity(package, BOBLIB, kind)
    if paired:
        identity.update(runtime=cache.digest(BOBLIB / "Tools/native/dae_system.py"))
        if kind == "ggv" and args.ay_max is None:
            identity.update(ggv_worker=cache.digest(Path(ggv.__file__)), retry=cache.digest(ggv.RETRY),
                            section_worker=cache.digest(sections.WORKER))
    elif "_build/model_JacLSJac1.bin" in identity["files"]:
        raise ValueError("Pass the LiteDirect FMU itself for a paired study")
    if args.ay_max is not None:
        identity = dict(identity, section_worker=cache.digest(sections.WORKER),
                        sections=cache.digest(Path(sections.__file__)))
    return identity


def run(args: argparse.Namespace, *, paired_reference: bool = False) -> Path:
    """Execute a study for an explicitly selected compiled calibration."""
    start = time.perf_counter()
    kind = "ymd" if args.study == "ymd" else "ggv"
    root = output_path(args.out.resolve())
    reference = evidence = contract = None
    archive = None
    original_fit = None
    if args.package.suffix.lower() == ".fmu":
        from bobsim.interfaces.equations import lite

        archive = args.package.resolve()
        expected = os.getenv("BOBSIM_LITE_SHA256")
        if expected and cache.digest(archive) != expected:
            raise ValueError("The selected LiteDirect vehicle has changed")
        package, full = lite.prepare(archive, root, kind, BOBLIB, args.fmu_source)
        if args.wide_front_fit:
            from bobsim.interfaces.equations.actuation import wide_front

            original_fit = package
            package = wide_front(package, BOBLIB)
    elif args.package == Path("reference"):
        from bobsim.interfaces.equations.reference import prepare
        package = prepare(root, kind)
    else:
        package = args.package.resolve()
    identity = study_identity(args, package, kind, paired_reference or archive is not None)
    fingerprint = cache.key(identity)
    if archive:
        from bobsim.interfaces.equations import qualification

        full_key = cache.key(study_identity(args, full, kind, True))
        digest = json.loads((package / "system.json").read_bytes())["archive_sha256"]
        if expected and digest != expected:
            raise ValueError("The selected LiteDirect vehicle has changed")
        contract = qualification.contract(args, digest, fingerprint, full_key)
        domain = qualification.domain(args)
        if args.validation != "paired":
            evidence = qualification.find(root, contract, domain)
        if evidence:
            print(f"LiteDirect qualified by {evidence['run']}", flush=True)
        elif args.validation == "qualified":
            raise ValueError("No matching LiteDirect qualification for this study domain. Use --validation paired.")
        else:
            request = argparse.Namespace(**vars(args))
            request.package, request.refresh = full, False
            reference = run(request, paired_reference=True)
    destination = root / f"{args.study}-{uuid4().hex}"
    directory = destination.with_name(".pending-" + destination.name) if archive else destination
    directory.mkdir(parents=True)
    # The reference GGV and YMD workers peaked at 0.65 and 0.76 GiB on Linux.
    tasks = len(args.speeds) * (args.directions if kind == "ggv" else 1)
    if args.ay_max is not None:
        tasks = 2 * len(args.speeds)
    workers = worker_budget(min(tasks, args.workers), memory_per_worker=GIB)["workers"]
    report = dict(study=args.study, fingerprint=fingerprint, speeds_mps=args.speeds,
                  workers=workers, requested_workers=args.workers,
                  model=identity["model"], package=package.as_posix())
    if paired_reference:
        report["archive_sha256"] = json.loads((package / "system.json").read_bytes())["archive_sha256"]
    if archive:
        report.update(archive=archive.as_posix(), archive_sha256=cache.digest(archive))
        if args.wide_front_fit:
            from bobsim.interfaces.equations.actuation import UPPER_RAD

            report["front_fit_upper_rad"] = UPPER_RAD
        if report["archive_sha256"] != json.loads((package / "system.json").read_bytes())["archive_sha256"]:
            raise ValueError("FMU changed during the reference study")
    cache.write_json(directory / "source.json", identity)
    if not archive:
        print(f"Output: {directory}", flush=True)
    ready = time.perf_counter()
    report["preparation_s"] = ready - start
    if args.ay_max is not None:
        report.update(sections.solve(package, root / ".section-cache" / fingerprint, directory,
                                     args.speeds, args.ay_max, args.ay_points, workers, args.refresh))
    elif kind == "ggv":
        rays, hits = ggv.solve(package, BOBLIB, root / ".ggv-cache" / fingerprint,
                              args.speeds, args.directions, workers, args.refresh, args.allow_inner, original_fit)
        inner = [(r["speed"], r["angle"]) for r in rays if r["status"] == "feasible_only"]
        report.update(cached_rays=hits, rays=len(rays), directions=args.directions, feasible_only=inner,
                      axial_only=args.directions == 4)
        cache.write_json(directory / "rays.json", rays)
        ggv.write_map(directory / "ggv.csv", rays)
        if args.study == "lap":
            report["ggv_s"] = time.perf_counter() - ready
            report.update(run_lap(args, directory))
    else:
        report.update(run_ymd(args, package, directory, fingerprint, workers))
    solved = time.perf_counter()
    if reference:
        from bobsim.interfaces.equations import parity

        try:
            check = parity.audit(directory, report, reference)
            if check["reference_fingerprint"] != contract["reference_fingerprint"]:
                raise ValueError("Reference changed during qualification")
        except ValueError:
            qualification.revoke(root, contract)
            raise
        report.update(validation="paired", parity=check, validation_s=time.perf_counter() - solved)
    elif evidence:
        if qualification.find(root, contract, domain) != evidence:
            raise ValueError("LiteDirect qualification changed during solve")
        report.update(validation="qualified", qualification=evidence, validation_s=time.perf_counter() - solved)
    if archive:
        report["csv_sha256"] = cache.digest(directory / f"{args.study}.csv")
    report.update(wall_s=time.perf_counter() - start, study_s=solved - ready)
    cache.write_json(directory / "summary.json", report)
    if archive:
        directory.rename(destination)
        if reference:
            qualification.record(destination, contract, domain)
        print(f"Output: {destination}", flush=True)
    print(json.dumps(report, indent=2))
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=("ggv", "ymd", "lap"))
    parser.add_argument("package", type=Path, help="reference, trusted BobLib DAE package or LiteDirect FMU")
    parser.add_argument("--validation", choices=("auto", "paired", "qualified"), default="auto",
                        help="Reuse matching FMU qualification, require a comparison, or require prior qualification")
    parser.add_argument("--fmu-source", type=Path, help="Matching LiteDirect build's model/source folder")
    parser.add_argument("--speeds", type=float, nargs="+", required=True, help="Distinct speeds in m/s")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--out", type=Path, default=ROOT / "bobsim/analyses/envelope/Build/native")
    parser.add_argument("--refresh", action="store_true", help="Recompute without reading previous results")
    parser.add_argument("--wide-front-fit", action="store_true",
                        help="Refit the front suspension up to 0.20 rad for radial LiteDirect studies")
    parser.add_argument("--directions", type=int, help="GGV rays per speed (8 for LiteDirect laps, otherwise 4)")
    parser.add_argument("--ay-max", type=float, help="Solve both longitudinal limits out to ±AY_MAX in m/s²")
    parser.add_argument("--ay-points", type=int, help="Odd number of signed lateral samples including zero (321)")
    parser.add_argument("--allow-inner", action="store_true",
                        help="Allow verified feasible points where the solver could not prove a GGV limit")
    parser.add_argument("--track", type=Path, default=ROOT / "bobsim/tracks/endurance_michigan_2019.csv")
    parser.add_argument("--width", type=float, help="Vehicle width in metres, required for lap")
    parser.add_argument("--margin", type=float, default=0.15)
    parser.add_argument("--step", type=float, default=1.0)
    parser.add_argument("--line", choices=["centerline", "minimum_curvature"], default="minimum_curvature")
    args = parser.parse_args()
    radial = args.study != "ymd" and args.ay_max is None
    if args.wide_front_fit and (args.package.suffix.lower() != ".fmu" or not radial):
        parser.error("--wide-front-fit requires a radial GGV or lap with a LiteDirect FMU")
    if args.directions is None:
        args.directions = 8 if args.study == "lap" and args.package.suffix.lower() == ".fmu" else 4
    if args.validation != "auto" and args.package.suffix.lower() != ".fmu":
        parser.error("--validation requires a LiteDirect FMU")
    if args.fmu_source and args.package.suffix.lower() != ".fmu":
        parser.error("--fmu-source requires a LiteDirect FMU")
    if args.package.suffix.lower() == ".fmu" and args.allow_inner:
        parser.error("FMU studies require verified limits")
    if args.ay_points is not None and args.ay_max is None:
        parser.error("--ay-points requires --ay-max")
    if args.ay_max is not None:
        if args.ay_points is None:
            args.ay_points = 321
        if args.study != "ggv" or args.allow_inner or args.directions != 4:
            parser.error("Fixed lateral sections require ggv without radial options")
        if not 0 < args.ay_max <= 40 or not 3 <= args.ay_points <= 2001 or not args.ay_points % 2:
            parser.error("Use 0 < --ay-max <= 40 m/s² and an odd --ay-points from 3 to 2001")
    if os.getenv("BOBSIM_VEHICLE"):
        parser.error("The native package embeds its calibration. Unset BOBSIM_VEHICLE to use this export.")
    if (not 1 <= args.workers <= 8 or not 4 <= args.directions <= 360 or args.directions % 4
            or any(not 0 < v <= 100 for v in args.speeds)
            or len({f"{v:g}" for v in args.speeds}) != len(args.speeds)):
        parser.error("Use 1–8 workers, 4–360 directions divisible by four and distinct speeds in (0, 100] m/s")
    if args.study == "lap" and (len(args.speeds) < 2 or not args.width or args.width <= 0 or args.margin < 0
                                or args.step <= 0 or not all(map(math.isfinite, (args.width, args.margin, args.step)))):
        parser.error("A lap needs at least two speeds, positive --width and --step and a nonnegative --margin")
    args.speeds.sort()
    try:
        run(args)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
