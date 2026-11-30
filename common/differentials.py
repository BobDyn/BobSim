"""Generic differential setups shared by the editor and native runner.

Values are engineering starting points, not measured hardware calibrations.
Inactive settings stay in the vehicle so switching architecture preserves tuning.
"""
from __future__ import annotations

import math

PLATE_DEFAULTS = {
    "diff_T_preload": 20.0,
    "diff_lockFractionAccel": 0.35,
    "diff_lockFractionDecel": 0.15,
    "diff_kineticFrictionRatio": 0.85,
}
HELICAL_DEFAULTS = {
    "diff_driveTorqueBiasRatio": 3.0,
    "diff_coastTorqueBiasRatio": 1.0,
}
DEFAULTS = {"diff_driveSideTorqueSign": 1, **PLATE_DEFAULTS, **HELICAL_DEFAULTS}
FIELDS = {
    "Open": (),
    "ClutchLSD": ("diff_driveSideTorqueSign", *PLATE_DEFAULTS),
    "TorqueBiasing": ("diff_driveSideTorqueSign", *HELICAL_DEFAULTS),
    "Locked": (),
}
MEMBERS = {
    "diff_driveSideTorqueSign": "driveSideTorqueSign",
    "diff_T_preload": "preloadTorque",
    "diff_lockFractionAccel": "driveLockingFraction",
    "diff_lockFractionDecel": "coastLockingFraction",
    "diff_kineticFrictionRatio": "slidingFrictionRatio",
    "diff_driveTorqueBiasRatio": "driveTorqueBiasRatio",
    "diff_coastTorqueBiasRatio": "coastTorqueBiasRatio",
}


def selected_type(vehicle: dict) -> str:
    """Resolve the explicit architecture, falling back to legacy vehicles."""
    legacy = vehicle.get("powertrain", {}).get("pDriveline", {})
    kind = vehicle.get("architecture", {}).get(
        "differential", "ClutchLSD" if legacy.get("diff_use_lsd", True) else "Open")
    if kind not in FIELDS:
        raise ValueError(f"Unsupported differential: {kind}")
    return kind


def calibration(vehicle: dict) -> dict[str, float]:
    """Return validated active Modelica members without resetting saved tuning."""
    setup = vehicle.get("powertrain", {}).get("pDriveline", {})
    result = {}
    for key in FIELDS[selected_type(vehicle)]:
        raw = setup.get(key, DEFAULTS[key])
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
            raise ValueError(f"{key} must be a finite number")
        valid = raw >= 0
        if key == "diff_driveSideTorqueSign":
            valid = raw in (-1, 1)
        elif key in ("diff_lockFractionAccel", "diff_lockFractionDecel"):
            valid = 0 <= raw <= 1
        elif key == "diff_kineticFrictionRatio":
            valid = 0 < raw <= 1
        elif key in HELICAL_DEFAULTS:
            valid = raw >= 1
        if not valid:
            raise ValueError(f"Invalid differential calibration: {key}={raw}")
        result[MEMBERS[key]] = raw
    return result
