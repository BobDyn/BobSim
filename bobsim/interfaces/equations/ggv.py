"""Batch native BobLib boundary solves and project closed polar maps into QSS tables."""
from __future__ import annotations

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


RETRY = Path(__file__).with_name("ray_retry.py")


def accepted(row: dict, speed: float, angle: float, inner: bool = False) -> bool:
    """Require a physical bound in the requested direction, including the post-event audit."""
    b = row.get("boundary")
    valid = row.get("status") in ("active_control_bound", "verified_local_peak", "operating_bound_bracket")
    if not b or not (valid or (inner and row.get("status") == "feasible_only")):
        return False
    x, y = b["ax"], b["ay"]
    theta = math.radians(angle)
    return (row["speed"] == speed == b["speed"] and row["angle"] == angle
            and b["accepted"] and b["mode_valid"] and 0 <= b["residual_max"] < 1e-6
            and 0 <= b["post_event_residual_max"] < 1e-6
            and math.isfinite(x) and math.isfinite(y)
            and x * math.cos(theta) + y * math.sin(theta) > 0
            and abs(x * math.sin(theta) - y * math.cos(theta)) < 1e-6)


def solve(package: Path, boblib: Path, folder: Path, speeds: list[float], directions: int,
          workers: int, refresh: bool = False, inner: bool = False,
          original_fit: Path | None = None) -> tuple[list[dict], int]:
    """Reuse individual accepted rays across grids, speeds and track changes."""
    angles = [360.0 * i / directions for i in range(directions)]
    requests = {(v, a): dict(speed=v, angle=a) for v in speeds for a in angles}
    solved = {}
    missing: dict[tuple[float, ...], list[float]] = {}
    for speed in speeds:
        gaps = []
        for angle in angles:
            request = requests[speed, angle]
            row = None if refresh else cache.read_result(folder / cache.key(request), request)
            if row and accepted(row, speed, angle, inner):
                solved[speed, angle] = row
            else:
                gaps.append(angle)
        if gaps:
            missing.setdefault(tuple(gaps), []).append(speed)
    hits = len(solved)
    folder.mkdir(parents=True, exist_ok=True)
    for group, velocities in missing.items():
        # The high-speed rays share one initialization batch. Queue it first
        # so its longer continuation solves overlap the low-speed batches.
        velocities.sort(reverse=True)
        with TemporaryDirectory(dir=folder) as work:
            output = Path(work) / "batch"
            cmd = [sys.executable, str(boblib / "Tests/benchmark_native_ggv_batches.py"), str(package), str(output),
                   "--workers", str(workers), "--angles", *map(str, group), "--speeds", *map(str, velocities)]
            subprocess.run(cmd, check=True, env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1"))
            report = json.loads((output / "report.json").read_text())

            assembly = report.get("package_metadata", {}).get("assembly")

            def retry_missing(row):
                if row.get("boundary") or assembly not in ("MBD", "LiteDirect"):
                    return row
                retry = Path(work) / f"retry-{row['speed']}-{row['angle']}.json"
                args = [sys.executable, str(RETRY), str(package), str(row["speed"]), str(row["angle"]), str(retry)]
                if original_fit:
                    args.extend(["refit", str(original_fit)])
                subprocess.run(args, check=True, timeout=360,
                               env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1"))
                return json.loads(retry.read_bytes())

            with ThreadPoolExecutor(max_workers=workers) as pool:
                rows = list(pool.map(retry_missing, report["rays"]))
            for row in rows:
                point = row["speed"], row["angle"]
                request = requests[point]
                if inner and row["status"] == "unresolved_solver_limit" and row.get("best_feasible"):
                    row = dict(row, boundary=row["best_feasible"], status="feasible_only")
                if accepted(row, *point, inner=inner):
                    b = row["boundary"]
                    # Store the audited endpoint, not the iterative solver's trial states.
                    row = dict(request, status=row["status"], boundary={
                        name: b[name] for name in ("ax", "ay", "speed", "accepted", "mode_valid", "residual_max",
                                                    "post_event_residual_max", "controls", "outputs")
                    })
                    if "locked" in b:
                        row["boundary"]["locked"] = b["locked"]
                    cache.save_result(folder / cache.key(request), request, row)
                    solved[point] = row
            if any((v, a) not in solved for v in velocities for a in group):
                for log in output.glob("*.log"):
                    if log.stat().st_size:
                        print(log.read_text(errors="replace")[-500:], file=sys.stderr)
    gaps_left = requests.keys() - solved.keys()
    if gaps_left:
        raise ValueError(f"Unresolved GGV points (m/s, deg): {sorted(gaps_left)}. Accepted points retained for retry.")
    return [solved[p] for p in requests], hits


def section(rays: list[dict]) -> list[tuple[float, float, float]]:
    """Intersect a signed radial polygon with lines of constant lateral acceleration.

    Follow only the interval containing zero longitudinal acceleration. The
    pure cornering rays bound the range even if a combined-load ray extends
    farther laterally. Preserve the breakpoints on both sides of the polygon.
    """
    points = [(r["boundary"]["ax"], r["boundary"]["ay"]) for r in rays]
    quarter = len(points) // 4
    low, high = points[3 * quarter][1], points[quarter][1]
    rows = []
    for y in sorted({y for _, y in points if low <= y <= high}):
        xs = []
        for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
            if y == y0:
                xs.append(x0)
            if min(y0, y1) < y < max(y0, y1):
                xs.append(x0 + (x1 - x0) * (y - y0) / (y1 - y0))
        rows.append((y, min(x for x in xs if x >= 0), max(x for x in xs if x <= 0)))
    return rows


def write_map(path: Path, rays: list[dict]) -> None:
    """Write the existing signed GGVMap exchange format."""
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("speed_mps", "ay_mps2", "ax_accel_mps2", "ax_brake_mps2"))
        for speed in sorted({row["speed"] for row in rays}):
            for row in section([r for r in rays if r["speed"] == speed]):
                writer.writerow((speed, *row))
