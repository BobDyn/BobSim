"""Signed, fixed-lateral-acceleration cuts through the native GGV surface."""

from concurrent.futures import ThreadPoolExecutor
import csv
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from bobsim.interfaces.equations import cache

WORKER = Path(__file__).with_name("section_worker.py")


def validate(rows: dict, side: int, step: float, count: int) -> None:
    """Reject gaps and invalid extrema before publishing a signed half-slice."""
    for direction in (1, -1):
        branch = rows[str(direction)]
        for index in range(count + 1):
            ay = index * side * step
            point = branch.get(str(index))
            if point is None:
                raise ValueError(f"Missing {'drive' if direction == 1 else 'brake'} limit at ay={ay:g} m/s²")
            kind = point["kind"]
            valid = (
                (kind == "pedal" and direction == 1 and abs(point["controls"][0] - 1) < 1e-7)
                or (kind == "stationary" and direction * point["curvature"] < 0)
                or (kind == "breakaway" and direction == -1 and abs(point["state"][41]) < 1e-6)
            )
            if not (
                valid
                and point["ay"] == ay
                and math.isfinite(point["ax"])
                and 0 <= point["residual"] < 1e-6
                and 0 <= point["post"] < 1e-6
            ):
                raise ValueError(f"Invalid {kind} at ay={ay:g} m/s²")
            if direction == -1 and point["ax"] > rows["1"][str(index)]["ax"]:
                raise ValueError(f"Reversed limits at ay={ay:g} m/s²")


def solve(
    package: Path,
    folder: Path,
    directory: Path,
    speeds: list[float],
    limit: float,
    samples: int,
    workers: int,
    refresh: bool,
) -> dict:
    """Compute both turn directions in separate processes, assembling in grid order."""
    count = samples // 2
    step = limit / count
    folder.mkdir(parents=True, exist_ok=True)

    def half_slice(job):
        speed, side = job
        request = dict(speed=speed, side=side, step=step, count=count)
        path = folder / cache.key(request)
        if not refresh:
            rows = cache.read_result(path, request)
            if rows is not None:
                try:
                    validate(rows, side, step, count)
                    return rows, True
                except (ValueError, KeyError, TypeError, IndexError):
                    pass
        log = directory / f"section-{speed:g}-{side}.log"
        with TemporaryDirectory(dir=folder) as tmp, log.open("w") as stream:
            output = Path(tmp) / "section.json"
            cmd = [sys.executable, str(WORKER), str(package), str(speed), str(side), str(step), str(count), str(output)]
            subprocess.run(
                cmd,
                stdout=stream,
                stderr=subprocess.STDOUT,
                check=True,
                env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONHASHSEED="0"),
            )
            rows = json.loads(output.read_bytes())
            try:
                validate(rows, side, step, count)
            except ValueError as exc:
                raise ValueError(f"{speed:g} m/s: {exc}. See {log}") from exc
        cache.save_result(path, request, rows)
        print(f"Solved {speed:g} m/s, side {side:+}", flush=True)
        return rows, False

    jobs = [(speed, side) for speed in speeds for side in (-1, 1)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = dict(zip(jobs, pool.map(half_slice, jobs), strict=True))
    table = []
    audits = []
    for speed in speeds:
        for branch in ("1", "-1"):
            center = [results[speed, side][0][branch]["0"]["ax"] for side in (-1, 1)]
            if abs(center[0] - center[1]) > 1e-6:
                raise ValueError(f"Inconsistent straight-line limits at {speed:g} m/s")
        for i in range(-count, count + 1):
            rows = results[speed, -1 if i < 0 else 1][0]
            drive, brake = (rows[key][str(abs(i))] for key in ("1", "-1"))
            table.append((speed, i * step, drive["ax"], brake["ax"]))
            audits.append(dict(speed_mps=speed, ay_mps2=i * step, drive=drive, brake=brake))
    cache.write_json(directory / "sections.json", audits)
    with (directory / "ggv.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("speed_mps", "ay_mps2", "ax_accel_mps2", "ax_brake_mps2"))
        writer.writerows(table)
    return dict(
        method="fixed_ay",
        ay_max_mps2=limit,
        samples_per_speed=samples,
        rows=len(table),
        cached_half_slices=sum(hit for _, hit in results.values()),
        lateral_limit_solved=False,
        csv_sha256=cache.digest(directory / "ggv.csv"),
    )
