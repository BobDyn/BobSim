"""Run QSS racing-line optimization and/or a dyn_py forward-transient lap."""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import shutil
import csv
import time
import json
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np

from engines.dynpy import DOFModel, Vehicle
from simulations.lap.core import (
    GGVMap,
    TrackCorridor,
    optimize_racing_line,
    simulate_transient_lap,
    write_qss_lap_csv,
    write_transient_lap_csv,
)
from simulations.lap.core.racing_line import LineMode
from simulations.lap.core.usage import interval_durations, operating_points, save_usage
from common.physics_provenance import ggv_physics_sha256
from common.vehicle_io import (
    active_vehicle,
    load_yaml,
    output_path,
    repo_root,
    tire_template_name,
    tire_templates_root,
)


DEFAULT_CONFIG = repo_root() / "simulations/lap/lap_time_eval_config.yml"
Scenario = Literal["qss", "transient", "both"]


def run_lap_time_evaluation(
    config_path: str | Path = DEFAULT_CONFIG,
    *,
    scenario: Scenario = "both",
    model_dof_override: int | None = None,
) -> dict[str, Any]:
    """Run both scenarios on one shared optimized line and return summary metrics."""

    started = time.perf_counter()
    root = repo_root()
    config = load_yaml(Path(config_path))
    track_config = _mapping(config, "track")
    event_config = _mapping(config, "event")
    line_config = _mapping(config, "racing_line")
    qss_config = _mapping(config, "qss")
    transient_config = _mapping(config, "transient")
    output_config = _mapping(config, "output")

    model_dof_value = int(
        model_dof_override
        if model_dof_override is not None
        else config.get("model_dof", 3)
    )
    if model_dof_value not in {3, 6, 10, 14}:
        raise ValueError("model_dof must be 3, 6, 10, or 14.")
    model_dof = cast(DOFModel, model_dof_value)
    format_values = {"model_dof": model_dof_value}
    vehicle_path = active_vehicle(_root_path(root, config.get("vehicle", "vehicle.yml")))
    from simulations.lap.racing_line_sim import load_line, vehicle_wheelbase_m, vehicle_width_m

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
        corridor = TrackCorridor.from_csv(track_path).resampled_gates(vehicle_wheelbase_m(vehicle_data))
        corridor.offset_bounds(vehicle_width_m=vehicle_width_m(vehicle_data, root),
                               safety_margin_m=float(track_config.get("safety_margin_m", 0.1)))
    vehicle = Vehicle.from_yaml(vehicle_path)
    configured_power_limit = event_config.get("drive_power_limit_w")
    if configured_power_limit is not None:
        vehicle = vehicle.with_power_limit(float(configured_power_limit))
    ggv_path = output_path(_root_path(
        root,
        str(qss_config["ggv_csv"]).format_map(format_values),
    ))
    output_directory = output_path(_root_path(
        root,
        str(output_config["directory"]).format_map(format_values),
    ))
    if model_dof_override is not None and "{model_dof}" not in str(
        output_config["directory"]
    ):
        output_directory /= f"{model_dof_value}dof"
    output_directory.mkdir(parents=True, exist_ok=True)
    ggv, ggv_provenance = _load_or_generate_ggv(
        ggv_path,
        vehicle_path=vehicle_path,
        model_dof=model_dof,
        qss_config=qss_config,
        effective_power_limit_w=vehicle.parameters.peak_drive_power_w,
        event_power_limit_w=(
            float(configured_power_limit) if configured_power_limit is not None else None
        ),
    )
    if config.get("linked_racing_line"):
        from simulations.lap.core.qss import solve_qss_lap
        from simulations.lap.core.racing_line import LineOptimizationResult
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
        "engine": "DynPy",
        "runtime": "Python",
        "model_dof": model_dof,
        "event": str(event_config.get("name", "unspecified")),
        "effective_drive_power_limit_w": vehicle.parameters.peak_drive_power_w,
        "ggv_csv": _display_path(ggv_path, root),
        "ggv_provenance": ggv_provenance,
        "ggv_speed_min_mps": ggv.min_speed_mps,
        "ggv_speed_max_mps": ggv.max_speed_mps,
        "qss_max_speed_mps": float(np.max(optimized.qss_lap.speed_mps)),
        "ggv_range_limited": bool(
            ggv.max_speed_mps < vehicle.parameters.maximum_drive_speed_mps - 1e-6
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
        "study_scope": _study_scope_summary(vehicle, model_dof, qss_config),
    }
    if scenario in {"transient", "both"}:
        transient = simulate_transient_lap(
            vehicle.model(model_dof),
            optimized.qss_lap,
            sample_period_s=float(transient_config.get("sample_period_s", 0.02)),
            lookahead_m=float(transient_config.get("lookahead_m", 5.0)),
            steering_trim_step_m=float(
                transient_config.get("steering_trim_step_m", 5.0)
            ),
        )
        write_transient_lap_csv(output_directory / "transient_lap.csv", transient)
        with (output_directory / "transient_signals.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["time", *transient.transient.signals])
            writer.writerows(zip(transient.transient.time_s, *transient.transient.signals.values()))
        if transient.completed_lap:
            finish_index = int(
                np.flatnonzero(
                    transient.unwrapped_progress_m >= optimized.line.track_length_m
                )[0]
            ) + 1
        else:
            finish_index = transient.transient.time_s.size
        summary.update(
            {
                "transient_success": transient.transient.success,
                "transient_completed_lap": transient.completed_lap,
                "transient_lap_time_s": transient.lap_time_s,
                "transient_lap_delta_s": transient.lap_time_s - optimized.qss_lap.lap_time_s,
                "transient_max_abs_lateral_error_m": float(
                    np.max(np.abs(transient.lateral_error_m[:finish_index]))
                ),
                "transient_max_abs_heading_error_rad": float(
                    np.max(np.abs(transient.heading_error_rad[:finish_index]))
                ),
            }
        )
        # Clip weights to the first finish crossing (or the incomplete run end).
        times = transient.transient.time_s
        duration = interval_durations(times, transient.unwrapped_progress_m,
                                      optimized.line.track_length_m, transient.completed_lap)
        active = duration > 0
        signals = transient.transient.signals
        actual = operating_points(ggv, signals["pathSpeed"][:-1][active],
                                  signals["pathAccX"][:-1][active], signals["pathAccY"][:-1][active],
                                  duration[active], transient.station_m[:-1][active])
        save_usage(output_directory, "transient", actual, ggv)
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


def _load_or_generate_ggv(
    path: Path,
    *,
    vehicle_path: Path,
    model_dof: DOFModel,
    qss_config: dict[str, Any],
    effective_power_limit_w: float,
    event_power_limit_w: float | None = None,
) -> tuple[GGVMap, dict[str, Any]]:
    """Reuse a matching GGV cache or generate one across worker processes.

    Parameters
    ----------
    path : Path
        GGV CSV to read or write. Its provenance sits beside it.
    vehicle_path : Path
        Vehicle definition for the envelope and the reduced model.
    model_dof : DOFModel
        Reduced-model fidelity.
    qss_config : dict
        ``qss`` section of the lap config.
    effective_power_limit_w : float
        Drive power after the event cap, applied to the envelope parameters.
    event_power_limit_w : float, optional
        Configured event cap, applied to the DynPy vehicle in each worker as
        ``run_lap_time_evaluation`` applies it to its own vehicle.

    Returns
    -------
    tuple[GGVMap, dict]
        Envelope map and its provenance with a cache status.
    """
    expected_provenance = _ggv_provenance(
        vehicle_path=vehicle_path,
        model_dof=model_dof,
        qss_config=qss_config,
        effective_power_limit_w=effective_power_limit_w,
    )
    metadata_path = path.with_suffix(path.suffix + ".metadata.json")
    if qss_config.get("linked_ggv") and not path.is_file():
        raise FileNotFoundError("The linked GGV result is missing. Reconnect a saved envelope.")
    if path.exists():
        if qss_config.get("linked_ggv"):
            linked = qss_config["linked_ggv"]
            signature = _ggv_provenance(
                vehicle_path=vehicle_path, model_dof=3, qss_config={}, effective_power_limit_w=0.,
            )["fingerprint"]
            if linked.get("signature") != signature or linked.get("model_dof") != model_dof \
                    or linked.get("power_limit_w") != effective_power_limit_w:
                raise ValueError("The linked GGV no longer matches the vehicle, model or power limit.")
            if hashlib.sha256(path.read_bytes()).hexdigest() != linked.get("csv_sha256"):
                raise ValueError("The linked GGV file changed. Reconnect its saved result.")
            return GGVMap.from_csv(path), {**linked, "status": "linked"}
        raw: dict[str, Any] = {}
        if metadata_path.exists():
            try:
                loaded = json.loads(metadata_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw = loaded
            except (OSError, json.JSONDecodeError):
                pass
        known_provenance = str(raw.get("schema", "")).startswith("bobsim.ggv-provenance.")
        current_formulation = known_provenance and all(
            raw.get(key) == expected_provenance[key] for key in ("schema", "formulation")
        )
        if not bool(qss_config.get("generate_if_missing", True)):
            if known_provenance and not current_formulation:
                raise ValueError("This GGV uses an older acceleration formulation. Regenerate it for this lap.")
            return GGVMap.from_csv(path), {
                "status": "supplied_unverified",
                "fingerprint": None,
            }
        if current_formulation and not bool(qss_config.get("regenerate", False)) \
                and raw.get("fingerprint") == expected_provenance["fingerprint"]:
            return GGVMap.from_csv(path), {**raw, "status": "verified_cache"}
    if not bool(qss_config.get("generate_if_missing", True)):
        raise FileNotFoundError(
            f"GGV CSV does not exist: {path}. Run make envelope-ggv or enable generation."
        )

    # This layer may compose EnvelopeSim and dyn_py; neither lower layer imports it.
    from simulations.envelope.ggv.ggv_generation import config_to_ggv_config, save_ggv_csv
    from simulations.envelope.ggv.parallel import automatic_vehicle_speed_grid, generate_ggv_speeds
    from simulations.envelope.vehicle_yaml import load_vehicle_yaml, project_vehicle_yaml

    ggv_vehicle = project_vehicle_yaml(load_vehicle_yaml(vehicle_path)).ggv
    ggv_vehicle = replace(
        ggv_vehicle,
        max_drive_power=min(ggv_vehicle.max_drive_power, effective_power_limit_w),
    )
    generation = replace(
        config_to_ggv_config({"generation": {"model_dof": model_dof}}),
        speeds=automatic_vehicle_speed_grid(ggv_vehicle.max_drive_speed),
        verbose=True, progress_every=1, warn_tire_load_range=False,
    )
    # Speed slices are independent, so workers reproduce the serial solve.
    envelopes = generate_ggv_speeds(
        vehicle_path, generation, vehicle=ggv_vehicle, drive_power_limit_w=event_power_limit_w,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    save_ggv_csv(envelopes, path)
    metadata_path.write_text(
        json.dumps(expected_provenance, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return GGVMap.from_csv(path), {**expected_provenance, "status": "generated"}


def _ggv_provenance(
    *,
    vehicle_path: Path,
    model_dof: DOFModel,
    qss_config: dict[str, Any],
    effective_power_limit_w: float,
) -> dict[str, Any]:
    root = repo_root()
    vehicle_data = load_yaml(vehicle_path)
    tire_root = tire_templates_root(vehicle_data)
    tire_paths = {
        tire_root / f"{tire_template_name(vehicle_data, vehicle_data[side])}.tir"
        for side in ("front", "rear")
    }
    # Both the reduced model and envelope projection have consumed FourPost
    # metrics. Track absence too: creating/removing a report changes fallback
    # behavior. The projection also reads the repository baseline vehicle.
    optional_inputs = [
        root / "vehicle.yml",
        output_path(root / "simulations/mbd/generated_results/four_post_eval_report_metrics.csv"),
        output_path(root / "simulations/mbd/results/four_post_eval_report_metrics.csv"),
    ]
    input_hashes = {}
    for source in sorted(tire_paths) + optional_inputs:
        key = source.relative_to(root).as_posix() if source.is_relative_to(root) else source.as_posix()
        input_hashes[key] = (
            hashlib.sha256(source.read_bytes()).hexdigest()
            if source in tire_paths or source.is_file() else "missing"
        )
    payload = {
        "schema": "bobsim.ggv-provenance.v3",
        "formulation": {
            "acceleration_frame": "path_tangent_normal",
            "beta_dot_radps": 0.0,
            "yaw_rate_radps": "ay_mps2 / speed_mps",
            "yaw_acceleration_radps2": 0.0,
        },
        "model_dof": int(model_dof),
        "effective_drive_power_limit_w": float(effective_power_limit_w),
        "settings": {"sampling": "automatic", "acceleration_bounds": "adaptive"},
        "vehicle_sha256": hashlib.sha256(vehicle_path.read_bytes()).hexdigest(),
        "physics_sha256": ggv_physics_sha256(root),
        "input_sha256": input_hashes,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {**payload, "fingerprint": hashlib.sha256(encoded).hexdigest()}


def _study_scope_summary(
    vehicle: Vehicle,
    model_dof: DOFModel,
    qss_config: dict[str, Any],
) -> dict[str, Any]:
    from simulations.envelope.ggv.ggv_generation import config_to_ggv_config

    parameters = vehicle.parameters
    generation = config_to_ggv_config({})
    return {
        "evidence_level": "simulation_only_design_trend",
        "competition_points_supported": False,
        "swept_parameters": [],
        "active_model_space": [
            f"{model_dof}DOF reduced vehicle equations",
            "speed-dependent QSS GGV",
            "forward transient lap when requested",
            "MF5.2 steady-state force and moment curves",
            "nominal ride-height aero map applied at mapped CoP",
            "component-derived mass, CG, and full inertia tensor",
        ],
        "validity_limits": {
            "tire_fit_normal_load_min_n": [tire.fz_min_n for tire in parameters.tires],
            "positive_wheel_contact_required": True,
            "tire_normal_load_max_n": [tire.fz_max_n for tire in parameters.tires],
            "tire_slip_angle_min_rad": [tire.coefficients["ALPMIN"] for tire in parameters.tires],
            "tire_slip_angle_max_rad": [tire.coefficients["ALPMAX"] for tire in parameters.tires],
            "tire_slip_ratio_min": [tire.coefficients["KPUMIN"] for tire in parameters.tires],
            "tire_slip_ratio_max": [tire.coefficients["KPUMAX"] for tire in parameters.tires],
            "tire_upper_load_limit_enforced": generation.enforce_tire_load_range,
            "max_abs_sideslip_rad": generation.max_abs_beta_rad,
            "max_abs_roadwheel_steer_rad": generation.max_abs_steering_rad,
            "trim_multistart": generation.trim_multistart,
        },
        "known_unmodeled_or_uncorrelated": [
            "aero yaw dependence and in-motion ride-height map lookup",
            "tire temperature, wear, and relaxation length",
            "energy depletion and thermal derating",
            "driver execution, surface/weather, reliability, and penalties",
            "competition telemetry response-space coverage",
        ],
    }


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


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--scenario", choices=("qss", "transient", "both"), default="both")
    parser.add_argument("--model-dof", type=int, choices=(3, 6, 10, 14))
    parser.add_argument("--all-dof", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.all_dof and args.model_dof is not None:
        raise ValueError("Use either --all-dof or --model-dof, not both.")
    dofs = (3, 6, 10, 14) if args.all_dof else (args.model_dof,)
    summaries = [
        run_lap_time_evaluation(
            args.config,
            scenario=cast(Scenario, args.scenario),
            model_dof_override=dof,
        )
        for dof in dofs
    ]
    output: Any = summaries if args.all_dof else summaries[0]
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
