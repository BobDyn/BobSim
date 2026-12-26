"""One-at-a-time comparisons of calibrated BobLib vehicle records."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any
import shutil

import numpy as np
import pandas as pd
import yaml

from bobsim.vehicle.vehicle_io import active_vehicle, dump_vehicle, output_path, repo_root
from bobsim.analyses.envelope import compiled_case, lite_setup
from bobsim.interfaces.equations import cache


PIPELINE_DIR = repo_root() / "bobsim/optimization/envelope/_pipeline"
ENVELOPE_DIR = PIPELINE_DIR.parent
OPTSIM_DIR = ENVELOPE_DIR.parent
REPO_ROOT = repo_root()
ENVELOPE_CONFIG = ENVELOPE_DIR / "config.yml"
BUILD_DIR = output_path(OPTSIM_DIR / "Build" / "EnvelopeSens")
RESULTS_DIR = output_path(OPTSIM_DIR / "results")


AXIS_INDEX = {"x": 0, "y": 1, "z": 2}


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open() as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Config did not parse as a mapping: {path}")
    return data


def _resolve_vehicle_path(config: dict[str, Any], config_path: Path) -> Path:
    template = config.get("vehicle_template", "../../vehicle.yml")
    path = active_vehicle((config_path.parent / str(template)).resolve())
    if not path.exists():
        raise FileNotFoundError(f"vehicle_template not found: {path}")
    return path


def _sample_interval_splice(
    variables: list[dict[str, Any]],
    baseline: dict[str, float],
    default_intervals: int,
) -> list[dict[str, float]]:
    variants = [baseline.copy()]
    for var in variables:
        path = str(var["path"])
        baseline_value = baseline[path]
        values = var.get("values")
        if values is None:
            low, high = var["range"]
            intervals = int(var.get("intervals", default_intervals))
            if intervals < 1:
                raise ValueError("intervals must be >= 1")
            values = [
                float(low) + (float(high) - float(low)) * i / intervals
                for i in range(intervals + 1)
            ]

        for value_raw in values:
            value = float(value_raw)
            if abs(value - baseline_value) <= 1e-12:
                continue
            variant = baseline.copy()
            variant[path] = value
            variants.append(variant)
    return variants


def _get_vehicle_value(vehicle_data: dict[str, Any], path: str) -> float:
    parts = path.split(".")
    current: Any = vehicle_data
    for part in parts:
        if part in AXIS_INDEX:
            current = current[AXIS_INDEX[part]]
        else:
            current = current[part]
    return float(current)


def _set_vehicle_value(vehicle_data: dict[str, Any], path: str, value: float) -> None:
    parts = path.split(".")
    current: Any = vehicle_data
    for part in parts[:-1]:
        if part in AXIS_INDEX:
            current = current[AXIS_INDEX[part]]
        else:
            current = current[part]

    leaf = parts[-1]
    if leaf in AXIS_INDEX:
        current[AXIS_INDEX[leaf]] = value
    else:
        current[leaf] = value


def build_envelope_variants(config_path: Path = ENVELOPE_CONFIG) -> list[tuple[str, dict, dict]]:
    """Validate the entire sweep against BobLib calibration before any solves."""
    config = _load_yaml(config_path)
    if config.get("schema") != "bobsim.envelope_sensitivities.v2":
        raise ValueError("Use the BobLib envelope sweep schema with vehicle record paths")
    vehicle = _load_yaml(_resolve_vehicle_path(config, config_path))
    variables = config["variables"]
    sampling = config["sampling"]
    if sampling["method"] != "interval_splice" or not variables:
        raise ValueError("Specify one or more interval_splice variables")
    baseline = {}
    for var in variables:
        path = var["path"]
        if path in baseline:
            raise ValueError(f"Duplicate sweep variable {path}")
        try:
            baseline[path] = _get_vehicle_value(vehicle, path)
        except (KeyError, ValueError, IndexError, TypeError) as exc:
            raise ValueError(f"Expected a numeric vehicle field at {path}") from exc
    variants = []
    seen = set()
    for params in _sample_interval_splice(variables, baseline, int(sampling["intervals"])):
        data = deepcopy(vehicle)
        changed = "baseline"
        for path, value in params.items():
            if value != baseline[path]:
                if not np.isfinite(value):
                    raise ValueError(f"Non-finite sweep input for {path}")
                changed = path
                _set_vehicle_value(data, path, value)
        key = cache.key(lite_setup.inputs(data))
        if key in seen:
            raise ValueError(f"{changed} repeats a calibration or has no effect on the Lite model")
        seen.add(key)
        variants.append((changed, params, data))
    if len(variants) < 2:
        raise ValueError("The sweep needs at least one distinct vehicle variant")
    return variants


def run_envelope_sensitivities(config_path: Path, output: Path) -> pd.DataFrame:
    """Evaluate both maps from the same calibration and retain the solver receipts."""
    config = _load_yaml(config_path)
    cases = {}
    for kind in ("ggv", "ymd"):
        generation = dict(speeds_mps=config["speeds_mps"])
        if kind == "ggv":
            generation["directions"] = config["directions"]
        cases[kind] = dict(engine=compiled_case.ENGINE, base="auto", generation=generation)
        compiled_case.settings(kind, cases[kind])
    variants = build_envelope_variants(config_path)
    rows = []
    for index, (field, params, data) in enumerate(variants):
        name = f"variant_{index:04d}"
        print(f"{index + 1}/{len(variants)}  {name}  {field}", flush=True)
        folder = output / name
        folder.mkdir(parents=True, exist_ok=True)
        vehicle = folder / "vehicle.yml"
        vehicle.write_text(dump_vehicle(data), encoding="utf-8")
        tables = {}
        receipts: dict[str, dict] = {}
        for kind, case in cases.items():
            source, receipt, identity = compiled_case.solve_calibration(kind, case, data)
            if receipts and (identity != receipts["ggv"]["setup"]
                             or receipt["archive_sha256"] != receipts["ggv"]["archive_sha256"]):
                raise ValueError("GGV and YMD used different vehicle calibrations")
            receipts[kind] = dict(receipt, setup=identity)
            table = folder / f"{kind}.csv"
            shutil.copyfile(source, table)
            tables[kind] = pd.read_csv(table)
        cache.write_json(folder / "sources.json", receipts)
        ggv, ymd = tables["ggv"], tables["ymd"]
        metrics = dict(lateral_max_mps2=ggv.ay_mps2.abs().max(), drive_max_mps2=ggv.ax_accel_mps2.max(),
                       brake_min_mps2=ggv.ax_brake_mps2.min(), yaw_min_nm=ymd.yaw_moment_Nm.min(),
                       yaw_max_nm=ymd.yaw_moment_Nm.max())
        if not np.isfinite(list(metrics.values())).all():
            raise ValueError(f"Missing operating points for {name}")
        rows.append(dict(variant=name, active_swept_parameter=field, **params, **metrics))
    return pd.DataFrame(rows)
