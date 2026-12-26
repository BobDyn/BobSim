"""Compare every solved operating point before publishing a LiteDirect study."""

from __future__ import annotations

import json
import math
from pathlib import Path

from simulations.envelope.native import cache
from simulations.envelope.native.lite import LIMITS


def points(folder: Path, report: dict) -> dict:
    """Index actual solver results by the prescribed quantities, independent of solve order."""
    result: dict = {}

    def insert(key, row):
        if key in result:
            raise ValueError(f"Duplicate operating point {key}")
        result[key] = row

    if report["study"] == "ymd":
        for speed in report["speeds_mps"]:
            cases = json.loads((folder / f"v{speed:g}/report.json").read_bytes())["cases"]
            for row in cases:
                insert((speed, row["beta_deg"], row["steering_deg"]), row)
        count = 117
    elif report.get("method") == "fixed_ay":
        for item in json.loads((folder / "sections.json").read_bytes()):
            for mode in ("drive", "brake"):
                row = item[mode]
                if item["ay_mps2"] != row["ay"]:
                    raise ValueError("Incorrect lateral target")
                insert((item["speed_mps"], row["ay"], mode), row)
        count = report["samples_per_speed"] * 2
    else:
        for item in json.loads((folder / "rays.json").read_bytes()):
            insert((item["speed"], item["angle"]), dict(item["boundary"], kind=item["status"]))
        count = report["directions"]
    if len(result) != count * len(report["speeds_mps"]):
        raise ValueError("Incomplete parity grid")
    return result


def compare(reference: dict, candidate: dict) -> dict:
    """Check the same physical branch, control solution and all four normal loads."""
    if not reference or reference.keys() != candidate.keys():
        raise ValueError("Full MBD and FMU grids differ")
    maxima: dict[str, float] = {}
    worst = {}
    mismatches = []
    for key, left in reference.items():
        right = candidate[key]
        if left["locked"] != right["locked"] or left.get("kind") != right.get("kind"):
            mismatches.append(key)

        def check(name, a, b):
            error = abs(a - b)
            if not math.isfinite(error):
                raise ValueError(f"Non-finite {name} at {key}")
            if error > maxima.get(name, -1):
                maxima[name] = error
                worst[name] = key

        check("acceleration", left["ay"], right["ay"])
        for corner in ("FL", "FR", "RL", "RR"):
            load = "Fz_" + corner
            check("load", left["outputs"][load], right["outputs"][load])
        if "yaw_moment_Nm" in left:
            check("yaw_moment", left["yaw_moment_Nm"], right["yaw_moment_Nm"])
            check("yaw_moment", left["holding_torque_Nm"], right["holding_torque_Nm"])
            check("controls", left["pedal"], right["pedal"])
            check("controls", left["yaw_rate"], right["yaw_rate"])
        else:
            check("acceleration", left["ax"], right["ax"])
            if len(left["controls"]) != 3:
                raise ValueError("Incomplete trim controls")
            for x, y in zip(left["controls"], right["controls"], strict=True):
                check("controls", x, y)
    return dict(points=len(reference), maxima=maxima, worst_points=worst, mode_or_bound_mismatches=mismatches)


def audit(folder: Path, report: dict, reference: Path) -> dict:
    """Write failure diagnostics as well as the evidence for an accepted run."""
    baseline = json.loads((reference / "summary.json").read_bytes())
    fields = ["study", "archive_sha256", "speeds_mps"]
    if report["study"] == "lap":
        fields.extend(["track_sha256", "line", "width_m", "margin_m", "step_m"])
    for name in fields:
        if baseline[name] != report[name]:
            raise ValueError(f"Full MBD and FMU studies differ in {name}")
    result = compare(points(reference, baseline), points(folder, report))
    if report["study"] == "lap":
        result["maxima"]["lap_time"] = abs(baseline["lap_time_s"] - report["lap_time_s"])
    result.update(
        reference=reference.as_posix(),
        reference_fingerprint=baseline["fingerprint"],
        fingerprint=report["fingerprint"],
        limits=LIMITS,
        archive_sha256=report["archive_sha256"],
    )
    result["passed"] = not result["mode_or_bound_mismatches"] and all(
        value <= LIMITS[k] for k, value in result["maxima"].items()
    )
    cache.write_json(folder / "parity.json", result)
    if not result["passed"]:
        raise ValueError(f"LiteDirect failed full MBD comparison. See {folder / 'parity.json'}")
    return result
