"""Resolve damper settings to passive, compression-positive shaft force tables."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import uuid
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.spatial import Delaunay

from common.vehicle_io import repo_root


DAMPER_CORNERS = {"fl": "frontLeft", "fr": "frontRight", "rl": "rearLeft", "rr": "rearRight"}
_PDF_DATASET = "ttx25_mkii_c12_r12_pdf_v1"
_SPA_DATASET = "ttx25_spa_2026_05_27_experimental"


@dataclass(frozen=True)
class ResolvedDamperCurve:
    """Positive input is shaft shortening; positive output resists shortening.

    Extrapolation uses the terminal segment, matching BobLib's CombiTable1Ds.
    The metadata records the measured range; extrapolated forces are predictions.
    """

    table: tuple[tuple[float, float], ...]
    provenance: Mapping[str, Any]

    def force(self, compression_velocity_mps: float) -> float:
        return interpolate_force(self.table, compression_velocity_mps)

    @property
    def velocity_limits(self) -> tuple[float, float]:
        return self.table[0][0], self.table[-1][0]


def interpolate_force(table: Sequence[Sequence[float]], velocity: float) -> float:
    """Piecewise linear interpolation and terminal-slope extrapolation."""
    i = max(0, min(bisect_right([row[0] for row in table], velocity) - 1, len(table) - 2))
    x0, y0 = table[i]
    x1, y1 = table[i + 1]
    return float(y0 + (velocity - x0) * (y1 - y0) / (x1 - x0))


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def _validate_table(value: Any) -> tuple[tuple[float, float], ...]:
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        raise ValueError("damper_table.table needs at least three [velocity_mps, force_n] rows")
    rows = []
    for row in value:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise ValueError("Each damper row must contain [velocity_mps, force_n]")
        rows.append((_number(row[0], "damper velocity"), _number(row[1], "damper force")))
    if any(b[0] <= a[0] for a, b in zip(rows, rows[1:])):
        raise ValueError("Damper velocities must be strictly increasing")
    if rows[0][0] >= 0 or rows[-1][0] <= 0 or (0.0, 0.0) not in rows:
        raise ValueError("Damper table must cover rebound and compression and include [0, 0]")
    if any(v * f < 0 for v, f in rows):
        raise ValueError("Damper force must resist motion: velocity * force must be nonnegative")
    if rows[1][1] < rows[0][1] or rows[-1][1] < rows[-2][1]:
        raise ValueError("Terminal damper slopes must be nonnegative for passive extrapolation")
    return tuple(rows)


def _keys(config: Mapping[str, Any], allowed: set[str], label: str) -> None:
    extra = set(config) - allowed
    if extra:
        raise ValueError(f"Unknown {label} fields: {', '.join(sorted(extra))}")


def _adjusters(settings: Any, direction: str) -> tuple[Any, float, float]:
    if not isinstance(settings, Mapping):
        raise ValueError(f"damper.{direction} must specify valve and adjuster settings")
    _keys(settings, {"valve", "low_speed_clicks_from_closed", "high_speed_turns_from_open"}, direction)
    valve = settings.get("valve")
    ls = _number(settings.get("low_speed_clicks_from_closed"), f"{direction} low-speed clicks")
    hs = _number(settings.get("high_speed_turns_from_open"), f"{direction} high-speed turns")
    if not ls.is_integer():
        raise ValueError("Low-speed clicks must be integers")
    return valve, ls, hs


def _branch(dataset: Mapping[str, Any], settings: Any, direction: str) -> tuple[list[float], dict[str, Any]]:
    valve, ls, hs = _adjusters(settings, direction)
    candidates = [c for c in dataset["curves"] if c["direction"] == direction and c["valve"] == valve]
    if not candidates:
        raise ValueError(f"Unsupported {direction} valve {valve!r} in {dataset['id']}")
    # Only interpolate along an actually measured sweep, never across its missing interior.
    # Compare turns with a tolerance: the app and computed configs may not round-trip 4.3 exactly.
    if math.isclose(hs, 4.3):
        candidates = [c for c in candidates if math.isclose(c["high_speed_turns_from_open"], 4.3)]
        axis, target = "low_speed_clicks_from_closed", ls
    elif ls == 0:
        candidates = [c for c in candidates if c["low_speed_clicks_from_closed"] == 0]
        axis, target = "high_speed_turns_from_open", hs
    else:
        raise ValueError("TTX25 PDF supports HS=4.3 with LS=0..25, or LS=0 with HS=0..4.3; "
                         "this combination is unmeasured")
    candidates.sort(key=lambda c: c[axis])
    if not candidates or not candidates[0][axis] <= target <= candidates[-1][axis]:
        raise ValueError(f"Unsupported TTX25 {axis}={target}; no setting extrapolation is allowed")
    lo = max((c for c in candidates if c[axis] <= target), key=lambda c: c[axis])
    hi = min((c for c in candidates if c[axis] >= target), key=lambda c: c[axis])
    weight = 0.0 if lo[axis] == hi[axis] else (target - lo[axis]) / (hi[axis] - lo[axis])
    forces = [(1 - weight) * a + weight * b for a, b in zip(lo["force_n"], hi["force_n"])]
    return forces, {
        "settings": dict(settings), "interpolated": lo is not hi,
        "source_curves": [lo["id"]] if lo is hi else [lo["id"], hi["id"]],
        "upper_weight": weight,
    }


def _spa_table(
    dataset: Mapping[str, Any], config: Mapping[str, Any],
) -> tuple[list[list[float]], dict[str, Any]]:
    """Resolve an experimental table from the named tested shock."""
    specimen = config.get("specimen")
    specimens = dataset["specimens"]
    if not isinstance(specimen, str) or specimen not in specimens:
        raise ValueError(f"TTX25 SPA specimen must be one of {', '.join(specimens)}")
    samples = specimens[specimen]
    settings_grid = np.asarray([sample["setting"] for sample in samples], dtype=float)
    # Clicks and turns have different scales. Give both axes unit span.
    span = np.ptp(settings_grid, axis=0)
    mesh = Delaunay(settings_grid / span)
    speeds = dataset["velocity_mps"]
    table = [[0.0, 0.0]]
    details: dict[str, Any] = {"experimental": True, "specimen": specimen, "archive_sha256": dataset["archive_sha256"]}
    for direction, valve, sign in (("compression", "C12", 1), ("rebound", "R12", -1)):
        settings = config.get(direction)
        selected_valve, ls, hs = _adjusters(settings, direction)
        if selected_valve != valve:
            raise ValueError(f"Unsupported {direction} valve {selected_valve!r} in {dataset['id']}")
        point = np.array([ls, hs]) / span
        triangle = int(mesh.find_simplex(point).item())
        if triangle < 0:
            raise ValueError(f"TTX25 SPA {specimen} {direction} LS={ls:g}/HS={hs:g} is outside measured settings")
        transform = mesh.transform[triangle]
        first_weights = transform[:2] @ (point - transform[2])
        weights = np.append(first_weights, 1 - first_weights.sum())
        active = weights > 1e-12
        weights = weights[active]
        weights /= weights.sum()
        sources = [samples[int(i)] for i in mesh.simplices[triangle][active]]
        forces = weights @ np.asarray([s[f"{direction}_force_n"] for s in sources], dtype=float)

        # These raw sweeps can retain preload near zero. Keep the passive tail
        # and connect it to the origin without changing any retained force.
        first = max((i + 1 for i, force in enumerate(forces) if force < 0), default=0)
        if len(speeds) - first < 2:
            raise ValueError(f"TTX25 SPA {specimen} {direction} has insufficient passive force samples")
        table.extend(
            [sign * speed, sign * float(force)] for speed, force in zip(speeds[first:], forces[first:], strict=True)
        )
        details[direction] = {
            "settings": dict(settings),
            "interpolated": len(sources) > 1,
            "source_curves": [
                {"setting": s["setting"], "runs": s["runs"], "weight": float(weight)}
                for s, weight in zip(sources, weights, strict=True)
            ],
            "first_supported_speed_mps": speeds[first],
        }
    return sorted(table), details


def resolve_damper_curve(shock: Mapping[str, Any]) -> ResolvedDamperCurve:
    """Resolve exactly one legacy table or named TTX25 configuration."""
    if ("damper" in shock) == ("damper_table" in shock):
        raise ValueError("Specify exactly one of shock.damper or shock.damper_table")
    if "damper_table" in shock:
        table = shock["damper_table"]
        if not isinstance(table, Mapping):
            raise ValueError("damper_table must contain a table mapping")
        provenance = {"model": "table"}
        if "source" in table:
            source = table["source"]
            if not isinstance(source, str) or not source.strip():
                raise ValueError("damper_table.source must be a nonempty description")
            provenance["source"] = source
        return ResolvedDamperCurve(_validate_table(table.get("table")), provenance)
    config = shock["damper"]
    if not isinstance(config, Mapping):
        raise ValueError("shock.damper must be a mapping")
    dataset_id = config.get("dataset")
    spa = dataset_id == _SPA_DATASET
    allowed = {"model", "dataset", "compression", "rebound"}
    if spa:
        allowed.add("specimen")
    _keys(config, allowed, "damper")
    if config.get("model") != "ohlins_ttx25_mkii":
        raise ValueError(f"Unsupported damper model {config.get('model')!r}")
    if dataset_id not in (_PDF_DATASET, _SPA_DATASET):
        raise ValueError(f"Supported datasets: {_PDF_DATASET}, {_SPA_DATASET}")
    path = repo_root() / "common" / "damper_data" / f"{dataset_id}.json"
    raw = path.read_bytes()
    dataset = json.loads(raw)
    grid = dataset["velocity_mps"]
    if (dataset.get("id") != dataset_id or len(grid) < 2 or (grid[0] <= 0 if spa else grid[0] != 0)
            or any(not math.isfinite(v) for v in grid)
            or any(b <= a for a, b in zip(grid, grid[1:]))):
        raise ValueError("Invalid TTX25 dataset velocity grid or identity")
    if spa:
        table, details = _spa_table(dataset, config)
    else:
        for item in dataset["curves"]:
            values = item["force_n"]
            if (len(values) != len(grid) or values[0] != 0
                    or any(not math.isfinite(f) or f < 0 for f in values)
                    or any(b < a for a, b in zip(values, values[1:]))):
                raise ValueError(f"Invalid TTX25 dataset force samples: {item['id']}")
        compression, cp = _branch(dataset, config.get("compression"), "compression")
        rebound, rp = _branch(dataset, config.get("rebound"), "rebound")
        table = [[-v, -f] for v, f in reversed(list(zip(grid[1:], rebound[1:])))]
        table += list(map(list, zip(grid, compression)))
        details = {"compression": cp, "rebound": rp}
    return ResolvedDamperCurve(_validate_table(table), {
        "model": config["model"], "dataset": dataset["id"],
        "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "source": dataset["source"], "limitations": dataset["limitations"],
        **details,
        "measured_max_speed_mps": grid[-1],
        "extrapolation": "last_two_points",
    })


def resolve_axle_damper_curves(shock: Mapping[str, Any]) -> tuple[ResolvedDamperCurve, ResolvedDamperCurve]:
    """Return the left and right curves, using the axle curve when no sides are set."""
    shared = resolve_damper_curve(shock)
    if "damper_by_side" not in shock:
        return shared, shared
    sides = shock["damper_by_side"]
    if not isinstance(sides, Mapping) or set(sides) != {"left", "right"}:
        raise ValueError("shock.damper_by_side must specify left and right curves")
    if any(not isinstance(sides[side], Mapping) for side in ("left", "right")):
        raise ValueError("Each shock.damper_by_side entry must be a mapping")
    for side in ("left", "right"):
        _keys(sides[side], {"damper", "damper_table"}, f"damper_by_side.{side}")
    return resolve_damper_curve(sides["left"]), resolve_damper_curve(sides["right"])


def vehicle_damper_provenance(data: Mapping[str, Any]) -> dict[str, Any]:
    """Serializable active tables and provenance, keyed by axle or corner."""
    shocks = {axle: data[axle]["actuation"]["shock"] for axle in ("front", "rear")}
    corners = any("damper_by_side" in shock for shock in shocks.values())
    result = {}
    for axle, shock in shocks.items():
        left, right = resolve_axle_damper_curves(shock)
        curves = {axle + "Left": left, axle + "Right": right} if corners else {axle: left}
        result.update({key: {**curve.provenance, "table": curve.table} for key, curve in curves.items()})
    return result


def write_runtime_damper_file(data: Mapping[str, Any], build_dir: Path) -> Path:
    """Write MSL named tables loaded by the dynamic VehicleSim at startup."""
    sections = ["#1"]
    for name, curve in vehicle_damper_provenance(data).items():
        table = curve["table"]
        sections.append(f"double {name}({len(table)},2)")
        sections.extend(f"{speed:.15g} {force:.15g}" for speed, force in table)
    destination = build_dir / "damper_tables.txt"
    build_dir.mkdir(parents=True, exist_ok=True)
    temporary = build_dir / f".damper_tables.{uuid.uuid4().hex}.tmp"
    try:
        temporary.write_text("\n".join(sections) + "\n", encoding="ascii")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def main() -> None:
    """Inspect resolved curves and provenance without modifying the vehicle."""
    import argparse
    from pathlib import Path
    from common.vehicle_io import load_yaml

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("vehicle", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = load_yaml(args.vehicle)
    payload = json.dumps(vehicle_damper_provenance(data), indent=2) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
