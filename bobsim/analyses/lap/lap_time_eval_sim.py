"""Solve a QSS lap using a qualified BobLib acceleration map."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import time
import json
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np

from bobsim.analyses.lap.core import (
    GGVMap,
    TrackCorridor,
    optimize_racing_line,
    write_qss_lap_csv,
)
from bobsim.analyses.lap.core.racing_line import LineMode
from bobsim.analyses.lap.core.usage import operating_points, save_usage
from bobsim.vehicle.powertrain import project_powertrain_limits
from bobsim.vehicle.vehicle_io import (
    active_vehicle,
    load_yaml,
    output_path,
    repo_root,
)


DEFAULT_CONFIG = repo_root() / "bobsim/analyses/lap/lap_time_eval_config.yml"
Scenario = Literal["qss"]


def run_lap_time_evaluation(
    config_path: str | Path = DEFAULT_CONFIG,
    *,
    scenario: Scenario = "qss",
    model_dof_override: int | None = None,
) -> dict[str, Any]:
    """Solve the speed profile on a saved or newly optimized racing line."""

    started = time.perf_counter()
    root = repo_root()
    config = load_yaml(Path(config_path))
    if (config.get("engine") != "BobLib.LiteDirect" or "model_dof" in config
            or model_dof_override is not None or scenario != "qss"):
        raise ValueError("Retired lap settings. Use LiteDirect QSS or the Michigan transient driver.")
    format_values = {"model_dof": "LiteDirect"}
    track_config = _mapping(config, "track")
    event_config = _mapping(config, "event")
    line_config = _mapping(config, "racing_line")
    qss_config = _mapping(config, "qss")
    output_config = _mapping(config, "output")

    vehicle_path = active_vehicle(_root_path(root, config.get("vehicle", "vehicle.yml")))
    from bobsim.analyses.racing_line.racing_line_sim import load_line, vehicle_wheelbase_m, vehicle_width_m

    track_path = _root_path(root, track_config["boundary_csv"])
    vehicle_data = load_yaml(vehicle_path)
    corridor = None
    line = None
    if config.get("linked_racing_line"):
        link = config["linked_racing_line"]
        line_path = _root_path(root, link["path"])
        if hashlib.sha256(line_path.read_bytes()).hexdigest() != link["sha256"]:
            raise ValueError("Linked racing-line file changed. Reconnect the generated result.")
        line = load_line(line_path)
    else:
        corridor = TrackCorridor.from_csv(track_path)
        sampling = track_config.get("gate_sampling", "track_rows")
        if sampling == "wheelbase":
            corridor = corridor.resampled_gates(vehicle_wheelbase_m(vehicle_data))
        elif sampling != "track_rows":
            raise ValueError("Choose wheelbase or track_rows for gate sampling")
        corridor.offset_bounds(vehicle_width_m=vehicle_width_m(vehicle_data, root),
                               safety_margin_m=float(track_config.get("safety_margin_m", 0.1)))
    powertrain = project_powertrain_limits(
        vehicle_data, driven_wheel_radius_m=float(vehicle_data["rear"]["wheel"]["radius_m"])
    )
    power = powertrain.peak_power_w
    configured_power_limit = event_config.get("drive_power_limit_w")
    if configured_power_limit is not None:
        raise ValueError("Compiled maps require the original vehicle power limit")
    ggv_path = output_path(_root_path(
        root,
        str(qss_config["ggv_csv"]).format_map(format_values),
    ))
    output_directory = output_path(_root_path(
        root,
        str(output_config["directory"]).format_map(format_values),
    ))
    output_directory.mkdir(parents=True, exist_ok=True)
    ggv, ggv_path, ggv_provenance = _compiled_map(
        ggv_path,
        vehicle_path=vehicle_path,
        linked=qss_config.get("linked_ggv"), power=power,
    )
    if config.get("linked_racing_line"):
        from bobsim.analyses.lap.core.qss import solve_qss_lap
        from bobsim.analyses.lap.core.racing_line import LineOptimizationResult
        assert line is not None
        lap = solve_qss_lap(line, ggv, max_speed_mps=qss_config.get("max_speed_mps"))
        line_mode = "linked"
        optimized = LineOptimizationResult("minimum_curvature", line, lap, lap.lap_time_s,
                                           lap.lap_time_s, True, "Saved racing line", 0)
    else:
        assert corridor is not None
        line_mode = cast(LineMode, str(line_config.get("mode", "minimum_curvature")))
        optimized = optimize_racing_line(
            corridor,
            ggv,
            mode=line_mode,
            vehicle_width_m=vehicle_width_m(load_yaml(vehicle_path), root),
            safety_margin_m=float(track_config.get("safety_margin_m", 0.1)),
            sample_step_m=float(track_config.get("sample_step_m", 1.0)),
            curvature_max_iterations=int(line_config.get("curvature_max_iterations", 10000)),
            lap_time_max_iterations=int(line_config.get("lap_time_max_iterations", 25)),
            max_speed_mps=(
                float(qss_config["max_speed_mps"])
                if qss_config.get("max_speed_mps") is not None
                else None
            ),
        )
    if not optimized.qss_lap.converged:
        raise ValueError("The linked QSS speed profile did not converge")
    minimum = min(optimized.qss_lap.speed_mps)
    if minimum < ggv.min_speed_mps - 1e-6:
        raise ValueError(f"Extend the GGV grid below {minimum:.2f} m/s for this racing line")
    write_qss_lap_csv(output_directory / "qss_lap.csv", optimized.qss_lap)
    lap = optimized.qss_lap
    usage = operating_points(ggv, lap.speed_mps, lap.longitudinal_acceleration_mps2,
                             lap.lateral_acceleration_mps2, lap.segment_time_s, lap.line.station_m)
    save_usage(output_directory, "qss", usage, ggv)
    # Retain the exact map alongside usage artifacts; provenance is in summary.json.
    snapshot = output_directory / "usage_ggv.csv"
    if ggv_path.resolve() != snapshot.resolve():
        shutil.copyfile(ggv_path, snapshot)
    summary: dict[str, Any] = {
        "scenario": scenario,
        "engine": "BobLib.LiteDirect",
        "runtime": "Native envelope / Python QSS",
        "model_dof": None,
        "event": str(event_config.get("name", "unspecified")),
        "effective_drive_power_limit_w": power,
        "ggv_csv": _display_path(ggv_path, root),
        "ggv_provenance": ggv_provenance,
        "ggv_speed_min_mps": ggv.min_speed_mps,
        "ggv_speed_max_mps": ggv.max_speed_mps,
        "qss_max_speed_mps": float(np.max(optimized.qss_lap.speed_mps)),
        "ggv_range_limited": bool(
            ggv.max_speed_mps < powertrain.maximum_vehicle_speed_mps - 1e-6
            and np.max(optimized.qss_lap.speed_mps) >= ggv.max_speed_mps - 1e-6
        ),
        "line_mode": line_mode,
        "racing_line_source": config.get("linked_racing_line"),
        "track_length_m": optimized.line.track_length_m,
        "centerline_qss_lap_time_s": None if config.get("linked_racing_line") else optimized.centerline_lap_time_s,
        "minimum_curvature_qss_lap_time_s": (None if config.get("linked_racing_line")
                                             else optimized.minimum_curvature_lap_time_s),
        "optimized_qss_lap_time_s": optimized.qss_lap.lap_time_s,
        "qss_converged": optimized.qss_lap.converged,
        "line_optimizer_converged": optimized.success,
        "line_optimizer_message": optimized.message,
        "line_optimizer_iterations": optimized.iterations,
        "study_scope": {"evidence_level": "simulation_only_design_trend", "competition_points_supported": False,
                        "active_model_space": ["BobLib LiteDirect equilibrium map", "QSS speed profile"]},
    }
    summary["envelope_usage"] = {
        "weighting": "time", "frame": "horizontal path tangent/normal",
        "ggv_snapshot": "usage_ggv.csv", "ymd_consumed": False,
        "qss_duration_s": float(usage.duration_s.sum()),
        "qss_speed_outside_map_time_s": float(usage.loc[~usage.speed_in_map, "duration_s"].sum()),
    }
    summary["wall_time_s"] = time.perf_counter() - started
    summary_path = output_directory / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def _mapping(config: dict[str, Any], key: str) -> dict[str, Any]:
    value = config.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"Config section {key!r} must be a mapping.")
    return value


def _root_path(root: Path, value: Any) -> Path:
    path = Path(str(value))
    return path if path.is_absolute() else root / path


def _display_path(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _compiled_map(path: Path, *, vehicle_path: Path, linked: dict | None, power: float) -> tuple[GGVMap, Path, dict]:
    """Verify an explicit graph edge or prepare the default calibrated grid."""
    from bobsim.analyses.envelope import compiled_case
    from bobsim.interfaces.equations import cache

    if linked is None:
        config = load_yaml(repo_root() / "bobsim/analyses/ggv/ggv_config.yml")
        path, receipt, _ = compiled_case.solve("ggv", config, vehicle_path)
        return GGVMap.from_csv(path), path, dict(status="automatic", run=receipt["id"], csv_sha256=cache.digest(path))
    if not linked.get("compiled") or linked.get("model_dof") is not None:
        raise ValueError("Reconnect a qualified LiteDirect GGV to the lap")
    source = linked["compiled"]
    if (linked.get("signature") != compiled_case.signature(source["config"], vehicle_path)
            or linked.get("power_limit_w") != power):
        raise ValueError("The linked GGV no longer matches the vehicle or power limit")
    if cache.digest(path) != linked.get("csv_sha256"):
        raise ValueError("The linked GGV file changed. Reconnect its saved result.")
    compiled_case.verify(source["config"], vehicle_path, source["run"], linked["csv_sha256"])
    return GGVMap.from_csv(path), path, {**linked, "status": "linked"}


def main() -> None:
    """Run the standalone QSS study."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--scenario", choices=("qss",), default="qss")
    print(json.dumps(run_lap_time_evaluation(parser.parse_args().config), indent=2))


if __name__ == "__main__":
    main()
