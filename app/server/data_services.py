from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
import math
from itertools import islice
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any
import zipfile
from uuid import uuid4

import yaml

from bobsim.vehicle.yaml_io import safe_load

from bobsim.vehicle.vehicle_io import dump_vehicle

from bobsim.vehicle import differentials
from bobsim.studies import config_io
from bobsim.vehicle.damper_curves import resolve_damper_curve, vehicle_damper_provenance
from bobsim.vehicle.vehicle_io import load_yaml, parse_tir, resolve_bundled_inputs, tire_template_name
from bobsim.analyses.envelope import compiled_case
from app.server import registry as app_registry
from bobsim.results import storage as app_storage
from app.server import tire_eval as tire_eval_core
from app.server import visual as app_visual
from app.server.contracts import BuildTargetSpec, ConfigSpec, FieldSpec, PathPart, WorkflowSpec
from bobsim.build.modelica_generator import DRIVELINE_UNBOUND, generate_modelica_stack, modelica_generation_payload
from app.server.registry import (
    BASE_CONFIG_SPECS,
    POWERTRAIN_DEFAULTS,
    POWERTRAIN_IMPLEMENTATIONS,
    VEHICLE_FIELDS,
    VISUAL_FIELDS,
)


BELLCRANK_ORDER_CHOICES = app_registry.BELLCRANK_ORDER_CHOICES
STABAR_BELLCRANK_ORDER_CHOICES = app_registry.STABAR_BELLCRANK_ORDER_CHOICES
_SIMULATION_LOCK = threading.RLock()
ROOT = Path.cwd()
SAVED_VEHICLE_ROOT = app_storage.SAVED_VEHICLE_ROOT
SAVED_SIM_CONFIG_ROOT = app_storage.SAVED_SIM_CONFIG_ROOT
DEFAULT_SNAPSHOT_ROOT = app_storage.DEFAULT_SNAPSHOT_ROOT
SAVED_RESULTS_ROOT = app_storage.SAVED_RESULTS_ROOT
VEHICLE_WORKSPACE_ROOT = app_storage.VEHICLE_WORKSPACE_ROOT
RESULT_EXPLORER_ROOTS: tuple[Path, ...] = (
    Path("app/user_data/results/imported"),
    Path("bobsim/analyses/mbd/generated_results"),
    Path("bobsim/analyses/mbd/results"),
    Path("bobsim/analyses/mbd/Build"),
    Path("bobsim/analyses/mbd/BuildBobLib"),
    Path("bobsim/analyses/envelope/results"),
    Path("bobsim/analyses/envelope/Build"),
    Path("bobsim/optimization/results"),
    Path("bobsim/optimization/Build"),
    SAVED_RESULTS_ROOT,
    VEHICLE_WORKSPACE_ROOT,
)
WORKFLOWS: tuple[WorkflowSpec, ...] = ()
MODELICA_RUN_TARGETS_BY_ACTION: dict[str, BuildTargetSpec] = {}
_num = tire_eval_core._num


def vehicle_workspace_payload(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
    raise RuntimeError("vehicle_workspace_payload has not been connected")


def _safe_repo_path(raw_path: str | Path) -> Path:
    rel = Path(str(raw_path))
    if rel.is_absolute():
        candidate = rel.resolve()
    else:
        candidate = (ROOT / rel).resolve()
    if candidate != ROOT and ROOT not in candidate.parents:
        raise ValueError(f"Path escapes repo: {raw_path}")
    return candidate


def _path_payload(raw_path: str) -> dict[str, Any]:
    path = _safe_repo_path(raw_path)
    exists = path.exists()
    payload: dict[str, Any] = {
        "path": raw_path,
        "exists": exists,
        "url": f"/files/{raw_path}" if exists and path.is_file() else None,
    }
    if exists and path.is_file():
        stat = path.stat()
        payload.update(
            {
                "size": stat.st_size,
                "modified": stat.st_mtime,
                "modified_label": time.strftime(
                    "%Y-%m-%d %H:%M:%S",
                    time.localtime(stat.st_mtime),
                ),
            }
        )
    return payload


def _csv_preview(raw_path: str, limit: int = 8) -> dict[str, Any]:
    path = _safe_repo_path(raw_path)
    if not path.is_file():
        return {"headers": [], "rows": []}
    with path.open("r", encoding="utf-8", newline="", errors="replace") as handle:
        reader = csv.DictReader(handle)
        rows = []
        for idx, row in enumerate(reader):
            if idx >= limit:
                break
            rows.append(dict(row))
    return {"headers": list(reader.fieldnames or []), "rows": rows}


def _result_source_roots(vehicle_key: str | None = None, *, include_global: bool = True) -> tuple[Path, ...]:
    roots: list[Path] = []
    if vehicle_key:
        roots.append(_vehicle_workspace_dir(vehicle_key, create=False) / "results")
    if include_global or not vehicle_key:
        roots.extend(_safe_repo_path(root) for root in RESULT_EXPLORER_ROOTS)
    return tuple(roots)


def _is_result_source_path(path: Path, *, roots: tuple[Path, ...] | None = None) -> bool:
    path = path.resolve()
    if path.suffix.lower() != ".csv" or not path.is_file():
        return False
    for root_path in roots or _result_source_roots():
        if root_path.exists() and (path == root_path or root_path in path.parents):
            return True
    return False


def _result_source_group(rel_path: str) -> str:
    if rel_path.startswith(f"{VEHICLE_WORKSPACE_ROOT.as_posix()}/"):
        return "Vehicle"
    if rel_path.startswith("bobsim/analyses/response/mbd/"):
        return "Simulation"
    if rel_path.startswith("bobsim/analyses/envelope/"):
        return "Envelope"
    if rel_path.startswith("bobsim/optimization/"):
        return "Optimization"
    if rel_path.startswith(f"{SAVED_RESULTS_ROOT.as_posix()}/"):
        return "Saved"
    return "Results"


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _is_float_like(value: Any) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    if not text:
        return False
    try:
        float(text)
    except ValueError:
        return False
    return True


def _csv_source_summary(path: Path, *, sample_limit: int = 240) -> dict[str, Any]:
    rel_path = path.relative_to(ROOT).as_posix()
    with path.open("r", encoding="utf-8", newline="", errors="replace") as handle:
        reader = csv.DictReader(handle)
        columns = list(reader.fieldnames or [])
        numeric_counts = {column: 0 for column in columns}
        non_empty_counts = {column: 0 for column in columns}
        row_count = 0
        for row in reader:
            row_count += 1
            if row_count > sample_limit:
                continue
            for column in columns:
                raw = row.get(column)
                if raw is None or str(raw).strip() == "":
                    continue
                non_empty_counts[column] += 1
                if _is_float_like(raw):
                    numeric_counts[column] += 1

    numeric_columns = [
        column
        for column in columns
        if non_empty_counts[column] > 0 and numeric_counts[column] / non_empty_counts[column] >= 0.85
    ]
    x_candidates: list[str] = [
        column for column in ("time", "Time", "t", "speed_mps") if column in numeric_columns
    ]
    x_candidates.extend(column for column in numeric_columns if column not in x_candidates)
    return {
        "id": rel_path,
        "label": path.stem.replace("_", " ").replace("-", " ").title(),
        "group": _result_source_group(rel_path),
        "row_count": row_count,
        "columns": columns,
        "numeric_columns": numeric_columns,
        "x_candidates": x_candidates,
        **_path_payload(rel_path),
    }


def result_sources_payload(vehicle_key: str | None = None) -> dict[str, Any]:
    sources_by_path: dict[Path, dict[str, Any]] = {}
    roots = _result_source_roots(vehicle_key, include_global=not vehicle_key)
    for root_path in roots:
        if not root_path.exists():
            continue
        for path in root_path.rglob("*.csv"):
            try:
                if _is_result_source_path(path, roots=roots):
                    sources_by_path[path.resolve()] = _csv_source_summary(path)
            except (OSError, csv.Error, UnicodeDecodeError, ValueError):
                continue
    sources = sorted(
        sources_by_path.values(),
        key=lambda item: (str(item.get("group") or ""), str(item.get("path") or "")),
    )
    return {"vehicle_key": vehicle_key or _active_vehicle_workspace_key(), "sources": sources}


def result_source_payload(raw_path: str) -> dict[str, Any]:
    path = _safe_repo_path(raw_path)
    if not _is_result_source_path(path):
        raise ValueError("Result source must be a CSV file under a results directory")
    source = _csv_source_summary(path)
    if ({"speed_mps", "beta_deg", "hwa_deg", "ay_g", "mz_nm", "converged"} <= set(source["columns"])
            or {"speed", "beta_deg", "steering_deg", "ay", "yaw_moment_Nm", "residual_max"} <= set(source["columns"])):
        from app.server.ymd_view import speed_slices
        source["ymd"] = speed_slices(path)
    return source


def _extrema_rows(reader, columns: list[str], bucket_size: int):
    """## Plot Samples

    Yield bucket endpoints, extrema, and missing-value markers in source order.
    """
    indexed = enumerate(reader)
    while bucket := list(islice(indexed, bucket_size)):
        selected = {0, len(bucket) - 1}
        for column in columns:
            finite = [(i, value) for i, (_, row) in enumerate(bucket)
                      if (value := _float_or_none(row.get(column))) is not None]
            if finite:
                selected.add(min(finite, key=lambda item: item[1])[0])
                selected.add(max(finite, key=lambda item: item[1])[0])
            missing = next((i for i, (_, row) in enumerate(bucket)
                            if _float_or_none(row.get(column)) is None), None)
            if missing is not None:
                selected.add(missing)
        for index in sorted(selected):
            yield bucket[index]


def _signal_unit(name: str) -> str | None:
    """## Signal Units

    Return known exported units. Unrecognized channels remain explicitly unknown.
    """
    units = {
        "time": "s", "time_s": "s", "x": "m", "y": "m", "z": "m", "station_m": "m",
        "u": "m/s", "v": "m/s", "w": "m/s", "velX": "m/s", "velY": "m/s",
        "accX": "m/s²", "accY": "m/s²", "yawAccel": "rad/s²",
        "yawVel": "rad/s", "yaw_rate": "rad/s", "roll_rate": "rad/s", "pitch_rate": "rad/s",
        "roll": "rad", "pitch": "rad", "yaw": "rad", "sideslip": "rad",
        "roadwheelSteer": "rad", "handwheelAngle": "rad", "steering_rad": "rad",
    }
    if name in units:
        return units[name]
    for pattern, unit in (
        (r"tireF[xyzXYZ](FL|FR|RL|RR)", "N"), (r"tireM[xyzXYZ](FL|FR|RL|RR)", "N m"),
        (r"(camber|toe|caster|kpi)(FL|FR|RL|RR)", "rad"),
        (r"(jounce|mechanicalTrail|scrubRadius|contactPatch[XYZ]|wheelCenterOffset[XYZ])(FL|FR|RL|RR)", "m"),
        (r"jounceVel(FL|FR|RL|RR)", "m/s"),
        (r"(contactPatchTangent[XYZ]|instantLinkLongitudinal|instantLinkLateral)(FL|FR|RL|RR)", "1"),
        (r"wheel_angle_(fl|fr|rl|rr)", "rad"), (r"wheel_speed_(fl|fr|rl|rr)", "rad/s"),
    ):
        if re.fullmatch(pattern, name):
            return unit
    return None


def result_series_payload(
    raw_path: str,
    *,
    x_axis: str = "__index__",
    signals: list[str] | None = None,
    max_points: int = 1800,
    color_signal: str | None = None,
) -> dict[str, Any]:
    source = result_source_payload(raw_path)
    path = _safe_repo_path(raw_path)
    numeric_columns = set(source["numeric_columns"])
    if x_axis != "__index__" and x_axis not in numeric_columns:
        raise ValueError("x_axis must be __index__ or a numeric column")
    if color_signal and color_signal not in numeric_columns:
        raise ValueError("color_signal must be a numeric column")
    selected_signals = [signal for signal in signals or [] if signal in numeric_columns and signal != x_axis]
    if not selected_signals:
        selected_signals = [column for column in source["numeric_columns"] if column != x_axis][:3]
    if not selected_signals:
        raise ValueError("Select at least one numeric signal to plot")

    row_count = int(source.get("row_count") or 0)
    point_limit = max(50, min(10_000, int(max_points or 1800)))
    sampled_columns = list(dict.fromkeys([*selected_signals, *([x_axis] if x_axis != "__index__" else []),
                                          *([color_signal] if color_signal else [])]))
    bucket_count = max(1, point_limit // (3 * len(sampled_columns) + 2))
    stride = max(1, math.ceil(row_count / bucket_count)) if row_count > point_limit else 1
    coordinate_columns = {name: next((column for column in columns if column in numeric_columns), None)
                          for name, columns in (("time", ("time", "time_s")), ("station_m", ("station_m",)))}
    coordinates: dict[str, list[float | None]] = {name: [] for name, column in coordinate_columns.items() if column}
    row_indices: list[int] = []
    color_values: list[float | None] = []
    x_values: list[float] = []
    series: dict[str, list[float | None]] = {signal: [] for signal in selected_signals}

    with path.open("r", encoding="utf-8", newline="", errors="replace") as handle:
        reader = csv.DictReader(handle)
        for index, row in _extrema_rows(reader, sampled_columns, stride):
            x_value = float(index) if x_axis == "__index__" else _float_or_none(row.get(x_axis))
            if x_value is None:
                continue
            x_values.append(x_value)
            row_indices.append(index)
            for name in coordinates:
                coordinates[name].append(_float_or_none(row.get(coordinate_columns[name] or "")))
            if color_signal:
                color_values.append(_float_or_none(row.get(color_signal)))
            for signal in selected_signals:
                series[signal].append(_float_or_none(row.get(signal)))

    return {
        "source": source,
        "color": ({"signal": color_signal, "values": color_values, "unit": _signal_unit(color_signal)}
                  if color_signal else None),
        "coordinates": coordinates,
        "row_indices": row_indices,
        "x_axis": x_axis,
        "x_unit": _signal_unit(x_axis),
        "x": x_values,
        "stride": stride,
        "row_count": row_count,
        "series": [
            {
                "signal": signal,
                "label": signal.replace("_", " "),
                "unit": _signal_unit(signal),
                "values": values,
            }
            for signal, values in series.items()
        ],
    }


def config_specs() -> dict[str, ConfigSpec]:
    specs = dict(BASE_CONFIG_SPECS)
    visual_root = _safe_repo_path("bobsim/visualization/visual_templates")
    if visual_root.is_dir():
        for path in sorted(visual_root.glob("*.yml")):
            rel_path = path.relative_to(ROOT).as_posix()
            config_id = f"visual-{path.stem.replace('_', '-')}"
            label = path.stem.replace("_", " ").title()
            specs[config_id] = ConfigSpec(
                id=config_id,
                group="visualization",
                label=label,
                path=rel_path,
                fields=VISUAL_FIELDS,
            )
    return specs


def _config_spec(config_id: str) -> ConfigSpec:
    specs = config_specs()
    if config_id not in specs:
        raise KeyError(config_id)
    return specs[config_id]


def _config_file_path(spec: ConfigSpec) -> Path:
    """The file the app reads and writes for this config.

    A relocatable spec resolves to a per-user copy under
    app/user_data/config/active/, seeded from the checked-in config the first
    time it is touched, so editing in the app never writes a tracked file. Every
    other spec is still edited in place.
    """
    if not spec.relocatable:
        return _safe_repo_path(spec.path)
    _safe_repo_path(spec.path)  # keep the traversal guard on the seed path
    return config_io.ensure_active(spec.path, root=ROOT)


def _config_seed_path(spec: ConfigSpec) -> Path:
    """The checked-in config a relocatable spec is seeded and reset from."""
    return _safe_repo_path(spec.path)


def _load_yaml_config(spec: ConfigSpec) -> tuple[Path, str, Any]:
    path = _config_file_path(spec)
    if not path.is_file():
        raise FileNotFoundError(spec.path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    data = safe_load(raw) or {}
    if not isinstance(data, (dict, list)):
        raise TypeError(f"{spec.path} must contain a YAML mapping or list")
    if isinstance(data, dict) and resolve_bundled_inputs(data):
        raw = yaml.safe_dump(data, sort_keys=False)
    if spec.id == "four-post" and isinstance(data, dict):
        internal_sections = {"standard", "simulation", "execution", "model_overrides"}
        report = data.get("report", {})
        if internal_sections.intersection(data) or "brand" in report:
            report.pop("brand", None)
            for section in internal_sections:
                data.pop(section, None)
            _write_yaml_config(path, data)
            raw = path.read_text(encoding="utf-8")
    if spec.id in {"reduced-ramp-steer", "reduced-step-steer"} and isinstance(data, dict):
        if data.get("kinematics_mode") != "lookup":
            data["kinematics_mode"] = "lookup"
            _write_yaml_config(path, data)
            raw = path.read_text(encoding="utf-8")
    if spec.id == "reduced-ramp-steer" and isinstance(data, dict):
        data.setdefault("ramp_end_time_s", data["stop_time_s"])
    return path, raw, data


def _write_yaml_config(path: Path, data: Any) -> None:
    text = (dump_vehicle(data) if isinstance(data, dict) and data.get("schema") == "boblib.vehicle.v1"
            else yaml.safe_dump(data, allow_unicode=False, default_flow_style=False, sort_keys=False))
    path.write_text(text, encoding="utf-8")


def _humanize_path_part(value: PathPart) -> str:
    return str(value).replace("_", " ").replace("-", " ").title()


def _field_key(path: tuple[PathPart, ...]) -> str:
    return json.dumps(list(path), separators=(",", ":"))


def _decode_field_key(raw_key: str) -> tuple[PathPart, ...]:
    if raw_key.startswith("["):
        parts = json.loads(raw_key)
        if not isinstance(parts, list):
            raise TypeError("Config field path must be a list")
        return tuple(int(part) if type(part) is int else str(part) for part in parts)
    return tuple(raw_key.split("."))


def _is_scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _is_scalar_list(value: list[Any]) -> bool:
    return all(_is_scalar(item) for item in value)


def _array_scalars(value: list[Any]) -> list[Any]:
    scalars: list[Any] = []
    for item in value:
        if isinstance(item, list):
            scalars.extend(_array_scalars(item))
        elif _is_scalar(item):
            scalars.append(item)
    return scalars


def _array_shape(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    if not value or _is_scalar_list(value):
        return [len(value)]
    if all(isinstance(row, list) and _is_scalar_list(row) for row in value):
        width = max((len(row) for row in value), default=0)
        return [len(value), width]
    return []


def _array_element_kind(value: list[Any]) -> str:
    scalars = [item for item in _array_scalars(value) if item is not None]
    if not scalars:
        return "number"
    if all(isinstance(item, bool) for item in scalars):
        return "boolean"
    if all(isinstance(item, int) and not isinstance(item, bool) for item in scalars):
        return "integer"
    if all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in scalars):
        return "number"
    if all(isinstance(item, str) for item in scalars):
        return "string"
    return "mixed"


def _array_payload(value: Any) -> dict[str, Any]:
    shape = _array_shape(value)
    if not shape:
        return {}
    return {
        "array_shape": shape,
        "array_element_kind": _array_element_kind(value),
    }


def _infer_field_kind(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int) and not isinstance(value, bool):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, list):
        return "list" if _is_scalar_list(value) else "json"
    if isinstance(value, dict):
        return "json"
    return "string"


def _discover_fields(data: Any, path: tuple[PathPart, ...] = ()) -> list[FieldSpec]:
    if isinstance(data, dict):
        fields: list[FieldSpec] = []
        for key, value in data.items():
            fields.extend(_discover_fields(value, (*path, str(key))))
        return fields
    if isinstance(data, list):
        if _is_scalar_list(data) or path:
            return [
                FieldSpec(
                    path=path,
                    label=_humanize_path_part(path[-1]) if path else "Value",
                    kind=_infer_field_kind(data),
                    group=_humanize_path_part(path[0]) if path else "General",
                )
            ]
        return []
    if path:
        return [
            FieldSpec(
                path=path,
                label=_humanize_path_part(path[-1]),
                kind=_infer_field_kind(data),
                group=_humanize_path_part(path[0]),
            )
        ]
    return []


def _get_nested(data: Any, path: tuple[PathPart, ...]) -> Any:
    current = data
    for part in path:
        current = current[part]
    return current


def _deep_merge_missing(target: dict[str, Any], defaults: dict[str, Any]) -> None:
    for key, value in defaults.items():
        if key == "damper_table" and "damper" in target:
            # Named dampers own their curve; architecture defaults must not add
            # a second, conflicting linear source during load/save or switching.
            continue
        if isinstance(value, dict):
            current = target.get(key)
            if not isinstance(current, dict):
                target[key] = copy.deepcopy(value)
            else:
                _deep_merge_missing(current, value)
        else:
            target.setdefault(key, copy.deepcopy(value))


def _vehicle_template_data() -> list[dict[str, Any]]:
    template_root = _safe_repo_path("bobsim/vehicle/templates")
    if not template_root.is_dir():
        return []
    templates: list[dict[str, Any]] = []
    for path in sorted(template_root.glob("*.yml")):
        data = safe_load(path.read_text(encoding="utf-8", errors="replace")) or {}
        if isinstance(data, dict):
            templates.append(data)
    return templates


def _vehicle_template_for_architecture(
    front: str, rear: str, templates: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    for data in _vehicle_template_data() if templates is None else templates:
        architecture = data.get("architecture", {})
        if not isinstance(architecture, dict):
            continue
        if architecture.get("front") == front and architecture.get("rear") == rear:
            return data
    return None


def _vehicle_template_for_axle_architecture(
    axle: str, architecture_id: str, templates: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    for data in _vehicle_template_data() if templates is None else templates:
        architecture = data.get("architecture", {})
        if isinstance(architecture, dict) and architecture.get(axle) == architecture_id:
            return data
    return None


def _merge_axle_defaults(data: dict[str, Any], axle: str, defaults: dict[str, Any] | None) -> None:
    if not isinstance(defaults, dict):
        return
    current = data.get(axle)
    if not isinstance(current, dict):
        data[axle] = copy.deepcopy(defaults)
        return
    _deep_merge_missing(current, defaults)


def _normalized_bellcrank_order(values: Any, choices: tuple[str, ...]) -> list[str]:
    order: list[str] = []
    raw_values = values if isinstance(values, list) else []
    for value in raw_values:
        text = str(value)
        if text in choices and text not in order:
            order.append(text)
    for choice in choices:
        if choice not in order:
            order.append(choice)
    return order[: len(choices)]


def _normalize_vehicle_actuation_for_architecture(data: dict[str, Any], *, prune_inactive: bool) -> None:
    architecture = data.get("architecture", {})
    if not isinstance(architecture, dict):
        return
    for axle in ("front", "rear"):
        axle_data = data.get(axle)
        if not isinstance(axle_data, dict):
            continue
        actuation = axle_data.get("actuation")
        if not isinstance(actuation, dict):
            continue
        axle_architecture = str(architecture.get(axle) or "direct")
        has_bellcrank = "bellcrank" in axle_architecture
        has_stabar = "stabar" in axle_architecture
        if has_bellcrank:
            bellcrank = actuation.get("bellcrank")
            if isinstance(bellcrank, dict):
                choices = STABAR_BELLCRANK_ORDER_CHOICES if has_stabar else BELLCRANK_ORDER_CHOICES
                bellcrank["order"] = _normalized_bellcrank_order(bellcrank.get("order"), choices)
                pickups = bellcrank.get("pickups_m")
                if prune_inactive and not has_stabar and isinstance(pickups, dict):
                    pickups.pop("stabar", None)
        elif prune_inactive:
            actuation.pop("bellcrank", None)
        if prune_inactive and not has_stabar:
            actuation.pop("stabar", None)


def _vehicle_with_powertrain_defaults(data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    powertrain_id = _powertrain_id(data)
    defaults = POWERTRAIN_DEFAULTS.get(powertrain_id, POWERTRAIN_DEFAULTS["EVBatInvMotDiff"])
    existing = data.get("powertrain")
    if not isinstance(existing, dict):
        data["powertrain"] = copy.deepcopy(defaults)
    else:
        _deep_merge_missing(existing, defaults)
        existing["implementation"] = str(existing.get("implementation") or powertrain_id)
    return data


def _vehicle_with_architecture_defaults(data: Any, *, prune_inactive: bool = False) -> Any:
    if not isinstance(data, dict):
        return data
    resolve_bundled_inputs(data)
    architecture = data.get("architecture")
    if not isinstance(architecture, dict):
        architecture = {}
        data["architecture"] = architecture
    front = str(architecture.get("front") or "direct")
    rear = str(architecture.get("rear") or "direct")
    architecture["front"] = front
    architecture["rear"] = rear
    lsd = data.get("powertrain", {}).get("pDriveline", {}).get("diff_use_lsd", True)
    architecture.setdefault("differential", "ClutchLSD" if lsd else "Open")
    architecture.setdefault("front_brakes", "Outboard")
    architecture.setdefault("rear_brakes", "Outboard")
    architecture.pop("rotor_effects", None)  # Retired option: full vehicles always include it.
    data.setdefault("native", {}).setdefault("halfshaft_inertia_kg_m2", 0.02)

    templates = _vehicle_template_data()
    combined_defaults = _vehicle_template_for_architecture(front, rear, templates)
    if combined_defaults:
        for axle in ("front", "rear"):
            _merge_axle_defaults(data, axle, combined_defaults.get(axle))

    inactive_default_order = ("direct", "bellcrank_stabar", "bellcrank")
    for axle in ("front", "rear"):
        for architecture_id in inactive_default_order:
            template = _vehicle_template_for_axle_architecture(axle, architecture_id, templates)
            axle_defaults = template.get(axle) if isinstance(template, dict) else None
            if isinstance(axle_defaults, dict):
                actuation_defaults = axle_defaults.get("actuation")
                if isinstance(actuation_defaults, dict):
                    current_axle = data.setdefault(axle, {})
                    if isinstance(current_axle, dict):
                        current_actuation = current_axle.setdefault("actuation", {})
                        if isinstance(current_actuation, dict):
                            _deep_merge_missing(current_actuation, actuation_defaults)

    for axle in ("front", "rear"):
        compliance = data.setdefault(axle, {}).setdefault("wheel_compliance", {})
        from bobsim.vehicle.bearing_curves import normalize
        normalize(compliance)
    _normalize_vehicle_actuation_for_architecture(data, prune_inactive=prune_inactive)
    return data


def _bellcrank_order_choices(data: Any, axle: str) -> tuple[str, ...]:
    if not isinstance(data, dict):
        return BELLCRANK_ORDER_CHOICES
    architecture = data.get("architecture", {})
    axle_architecture = architecture.get(axle, "") if isinstance(architecture, dict) else ""
    if "stabar" in str(axle_architecture):
        return STABAR_BELLCRANK_ORDER_CHOICES
    return BELLCRANK_ORDER_CHOICES


def _field_choices(field: FieldSpec, data: Any) -> tuple[str, ...]:
    if (
        len(field.path) == 4
        and field.path[0] in {"front", "rear"}
        and field.path[1:] == ("actuation", "bellcrank", "order")
    ):
        return _bellcrank_order_choices(data, str(field.path[0]))
    return field.choices


def _set_nested(data: Any, path: tuple[PathPart, ...], value: Any) -> None:
    if not path:
        raise ValueError("Cannot replace config root through patch mode")
    current = data
    for index, part in enumerate(path):
        if isinstance(current, list):
            if type(part) is not int or not 0 <= part < len(current):
                raise IndexError("Config array index must be an integer within the existing array")
        elif not isinstance(current, dict):
            raise TypeError("Cannot patch through a scalar value")
        if index == len(path) - 1:
            current[part] = value
            return
        if isinstance(current, dict) and not isinstance(current.get(part), (dict, list)):
            current[part] = {}
        current = current[part]


def _field_payload(field: FieldSpec, data: Any) -> dict[str, Any]:
    try:
        value = _get_nested(data, field.path)
    except (KeyError, IndexError, TypeError):
        if not field.disabled:
            raise
        value = None
    kind = _infer_field_kind(value) if field.kind == "auto" else field.kind
    choices = _field_choices(field, data)
    return {
        "key": _field_key(field.path),
        "path": list(field.path),
        "label": field.label,
        "kind": kind,
        "group": field.group or (_humanize_path_part(field.path[0]) if field.path else "General"),
        "unit": field.unit,
        "choices": list(choices),
        "value": value,
        "disabled": field.disabled,
        "placeholder": field.placeholder,
        "help": field.help_text,
        **_array_payload(value),
    }


def _config_fields(spec: ConfigSpec, data: Any) -> list[dict[str, Any]]:
    if spec.id == "vehicle":
        return _vehicle_config_fields(data)

    if spec.id in {"ggv", "ymd"} and data.get("engine") == compiled_case.ENGINE:
        parameters = [FieldSpec(("generation", "speeds_mps"), "Speeds", "list", "Simulation", "m/s")]
        if spec.id == "ggv":
            parameters.append(FieldSpec(("generation", "directions"), "Directions", "integer", "Simulation",
                                        help_text="Uniform directions per speed in multiples of four."))
        return [_field_payload(field, data) for field in parameters]
    fields: list[FieldSpec] = []
    for field in spec.fields:
        try:
            _get_nested(data, field.path)
        except (KeyError, IndexError, TypeError):
            continue
        fields.append(field)
    payloads = [_field_payload(field, data) for field in fields]
    if spec.id == "four-post":
        from bobsim.analyses.four_post.native import force_settings, report_plots
        vehicle_path = ROOT / "vehicle.yml"
        vehicle = safe_load(vehicle_path.read_text()) if vehicle_path.is_file() else {}
        shares = force_settings(vehicle, data)
        labels = {"front_brake_share": "Front brake-force share",
                  "front_left_lateral_share": "Front: left (+) lateral-force share",
                  "rear_left_lateral_share": "Rear: left (+) lateral-force share"}
        for name, label in labels.items():
            payloads.append({**_field_payload(FieldSpec(
                path=("force_based", name), label=label, kind="number", group="Force-based",
                help_text=("Weights anti-dive by the front share of total braking force. Anti-squat assumes RWD."
                           if name == "front_brake_share" else
                           "Share of this axle's lateral force applied on the left (+Y). Not vertical load transfer."),
            ), {"force_based": shares}), "display_unit": "%", "display_scale": 100})
        for name, plot in report_plots(data).items():
            label = {"jacking_roll": "Force-based anti-roll vs roll",
                     "fbrc_roll": "Force-based equivalent RC height vs roll",
                     "jacking_heave": "Anti-dive / anti-squat vs heave"}.get(
                         name, plot.get("title", _humanize_path_part(name)))
            payloads.append(_field_payload(FieldSpec(
                path=("plots", name, "enabled"), label=label,
                kind="boolean", group="Report", help_text="Include this plot in the report.",
            ), {"plots": {name: {"enabled": plot.get("enabled", True)}}}))
        for payload in payloads:
            display = {"m": ("mm", 1000), "rad": ("deg", 180 / math.pi)}.get(payload["unit"])
            if display:
                payload.update(display_unit=display[0], display_scale=display[1])
    return payloads


def _vehicle_field_payload(field: FieldSpec, data: Any) -> dict[str, Any]:
    """## Vehicle Field Display

    Add editor labels and display units without changing stored values.

    Parameters
    ----------
    field : FieldSpec
        Vehicle field definition.
    data : Any
        Vehicle configuration.

    Returns
    -------
    dict[str, Any]
        Field payload with display metadata.
    """
    payload = _field_payload(field, data)
    name = str(field.path[-1])
    labels = {
        "rack_travel_per_rev_m": "Rack travel per revolution",
        "reference_speed_m_per_s": "Reference speed",
        "aero_ref_m": "Wrench reference point",
        "front_left_ride_height_ref_m": "Front left ride-height reference point",
        "rear_left_ride_height_ref_m": "Rear left ride-height reference point",
        "front_ride_height_grid_m": "Front ride heights",
        "rear_ride_height_grid_m": "Rear ride heights",
        "drag_table_n": "Drag",
        "downforce_table_n": "Downforce",
        "mx_table_nm": "Roll moment",
        "my_table_nm": "Pitch moment",
        "mz_table_nm": "Yaw moment",
        "rim_radius_ratio": "Rim radius ratio",
        "rim_width_ratio": "Rim width ratio",
        "wheel_inertia_kg_m2": "Wheel rotational inertia",
        "vertical_stiffness_n_per_m": "Vertical stiffness",
        "vertical_damping_n_s_per_m": "Vertical damping",
        "front_bias": "Front brake bias",
        "SOC_start": "Initial charge",
        "rpm_max_peak": "Maximum speed",
        "P_max_mot": "Drive power limit",
        "diff_lockFractionAccel": "Acceleration locking",
        "diff_lockFractionDecel": "Deceleration locking",
        "axis": "Axis direction",
    }
    if name in labels:
        payload["label"] = labels[name]
    if not payload["unit"]:
        for suffix, unit in (
            ("_kg_m2", "kg m2"), ("_n_s_per_m", "N s/m"),
            ("_n_per_m", "N/m"), ("_m_per_s", "m/s"),
            ("_kg", "kg"), ("_nm", "N m"), ("_n", "N"), ("_m", "m"),
        ):
            if name.endswith(suffix):
                payload["unit"] = unit
                break
    unit = payload["unit"]
    if payload.get("array_shape") and (unit or field.path[-2:-1] in
                                       (("spring_table",), ("damper_table",))):
        # YAML 1.1 may decode exponent-only literals such as -1e-07 as
        # strings. Physical numeric arrays still belong in vector/matrix editors.
        try:
            values = _array_scalars(payload["value"])
            if all(not isinstance(value, bool) and math.isfinite(float(value)) for value in values):
                payload["array_element_kind"] = "number"
        except (TypeError, ValueError, OverflowError):
            pass
    display_unit, scale = {
        "m": ("mm", 1000), "W": ("kW", 0.001),
        "N/m": ("N/mm", 0.001), "kg m2": ("kg·m²", 1),
        "N m": ("N·m", 1), "N m/rad": ("N·m/rad", 1),
    }.get(unit, (unit, 1))
    if name == "rack_travel_per_rev_m":
        display_unit, scale = "mm/rev", 1000
    if name in {"SOC_start", "eta_mot", "eta_reg", "front_bias", "diff_lockFractionAccel", "diff_lockFractionDecel"}:
        display_unit, scale = "%", 100
    if name == "P_max_mot":
        payload["unit"] = "W"
        display_unit, scale = "kW", 0.001
    if (payload["unit"] or scale != 1) and payload["kind"] == "integer":
        payload["kind"] = "number"
    if payload.get("array_element_kind") == "integer" and (unit or name == "axis"):
        payload["array_element_kind"] = "number"
    payload.update(display_unit=display_unit, display_scale=scale)
    return payload


def _vehicle_config_fields(data: Any) -> list[dict[str, Any]]:
    overrides = {_field_key(field.path): field for field in VEHICLE_FIELDS}
    fields: list[FieldSpec] = []
    seen: set[str] = set()
    hidden_driveline_fields = {*DRIVELINE_UNBOUND, "diff_use_lsd", "halfshaftLeftD", "halfshaftRightD"}
    active_diff_fields = differentials.FIELDS[differentials.selected_type(data)]
    for field in _discover_fields(data):
        if (field.path[:2] == ("powertrain", "pDriveline")
                and field.path[-1] in differentials.DEFAULTS
                and field.path[-1] not in active_diff_fields):
            continue
        if field.path[:2] == ("powertrain", "pDriveline") and field.path[-1] in hidden_driveline_fields:
            continue
        if not field.path or field.path[0] in {"schema", "paths"}:
            continue
        key = _field_key(field.path)
        fields.append(overrides.get(key, field))
        seen.add(key)
    for field in VEHICLE_FIELDS:
        key = _field_key(field.path)
        if field.disabled and key not in seen:
            fields.append(field)
    return [_vehicle_field_payload(field, data) for field in fields]


def config_summary(spec: ConfigSpec) -> dict[str, Any]:
    return {
        "id": spec.id,
        "group": spec.group,
        "label": spec.label,
        "workflow_id": spec.workflow_id,
        **_path_payload(_config_file_path(spec).relative_to(ROOT).as_posix()),
    }


def config_payload(config_id: str) -> dict[str, Any]:
    spec = _config_spec(config_id)
    path, raw, data = _load_yaml_config(spec)
    return _config_view(spec, path, raw, data)


def _config_view(spec: ConfigSpec, path: Path, raw: str, data: Any) -> dict[str, Any]:
    context = {}
    if spec.id == "vehicle":
        data = _vehicle_with_powertrain_defaults(data)
        data = _vehicle_with_architecture_defaults(data)
        key = _vehicle_workspace_key_from_data(data)
        context['vehicle_workspace'] = {
            'key': key, 'label': data.get('vehicle', {}).get('name', key),
            'config': _path_payload((SAVED_VEHICLE_ROOT / f'{key}.yml').as_posix()),
        }
    if spec.id == "racing-line":
        data.setdefault("gate_sampling", "wheelbase")
    if spec.id == "ymd" and data.get("engine") != compiled_case.ENGINE:
        data.setdefault("generation", {}).setdefault("resolution", "standard")

    resolved_dampers: dict[str, Any] = {}
    if spec.id == "vehicle":
        for axle in ("front", "rear"):
            shock = data.get(axle, {}).get("actuation", {}).get("shock", {})
            if "damper" in shock:
                try:
                    curve = resolve_damper_curve(shock)
                    resolved_dampers[axle] = {
                        "configuration": shock["damper"], "table": curve.table,
                        "provenance": curve.provenance,
                    }
                except ValueError as error:
                    resolved_dampers[axle] = {"error": str(error)}
    return {
        **config_summary(spec),
        **context,
        "modified": path.stat().st_mtime,
        "raw": raw,
        "data": data,
        "fields": _config_fields(spec, data),
        "resolved_dampers": resolved_dampers,
    }


def _validate_model_dof(data: Any) -> None:
    """## Validate Model DOF

    Normalize a configured DynPy DOF and reject unsupported model sizes.

    Parameters
    ----------
    data : Any
        Simulation configuration mapping, updated in place.
    """
    if not isinstance(data, dict):
        return
    for section in (data, data.get("generation", {})):
        if isinstance(section, dict) and "model_dof" in section:
            value = section["model_dof"]
            if str(value) not in {"3", "6", "10", "14"}:
                raise ValueError("Model DOF must be 3, 6, 10, or 14.")
            section["model_dof"] = int(value)


def patch_config(config_id: str, values: dict[str, Any]) -> dict[str, Any]:
    spec = _config_spec(config_id)
    path, _, data = _load_yaml_config(spec)
    _write_yaml_config(path, _patched_data(spec, data, values))
    return config_payload(config_id)


def _patched_data(spec: ConfigSpec, data: Any, values: dict[str, Any]) -> Any:
    config_id = spec.id
    if spec.id == "vehicle":
        data = _vehicle_with_powertrain_defaults(data)
        data = _vehicle_with_architecture_defaults(data)
    disabled_paths = {
        field.path
        for field in (VEHICLE_FIELDS if spec.id == "vehicle" else spec.fields)
        if field.disabled
    }
    for raw_key, value in values.items():
        decoded_path = _decode_field_key(raw_key)
        if decoded_path in disabled_paths:
            continue
        _set_nested(data, decoded_path, value)
    if spec.id == "vehicle":
        data = _vehicle_with_powertrain_defaults(data)
        data = _vehicle_with_architecture_defaults(data, prune_inactive=True)
        differentials.calibration(data)
    if config_id == "vehicle":
        from bobsim.vehicle.bearing_curves import normalize
        for axle in ("front", "rear"):
            if "wheel_compliance" in data.get(axle, {}):
                normalize(data[axle]["wheel_compliance"])
    _validate_model_dof(data)
    if config_id in {"ggv", "ymd"} and isinstance(data, dict) and data.get("engine") == compiled_case.ENGINE:
        compiled_case.settings(config_id, data)
    elif config_id == "ymd":
        if not isinstance(data, dict):
            raise ValueError("YMD settings must be a mapping.")
        from bobsim.analyses.ymd.ymd_generation import config_to_ymd_config
        config_to_ymd_config(data)
    if config_id == "four-post":
        from bobsim.analyses.four_post.native import force_settings
        if not isinstance(data, dict):
            raise ValueError("Four Post settings must be a mapping.")
        force_settings({}, data)
    if config_id in {"maneuver", "mbd-maneuver"}:
        from bobsim.analyses.maneuver.maneuver import validate_maneuver
        if not isinstance(data, dict):
            raise ValueError("Maneuver settings must be a mapping.")
        validate_maneuver(data)
    return data


def snapshot_config(vehicle: dict, path: Path, changes: dict) -> dict[str, Any]:
    """Build a Study editor payload against its own vehicle and modification time."""
    spec = _config_spec("vehicle")
    data = safe_load(changes["raw"]) if "raw" in changes else copy.deepcopy(vehicle)
    if not isinstance(data, dict):
        raise ValueError("Vehicle settings must be a mapping.")
    if "values" in changes or "raw" in changes:
        data = _patched_data(spec, data, changes.get("values", {}))
    return _config_view(spec, path, dump_vehicle(data), data)


def save_raw_config(config_id: str, text: str) -> dict[str, Any]:
    spec = _config_spec(config_id)
    path = _config_file_path(spec)
    data = safe_load(text) or {}
    if not isinstance(data, (dict, list)):
        raise TypeError("Config must contain a YAML mapping or list")
    if config_id == "vehicle":
        if not isinstance(data, dict):
            raise ValueError("Vehicle settings must be a mapping.")
        from bobsim.vehicle.bearing_curves import normalize
        for axle in ("front", "rear"):
            if "wheel_compliance" in data.get(axle, {}):
                normalize(data[axle]["wheel_compliance"])
    _validate_model_dof(data)
    if config_id in {"ggv", "ymd"} and isinstance(data, dict) and data.get("engine") == compiled_case.ENGINE:
        compiled_case.settings(config_id, data)
    elif config_id == "ymd":
        if not isinstance(data, dict):
            raise ValueError("YMD settings must be a mapping.")
        from bobsim.analyses.ymd.ymd_generation import config_to_ymd_config
        config_to_ymd_config(data)
    if config_id == "four-post":
        from bobsim.analyses.four_post.native import force_settings
        if not isinstance(data, dict):
            raise ValueError("Four Post settings must be a mapping.")
        force_settings({}, data)
    if config_id in {"maneuver", "mbd-maneuver"}:
        from bobsim.analyses.maneuver.maneuver import validate_maneuver
        if not isinstance(data, dict):
            raise ValueError("Maneuver settings must be a mapping.")
        validate_maneuver(data)
    path.write_text(text if text.endswith("\n") else f"{text}\n", encoding="utf-8")
    return config_payload(config_id)


def generate_modelica_payload() -> dict[str, Any]:
    vehicle_path = _safe_repo_path("vehicle.yml")
    result = generate_modelica_stack(vehicle_path, root=ROOT)
    if vehicle_path.is_file():
        data = _load_vehicle_yaml_file(vehicle_path)
        _sync_vehicle_workspace_config(_vehicle_workspace_key_from_data(data), vehicle_path, data)
    return modelica_generation_payload(result, ROOT)


def _configurable_workflow_ids() -> set[str]:
    return {workflow.id for workflow in WORKFLOWS if workflow.config}


def _sim_config_spec(workflow_id: str) -> ConfigSpec:
    spec = _config_spec(workflow_id)
    if spec.workflow_id not in _configurable_workflow_ids():
        raise ValueError("Only runnable workflow configs are supported here")
    return spec


def _sim_config_slug(raw_name: str) -> str:
    base = raw_name.strip() or "sim-config"
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-_.").lower()
    return slug or "sim-config"


def _saved_sim_config_dir(workflow_id: str) -> Path:
    _sim_config_spec(workflow_id)
    root = _safe_repo_path(SAVED_SIM_CONFIG_ROOT / workflow_id)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _default_sim_config_path(workflow_id: str) -> Path:
    """Where "restore the default" reads from: the checked-in config itself.

    It used to be a snapshot under app/sim_configs/_defaults/. Nothing tied
    those snapshots to their sources, so six of nine had drifted -- reverting
    report paths, worker counts and envelope physics whenever someone picked
    Default. The seed cannot drift from itself.

    A spec that is edited in place has no pristine seed left once the user saves,
    so those keep a snapshot -- but under user_data, taken from the checked-in
    file the first time it is needed, rather than committed alongside it.
    """
    spec = _sim_config_spec(workflow_id)
    if spec.relocatable:
        return _config_seed_path(spec)
    snapshot = _safe_repo_path(DEFAULT_SNAPSHOT_ROOT / f"{workflow_id}.yml")
    if not snapshot.is_file():
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text(_config_seed_path(spec).read_text(encoding="utf-8"), encoding="utf-8")
    return snapshot


def _sim_config_summary(source_id: str, source_type: str, path: Path, workflow_id: str) -> dict[str, Any]:
    stat = path.stat()
    label = "Default" if source_type == "default" else path.stem.replace("-", " ").replace("_", " ").title()
    return {
        "id": source_id,
        "type": source_type,
        "workflow_id": workflow_id,
        "label": label,
        "modified": stat.st_mtime,
        **_path_payload(path.relative_to(ROOT).as_posix()),
    }


def sim_config_library_payload(workflow_id: str) -> dict[str, Any]:
    spec = _sim_config_spec(workflow_id)
    default_path = _default_sim_config_path(workflow_id)
    sources = [_sim_config_summary(f"default:{workflow_id}", "default", default_path, workflow_id)]
    saved_dir = _saved_sim_config_dir(workflow_id)
    for path in sorted(saved_dir.glob("*.yml")):
        sources.append(_sim_config_summary(f"saved:{workflow_id}:{path.stem}", "saved", path, workflow_id))
    return {
        "workflow_id": workflow_id,
        "config_id": spec.id,
        "active": config_payload(spec.id),
        "sources": sources,
    }


def _parse_sim_config_source(source_id: str) -> tuple[str, str, str | None]:
    parts = source_id.split(":", 2)
    if len(parts) < 2 or parts[0] not in {"default", "saved"}:
        raise ValueError("Invalid sim config source")
    workflow_id = parts[1]
    _sim_config_spec(workflow_id)
    slug = parts[2] if len(parts) == 3 else None
    if parts[0] == "saved" and not slug:
        raise ValueError("Saved sim config id is missing a name")
    return parts[0], workflow_id, slug


def load_sim_config_source(source_id: str) -> dict[str, Any]:
    source_type, workflow_id, slug = _parse_sim_config_source(source_id)
    spec = _sim_config_spec(workflow_id)
    source = (
        _default_sim_config_path(workflow_id)
        if source_type == "default"
        else _saved_sim_config_dir(workflow_id) / f"{slug}.yml"
    )
    if not source.is_file():
        raise FileNotFoundError(source_id)
    target = _config_file_path(spec)
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return {
        "source": _sim_config_summary(source_id, source_type, source, workflow_id),
        "library": sim_config_library_payload(workflow_id),
        "config": config_payload(spec.id),
    }


def save_active_sim_config(workflow_id: str, name: str | None = None) -> dict[str, Any]:
    spec = _sim_config_spec(workflow_id)
    source = _config_file_path(spec)
    slug = _sim_config_slug(name or f"{spec.label} Config")
    saved_path = _saved_sim_config_dir(workflow_id) / f"{slug}.yml"
    saved_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return {
        "saved": _sim_config_summary(f"saved:{workflow_id}:{slug}", "saved", saved_path, workflow_id),
        "library": sim_config_library_payload(workflow_id),
    }


def delete_saved_sim_config(source_id: str) -> dict[str, Any]:
    source_type, workflow_id, slug = _parse_sim_config_source(source_id)
    if source_type != "saved" or not slug:
        raise ValueError("Only saved simulation configs can be deleted")
    path = _saved_sim_config_dir(workflow_id) / f"{slug}.yml"
    if not path.is_file():
        raise FileNotFoundError(source_id)
    path.unlink()
    return sim_config_library_payload(workflow_id)


def _simulation_line_input(item: dict[str, Any], items: list[dict[str, Any]], key: str,
                           *, runs: list[dict] | None = None) -> dict[str, Any]:
    """## Racing-Line Connection

    Parameters
    ----------
    item : dict
        Lap analysis with a source ID.
    items : list of dict
        Analyses in this vehicle workspace.
    key : str
        Workspace key.

    Returns
    -------
    dict
        Latest result and its compatibility with current track and vehicle width.
    """
    source_id = item.get("racing_line_source_id")
    result: dict[str, Any] = {"source_id": source_id, "status": "Unavailable"}
    source = next((entry for entry in items
                   if entry["id"] == source_id and entry["workflow_id"] == "racing-line"), None)
    if source is None:
        return {**result, "message": "Connect a racing-line result from this vehicle."}
    result["name"] = source["name"]
    try:
        from bobsim.analyses.racing_line.racing_line_sim import line_signature
        candidates = saved_results_payload(key)["results"] if runs is None else runs
        run = next((run for run in candidates
                    if (run.get("simulation") or {}).get("id") == source_id), None)
        if run is None:
            return {**result, "message": "Run the connected racing-line analysis first."}
        file = next((file for file in run["files"] if file["label"] == "Racing line"), None)
        if file is None:
            return {**result, "message": "The saved racing line is missing. Rerun its analysis."}
        path = _safe_repo_path(file["path"])
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        saved = json.loads(path.read_text())
        config = safe_load(source["config_text"])
        if file.get("sha256") != digest or saved.get("signature") != line_signature(config, ROOT):
            return {**result, "status": "Stale", "message": "Track, width or clearance changed. Rerun the racing line."}
        return {**result, "status": "Ready", "message": "Uses the latest successful racing line.",
                "path": file["path"], "sha256": digest, "run_id": run["id"], "track": config["track"]}
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        return {**result, "message": str(exc)}


def _simulation_ggv_input(item: dict[str, Any], items: list[dict[str, Any]], key: str,
                          *, runs: list[dict] | None = None) -> dict[str, Any]:
    """## GGV Connection

    Parameters
    ----------
    item : dict
        Lap analysis with an optional source analysis ID.
    items : list of dict
        Analyses belonging to the same vehicle.
    key : str
        Vehicle workspace key.

    Returns
    -------
    dict
        Connection status and the latest compatible archived envelope.
    """
    source_id = item.get("ggv_source_id")
    if not source_id:
        return {"mode": "linked", "status": "Unavailable", "message": "Connect a GGV result from this vehicle."}
    result: dict[str, Any] = {"mode": "linked", "source_id": source_id, "status": "Unavailable"}
    try:
        source = next((entry for entry in items if entry["id"] == source_id and entry["workflow_id"] == "ggv"), None)
        if source is None:
            return {**result, "message": "The connected GGV analysis was deleted. Choose another source."}
        result["name"] = source["name"]
        runs = saved_results_payload(key)["results"] if runs is None else runs
        run = next((run for run in runs if (run.get("simulation") or {}).get("id") == source_id), None)
        if run is None:
            return {**result, "message": "Run the connected GGV analysis first."}
        result["run_id"] = run["id"]
        lap_config = safe_load(item["config_text"])
        source_config = safe_load(source["config_text"])
        if not isinstance(lap_config, dict) or not isinstance(source_config, dict):
            raise ValueError("Invalid analysis settings")
        if _safe_repo_path(lap_config.get("vehicle", "vehicle.yml")) != _safe_repo_path("vehicle.yml"):
            return {**result, "status": "Incompatible", "message": "The linked lap must use this workspace's vehicle."}
        compiled = source_config.get("engine") == compiled_case.ENGINE
        dof = None
        if ("model_dof" in lap_config or lap_config.get("event", {}).get("drive_power_limit_w") is not None):
            return {**result, "status": "Incompatible",
                    "message": "Create a Lite lap using vehicle power limits."}
        if not compiled or lap_config.get("engine") != compiled_case.ENGINE:
            return {**result, "status": "Incompatible", "message": "The lap and GGV must use the same model fidelity."}
        archived_config = run.get("config_snapshot")
        if not archived_config or safe_load(_safe_repo_path(archived_config).read_text()) != source_config:
            return {**result, "status": "Stale", "message": "GGV settings changed. Rerun the connected analysis."}
        signature = compiled_case.signature(source_config, ROOT / "vehicle.yml") if compiled else None
        if run.get("input_capture_phase") != "job_start" or run.get("ggv_signature") != signature:
            return {**result, "status": "Stale", "message": "Rerun the GGV for the current vehicle, tires and solver."}
        parameters = run.get("ggv_parameters")
        if not parameters:
            return {**result, "status": "Stale", "message": "Rerun the GGV to record its model and power limit."}
        if parameters.get("model_dof") != dof or compiled != (parameters.get("engine") == compiled_case.ENGINE):
            return {**result, "status": "Incompatible",
                    "message": "The saved GGV model differs from its settings. Rerun it."}
        file = next((file for file in run.get("files", []) if file.get("label") == "Raw CSV"), None)
        if not file or not _safe_repo_path(file["path"]).is_file():
            return {**result, "message": "The connected GGV has no saved envelope CSV. Rerun it."}
        csv_digest = hashlib.sha256(_safe_repo_path(file["path"]).read_bytes()).hexdigest()
        if file.get("sha256") != csv_digest:
            return {**result, "status": "Stale", "message": "The saved GGV file changed. Rerun its analysis."}
        if compiled:
            proof = next((file for file in run["files"] if file["label"] == "Qualification"), None)
            if not proof:
                raise ValueError("Missing Lite comparison record")
            payload = _safe_repo_path(proof["path"]).read_bytes()
            if hashlib.sha256(payload).hexdigest() != proof.get("sha256"):
                raise ValueError("Lite comparison record changed")
            receipt = json.loads(payload)
            if receipt.get("csv_sha256") != csv_digest:
                raise ValueError("The linked map differs from the qualified result")
            compiled_case.verify(source_config, ROOT / "vehicle.yml", receipt["id"], csv_digest)
            result["compiled"] = dict(config=source_config, run=receipt["id"])
        latest_lap = next((entry for entry in runs if (entry.get("simulation") or {}).get("id") == item["id"]), None)
        previous = {}
        if latest_lap and latest_lap.get("config_snapshot"):
            lap_snapshot = safe_load(_safe_repo_path(latest_lap["config_snapshot"]).read_text())
            previous = lap_snapshot.get("qss", {}).get("linked_ggv", {})
        return {**result, "status": "Ready", "message": "Uses the latest successful GGV run.",
                "path": file["path"], "signature": run["ggv_signature"], "csv_sha256": csv_digest,
                "model_dof": parameters["model_dof"], "power_limit_w": parameters["power_limit_w"],
                "needs_rerun": previous.get("run_id") != run["id"]}
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        return {**result, "message": "GGV inputs are unavailable. Rerun the source or choose another analysis."}


def linked_lap_config(item: dict, items: list[dict], key: str, *, runs: list[dict] | None = None) -> str:
    """Bind a lap to validated, archived GGV and racing-line results.

    Parameters
    ----------
    item, items : dict, list of dict
        Lap and its simulation graph.
    key : str
        Vehicle workspace key for ordinary simulation runs.
    runs : list of dict, optional
        Exact successful results for one vehicle in a study batch. Supplying
        this list prevents fallback to a different vehicle or earlier batch.
    """
    kwargs = {} if runs is None else {"runs": runs}
    line = _simulation_line_input(item, items, key, **kwargs)
    ggv = _simulation_ggv_input(item, items, key, **kwargs)
    for label, dependency in (("Racing line", line), ("GGV", ggv)):
        if dependency["status"] != "Ready":
            raise ValueError(f"{label}: {dependency['message']}")
    config = safe_load(item["config_text"])
    config["linked_racing_line"] = {name: line[name] for name in ("path", "sha256", "source_id", "run_id")}
    config["track"] = line["track"]
    qss = config.setdefault("qss", {})
    qss["ggv_csv"] = ggv["path"]
    qss["generate_if_missing"] = False
    qss["linked_ggv"] = {name: ggv[name] for name in (
        "source_id", "run_id", "signature", "csv_sha256", "model_dof", "power_limit_w")}
    if "compiled" in ggv:
        qss["linked_ggv"]["compiled"] = ggv["compiled"]
    return yaml.safe_dump(config, sort_keys=False)


def _inherit_ggv_fidelity(items: list[dict[str, Any]]) -> None:
    """## Linked Lap Fidelity

    Parameters
    ----------
    items : list of dict
        Workspace analyses whose linked lap configurations are updated in place.
    """
    for lap in items:
        source = next((item for item in items if item["id"] == lap.get("ggv_source_id")
                       and item["workflow_id"] == "ggv"), None)
        if lap["workflow_id"] != "lap-qss" or source is None:
            continue
        generation = safe_load(source["config_text"])
        config = safe_load(lap["config_text"])
        if (generation.get("engine") == config.get("engine") == compiled_case.ENGINE
                and "model_dof" not in config and config.get("event", {}).get("drive_power_limit_w") is None):
            lap["model"] = compiled_case.model()


def _snapshot_changes(before: Any, after: Any, path: str) -> list[dict[str, Any]]:
    """## Archived Input Changes

    Parameters
    ----------
    before, after : Any
        Values from the baseline and current archived inputs.
    path : str
        Input field path.

    Returns
    -------
    list of dict
        Changed fields with their archived values.
    """
    if isinstance(before, dict) and isinstance(after, dict):
        return [change for key in sorted(before.keys() | after.keys(), key=str)
                for change in _snapshot_changes(before.get(key), after.get(key), f"{path}.{key}")]
    if before == after:
        return []
    return [{"path": path, "before": before, "after": after}]


def _simulation_comparison(item: dict[str, Any], runs: list[dict[str, Any]], run_id: str | None) -> dict[str, Any]:
    """## Baseline Comparison

    Parameters
    ----------
    item : dict
        Analysis containing a pinned baseline ID.
    runs : list of dict
        Saved runs from the active vehicle.
    run_id : str or None
        Current run ID, or None for the analysis's latest run.

    Returns
    -------
    dict
        Saved runs and their vehicle and analysis input differences.
    """
    baseline = next((run for run in runs if run["id"] == item.get("baseline_run_id")), None)
    current = next((run for run in runs if (run.get("simulation") or {}).get("id") == item["id"]
                    and (run_id is None or run["id"] == run_id)), None)
    if run_id and current is None:
        raise ValueError("Choose a saved run from this simulation.")
    result: dict[str, Any] = {"baseline": baseline, "current": current, "changes": [], "available": False}
    if baseline is None or current is None:
        return {**result, "message": "Choose a baseline and run this analysis to compare results."}
    try:
        for kind in ("vehicle", "config"):
            before = safe_load(_safe_repo_path(baseline[f"{kind}_snapshot"]).read_text(encoding="utf-8"))
            after = safe_load(_safe_repo_path(current[f"{kind}_snapshot"]).read_text(encoding="utf-8"))
            if not isinstance(before, dict) or not isinstance(after, dict):
                raise ValueError("Archived inputs must be mappings.")
            if kind == "config":
                for config in (before, after):
                    if isinstance(config, dict) and isinstance(config.get("qss"), dict):
                        linked = config["qss"].get("linked_ggv")
                        if isinstance(linked, dict):
                            config["qss"].pop("ggv_csv", None)
                            config["qss"].pop("generate_if_missing", None)
                            config["qss"]["linked_ggv"] = {key: linked.get(key) for key in ("source_id", "run_id")}
            result["changes"].extend(_snapshot_changes(before, after, kind))
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError):
        return {**result, "changes": [], "message": "Archived inputs are unavailable for this comparison."}
    result["available"] = True
    return result


def simulation_workspace(action: str = "list", payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """## Vehicle Simulations

    Read or update named simulations in the active vehicle workspace.

    Parameters
    ----------
    action : str
        List, create, load, save, rename or delete a simulation, or edit its visualizations.
    payload : dict[str, Any] | None
        Simulation ID, workflow and name supplied by the editor.

    Returns
    -------
    dict[str, Any]
        Simulation list and, when loaded, its active configuration.
    """
    with _SIMULATION_LOCK:
        return _simulation_workspace(action, payload or {})


def _simulation_analysis_group(workflow_id: str) -> str:
    if workflow_id == "racing-line":
        return "track"
    if workflow_id == "four-post":
        return "kinematic"
    if workflow_id in {"ggv", "ymd"}:
        return "steady-state"
    if workflow_id in {"lap-qss", "lap-transient"}:
        return "lap"
    return "transient"


def _reorder_workspace_ids(order: list[str], selected: str, payload: dict[str, Any]) -> list[str]:
    """Reorder siblings by one step or relative to a validated insertion target."""
    if selected not in order:
        raise ValueError("Workspace item not found.")
    result = list(order)
    index = result.index(selected)
    if "direction" in payload:
        direction = payload["direction"]
        if direction not in {"up", "down"}:
            raise ValueError("Choose up or down.")
        destination = index + (-1 if direction == "up" else 1)
        if 0 <= destination < len(result):
            result[index], result[destination] = result[destination], result[index]
    else:
        target, position = payload.get("target_id"), payload.get("position")
        if target not in result or position not in {"before", "after"}:
            raise ValueError("Choose an insertion position within the same group.")
        if target != selected:
            result.remove(selected)
            result.insert(result.index(target) + (position == "after"), selected)
    return result


def _simulation_workspace(action: str, payload: dict[str, Any]) -> dict[str, Any]:
    key = _active_vehicle_workspace_key()
    if payload.get("vehicle_key", key) != key:
        raise ValueError("The active vehicle changed. Reopen the simulation.")
    path = _vehicle_workspace_dir(key) / "simulations.json"
    items = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    study_document = None
    if payload.get("study_id"):
        from app.server import studies
        study_document = studies._read(str(payload["study_id"]))
        items = study_document["analyses"]
        for entry in items:
            entry.setdefault("model", workflow_model(_workflow_by_id(entry["workflow_id"]), root=ROOT))
    outputs_migrated = False
    for entry in items:
        model = entry.get("model") or {}
        known_engine = bool(model.get("engine"))
        modelica = model.get("engine") == "BobLib"
        if known_engine:
            entry["supports_animation"] = modelica
        if known_engine and not entry.get("output_defaults_initialized"):
            children = entry.setdefault("visualizations", [])
            if not modelica:
                children[:] = [child for child in children if child["kind"] != "replay"]
            kind = "replay" if modelica else "signals"
            if not any(child["kind"] == kind for child in children):
                children.append({"id": uuid4().hex, "kind": kind,
                                 "name": "Animation" if modelica else "Signal Explorer 1", "run_id": None})
            entry["output_defaults_initialized"] = True
            outputs_migrated = True
        children = entry.get("visualizations", [])
        for child in children:
            if child["kind"] == "replay":
                child["name"] = "Animation"
            elif child["kind"] == "signals":
                name = child.get("name", "")
                if name.startswith("Signal explorer "):
                    child["name"] = name.replace("Signal explorer ", "Signal Explorer ", 1)
                elif name in {"", "Visualization", "Signal explorer", "Signal Explorer"}:
                    number = 1
                    while any(view.get("name") == f"Signal Explorer {number}" for view in children):
                        number += 1
                    child["name"] = f"Signal Explorer {number}"
    groups_path = path.with_name("analysis_groups.json")
    group_order: tuple[str, ...] = ("kinematic", "steady-state", "transient", "track", "lap")
    order_path = path.with_name("group_order.json")
    saved_order = json.loads(order_path.read_text(encoding="utf-8")) if order_path.is_file() else []
    group_order = tuple(dict.fromkeys([group for group in saved_order if group in group_order] + list(group_order)))
    saved_groups = json.loads(groups_path.read_text(encoding="utf-8")) if groups_path.is_file() else []
    groups = {group for group in saved_groups if isinstance(group, str) and group in group_order}
    groups.update(_simulation_analysis_group(entry["workflow_id"]) for entry in items)
    if study_document is not None:
        saved_groups = study_document.get("simulation_groups", [])
        groups = set(saved_groups)
        groups.update(_simulation_analysis_group(entry["workflow_id"]) for entry in items)
        group_order = tuple(study_document.get("simulation_group_order", group_order))
    _inherit_ggv_fidelity(items)
    item = next((item for item in items if item["id"] == payload.get("id")), None)
    result: dict[str, Any] = {}
    if action == "move":
        scope = payload.get("scope", "simulation")
        if scope == "group":
            group_order = tuple(_reorder_workspace_ids(list(group_order), str(payload.get("id", "")), payload))
        elif scope == "simulation":
            if item is None:
                raise ValueError("Simulation not found for this vehicle.")
            group = _simulation_analysis_group(item["workflow_id"])
            indices = [i for i, entry in enumerate(items)
                       if _simulation_analysis_group(entry["workflow_id"]) == group]
            siblings = {items[i]["id"]: items[i] for i in indices}
            order = _reorder_workspace_ids(list(siblings), item["id"], payload)
            for index, identity in zip(indices, order):
                items[index] = siblings[identity]
        else:
            raise ValueError("Choose an analysis group or simulation.")
    elif action in {"add-analysis", "remove-analysis"}:
        group = str(payload.get("group", ""))
        if group not in group_order:
            raise ValueError("Choose Kinematics, Performance envelopes, Vehicle response, Track or Laptime.")
        if action == "remove-analysis":
            if any(_simulation_analysis_group(entry["workflow_id"]) == group for entry in items):
                raise ValueError("Remove the simulations in this analysis first.")
            groups.discard(group)
        else:
            groups.add(group)
    elif action == "create":
        workflow = _workflow_by_id(str(payload.get("workflow_id", "")))
        if study_document is not None:
            from app.server import studies
            if workflow.id not in studies.SUPPORTED:
                raise ValueError("This simulation is not supported in studies yet.")
        if workflow.id in app_registry.LEGACY_RESPONSE_WORKFLOWS:
            raise ValueError(app_registry.MODELICA_RESPONSE_REASON)
        if workflow.group not in {"standard", "response", "envelope", "lap", "track"}:
            raise ValueError("Choose a simulation workflow.")
        spec = _sim_config_spec(workflow.id)
        item = {"id": uuid4().hex, "workflow_id": workflow.id,
                "name": str(payload.get("name") or workflow.label).strip()[:120],
                "model": workflow_model(workflow, root=ROOT),
                "config_text": _config_file_path(spec).read_text(encoding="utf-8")}
        vehicles = ([v["vehicle"] for v in study_document["vehicles"]] if study_document is not None
                    else [load_yaml(ROOT / "vehicle.yml")]) if workflow.id in {"ggv", "ymd", "lap-qss"} else []
        compiled_case.select(item, vehicles)
        modelica = item["model"].get("engine") == "BobLib"
        item["supports_animation"] = modelica
        if item["model"].get("engine"):
            item["visualizations"] = [{"id": uuid4().hex, "kind": "replay" if modelica else "signals",
                                       "name": "Animation" if modelica else "Signal Explorer 1", "run_id": None}]
            item["output_defaults_initialized"] = True
        items.append(item)
        if study_document is not None:
            from app.server.study_dependencies import ensure_inputs
            ensure_inputs(items, item, vehicles)
    elif action in {"duplicate", "set-baseline", "comparison"}:
        if item is None:
            raise ValueError("Simulation not found for this vehicle.")
        runs = saved_results_payload(key)["results"]
        if action == "duplicate":
            latest = next((run for run in runs if (run.get("simulation") or {}).get("id") == item["id"]), None)
            item = copy.deepcopy(item)
            item["id"] = uuid4().hex
            item["name"] = str(payload.get("name") or f"{item['name']} copy").strip()[:120] or "Copy"
            item["baseline_run_id"] = latest["id"] if latest else None
            for child in item.get("visualizations", []):
                child["id"] = uuid4().hex
                child["run_id"] = None
            items.append(item)
        elif action == "set-baseline":
            run_id = payload.get("run_id") or None
            if run_id is not None and not any(run["id"] == run_id
                    and run.get("workflow", {}).get("id") == item["workflow_id"] for run in runs):
                raise ValueError("Choose a baseline from this vehicle with the same analysis type.")
            item["baseline_run_id"] = run_id
        else:
            result["comparison"] = _simulation_comparison(item, runs, payload.get("run_id"))
    elif action == "report-layout":
        from bobsim.reporting.editable import validate_plots
        if item is None:
            raise ValueError("Simulation not found.")
        config = safe_load(item["config_text"])
        config["plots"] = validate_plots(payload.get("plots"))
        config.setdefault("report", {})["custom_plots"] = True
        item["config_text"] = yaml.safe_dump(config, sort_keys=False)
    elif action == "rename":
        if item is None:
            raise ValueError("Simulation not found for this vehicle.")
        item["name"] = str(payload.get("name") or item["name"]).strip()[:120] or item["name"]
    elif action == "set-maneuver-model":
        if item is None or item["workflow_id"] not in {"maneuver", "mbd-maneuver"}:
            raise ValueError("Choose a maneuver analysis.")
        model = str(payload.get("model", ""))
        if model != "mbd" or item["workflow_id"] != "mbd-maneuver":
            raise ValueError(app_registry.MODELICA_RESPONSE_REASON)
    elif action == "set-racing-line":
        if item is None or item["workflow_id"] != "lap-qss":
            raise ValueError("Racing-line connections require a QSS lap.")
        source_id = payload.get("source_id") or None
        if source_id and not any(entry["id"] == source_id and entry["workflow_id"] == "racing-line" for entry in items):
            raise ValueError("Choose a racing-line analysis from this vehicle.")
        item["racing_line_source_id"] = source_id
    elif action == "set-ggv":
        if item is None or item["workflow_id"] != "lap-qss":
            raise ValueError("GGV connections require a QSS lap analysis.")
        source_id = payload.get("source_id") or None
        if source_id and not any(entry["id"] == source_id and entry["workflow_id"] == "ggv" for entry in items):
            raise ValueError("Choose a GGV analysis from this vehicle.")
        item["ggv_source_id"] = source_id
        if source_id:
            data = safe_load(item["config_text"])
            data.setdefault("event", {})["drive_power_limit_w"] = None
            item["config_text"] = yaml.safe_dump(data, sort_keys=False)
        if source_id is None:
            data = safe_load(item["config_text"])
            data.setdefault("qss", {})["generate_if_missing"] = True
            item["config_text"] = yaml.safe_dump(data, sort_keys=False)
    elif action in {"add-visualization", "delete-visualization", "update-visualization", "rename-visualization"}:
        if item is None:
            raise ValueError("Simulation not found for this vehicle.")
        children = item.setdefault("visualizations", [])
        if action == "add-visualization":
            kind = payload.get("kind", "report")
            if kind == "replay" and (item.get("model") or {}).get("engine") not in {None, "", "BobLib"}:
                raise ValueError("Animation is available only for Modelica simulations. Use Signal Explorer.")
            if kind == "replay" and any(child["kind"] == "replay" for child in children):
                raise ValueError("This simulation already has an animation.")
            default_name = "Animation" if kind == "replay" else "Visualization"
            if kind == "signals":
                number = sum(child["kind"] == "signals" for child in children) + 1
                while any(child["name"] == f"Signal Explorer {number}" for child in children):
                    number += 1
                default_name = f"Signal Explorer {number}"
            source_id = payload.get("source_id", payload.get("run_id"))
            if kind in {"report", "signals", "lap"}:
                if kind == "lap" and item["workflow_id"] != "lap-qss":
                    raise ValueError("Lap maps require a QSS lap analysis.")
                valid = any(run["id"] == source_id and (run.get("simulation") or {}).get("id") == item["id"]
                            and (kind != "signals" or any(file.get("kind") == "csv" for file in run.get("files", [])))
                            for run in saved_results_payload(key)["results"])
            elif kind == "replay":
                valid = any(run["id"] == source_id
                            and run.get("simulation_id") == item["id"] and run.get("vehicle_key") == key
                            for run in app_visual.available_runs(ROOT))
            else:
                raise ValueError("Choose reports, signal explorer, lap map or 3D replay.")
            if source_id is not None and not valid:
                raise ValueError("Choose a saved run from this simulation or an available captured scene.")
            child = {"id": uuid4().hex,
                     "name": ("Animation" if kind == "replay" else
                              str(payload.get("name") or default_name).strip()[:120] or default_name),
                     "kind": kind, "run_id": source_id}
            children.append(child)
            result["visualization"] = child
        elif action == "rename-visualization":
            child = next((child for child in children if child["id"] == payload.get("child_id")), None)
            if child is None or child["kind"] != "signals":
                raise ValueError("Choose a signal explorer from this simulation.")
            child["name"] = str(payload.get("name") or child["name"]).strip()[:120] or child["name"]
            result["visualization"] = child
        elif action == "update-visualization":
            child = next((child for child in children if child["id"] == payload.get("child_id")), None)
            if child is None or child["kind"] not in {"signals", "lap"}:
                raise ValueError("Choose a signal explorer or lap map from this simulation.")
            settings = payload.get("settings")
            allowed = {"x_axis", "signals", "color_signal", "source_label", "compare_baseline"}
            if not isinstance(settings, dict) or settings.keys() - allowed:
                raise ValueError("Invalid plot settings.")
            for name, value in settings.items():
                if name == "compare_baseline":
                    if not isinstance(value, bool):
                        raise ValueError("Invalid plot settings.")
                    continue
                values = value if name == "signals" else [value]
                if not isinstance(values, list) or len(values) > 64 or any(
                        not isinstance(entry, str) or len(entry) > 256 for entry in values):
                    raise ValueError("Invalid plot settings.")
            child["settings"] = copy.deepcopy(settings)
            result["visualization"] = child
        else:
            item["visualizations"] = [child for child in children if child["id"] != payload.get("child_id")]
    elif action in {"load", "prepare-run", "save", "delete"}:
        if item is None:
            raise ValueError("Simulation not found for this vehicle.")
        if action == "prepare-run" and item["workflow_id"] == "lap-transient":
            raise ValueError("Archived lap. Open Michigan driver & advanced studies.")
        if action == "prepare-run" and item["workflow_id"] in app_registry.LEGACY_RESPONSE_WORKFLOWS:
            raise ValueError(app_registry.MODELICA_RESPONSE_REASON)
        if payload.get("workflow_id", item["workflow_id"]) != item["workflow_id"]:
            raise ValueError("Simulation workflow does not match.")
        spec = _sim_config_spec(item["workflow_id"])
        if action in {"load", "prepare-run"}:
            config_text = item["config_text"]
            if action == "prepare-run" and item["workflow_id"] in {"ggv", "ymd", "lap-qss"}:
                compiled_case.require_current(item["workflow_id"], safe_load(config_text))
            if action == "prepare-run" and item["workflow_id"] == "lap-qss":
                config_text = linked_lap_config(item, items, key)
            _config_file_path(spec).write_text(config_text, encoding="utf-8")
            result["config"] = config_payload(spec.id)
            result["library"] = sim_config_library_payload(item["workflow_id"])
        elif action == "save":
            item["model"] = workflow_model(_workflow_by_id(item["workflow_id"]), root=ROOT)
            config_text = _config_file_path(spec).read_text(encoding="utf-8")
            data = safe_load(config_text)
            if data.pop("linked_racing_line", None):
                data["track"] = safe_load(item["config_text"])["track"]
                config_text = yaml.safe_dump(data, sort_keys=False)
            if data.get("qss", {}).pop("linked_ggv", None):
                original = safe_load(item["config_text"]).get("qss", {})
                for name in ("ggv_csv", "generate_if_missing"):
                    if name in original:
                        data["qss"][name] = original[name]
                    else:
                        data["qss"].pop(name, None)
                config_text = yaml.safe_dump(data, sort_keys=False)
            item["config_text"] = config_text
            item["name"] = str(payload.get("name") or item["name"]).strip()[:120] or item["name"]
        else:
            items.remove(item)
    elif action != "list":
        raise ValueError("Unknown simulation action.")
    if study_document is not None:
        # Unlinked/deleted owners leave reusable dedicated inputs, not hidden orphans.
        for entry in items:
            owner = next((candidate for candidate in items
                          if candidate["id"] == entry.get("parent_analysis_id")), None)
            if owner is None or entry["id"] not in (owner.get("ggv_source_id"), owner.get("racing_line_source_id")):
                entry.pop("parent_analysis_id", None)
    _inherit_ggv_fidelity(items)
    groups.update(_simulation_analysis_group(entry["workflow_id"]) for entry in items)
    analysis_groups = [group for group in group_order if group in groups]
    if outputs_migrated or action in {"report-layout", "move", "add-analysis", "remove-analysis",
                                     "create", "save", "rename", "delete",
                  "duplicate", "set-baseline",
                  "set-ggv", "set-racing-line", "set-maneuver-model", "add-visualization", "delete-visualization",
                  "update-visualization", "rename-visualization"}:
        if study_document is not None:
            from app.server import studies
            study_document["analyses"] = items
            study_document["simulation_groups"] = analysis_groups
            study_document["simulation_group_order"] = list(group_order)
            studies._write(studies._path(study_document["id"]), study_document)
        else:
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(items, indent=2), encoding="utf-8")
            temporary.replace(path)
            temporary = groups_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(analysis_groups, indent=2), encoding="utf-8")
            temporary.replace(groups_path)
            if action == "move" and payload.get("scope") == "group":
                temporary = order_path.with_suffix(".tmp")
                temporary.write_text(json.dumps(group_order), encoding="utf-8")
                temporary.replace(order_path)
    summaries = [{k: v for k, v in item.items() if k != "config_text"} for item in items]
    for summary, entry in zip(summaries, items):
        if entry["workflow_id"] == "lap-qss":
            if study_document is None:
                summary["ggv_input"] = _simulation_ggv_input(entry, items, key)
                summary["racing_line_input"] = _simulation_line_input(entry, items, key)
            else:
                from app.server.study_dependencies import INPUTS
                for field, kind, label in INPUTS:
                    source = next((candidate for candidate in items
                                   if candidate["id"] == entry.get(field) and candidate["workflow_id"] == kind), None)
                    summary["ggv_input" if kind == "ggv" else "racing_line_input"] = {
                        "source_id": entry.get(field), "name": source["name"] if source else label,
                        "status": "Scheduled" if source else "Unavailable",
                        "message": "Runs before this lap for each study vehicle." if source else f"Connect a {label}.",
                    }
    if any(summary.get("visualizations") for summary in summaries):
        runs = saved_results_payload(key)["results"]
        captures = app_visual.available_runs(ROOT) if any(
            child["kind"] == "replay" for summary in summaries for child in summary.get("visualizations", [])
        ) else []
        for summary in summaries:
            latest = next((run for run in runs if (run.get("simulation") or {}).get("id") == summary["id"]), None)
            for child in summary.get("visualizations", []):
                if child["kind"] == "replay":
                    child["error"] = ((latest or {}).get("animation") or {}).get("error")
                    child["run_id"] = next((run["id"] for run in captures
                        if run.get("simulation_id") == summary["id"] and run.get("vehicle_key") == key
                        and (not run.get("result_id") or latest and run["result_id"] == latest["id"])
                        and (not run["id"].startswith("saved-")
                             or latest and run["id"] == "saved-" + latest["id"])), None)
                else:
                    child["run_id"] = latest["id"] if latest else None
    result.update(vehicle_key=key, simulations=summaries, analysis_groups=analysis_groups,
                  group_order=list(group_order))
    if item is not None and action != "delete":
        result["simulation"] = {k: v for k, v in item.items() if k != "config_text"}
    return result


def _workflow_by_id(workflow_id: str) -> WorkflowSpec:
    workflows = {workflow.id: workflow for workflow in WORKFLOWS}
    if workflow_id not in workflows:
        raise KeyError(workflow_id)
    return workflows[workflow_id]


def _result_slug(raw_name: str | None, fallback: str = "results") -> str:
    base = str(raw_name or "").strip() or fallback
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-_.").lower()
    return slug or fallback


def _vehicle_workspace_key_from_data(data: dict[str, Any] | None = None) -> str:
    if data is None:
        vehicle_path = _safe_repo_path("vehicle.yml")
        data = _load_vehicle_yaml_file(vehicle_path) if vehicle_path.is_file() else {}
    vehicle = data.get("vehicle", {}) if isinstance(data, dict) else {}
    name = vehicle.get("name") if isinstance(vehicle, dict) else None
    return _saved_vehicle_id(str(name or "active-vehicle"))


def _normalize_vehicle_workspace_key(vehicle_key: str | None = None) -> str:
    return _saved_vehicle_id(str(vehicle_key or _vehicle_workspace_key_from_data()))


def _active_vehicle_workspace_key() -> str:
    return _normalize_vehicle_workspace_key(None)


def _vehicle_workspace_dir(vehicle_key: str | None = None, *, create: bool = True) -> Path:
    key = _normalize_vehicle_workspace_key(vehicle_key)
    root = _safe_repo_path(VEHICLE_WORKSPACE_ROOT / key)
    if create:
        for child in ("config", "builds", "results", "processing"):
            (root / child).mkdir(parents=True, exist_ok=True)
    return root


def _sync_vehicle_workspace_config(vehicle_key: str, source_path: Path, data: dict[str, Any]) -> Path:
    workspace = _vehicle_workspace_dir(vehicle_key)
    target = workspace / "config" / "vehicle.yml"
    shutil.copy2(source_path, target)
    vehicle = data.get("vehicle", {}) if isinstance(data, dict) else {}
    source_label = source_path.relative_to(ROOT).as_posix() if source_path.is_relative_to(ROOT) else str(source_path)
    manifest = {
        "vehicle_key": vehicle_key,
        "vehicle_name": vehicle.get("name") if isinstance(vehicle, dict) else None,
        "source_path": source_label,
        "updated_at": time.time(),
        "updated_label": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
    }
    (workspace / "config" / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return target


def _result_matches_vehicle(result: dict[str, Any], vehicle_key: str | None) -> bool:
    if not vehicle_key:
        return True
    if str(result.get("vehicle_key") or "") == vehicle_key:
        return True
    vehicle_name = str(result.get("vehicle_name") or "")
    return bool(vehicle_name) and _saved_vehicle_id(vehicle_name) == vehicle_key


def _processing_workflows_path(vehicle_key: str | None = None, *, create: bool = True) -> Path:
    workspace = _vehicle_workspace_dir(vehicle_key, create=create)
    path = workspace / "processing" / "workflows.json"
    if create and not path.is_file():
        path.write_text("[]\n", encoding="utf-8")
    return path


def _processing_workflow_payload(item: dict[str, Any], vehicle_key: str) -> dict[str, Any]:
    created_at = float(item.get("created_at") or time.time())
    source_path = str(item.get("source_path") or "")
    signals = item.get("signals", [])
    if not isinstance(signals, list):
        signals = []
    payload = {
        "id": _result_slug(str(item.get("id") or item.get("label") or "processing"), "processing"),
        "label": str(item.get("label") or "Processing workflow"),
        "vehicle_key": vehicle_key,
        "source_path": source_path,
        "signals": [str(signal) for signal in signals],
        "output_name": str(item.get("output_name") or ""),
        "notes": str(item.get("notes") or ""),
        "created_at": created_at,
        "created_label": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(created_at)),
    }
    payload["source"] = _path_payload(source_path) if source_path else None
    return payload


def _read_processing_workflows(vehicle_key: str | None = None) -> list[dict[str, Any]]:
    key = _normalize_vehicle_workspace_key(vehicle_key)
    path = _processing_workflows_path(key, create=False)
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return []
    workflows = []
    for item in raw:
        if isinstance(item, dict):
            workflows.append(_processing_workflow_payload(item, key))
    return workflows


def _write_processing_workflows(vehicle_key: str, workflows: list[dict[str, Any]]) -> None:
    path = _processing_workflows_path(vehicle_key)
    path.write_text(json.dumps(workflows, indent=2) + "\n", encoding="utf-8")


def processing_workflows_payload(vehicle_key: str | None = None) -> dict[str, Any]:
    key = _normalize_vehicle_workspace_key(vehicle_key)
    return {
        "vehicle_key": key,
        "workflows": _read_processing_workflows(key),
    }


def add_processing_workflow(payload: dict[str, Any]) -> dict[str, Any]:
    key = _normalize_vehicle_workspace_key(str(payload.get("vehicle_key") or ""))
    label = str(payload.get("label") or "").strip() or "Processing workflow"
    source_path = str(payload.get("source_path") or "").strip()
    signals = payload.get("signals", [])
    if not isinstance(signals, list):
        signals = []
    if source_path:
        source = _safe_repo_path(source_path)
        if not _is_result_source_path(source):
            raise ValueError("Processing source must be a CSV result source")

    existing = _read_processing_workflows(key)
    base_id = _result_slug(str(payload.get("id") or label), "processing")
    workflow_id = base_id
    suffix = 2
    existing_ids = {workflow["id"] for workflow in existing}
    while workflow_id in existing_ids:
        workflow_id = f"{base_id}-{suffix}"
        suffix += 1
    workflow = {
        "id": workflow_id,
        "label": label,
        "source_path": source_path,
        "signals": [str(signal) for signal in signals],
        "output_name": str(payload.get("output_name") or "").strip(),
        "notes": str(payload.get("notes") or "").strip(),
        "created_at": time.time(),
    }
    _write_processing_workflows(key, [*existing, workflow])
    return {"saved": _processing_workflow_payload(workflow, key), **processing_workflows_payload(key)}


def delete_processing_workflow(workflow_id: str, vehicle_key: str | None = None) -> dict[str, Any]:
    key = _normalize_vehicle_workspace_key(vehicle_key)
    workflows = _read_processing_workflows(key)
    remaining = [workflow for workflow in workflows if workflow["id"] != workflow_id]
    if len(remaining) == len(workflows):
        raise FileNotFoundError(workflow_id)
    _write_processing_workflows(key, remaining)
    return processing_workflows_payload(key)


def _saved_results_dir() -> Path:
    root = _safe_repo_path(SAVED_RESULTS_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _unique_result_dir(slug: str) -> Path:
    timestamp = time.strftime("%Y%m%d-%H%M%S", time.localtime())
    root = _saved_results_dir()
    base = f"{timestamp}-{slug}"
    if os.environ.get("BOBSIM_RUN_ROOT"):
        base += "-" + Path(os.environ["BOBSIM_RUN_ROOT"]).name[:12]
    candidate = root / base
    index = 2
    while candidate.exists():
        candidate = root / f"{base}-{index}"
        index += 1
    candidate.mkdir(parents=True)
    return candidate


def _result_file_payload(raw_path: str, label: str, kind: str, source_path: str | None = None) -> dict[str, Any]:
    return {
        "label": label,
        "kind": kind,
        "source_path": source_path,
        **_path_payload(raw_path),
    }


def _json_ready(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _workflow_run_target(workflow: WorkflowSpec) -> BuildTargetSpec | None:
    for action_id in workflow.actions:
        target = MODELICA_RUN_TARGETS_BY_ACTION.get(action_id)
        if target:
            return target
    return None


def _workflow_run_roots(workflow: WorkflowSpec) -> tuple[Path, ...]:
    from bobsim.analyses.maneuver.native import ACTIONS
    if any(action in ACTIONS for action in workflow.actions):
        from bobsim.build import native_artifacts
        from bobsim.vehicle.vehicle_io import load_yaml
        try:
            selection = native_artifacts.architecture(load_yaml(ROOT / "vehicle.yml"))
            directory = native_artifacts.artifact_dir(selection, "maneuver")
            return (directory / "results", directory / "runs")
        except (OSError, ValueError, KeyError):
            return ()
    target = _workflow_run_target(workflow)
    if not target:
        return ()
    build_dir = _safe_repo_path(target.build_dir)
    return (build_dir / "results", build_dir / "runs")


def _workflow_run_dirs(workflow: WorkflowSpec, *, since: float | None = None, job_id: str | None = None) -> list[Path]:
    run_dirs: dict[Path, Path] = {}
    min_mtime = (since - 2.0) if since else None
    for root in _workflow_run_roots(workflow):
        if not root.is_dir():
            continue
        for path in root.glob("run_*"):
            if not path.is_dir():
                continue
            manifest = _read_run_manifest(path)
            if job_id is not None:
                if manifest.get("job_id") != job_id:
                    continue
            elif manifest.get("workflow_id") != workflow.id:
                continue
            try:
                file_mtimes = (child.stat().st_mtime for child in path.rglob("*") if child.is_file())
                mtime = max(file_mtimes, default=path.stat().st_mtime)
            except OSError:
                continue
            if min_mtime is not None and mtime < min_mtime:
                continue
            run_dirs[path.resolve()] = path
    return sorted(run_dirs.values(), key=lambda item: item.stat().st_mtime)


def _read_run_manifest(run_dir: Path) -> dict[str, Any]:
    manifest_path = run_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "run_id": run_dir.name.removeprefix("run_"),
        "case_label": run_dir.name.replace("_", " "),
        "run_dir": str(run_dir),
    }


def _run_result_csv(run_dir: Path) -> Path | None:
    candidates = sorted(run_dir.glob("*_res.csv"))
    if not candidates:
        candidates = sorted(path for path in run_dir.glob("*.csv") if path.is_file())
    return candidates[0] if candidates else None


def _zip_text(archive: zipfile.ZipFile, arcname: str, text: str) -> None:
    archive.writestr(arcname, text if text.endswith("\n") else f"{text}\n")


def _build_signal_archive(
    workflow: WorkflowSpec,
    archive_path: Path,
    *,
    since: float | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    run_dirs = _workflow_run_dirs(workflow, since=since, job_id=job_id)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    runs: list[dict[str, Any]] = []
    created_at = time.time()

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, run_dir in enumerate(run_dirs, start=1):
            manifest = _read_run_manifest(run_dir)
            label = str(manifest.get("case_label") or manifest.get("label") or run_dir.name)
            run_slug = _result_slug(label, run_dir.name)
            arc_prefix = f"runs/{index:03d}-{run_slug}"
            result_csv = _run_result_csv(run_dir)
            run_info = {
                "index": index,
                "id": str(manifest.get("run_id") or run_dir.name.removeprefix("run_")),
                "label": label,
                "source_dir": run_dir.relative_to(ROOT).as_posix() if run_dir.is_relative_to(ROOT) else str(run_dir),
                "signals_file": f"{arc_prefix}/signals.csv" if result_csv else None,
                "description_file": f"{arc_prefix}/description.json",
                "log_file": f"{arc_prefix}/run.log" if (run_dir / "run.log").is_file() else None,
                "overrides_file": f"{arc_prefix}/overrides.txt" if (run_dir / "overrides.txt").is_file() else None,
            }
            runs.append(run_info)

            if result_csv:
                archive.write(result_csv, f"{arc_prefix}/signals.csv")
            for source_name in ("overrides.txt", "run.log"):
                source = run_dir / source_name
                if source.is_file():
                    archive.write(source, f"{arc_prefix}/{source_name}")
            _zip_text(
                archive,
                f"{arc_prefix}/description.json",
                json.dumps(
                    {
                        "workflow": {"id": workflow.id, "label": workflow.label, "group": workflow.group},
                        "run": run_info,
                        "manifest": _json_ready(manifest),
                    },
                    indent=2,
                ),
            )

        archive_manifest = {
            "workflow": {"id": workflow.id, "label": workflow.label, "group": workflow.group},
            "created_at": created_at,
            "created_label": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(created_at)),
            "run_count": len(runs),
            "runs": runs,
        }
        _zip_text(archive, "manifest.json", json.dumps(archive_manifest, indent=2))
        if not runs:
            _zip_text(
                archive,
                "README.txt",
                "No retained Modelica run directories were found for this workflow. "
                "Run configs must keep execution.cleanup false to include raw per-run signals.",
            )

    return {
        "run_count": len(runs),
        "runs": runs,
        "archive_path": (
            archive_path.relative_to(ROOT).as_posix()
            if archive_path.is_relative_to(ROOT)
            else str(archive_path)
        ),
    }


def _result_manifest_payload(path: Path) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    files = []
    for item in manifest.get("files", []):
        if not isinstance(item, dict):
            continue
        raw_path = str(item.get("path") or "")
        if not raw_path:
            continue
        files.append(
            _result_file_payload(
                raw_path,
                str(item.get("label") or Path(raw_path).name),
                str(item.get("kind") or "file"),
                str(item.get("source_path") or ""),
            )
        )
        if item.get("sha256"):
            files[-1]["sha256"] = item["sha256"]
    manifest["files"] = files
    return manifest


def saved_results_payload(vehicle_key: str | None = None) -> dict[str, Any]:
    key = _normalize_vehicle_workspace_key(vehicle_key) if vehicle_key else None
    results = []
    if key:
        workspace_results = _vehicle_workspace_dir(key, create=False) / "results"
        if workspace_results.is_dir():
            for manifest_path in workspace_results.glob("*/manifest.json"):
                try:
                    result = _result_manifest_payload(manifest_path)
                except (OSError, json.JSONDecodeError, ValueError):
                    continue
                if not _result_matches_vehicle(result, key):
                    continue
                results.append(result)
    else:
        root = _saved_results_dir()
        for manifest_path in root.glob("*/manifest.json"):
            try:
                results.append(_result_manifest_payload(manifest_path))
            except (OSError, json.JSONDecodeError, ValueError):
                continue
    results.sort(key=lambda item: float(item.get("created_at") or 0.0), reverse=True)
    return {"vehicle_key": key or _active_vehicle_workspace_key(), "results": results}


def _validated_result_id(raw_result_id: str) -> str:
    result_id = str(raw_result_id or "").strip()
    if not result_id or not re.fullmatch(r"[A-Za-z0-9_.-]+", result_id):
        raise ValueError("Invalid archived result id")
    return result_id


def _remove_result_dir(path: Path, root: Path) -> bool:
    path = path.resolve()
    root = root.resolve()
    if path == root or root not in path.parents:
        raise ValueError(f"Archived result path escapes root: {path}")
    if not path.exists():
        return False
    if not path.is_dir():
        raise ValueError(f"Archived result is not a directory: {path}")
    shutil.rmtree(path)
    return True


def delete_saved_result(result_id: str, vehicle_key: str | None = None) -> dict[str, Any]:
    result_id = _validated_result_id(result_id)
    removed: list[str] = []
    manifest_vehicle_key = ""
    workspace_path = ""
    saved_root = _saved_results_dir()
    global_result_dir = _safe_repo_path(saved_root / result_id)
    global_manifest = global_result_dir / "manifest.json"

    if global_manifest.is_file():
        try:
            manifest = json.loads(global_manifest.read_text(encoding="utf-8"))
            if isinstance(manifest, dict):
                manifest_vehicle_key = str(manifest.get("vehicle_key") or "")
                workspace_path = str(manifest.get("workspace_result_path") or "")
        except (OSError, json.JSONDecodeError):
            pass

    if _remove_result_dir(global_result_dir, saved_root):
        removed.append(global_result_dir.relative_to(ROOT).as_posix())

    workspace_root = _safe_repo_path(VEHICLE_WORKSPACE_ROOT)
    workspace_candidates: dict[Path, None] = {}
    for key in (vehicle_key, manifest_vehicle_key):
        if key:
            workspace_candidates[_vehicle_workspace_dir(key, create=False) / "results" / result_id] = None
    if workspace_path:
        workspace_candidates[_safe_repo_path(workspace_path)] = None
    if workspace_root.is_dir():
        for candidate in workspace_root.glob(f"*/results/{result_id}"):
            workspace_candidates[candidate] = None

    for candidate in workspace_candidates:
        if _remove_result_dir(candidate, workspace_root):
            removed.append(candidate.relative_to(ROOT).as_posix())

    if not removed:
        raise FileNotFoundError(result_id)
    return {
        "deleted": result_id,
        "removed": removed,
        **saved_results_payload(vehicle_key if vehicle_key else None),
    }


def workflow_model(workflow: WorkflowSpec, *, root: Path) -> dict[str, Any]:
    """## Workflow Model

    Describe the selected engine using the workflow's current input configs.

    Parameters
    ----------
    workflow : WorkflowSpec
        Registered workflow.
    root : Path
        Repository or packaged runtime root.

    Returns
    -------
    dict[str, Any]
        Engine, fidelity, runtime and configured reduced model DOFs.
    """
    dofs: set[int] = set()
    if workflow.id in {"ggv", "ymd", "lap-qss"}:
        active = config_io.resolve(root / workflow.config, root=root)
        if active.is_file():
            data = safe_load(active.read_text()) or {}
            if data.get("engine") != compiled_case.ENGINE and (
                    "model_dof" in data or "model_dof" in data.get("generation", {})):
                dof = int(data.get("model_dof", data.get("generation", {}).get("model_dof")))
                return dict(engine="DynPy", fidelity=f"{dof} DOF QSS", runtime="Python",
                            model_dofs=[dof], method="QSS")
    if workflow.engine.startswith("DynPy"):
        configs = [root / workflow.config] if workflow.config else []
        if workflow.id == "vehicle-review":
            configs = [root / f"bobsim/analyses/{name}/{name}_config.yml" for name in ("ggv", "ymd")]
        for path in configs:
            if workflow.id in {"maneuver", "reduced-step-steer", "reduced-ramp-steer", "lap-qss", "lap-transient"}:
                path = config_io.resolve(path, root=root)
            if not path.is_file():
                continue
            config = safe_load(path.read_text(encoding="utf-8")) or {}
            if workflow.id in {"ggv", "ymd", "lap-qss"} and config.get("engine") == compiled_case.ENGINE:
                return compiled_case.model()
            dofs.add(int(config.get("model_dof", config.get("generation", {}).get("model_dof", 3))))
    fidelity = workflow.fidelity
    if dofs:
        fidelity = f"{'/'.join(str(dof) for dof in sorted(dofs))} DOF {fidelity}"
    return {"engine": workflow.engine, "fidelity": fidelity, "runtime": workflow.runtime,
            "model_dofs": sorted(dofs), "method": workflow.fidelity}


def capture_workflow_inputs(workflow_id: str) -> dict[str, Any]:
    """Read the inputs used by a workflow before it begins producing outputs."""
    workflow = _workflow_by_id(workflow_id)
    vehicle_path = _safe_repo_path("vehicle.yml")
    config_path = _safe_repo_path(workflow.config) if workflow.config else None
    if config_path is not None and any(
        spec.path == workflow.config and spec.relocatable for spec in BASE_CONFIG_SPECS.values()
    ):
        config_path = config_io.resolve(config_path, root=ROOT)
    vehicle_text = vehicle_path.read_text(encoding="utf-8") if vehicle_path.is_file() else None
    vehicle_data = safe_load(vehicle_text) if vehicle_text else {}
    tire_texts = {}
    for axle in ("front", "rear"):
        if axle not in vehicle_data:
            continue
        try:
            name = tire_template_name(vehicle_data, vehicle_data[axle])
        except KeyError:
            continue
        tire_root = Path(vehicle_data.get("paths", {}).get("tire_templates", "bobsim/vehicle/tires"))
        tire_path = ROOT / tire_root / f"{name}.tir"
        tire_texts[axle] = tire_path.read_text(encoding="utf-8")
    ggv_parameters = None
    if workflow_id == "ggv" and vehicle_text and config_path and config_path.is_file():
        from bobsim.analyses.envelope.vehicle_yaml import project_vehicle_yaml

        config = safe_load(config_path.read_text(encoding="utf-8"))
        if config.get("engine") == compiled_case.ENGINE:
            from bobsim.vehicle.powertrain import project_powertrain_limits
            power = project_powertrain_limits(
                vehicle_data, driven_wheel_radius_m=vehicle_data["rear"]["wheel"]["radius_m"])
            ggv_parameters = dict(model_dof=None, power_limit_w=power.peak_power_w, engine=compiled_case.ENGINE)
        else:
            ggv_parameters = {
                "model_dof": int(config.get("generation", {}).get("model_dof", 3)),
                "power_limit_w": project_vehicle_yaml(vehicle_data).ggv.max_drive_power,
            }
    return {
        "tire_texts": tire_texts,
        "ggv_parameters": ggv_parameters,
        "model": workflow_model(workflow, root=ROOT),
        "vehicle_text": vehicle_text,
        "config_text": config_path.read_text(encoding="utf-8") if config_path and config_path.is_file() else None,
        "config_source": config_path.relative_to(ROOT).as_posix() if config_path else None,
        "ggv_signature": (compiled_case.signature(config, vehicle_path)
                          if ggv_parameters and ggv_parameters.get("engine") == compiled_case.ENGINE
                          else None) if workflow_id == "ggv" and vehicle_path.is_file()
        and config_path is not None and config_path.is_file()
        and (config_path.parent / (safe_load(config_path.read_text()).get("vehicle_template")
                                   or "../../../vehicle.yml")).resolve() == vehicle_path.resolve() else None,
        "captured_at": time.time(),
    }


def save_active_results(
    workflow_id: str,
    name: str | None = None,
    *,
    since: float | None = None,
    job_id: str | None = None,
    input_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    workflow = _workflow_by_id(workflow_id)
    existing_outputs = []
    for output in workflow.outputs:
        source = _safe_repo_path(output.path)
        if source.is_file() and (since is None or source.stat().st_mtime >= since):
            existing_outputs.append((output, source))
    if not existing_outputs:
        raise FileNotFoundError(f"No active output files exist for {workflow.label}")

    inputs = input_snapshot if input_snapshot is not None else capture_workflow_inputs(workflow_id)
    vehicle_text = inputs.get("vehicle_text")
    vehicle_data = safe_load(vehicle_text) if vehicle_text else {}
    if not isinstance(vehicle_data, dict):
        vehicle_data = {}
    vehicle_key = _vehicle_workspace_key_from_data(vehicle_data)
    label = str(name or "").strip() or f"{workflow.label} results"
    result_dir = _unique_result_dir(_result_slug(label))
    workspace_result_dir = _vehicle_workspace_dir(vehicle_key) / "results" / result_dir.name
    files_dir = result_dir / "files"
    files_dir.mkdir()
    created_at = time.time()

    file_entries = []
    used_names: set[str] = set()
    for output, source in existing_outputs:
        stem = _result_slug(output.label, "output")
        suffix = source.suffix or ".dat"
        file_name = f"{stem}{suffix}"
        index = 2
        while file_name in used_names:
            file_name = f"{stem}-{index}{suffix}"
            index += 1
        used_names.add(file_name)
        target = files_dir / file_name
        shutil.copy2(source, target)
        file_entries.append(
            {
                "label": output.label,
                "kind": output.kind,
                "source_path": output.path,
                "path": target.relative_to(ROOT).as_posix(),
                "sha256": (hashlib.sha256(target.read_bytes()).hexdigest()
                           if workflow_id in {"ggv", "racing-line"} else None),
            }
        )

    for output, source in existing_outputs:
        bundle = source.with_suffix(".report-data.json")
        if output.kind == "pdf" and bundle.is_file() and (since is None or bundle.stat().st_mtime >= since):
            target = files_dir / "report-data.json"
            shutil.copy2(bundle, target)
            file_entries.append({"label": "Report Data", "kind": "json", "source_path": "",
                                 "path": target.relative_to(ROOT).as_posix()})
            break

    vehicle_snapshot = None
    if vehicle_text is not None:
        snapshot = result_dir / "vehicle.yml"
        snapshot.write_text(vehicle_text, encoding="utf-8")
        vehicle_snapshot = snapshot.relative_to(ROOT).as_posix()
        snapshot_data = load_yaml(snapshot)
        if all(snapshot_data.get(axle, {}).get("actuation", {}).get("shock") for axle in ("front", "rear")):
            damper_snapshot = files_dir / "damper_curves.json"
            damper_snapshot.write_text(
                json.dumps(vehicle_damper_provenance(snapshot_data), indent=2) + "\n",
                encoding="utf-8",
            )
            file_entries.append({
                "label": "Resolved damper curves", "kind": "json", "source_path": "",
                "path": damper_snapshot.relative_to(ROOT).as_posix(),
            })

    for axle, text in inputs.get("tire_texts", {}).items():
        if axle not in ("front", "rear"):
            raise ValueError("Unknown archived tire axle")
        tires_dir = result_dir / "tires"
        tires_dir.mkdir(exist_ok=True)
        (tires_dir / f"{axle}.tir").write_text(text, encoding="utf-8")

    config_snapshot = None
    if inputs.get("config_text") is not None:
        snapshot = result_dir / "config.yml"
        snapshot.write_text(inputs["config_text"], encoding="utf-8")
        config_snapshot = snapshot.relative_to(ROOT).as_posix()

    architecture = vehicle_data.get("architecture", {}) if isinstance(vehicle_data, dict) else {}
    vehicle = vehicle_data.get("vehicle", {}) if isinstance(vehicle_data, dict) else {}
    analysis = _build_signal_archive(workflow, files_dir / "signals.zip", since=since, job_id=job_id)
    file_entries.append(
        {
            "label": "Signal Archive",
            "kind": "zip",
            "source_path": "",
            "path": (files_dir / "signals.zip").relative_to(ROOT).as_posix(),
        }
    )
    description = {
        "label": label,
        "workflow": {"id": workflow.id, "label": workflow.label, "group": workflow.group},
        "vehicle_name": vehicle.get("name") if isinstance(vehicle, dict) else None,
        "architecture": architecture if isinstance(architecture, dict) else {},
        "created_at": created_at,
        "created_label": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(created_at)),
        "job_id": job_id,
        "model": inputs.get("model"),
        "simulation": inputs.get("simulation"),
        "action_wall_time_s": inputs.get("action_wall_time_s"),
        "ggv_signature": inputs.get("ggv_signature"),
        "ggv_parameters": inputs.get("ggv_parameters"),
        "inputs_captured_at": inputs.get("captured_at"),
        "input_capture_phase": "job_start" if input_snapshot is not None else "archive",
        "config_source": inputs.get("config_source"),
        "run_count": analysis["run_count"],
        "files": [
            {"label": item["label"], "kind": item["kind"], "source_path": item.get("source_path") or ""}
            for item in file_entries
        ],
    }
    description_path = files_dir / "run-description.json"
    description_path.write_text(json.dumps(_json_ready(description), indent=2), encoding="utf-8")
    file_entries.append(
        {
            "label": "Run Description",
            "kind": "json",
            "source_path": "",
            "path": description_path.relative_to(ROOT).as_posix(),
        }
    )
    manifest = {
        "id": result_dir.name,
        "label": label,
        "vehicle_key": vehicle_key,
        "workspace_result_path": workspace_result_dir.relative_to(ROOT).as_posix(),
        "created_at": created_at,
        "created_label": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(created_at)),
        "workflow": {"id": workflow.id, "label": workflow.label, "group": workflow.group},
        "vehicle_name": vehicle.get("name") if isinstance(vehicle, dict) else None,
        "architecture": architecture if isinstance(architecture, dict) else {},
        "vehicle_snapshot": vehicle_snapshot,
        "config_snapshot": config_snapshot,
        "model": inputs.get("model"),
        "simulation": inputs.get("simulation"),
        "action_wall_time_s": inputs.get("action_wall_time_s"),
        "ggv_signature": inputs.get("ggv_signature"),
        "ggv_parameters": inputs.get("ggv_parameters"),
        "inputs_captured_at": inputs.get("captured_at"),
        "input_capture_phase": "job_start" if input_snapshot is not None else "archive",
        "config_source": inputs.get("config_source"),
        "analysis": analysis,
        "run_count": analysis["run_count"],
        "files": file_entries,
    }
    from bobsim.studies import study_metrics
    metrics_path = files_dir / 'study-metrics.json'
    metrics = study_metrics.build(manifest, _safe_repo_path)
    metrics_path.write_text(json.dumps(metrics, indent=2, allow_nan=False), encoding='utf-8')
    file_entries.append(dict(label=study_metrics.LABEL, kind='json', source_path='',
                             path=metrics_path.relative_to(ROOT).as_posix()))
    from bobsim.studies import study_results
    results_path = files_dir / 'study-results.json'
    results_path.write_text(json.dumps(study_results.build(manifest, _safe_repo_path, metrics),
                                      indent=2, allow_nan=False), encoding='utf-8')
    file_entries.append(dict(label=study_results.LABEL, kind='json', source_path='',
                             path=results_path.relative_to(ROOT).as_posix()))
    (result_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    shutil.copytree(result_dir, workspace_result_dir, dirs_exist_ok=True)
    workspace_rel = workspace_result_dir.relative_to(ROOT).as_posix()
    workspace_manifest = copy.deepcopy(manifest)
    workspace_manifest["files"] = [
        {
            **entry,
            "path": f"{workspace_rel}/files/{Path(str(entry['path'])).name}",
        }
        for entry in file_entries
    ]
    if vehicle_snapshot:
        workspace_manifest["vehicle_snapshot"] = f"{workspace_rel}/vehicle.yml"
    if config_snapshot:
        workspace_manifest["config_snapshot"] = f"{workspace_rel}/config.yml"
    if isinstance(workspace_manifest.get("analysis"), dict) and workspace_manifest["analysis"].get("archive_path"):
        workspace_manifest["analysis"]["archive_path"] = f"{workspace_rel}/files/signals.zip"
    (workspace_result_dir / "manifest.json").write_text(json.dumps(workspace_manifest, indent=2), encoding="utf-8")
    if (inputs.get("model") or {}).get("engine") == "BobLib":
        from bobsim.visualization.saved_modelica import capture_saved
        try:
            capture_saved(workspace_result_dir, root=ROOT)
            workspace_manifest["animation"] = {"status": "ready"}
        except (ValueError, TypeError, OSError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
            # Preserve successful simulation outputs even if visualization fails.
            workspace_manifest["animation"] = {"status": "failed", "error": str(exc)}
        (workspace_result_dir / "manifest.json").write_text(json.dumps(workspace_manifest, indent=2), encoding="utf-8")
    return {
        "saved": _result_manifest_payload(workspace_result_dir / "manifest.json"),
        **saved_results_payload(),
    }


def vehicle_template_payloads() -> dict[str, Any]:
    template_root = _safe_repo_path("bobsim/vehicle/templates")
    templates = []
    for path in sorted(template_root.glob("*.yml")):
        raw = path.read_text(encoding="utf-8", errors="replace")
        data = safe_load(raw) or {}
        if not isinstance(data, dict):
            continue
        vehicle = data.get("vehicle", {})
        architecture = data.get("architecture", {})
        templates.append(
            {
                "id": path.stem,
                "path": path.relative_to(ROOT).as_posix(),
                "label": vehicle.get("name", path.stem) if isinstance(vehicle, dict) else path.stem,
                "front": architecture.get("front") if isinstance(architecture, dict) else None,
                "rear": architecture.get("rear") if isinstance(architecture, dict) else None,
                **_powertrain_payload(data),
            }
        )
    templates.sort(key=lambda item: item["id"] != "PracticeEV")
    result: dict[str, Any] = {"templates": templates, "powertrains": list(map(dict, POWERTRAIN_IMPLEMENTATIONS))}
    marker = ROOT / "Build/example.json"
    if marker.is_file():
        try:
            example = json.loads(marker.read_bytes()).get("study_id")
        except (OSError, ValueError, AttributeError):
            example = None
        if isinstance(example, str) and re.fullmatch("[0-9a-f]{32}", example):
            if (ROOT / "app/user_data/workspaces/studies" / f"{example}.json").is_file():
                result["example_id"] = example
    return result


def _powertrain_payload(data: dict[str, Any]) -> dict[str, Any]:
    powertrain_id = _powertrain_id(data)
    implementation = next(
        (item for item in POWERTRAIN_IMPLEMENTATIONS if item["id"] == powertrain_id),
        POWERTRAIN_IMPLEMENTATIONS[0],
    )
    return {
        "powertrain": implementation["id"],
        "powertrain_label": implementation["label"],
        "powertrain_status": implementation["status"],
        "powertrain_components": list(implementation["components"]),
    }


def _powertrain_id(data: dict[str, Any]) -> str:
    explicit = data.get("powertrain")
    if isinstance(explicit, dict) and explicit.get("implementation"):
        return str(explicit["implementation"])
    vehicle = data.get("vehicle", {})
    name = vehicle.get("name", "") if isinstance(vehicle, dict) else ""
    prefix = str(name).split("_", 1)[0]
    known = {str(item["id"]) for item in POWERTRAIN_IMPLEMENTATIONS}
    return prefix if prefix in known else str(POWERTRAIN_IMPLEMENTATIONS[0]["id"])


def _vehicle_summary(source_id: str, source_type: str, path: Path, data: dict[str, Any]) -> dict[str, Any]:
    vehicle = data.get("vehicle", {})
    architecture = data.get("architecture", {})
    label = vehicle.get("name", path.stem) if isinstance(vehicle, dict) else path.stem
    if source_id == "template:PracticeEV":
        label = "Practice EV"
    return {
        "id": source_id,
        "type": source_type,
        "path": path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path),
        "label": label,
        "front": architecture.get("front") if isinstance(architecture, dict) else None,
        "rear": architecture.get("rear") if isinstance(architecture, dict) else None,
        **_powertrain_payload(data),
    }


def _load_vehicle_yaml_file(path: Path) -> dict[str, Any]:
    data = safe_load(path.read_text(encoding="utf-8", errors="replace")) or {}
    if not isinstance(data, dict):
        raise TypeError(f"{path} must contain a vehicle YAML mapping")
    return data


def _saved_vehicle_id(raw_name: str) -> str:
    base = raw_name.strip() or "vehicle"
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-_.").lower()
    return slug or "vehicle"


def _saved_vehicle_path(vehicle_id: str) -> Path:
    if vehicle_id != _saved_vehicle_id(vehicle_id):
        raise ValueError("Invalid saved vehicle id")
    return _safe_repo_path(SAVED_VEHICLE_ROOT / f"{vehicle_id}.yml")


def vehicle_library_payload() -> dict[str, Any]:
    active_path = _safe_repo_path("vehicle.yml")
    active_data = _load_vehicle_yaml_file(active_path)
    sources = [_vehicle_summary("active", "active", active_path, active_data)]

    saved_root = _safe_repo_path(SAVED_VEHICLE_ROOT)
    if saved_root.is_dir():
        for path in sorted(saved_root.glob("*.yml")):
            data = _load_vehicle_yaml_file(path)
            sources.append(_vehicle_summary(f"saved:{path.stem}", "saved", path, data))

    template_root = _safe_repo_path("bobsim/vehicle/templates")
    if template_root.is_dir():
        for path in sorted(template_root.glob("*.yml")):
            data = _load_vehicle_yaml_file(path)
            sources.append(_vehicle_summary(f"template:{path.stem}", "template", path, data))

    return {"vehicles": sources}


def load_vehicle_source(source_id: str) -> dict[str, Any]:
    if source_id == "active":
        return config_payload("vehicle")
    if source_id.startswith("template:"):
        template_id = source_id.removeprefix("template:")
        return apply_vehicle_template(template_id)
    if source_id.startswith("saved:"):
        vehicle_id = source_id.removeprefix("saved:")
        source = _saved_vehicle_path(vehicle_id)
        if not source.is_file():
            raise FileNotFoundError(source_id)
        target = _safe_repo_path("vehicle.yml")
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        return config_payload("vehicle")
    raise ValueError(f"Unknown vehicle source: {source_id}")


def save_active_vehicle(name: str | None = None) -> dict[str, Any]:
    active_path = _safe_repo_path("vehicle.yml")
    data = _load_vehicle_yaml_file(active_path)
    vehicle = data.get("vehicle", {})
    default_name = vehicle.get("name", "vehicle") if isinstance(vehicle, dict) else "vehicle"
    saved_name = str(name or default_name).strip()
    vehicle_id = _saved_vehicle_id(saved_name)
    data.setdefault("vehicle", {})["name"] = saved_name
    saved_path = _saved_vehicle_path(vehicle_id)
    if saved_path.exists() and (saved_name != default_name or
                                _load_vehicle_yaml_file(saved_path).get("vehicle", {}).get("name") != saved_name):
        raise ValueError("A saved vehicle already uses that name. Choose another name or load the saved vehicle.")
    saved_path.parent.mkdir(parents=True, exist_ok=True)
    encoded = dump_vehicle(data)
    saved_path.write_text(encoded, encoding="utf-8")
    _sync_vehicle_workspace_config(vehicle_id, saved_path, data)
    if saved_name != default_name:
        active_path.write_text(encoded, encoding="utf-8")
    return {
        "saved": _vehicle_summary(f"saved:{vehicle_id}", "saved", saved_path, data),
        "workspace": vehicle_workspace_payload(vehicle_id),
        **vehicle_library_payload(),
    }


def delete_saved_vehicle(source_id: str) -> dict[str, Any]:
    if not source_id.startswith("saved:"):
        raise ValueError("Only saved vehicle configs can be deleted")
    vehicle_id = source_id.removeprefix("saved:")
    path = _saved_vehicle_path(vehicle_id)
    if not path.is_file():
        raise FileNotFoundError(source_id)
    path.unlink()
    return vehicle_library_payload()


def _tire_template_root_from_active_vehicle() -> Path:
    active_path = _safe_repo_path("vehicle.yml")
    data = _load_vehicle_yaml_file(active_path)
    paths = data.get("paths", {})
    raw_root = "bobsim/vehicle/tires"
    if isinstance(paths, dict) and paths.get("tire_templates"):
        raw_root = str(paths["tire_templates"])
    root = _safe_repo_path(raw_root)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _tire_template_slug(raw_name: str) -> str:
    name = Path(raw_name).stem
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("._-")
    if not slug:
        raise ValueError("Tire template name is required")
    return slug


def _tire_template_file(raw_name: str) -> Path:
    template_id = _tire_template_slug(raw_name)
    return _tire_template_root_from_active_vehicle() / f"{template_id}.tir"


def tire_template_library_payload() -> dict[str, Any]:
    root = _tire_template_root_from_active_vehicle()
    templates = []
    for path in sorted(root.glob("*.tir")):
        stat = path.stat()
        templates.append(
            {
                "id": path.stem,
                "label": path.name,
                "path": path.relative_to(ROOT).as_posix(),
                "size": stat.st_size,
                "modified": stat.st_mtime,
            }
        )
    return {"templates": templates}


def read_tire_template(raw_name: str) -> dict[str, Any]:
    path = _tire_template_file(raw_name)
    if not path.is_file():
        raise FileNotFoundError(raw_name)
    text = path.read_text(encoding="utf-8", errors="replace")
    parsed = parse_tir(path)
    return {
        "id": path.stem,
        "label": path.name,
        "path": path.relative_to(ROOT).as_posix(),
        "text": text,
        "metadata": {
            "fznom_n": _num(parsed, "FNOMIN"),
            "fzmin_n": _num(parsed, "FZMIN"),
            "fzmax_n": _num(parsed, "FZMAX"),
            "pressure_pa": _num(parsed, "IP_NOM"),
            "unloaded_radius_m": _num(parsed, "UNLOADED_RADIUS"),
            "width_m": _num(parsed, "WIDTH"),
            "longvl_mps": _num(parsed, "LONGVL"),
        },
    }


def save_tire_template(raw_name: str, text: str) -> dict[str, Any]:
    path = _tire_template_file(raw_name)
    if "[MDI_HEADER]" not in text and "FNOMIN" not in text:
        raise ValueError("Tire template text does not look like a .tir file")
    path.write_text(text if text.endswith("\n") else f"{text}\n", encoding="utf-8")
    return read_tire_template(path.stem)


def apply_vehicle_template(template_id: str) -> dict[str, Any]:
    if "/" in template_id or "\\" in template_id or template_id.startswith("."):
        raise ValueError("Invalid template id")
    source = _safe_repo_path(f"bobsim/vehicle/templates/{template_id}.yml")
    if not source.is_file():
        raise FileNotFoundError(template_id)
    target = _safe_repo_path("vehicle.yml")
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return config_payload("vehicle")
