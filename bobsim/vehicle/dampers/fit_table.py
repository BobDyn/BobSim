"""Convert measured adjuster sweeps to a standard BobSim damper table."""

from __future__ import annotations

import argparse
import csv
from hashlib import sha256
from io import StringIO
import math
from pathlib import Path

import numpy as np
from scipy.spatial import Delaunay, QhullError
import yaml

from bobsim.vehicle.damper_curves import resolve_damper_curve

Setting = tuple[float, float]
COLUMNS = ("low_speed", "high_speed", "velocity_mps", "force_n")


def _weights(points: list[Setting], target: Setting) -> dict[Setting, float]:
    """Interpolate a single adjuster sweep or a two-dimensional measured region."""
    if not all(math.isfinite(x) for x in target):
        raise ValueError("Adjuster settings must be finite")
    if target in points:
        return {target: 1.0}
    coordinates = np.asarray(points, dtype=float)
    span = np.ptp(coordinates, axis=0)
    if (span == 0).any():
        for a, b in zip(points, points[1:]):
            if all(x <= y <= z for x, y, z in zip(a, target, b, strict=True)):
                axis = int(span.argmax())
                w = (target[axis] - a[axis]) / (b[axis] - a[axis])
                return {a: 1 - w, b: w}
        raise ValueError(f"Setting {target} falls outside the measured sweep")

    # Normalize clicks and turns before triangulating so their units do not set the metric.
    origin = coordinates.min(axis=0)
    try:
        mesh = Delaunay((coordinates - origin) / span)
    except QhullError as exc:
        raise ValueError("Two-axis interpolation needs three non-collinear settings") from exc
    point = (np.asarray(target) - origin) / span
    triangle = int(mesh.find_simplex(point).item())
    if triangle < 0:
        raise ValueError(f"Setting {target} falls outside the measured region")
    transform = mesh.transform[triangle]
    first = transform[:2] @ (point - transform[2])
    weights = np.maximum(0, np.append(first, 1 - first.sum()))
    return {points[i]: float(w) for i, w in zip(mesh.simplices[triangle], weights / weights.sum(), strict=True)
            if w > 0}


def fit_table(raw: bytes, compression: Setting, rebound: Setting) -> dict:
    """Blend signed force samples on a common shaft velocity grid."""
    rows = csv.DictReader(StringIO(raw.decode("utf-8-sig")))
    if rows.fieldnames != list(COLUMNS):
        raise ValueError(f"Expected CSV columns {','.join(COLUMNS)}")
    samples: dict[Setting, dict[float, float]] = {}
    for row in rows:
        if None in row or any(not row[k] for k in COLUMNS):
            raise ValueError(f"Incomplete or extra fields at row {rows.line_num}")
        low, high, speed, force = (float(row[k]) for k in COLUMNS)
        if not all(math.isfinite(x) for x in (low, high, speed, force)):
            raise ValueError(f"Nonfinite measurement at row {rows.line_num}")
        curve = samples.setdefault((low, high), {})
        if speed in curve:
            raise ValueError(f"Duplicate velocity at row {rows.line_num}")
        curve[speed] = force
    if not samples:
        raise ValueError("No measured curves")
    points = sorted(samples)
    grid = sorted(samples[points[0]])
    for curve in samples.values():
        if sorted(curve) != grid:
            raise ValueError("All measured curves must share the same shaft velocity grid")
        resolve_damper_curve({"damper_table": {"table": sorted(curve.items())}})

    positive = _weights(points, compression)
    negative = _weights(points, rebound)
    table = []
    for speed in grid:
        blend = positive if speed >= 0 else negative
        table.append([speed, sum(w * samples[p][speed] for p, w in blend.items())])
    source = f"sha256={sha256(raw).hexdigest()} compression={compression} rebound={rebound}"
    result = {"damper_table": {"source": source, "table": table}}
    resolve_damper_curve(result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    for branch in ("compression", "rebound"):
        parser.add_argument(f"--{branch}", type=float, nargs=2, metavar=("LOW", "HIGH"), required=True)
    args = parser.parse_args()
    try:
        result = fit_table(args.csv.read_bytes(), tuple(args.compression), tuple(args.rebound))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(yaml.safe_dump(result, sort_keys=False), end="")


if __name__ == "__main__":
    main()
