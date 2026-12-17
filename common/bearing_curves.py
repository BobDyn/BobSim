"""Passive signed bearing tables shared by setup migration and native calibration."""
from __future__ import annotations

import math

CAPACITY = 64


def validate_table(value, label: str = "Bearing curve") -> list[list[float]]:
    """Return finite SI rows with positive slopes and an explicit unloaded origin."""
    if not isinstance(value, list) or not 2 <= len(value) <= CAPACITY:
        raise ValueError(f"{label}: provide 2–{CAPACITY} points")
    rows = []
    for row in value:
        if (not isinstance(row, (list, tuple)) or len(row) != 2
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in row)):
            raise ValueError(f"{label}: each point needs two finite numbers")
        rows.append([float(v) for v in row])
    if [0., 0.] not in rows:
        raise ValueError(f"{label}: include the unloaded origin (0, 0)")
    if any(b[0] <= a[0] or b[1] <= a[1] for a, b in zip(rows, rows[1:])):
        raise ValueError(f"{label}: deflection and load must both increase strictly (positive stiffness)")
    return rows


def bearing_table(compliance: dict, law: str, axis: str) -> list[list[float]]:
    """Read a table or migrate an existing linear stiffness without changing its law."""
    value = compliance.get(law + "_tables", {}).get(axis)
    if value is None:
        extent, default = (.001, 1e7) if law == "translation" else (.01, 1e5)
        stiffness = compliance.get(law + "_stiffness", {}).get(axis, default)
        if (isinstance(stiffness, bool) or not isinstance(stiffness, (int, float))
                or not math.isfinite(stiffness) or stiffness <= 0):
            raise ValueError(f"Set positive bearing {law} stiffness about {axis.upper()}")
        value = [[-extent, -extent * stiffness], [0., 0.], [extent, extent * stiffness]]
    return validate_table(value, f"{law.title()} {axis.upper()} bearing curve")


def normalize(compliance: dict) -> None:
    """Migrate linear calibration to authoritative tables, retaining enablement."""
    compliance.setdefault("enabled", False)
    for law in ("translation", "rotation"):
        tables = {axis: bearing_table(compliance, law, axis) for axis in "xyz"}
        compliance[law + "_tables"] = tables
        compliance.pop(law + "_stiffness", None)


def center_stiffness(rows: list[list[float]]) -> float:
    """Mean one-sided neutral slope, matching BobLib's damping calibration."""
    index = rows.index([0., 0.])
    slopes = [(b[1] - a[1]) / (b[0] - a[0]) for i, (a, b) in enumerate(zip(rows, rows[1:]))
              if i in (index - 1, index)]
    return sum(slopes) / len(slopes)
