"""Persistent vehicle studies, explicit sweeps, and resource-bounded snapshot execution.

Studies own copies of inputs. The existing runners use shared active files, so a
batch reserves the workspace and journals/restores those files byte-for-byte.
Native cases use private worker processes when the device has enough headroom.
"""
from __future__ import annotations

import base64
import copy
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import csv
import itertools
import json
import math
from pathlib import Path
import threading
import time
from uuid import uuid4

import yaml

from app.server import actions, data_services as data, execution
from bobsim.vehicle.vehicle_io import dump_vehicle, resolve_bundled_inputs
from bobsim.studies.compute_budget import worker_budget

MANEUVERS = {"mbd-maneuver", "ramp-steer", "steady-state", "transient", "mbd-step-steer"}
SUPPORTED = {"four-post", "ggv", "ymd", "racing-line", "lap-qss", *MANEUVERS}
LIMIT = 200
_LOCK = threading.RLock()
_RECOVERED: set[Path] = set()


def root() -> Path:
    """Return the runtime study directory."""
    return data.ROOT / "app/user_data/workspaces/studies"


def _path(identity: str) -> Path:
    if len(identity) != 32 or any(c not in "0123456789abcdef" for c in identity):
        raise ValueError("Invalid study ID")
    return root() / f"{identity}.json"


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def _read(identity: str) -> dict:
    from app.server.study_variants import normalize
    study = normalize(json.loads(_path(identity).read_text(encoding="utf-8")))
    # Archived batches keep the original vehicle paths and recorded configuration.
    for variant in study.get("vehicles", []):
        for key in ("vehicle", "baseline"):
            if isinstance(variant.get(key), dict):
                resolve_bundled_inputs(variant[key])
    for analysis in study.get("analyses", []):
        text = analysis.get("config_text") or ""
        if "simulations/lap/tracks/" in text:
            config = yaml.safe_load(text)
            if isinstance(config, dict) and resolve_bundled_inputs(config):
                analysis["config_text"] = yaml.safe_dump(config, sort_keys=False)
    return study


def _find(items: list, identity: str) -> dict:
    for item in items:
        if item["id"] == identity:
            return item
    raise ValueError("Item no longer exists. Reopen the study.")


def saved_vehicle(study_id: str, vehicle_id: str) -> dict:
    """Read one persisted Study variant without changing the active Setup."""
    with _LOCK:
        return _find(_read(study_id)["vehicles"], vehicle_id)


def fields(vehicle: dict) -> list[dict]:
    """Expose scalar leaves, including vector components, with registry metadata."""
    metadata = {tuple(f["path"]): f for f in data._vehicle_config_fields(vehicle)}
    result = []

    def walk(value, path=()):
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, (*path, key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, (*path, index))
        else:
            parent = path
            while parent and parent not in metadata:
                parent = parent[:-1]
            meta = metadata.get(parent, {})
            suffix = "".join(f" [{i}]" for i in path[len(parent):]) if parent else ""
            result.append({"path": list(path), "key": json.dumps(path), "value": value,
                           "label": (meta.get("label") or str(path[-1]).replace("_", " ")) + suffix,
                           "unit": meta.get("unit") or ("fraction (0–1)" if meta.get("display_unit") == "%" else ""),
                           "help": meta.get("help") or "",
                           "choices": meta.get("choices") or [],
                           "readonly": path[0] in {"schema", "paths"} or bool(meta.get("disabled")),
                           "numeric": isinstance(value, (int, float)) and not isinstance(value, bool)})
    walk(vehicle)
    return result


def _edit(vehicle: dict, changes: list[dict]) -> dict:
    result = copy.deepcopy(vehicle)
    available = {tuple(f["path"]): f for f in fields(vehicle)}
    for change in changes:
        path = tuple(change["path"])
        field = available.get(path)
        if not field or field["readonly"]:
            raise ValueError("Choose an editable vehicle parameter")
        value, old = change["value"], field["value"]
        if not isinstance(value, (str, int, float, bool, type(None))):
            raise ValueError("Choose a scalar parameter value")
        if field["numeric"]:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("Parameter values must be finite numbers")
        elif old is not None and not isinstance(value, type(old)):
            raise ValueError("Parameter type cannot change")
        if field["choices"] and value not in field["choices"]:
            raise ValueError("Choose one of the supported parameter values")
        data._set_nested(result, path, value)
    return result


def sweep_preview(study: dict, payload: dict) -> list[dict]:
    """Expand explicit/ranged dimensions without changing stored vehicles."""
    source = _find(study["vehicles"], payload["vehicle_id"])
    dimensions = payload.get("dimensions", [])
    if not dimensions or len(dimensions) > 10:
        raise ValueError("Choose between one and ten sweep parameters")
    paths, values = [], []
    for dimension in dimensions:
        path = dimension["path"]
        if path in paths:
            raise ValueError("A parameter may only appear once in a sweep")
        paths.append(path)
        if "values" in dimension:
            entries = dimension["values"]
        else:
            count = dimension.get("count")
            if isinstance(count, bool) or not isinstance(count, int) or not 2 <= count <= LIMIT:
                raise ValueError(f"Range count must be 2–{LIMIT}")
            start, end = float(dimension["start"]), float(dimension["end"])
            entries = [start + (end - start) * i / (count - 1) for i in range(count)]
        if not isinstance(entries, list) or not 1 <= len(entries) <= LIMIT:
            raise ValueError(f"Provide 1–{LIMIT} explicit values")
        for value in entries:
            _edit(source["vehicle"], [{"path": path, "value": value}])
        values.append(entries)
    mode = payload.get("mode", "one-at-a-time")
    if mode == "paired":
        if len({len(v) for v in values}) != 1:
            raise ValueError("Paired parameters need equal numbers of values")
        combinations = [list(zip(paths, row)) for row in zip(*values)]
    elif mode == "combinations":
        if math.prod(map(len, values)) > LIMIT:
            raise ValueError(f"Limit a sweep to {LIMIT} generated vehicles")
        combinations = [list(zip(paths, row)) for row in itertools.product(*values)]
    elif mode == "one-at-a-time":
        combinations = [[(path, value)] for path, entries in zip(paths, values) for value in entries]
    else:
        raise ValueError("Choose one-at-a-time, paired, or combinations")
    if len(combinations) + len(study["vehicles"]) > LIMIT:
        raise ValueError(f"A study may contain at most {LIMIT} vehicles")
    from app.server.study_variants import next_number
    start = next_number(study)
    return [{"name": f"Variant {start + index}", "variant_number": start + index,
             "changes": [{"path": p, "value": v} for p, v in row]} for index, row in enumerate(combinations)]


def _new_vehicle(name: str, vehicle: dict, baseline: dict | None = None, parent_id: str | None = None) -> dict:
    return {"id": uuid4().hex, "name": name[:180], "parent_id": parent_id, "vehicle": copy.deepcopy(vehicle),
            "baseline": copy.deepcopy(baseline if baseline is not None else vehicle)}


def _case_issues(cases: list[tuple[dict, dict]]) -> dict[str, str]:
    """Check each assigned calibration once, including the dependencies of selected laps."""
    from xml.etree.ElementTree import ParseError
    from zipfile import BadZipFile
    from app.server import compiled_studies
    from bobsim.analyses.envelope import compiled_case, lite_setup
    from bobsim.build.lite_build import base_directory

    issues: dict[str, str] = {}
    checks: dict[tuple[str, str], str] = {}
    configs: dict[str, dict] = {}
    for vehicle, analysis in cases:
        if analysis["workflow_id"] not in {"ggv", "ymd"}:
            continue
        if analysis["id"] not in configs:
            configs[analysis["id"]] = yaml.safe_load(analysis["config_text"]) or {}
        config = configs[analysis["id"]]
        if config.get("engine") != compiled_case.ENGINE:
            issues[analysis["id"]] = "Archived settings. Create a new compiled simulation."
            continue
        key = (vehicle["id"], config.get("base", "auto"))
        if key not in checks:
            try:
                base = base_directory()
                if key[1] != "auto":
                    source = compiled_studies.sources().get(key[1])
                    if source is None:
                        raise ValueError("The saved build is unavailable. Select the current Setup.")
                    base = source.parent
                if (base / "LiteDirect.fmu").is_file():
                    lite_setup.plan(base, vehicle["vehicle"])
                else:
                    lite_setup.inputs(vehicle["vehicle"])
                checks[key] = ""
            except KeyError as exc:
                checks[key] = f"{vehicle['name']} needs {exc} settings for compiled studies. Try Practice EV."
            except (ValueError, TypeError, OSError, BadZipFile, ParseError) as exc:
                checks[key] = f"{vehicle['name']} · {exc}"
        if checks[key]:
            issues.setdefault(analysis["id"], checks[key])
    return issues


def _view(study: dict, vehicle_id: str | None = None) -> dict:
    result = copy.deepcopy(study)
    for index, vehicle in enumerate(result["vehicles"]):
        if "parent_id" not in vehicle:
            vehicle["parent_id"] = next((parent["id"] for parent in reversed(result["vehicles"][:index])
                                         if parent.get("vehicle") == vehicle.get("baseline")), None)
            if vehicle["parent_id"] is None:
                # Older sweeps can outlive edits to their source; match retained
                # baseline provenance and the generator's source-name prefix.
                sources = [parent for parent in result["vehicles"][:index]
                           if parent.get("baseline") == vehicle.get("baseline")
                           and vehicle["name"].startswith(parent["name"] + " · ")]
                if len(sources) == 1:
                    vehicle["parent_id"] = sources[0]["id"]
    result["run_count"] = len(planned_cases(study))
    # The review page uses the runner's dependency ordering, including owned inputs.
    from app.server.study_dependencies import ordered_cases
    try:
        if any(a.get('workflow_id') not in SUPPORTED for a in study['analyses']):
            raise ValueError('This study includes workflows that must run from the simulation library.')
        cases = ordered_cases(study, strict=True)
        if len(cases) > 1000:
            raise ValueError('Limit a batch to 1,000 runs')
        issues = _case_issues(cases)
        result['run_plan'] = dict(cases=[dict(vehicle_id=v['id'], analysis_id=a['id']) for v, a in cases],
                                  error='')
        if issues:
            result['run_plan']['issues'] = issues
    except ValueError as error:
        result['run_plan'] = dict(cases=[], error=str(error))
    from app.server.study_status import coverage
    result['input_coverage'] = coverage(study, result['run_plan']['cases'])
    from app.server.study_setup import specification
    for analysis in result['analyses']:
        analysis['specification'] = specification(analysis)
    selected = vehicle_id if any(v["id"] == vehicle_id for v in result["vehicles"]) else (
        result["vehicles"][0]["id"] if result["vehicles"] else None)
    from app.server.study_variants import changes
    for vehicle in result["vehicles"]:
        vehicle["changes"] = changes(vehicle["baseline"], vehicle["vehicle"])
        vehicle['source_name'] = vehicle.get('baseline', vehicle['vehicle']).get('vehicle', {}).get(
            'name', 'Captured vehicle')
        if vehicle["id"] == selected:
            vehicle["fields"] = fields(vehicle["vehicle"])
            vehicle["setup_fields"] = data._vehicle_config_fields(vehicle["vehicle"])
        else:
            vehicle.pop("vehicle")
            vehicle.pop("baseline")
    from app.server.study_runs import describe, unique_names, native_entries
    metadata = unique_names([describe(b) for b in result['batches']])
    result['result_sets'] = [{k: v for k, v in entry.items() if k != 'setups'}
                             for entry in unique_names([*metadata, *native_entries(study)])]
    for batch, info in zip(result["batches"], metadata):
        batch.update({key: info[key] for key in ('name', 'description', 'selector_label', 'configuration')})
        batch.pop("vehicles", None)
        for analysis in batch.get("analyses", []):
            analysis.pop("config_text", None)
    return result


def catalog() -> dict:
    """List studies and the analyses/vehicles available for snapshotting."""
    with _LOCK:
        studies = [_read(p.stem) for p in root().glob("*.json") if p.stem != "input-journal"]
        workspace = data.simulation_workspace()
        return {"studies": [{"id": s["id"], "name": s["name"], "vehicles": len(s["vehicles"]),
                             "analyses": len(s["analyses"])} for s in studies],
                "sources": data.vehicle_library_payload()["vehicles"],
                "analyses": [s for s in workspace["simulations"] if s["workflow_id"] in SUPPORTED],
                "workflows": [{"id": w.id, "label": w.label} for w in data.WORKFLOWS if w.id in SUPPORTED],
                "supported": sorted(SUPPORTED)}


def planned_cases(study: dict) -> list[tuple[dict, dict]]:
    """Resolve simulation targets; omitted targets retain legacy all-vehicle behavior."""
    from app.server.study_dependencies import ordered_cases
    return ordered_cases(study)


def _targets(study: dict, value) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, list) or not value or any(not isinstance(v, str) for v in value):
        raise ValueError("Select at least one vehicle, or choose all vehicles")
    if set(value) - {v["id"] for v in study["vehicles"]}:
        raise ValueError("A selected vehicle no longer exists")
    return list(dict.fromkeys(value))


def request(payload: dict) -> dict:
    """Read or mutate a study. Mutation callers must reserve the workspace."""
    with _LOCK:
        action = payload.get("action", "get")
        if action == "create":
            source = payload.get("source_id", "active")
            if source == "active":
                vehicle = data._load_vehicle_yaml_file(data.ROOT / "vehicle.yml")
            else:
                choices = {v["id"]: v for v in data.vehicle_library_payload()["vehicles"]}
                if source not in choices:
                    raise ValueError("Choose an available vehicle")
                vehicle = data._load_vehicle_yaml_file(data._safe_repo_path(choices[source]["path"]))
            study: dict = {"id": uuid4().hex, "name": str(payload.get("name") or "Vehicle study")[:120],
                     "vehicles": [_new_vehicle("Baseline", vehicle)], "analyses": [], "batches": []}
        else:
            study = _read(payload["id"])
        if action == "get":
            return _view(study, payload.get("vehicle_id"))
        if action == "rename":
            study["name"] = str(payload["name"]).strip()[:120] or "Vehicle study"
        elif action == "add-vehicle":
            source = payload.get("source_id", "active")
            choices = {s["id"]: s for s in data.vehicle_library_payload()["vehicles"]}
            if source not in choices:
                raise ValueError("Choose an available vehicle")
            vehicle = data._load_vehicle_yaml_file(data._safe_repo_path(choices[source]["path"]))
            study["vehicles"].append(_new_vehicle(str(payload.get("name") or choices[source]["label"]), vehicle))
        elif action == "load-setup":
            variant = _find(study["vehicles"], payload["vehicle_id"])
            return data.snapshot_config(variant["vehicle"], _path(study["id"]), {})
        elif action == "save-loaded-setup":
            variant = _find(study["vehicles"], payload["vehicle_id"])
            config = data.snapshot_config(variant["vehicle"], _path(study["id"]), payload)
            variant["vehicle"] = copy.deepcopy(config["data"])
            _write(_path(study["id"]), study)
            return config
        elif action == "duplicate":
            source = _find(study["vehicles"], payload["vehicle_id"])
            from app.server.study_variants import next_number
            number = next_number(study)
            variant = _new_vehicle(f'Variant {number}', source['vehicle'], source['baseline'], source['id'])
            variant['variant_number'] = number
            study['vehicles'].append(variant)
        elif action == "edit":
            vehicle = _find(study["vehicles"], payload["vehicle_id"])
            vehicle["vehicle"] = _edit(vehicle["vehicle"], payload.get("changes", []))
            vehicle["name"] = str(payload.get("name") or vehicle["name"])[:180]
        elif action == "edit-setup":
            variant = _find(study["vehicles"], payload["vehicle_id"])
            definition = copy.deepcopy(variant["vehicle"])
            available = {f["key"]: f for f in data._vehicle_config_fields(definition)}
            for key, value in payload.get("values", {}).items():
                field = available.get(key)
                if not field or field.get("disabled"):
                    raise ValueError("Choose an editable vehicle setting")
                if field.get("choices") and not field.get("array_shape") and value not in field["choices"]:
                    raise ValueError("Unsupported vehicle setting")
                if field.get("array_shape"):
                    if not isinstance(value, list) or not value:
                        raise ValueError("Arrays must contain at least one value")
                    rank = len(field["array_shape"])
                    if rank == 2 and any(not isinstance(row, list) or len(row) != field["array_shape"][1]
                                         for row in value):
                        raise ValueError("Keep the table's column count")
                    if field["path"][-1].endswith("_kg_m2") and len(value) != 3:
                        raise ValueError("Inertia requires a 3 × 3 matrix")
                    leaves = list(itertools.chain.from_iterable(value)) if rank == 2 else value
                    if field.get("array_element_kind") == "number" and any(
                            isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                            for v in leaves):
                        raise ValueError("Array values must be finite numbers")
                elif field["kind"] in {"number", "integer"}:
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                        raise ValueError("Vehicle settings must be finite numbers")
                elif field["kind"] == "boolean" and not isinstance(value, bool):
                    raise ValueError("Use a boolean for this setting")
                data._set_nested(definition, tuple(field["path"]), value)
            variant["vehicle"] = data._vehicle_with_architecture_defaults(definition, prune_inactive=True)
            variant["name"] = str(payload.get("name") or variant["name"])[:180]
        elif action in {"remove-vehicle", "remove-vehicles", "remove-sweep"}:
            if any(batch["status"] in {"queued", "running"} for batch in study["batches"]):
                raise ValueError("Vehicles cannot be removed while study cases are running")
            selected: object
            if action == "remove-sweep":
                sweep_id = payload.get("sweep_id")
                if not isinstance(sweep_id, str) or not sweep_id:
                    raise ValueError("Select a recorded sweep")
                selected = [v["id"] for v in study["vehicles"] if v.get("sweep", {}).get("id") == sweep_id]
            else:
                selected = ([payload.get("vehicle_id")] if action == "remove-vehicle"
                            else payload.get("vehicle_ids"))
            if not isinstance(selected, list) or not selected or any(not isinstance(v, str) for v in selected):
                raise ValueError("Select at least one vehicle to remove")
            removed_ids = set(selected)
            originals = {v["id"]: v for v in study["vehicles"]}
            if removed_ids - originals.keys():
                raise ValueError("A selected vehicle no longer exists")
            study["vehicles"] = [v for v in study["vehicles"] if v["id"] not in removed_ids]
            for child in study["vehicles"]:
                parent = child.get("parent_id")
                visited = set()
                while parent in removed_ids and parent not in visited:
                    visited.add(parent)
                    parent = originals[parent].get("parent_id")
                if child.get("parent_id") in removed_ids:
                    child["parent_id"] = None if parent in visited else parent
            for analysis in study["analyses"]:
                if analysis.get("vehicle_ids") is not None:
                    analysis["vehicle_ids"] = [v for v in analysis["vehicle_ids"] if v not in removed_ids]
        elif action in {"preview", "generate"}:
            preview = sweep_preview(study, payload)
            if action == "preview":
                proposed = {**study, "vehicles": [*study["vehicles"],
                    *[{"id": f"preview-{index}"} for index in range(len(preview))]]}
                from app.server.study_dependencies import ordered_cases
                total_runs = len(ordered_cases(proposed, strict=True))
                excluded = [a["name"] for a in study["analyses"] if a.get("vehicle_ids") is not None]
                return {"vehicles": preview, "generated": len(preview), "total_runs": total_runs,
                        "additional_runs": total_runs - len(planned_cases(study)),
                        "excluded_analyses": excluded}
            source = _find(study["vehicles"], payload["vehicle_id"])
            design = {"id": uuid4().hex, "mode": payload.get("mode", "one-at-a-time"),
                      "source_id": source["id"], "dimensions": copy.deepcopy(payload["dimensions"])}
            for case in preview:
                definition = _edit(source["vehicle"], case["changes"])
                variant = _new_vehicle(case["name"], definition, source["vehicle"], source["id"])
                variant['variant_number'] = case['variant_number']
                variant["sweep"] = copy.deepcopy(design)
                study["vehicles"].append(variant)
        elif action == "promote":
            vehicle = _find(study["vehicles"], payload["vehicle_id"])
            name = str(payload.get("name") or vehicle["name"])
            path = data._saved_vehicle_path(data._saved_vehicle_id(name))
            if path.exists():
                raise ValueError("A saved vehicle already has that name. Choose a new name.")
            definition = copy.deepcopy(vehicle["vehicle"])
            definition.setdefault("vehicle", {})["name"] = name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(dump_vehicle(definition), encoding="utf-8")
        elif action == "add-analysis":
            if payload.get("workflow_id"):
                workflow = data._workflow_by_id(payload["workflow_id"])
                simulation = {"workflow_id": workflow.id, "name": workflow.label,
                              "config_text": data._config_file_path(data._sim_config_spec(workflow.id)).read_text()}
            else:
                workspace = data._vehicle_workspace_dir() / "simulations.json"
                simulation = _find(json.loads(workspace.read_text()), payload["simulation_id"])
            if simulation["workflow_id"] not in SUPPORTED:
                raise ValueError("This analysis is not yet supported in vehicle studies")
            study["analyses"].append({"id": uuid4().hex, "name": simulation["name"],
                                      "workflow_id": simulation["workflow_id"],
                                      "config_text": simulation["config_text"],
                                      "vehicle_ids": _targets(study, payload.get("vehicle_ids"))})
            from app.server.study_dependencies import ensure_inputs
            from bobsim.analyses.envelope.compiled_case import select
            targets = study["analyses"][-1]["vehicle_ids"]
            vehicles = [v["vehicle"] for v in study["vehicles"] if targets is None or v["id"] in targets]
            if payload.get("workflow_id"):
                select(study["analyses"][-1], vehicles)
            ensure_inputs(study["analyses"], study["analyses"][-1], vehicles)
            data._inherit_ggv_fidelity(study["analyses"])
        elif action == "edit-analysis":
            analysis = _find(study["analyses"], payload["analysis_id"])
            if "vehicle_ids" in payload:
                analysis["vehicle_ids"] = _targets(study, payload["vehicle_ids"])
            config = yaml.safe_load(analysis["config_text"])
            spec = data._sim_config_spec(analysis["workflow_id"])
            available = {f["key"]: f for f in data._config_fields(spec, config)}
            for key, value in payload.get("values", {}).items():
                field = available.get(key)
                if not field or field["disabled"]:
                    raise ValueError("Choose an editable simulation setting")
                if field["choices"] and value not in field["choices"]:
                    raise ValueError("Unsupported simulation setting")
                old = field["value"]
                if isinstance(old, bool) and not isinstance(value, bool):
                    raise ValueError("Use a boolean for this simulation setting")
                if isinstance(old, (int, float)) and not isinstance(old, bool):
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                        raise ValueError("Simulation settings must be finite numbers")
                    if field["kind"] == "integer" and int(value) != value:
                        raise ValueError("This simulation setting requires an integer")
                if isinstance(old, (list, dict, str)) and not isinstance(value, type(old)):
                    raise ValueError("Simulation setting type cannot change")
                data._set_nested(config, tuple(field["path"]), value)
            data._validate_model_dof(config)
            if analysis["workflow_id"] in {"ggv", "ymd", "lap-qss"}:
                data.compiled_case.require_current(analysis["workflow_id"], config)
            analysis["config_text"] = yaml.safe_dump(config, sort_keys=False)
            analysis["name"] = str(payload.get("name") or analysis["name"])[:120]
        elif action == "add-operating-analysis":
            from app.server import operating_points
            settings = study.setdefault("operating_points", {"run_ids": []})
            sources = operating_points.catalog()["sources"]
            settings.setdefault("source_id", sources[0]["id"] if sources else "")
            settings.setdefault("speeds", [10, 15, 20, 25])
            settings.setdefault("workers", 2)
            settings["enabled"] = True
        elif action == "remove-operating-analysis":
            from app.server import operating_points
            settings = study.get("operating_points", {})
            if any(operating_points.status(identity)["status"] == "running"
                   for identity in settings.get("run_ids", [])):
                raise ValueError("Stop YMD before removing its configuration")
            # Archives retain their source and remain selectable after removal.
            settings["enabled"] = False
        elif action == "operating-settings":
            from app.server import operating_points
            source_id = str(payload.get("source_id", ""))
            if source_id not in {s["id"] for s in operating_points.catalog()["sources"]}:
                raise ValueError("Choose a registered compiled vehicle")
            speeds, workers = operating_points.validate_settings(payload.get("speeds"), payload.get("workers", 2))
            settings = study.setdefault("operating_points", {"run_ids": []})
            settings.update(source_id=source_id, speeds=speeds, workers=workers, enabled=True)
        elif action == "attach-operating-run":
            from app.server import operating_points
            run = operating_points.status(str(payload["run_id"]))
            settings = study.setdefault("operating_points", dict(
                source_id=run["source_id"], speeds=run["speeds"], workers=run.get("workers", 2), run_ids=[]))
            if run["id"] not in settings["run_ids"]:
                settings["run_ids"].append(run["id"])
        elif action == "remove-analysis":
            study["analyses"].remove(_find(study["analyses"], payload["analysis_id"]))
        elif action not in {"create", "rename"}:
            raise ValueError("Unknown study action")
        if len(study["vehicles"]) > LIMIT:
            raise ValueError(f"A study may contain at most {LIMIT} vehicles")
        _write(_path(study["id"]), study)
        return _view(study, payload.get("vehicle_id"))


def simulation(identity: str, analysis_id: str) -> dict:
    """Expose a study simulation's own setup without switching active inputs."""
    analysis = _find(_read(identity)["analyses"], analysis_id)
    config = yaml.safe_load(analysis["config_text"])
    return {**analysis, "fields": data._config_fields(data._sim_config_spec(analysis["workflow_id"]), config)}


def _backup(paths: list[Path]) -> None:
    journal = root() / "input-journal.json"
    if journal.exists():
        raise RuntimeError("An interrupted study needs input recovery before another run")
    _write(journal, {p.relative_to(data.ROOT).as_posix():
                    base64.b64encode(p.read_bytes()).decode() if p.exists() else None for p in paths})


def recover_inputs() -> None:
    """Restore journaled input bytes after completion or an interrupted process."""
    journal = root() / "input-journal.json"
    if not journal.exists():
        return
    for relative, content in json.loads(journal.read_text()).items():
        path = data._safe_repo_path(relative)
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(base64.b64decode(content))
    journal.unlink()


def recover_once() -> None:
    """Recover interrupted study inputs once on application startup."""
    with _LOCK:
        if root() in _RECOVERED:
            return
        recover_inputs()
        for path in root().glob("*.json"):
            study = json.loads(path.read_text())
            changed = False
            for batch in study.get("batches", []):
                if batch["status"] in {"queued", "running"}:
                    batch["status"] = "interrupted"
                    for case in batch["cases"]:
                        if case["status"] in {"queued", "running"}:
                            case["status"] = "interrupted"
                    changed = True
            if changed:
                _write(path, study)
        _RECOVERED.add(root())


def _config_path(analysis: dict) -> Path:
    return data._config_file_path(data._sim_config_spec(analysis["workflow_id"]))


def _prepare_binary(vehicle: dict, workflow: str, job_id: str) -> None:
    from app.server.native_preparation import prepare
    prepare(vehicle, "run-" + workflow, job_id)


def _execution_analysis(analysis: dict) -> dict:
    result = copy.deepcopy(analysis)
    config = yaml.safe_load(result["config_text"])
    if result["workflow_id"] in {"ggv", "ymd"}:
        config["vehicle_template"] = (data.ROOT / "vehicle.yml").as_posix()
    elif result["workflow_id"] in {"lap-qss", "lap-transient"}:
        config["vehicle"] = "vehicle.yml"
    result["config_text"] = yaml.safe_dump(config, sort_keys=False)
    return result


def _execute_case(vehicle: dict, analysis: dict, job_id: str, label: str) -> dict:
    """Run and archive one case through the same actions as ordinary simulations."""
    workflow = data._workflow_by_id(analysis["workflow_id"])
    actions.JOBS.update(job_id, workflow_id=workflow.id)
    (data.ROOT / "vehicle.yml").write_text(dump_vehicle(vehicle), encoding="utf-8")
    path = _config_path(analysis)
    path.parent.mkdir(parents=True, exist_ok=True)
    analysis = _execution_analysis(analysis)
    path.write_text(analysis["config_text"], encoding="utf-8")
    _prepare_binary(vehicle, workflow.id, job_id)
    started = time.time()
    inputs = data.capture_workflow_inputs(workflow.id)
    inputs["simulation"] = {key: analysis[key] for key in ("id", "name", "workflow_id") if key in analysis}
    for action_id in workflow.actions:
        if actions.JOBS.get(job_id).get("cancel_requested"):
            raise InterruptedError("Cancelled")
        previous_log = actions.JOBS.get(job_id).get("log", "")
        if actions._run_action_process(actions.ACTION_SPECS[action_id], job_id):
            log = actions.JOBS.get(job_id).get("log", "")
            # Job logs are bounded; retain only this action when the prefix remains.
            detail = log[len(previous_log):] if log.startswith(previous_log) else log
            raise RuntimeError("Simulation failed.\n" + detail[-6000:])
    if actions.JOBS.get(job_id).get("cancel_requested"):
        raise InterruptedError("Cancelled")
    return data.save_active_results(workflow.id, label, since=started, job_id=job_id, input_snapshot=inputs)["saved"]


def start(identity: str, selected_cases: list | None = None) -> dict:
    """Reserve shared runners and queue an immutable vehicle × analysis batch."""
    execution.reserve()
    try:
        with _LOCK:
            study = _read(identity)
            if not study["vehicles"] or not study["analyses"]:
                raise ValueError("Add at least one vehicle and one analysis")
            if any(a["workflow_id"] not in SUPPORTED for a in study["analyses"]):
                raise ValueError("This study includes workflows that must run from the simulation library.")
            from app.server.study_dependencies import ordered_cases
            data._inherit_ggv_fidelity(study["analyses"])
            cases = ordered_cases(study, strict=selected_cases is None)
            if selected_cases is not None:
                if not isinstance(selected_cases, list) or not selected_cases:
                    raise ValueError("Select at least one case to run")
                if any(not isinstance(c, dict) or not isinstance(c.get("vehicle_id"), str)
                       or not isinstance(c.get("analysis_id"), str) for c in selected_cases):
                    raise ValueError("Each selected case requires a vehicle and simulation")
                keys = {(c["vehicle_id"], c["analysis_id"]) for c in selected_cases}
                if keys - {(v["id"], a["id"]) for v, a in cases}:
                    raise ValueError("Selected cases are no longer in the study run plan")
                cases = ordered_cases(study, keys, strict=True)
            if not cases:
                raise ValueError("Assign at least one vehicle to a simulation")
            issues = _case_issues(cases)
            if issues:
                raise ValueError(next(iter(issues.values())))
            if len(cases) > 1000:
                raise ValueError("Limit a batch to 1,000 runs")
            batch = {"id": uuid4().hex, "created_at": time.time(), "status": "queued", "cases": [],
                     "study_name": study["name"],
                     "vehicles": copy.deepcopy(study["vehicles"]), "analyses": copy.deepcopy(study["analyses"])}
            for v, a in cases:
                batch["cases"].append({"vehicle_id": v["id"], "analysis_id": a["id"],
                    "label": v["name"] + " / " + a["name"], "status": "queued"})
            job = actions.JOBS.create("study:" + identity, "Run " + study["name"], [])
            batch["job_id"] = job["id"]
            study["batches"].append(batch)
            _write(_path(identity), study)
        threading.Thread(target=_run, args=(study, batch, job["id"]), daemon=True).start()
        return job
    except BaseException:
        execution.LOCK.release()
        raise


def _serial_case(batch: dict, case: dict, job_id: str) -> dict:
    vehicle = _find(batch["vehicles"], case["vehicle_id"])
    analysis = _find(batch["analyses"], case["analysis_id"])
    if analysis["workflow_id"] == "lap-qss":
        from app.server.study_dependencies import INPUTS
        required = [analysis.get(field) for field, _, _ in INPUTS]
        dependencies = [entry for entry in batch["cases"] if entry["vehicle_id"] == vehicle["id"]
                        and entry["analysis_id"] in required]
        if len(dependencies) != 2 or any(entry["status"] != "succeeded" for entry in dependencies):
            raise ValueError("Lap blocked: its GGV or racing-line case did not succeed for this vehicle")
        (data.ROOT / "vehicle.yml").write_text(dump_vehicle(vehicle["vehicle"]), encoding="utf-8")
        analyses = [_execution_analysis(entry) for entry in batch["analyses"]]
        analysis = _find(analyses, analysis["id"])
        analysis["config_text"] = data.linked_lap_config(analysis, analyses, "",
            runs=[entry["result"] for entry in dependencies])
    return _execute_case(vehicle["vehicle"], analysis, job_id, case["label"])


def _run_cases(study: dict, batch: dict, job_id: str) -> None:
    """Dispatch isolated native cases; shared-file workflows remain exclusive."""
    from app.server import native_preparation, study_workers

    plan = worker_budget(len(batch["cases"]))
    batch["compute"] = plan
    actions.JOBS.append_log(job_id, f"Compute budget: up to {plan['workers']} concurrent cases; "
        f"{plan['cpu_threads']} CPU threads; available RAM "
        f"{(plan['available_memory_bytes'] or 0) / 1024**3:.1f} GiB.\n")
    pending = list(batch["cases"])
    running: dict = {}
    prepared: set = set()
    def cancelled():
        return bool((actions.JOBS.get(job_id) or {}).get("cancel_requested"))
    def finish(case, started, future=None, error=None):
        try:
            if error:
                raise error
            case["result"] = future.result() if future else _serial_case(batch, case, job_id)
            case["status"] = "cancelled" if cancelled() else "succeeded"
        except Exception as exc:
            case["status"] = "cancelled" if cancelled() else "failed"
            case["error"] = f"{type(exc).__name__}: {exc}"
            actions.JOBS.append_log(job_id, f"{case['label']}: {case['error']}\n")
        case["ended_at"] = time.time()
        case["duration_s"] = time.monotonic() - started
        _write(_path(study["id"]), study)
    with ThreadPoolExecutor(max_workers=plan['workers']) as pool:
        while pending or running:
            if cancelled():
                for case in pending:
                    case['status'] = 'cancelled'
                pending.clear()
            while pending and len(running) < plan['workers'] and not cancelled():
                case = pending[0]
                analysis = _find(batch['analyses'], case['analysis_id'])
                parallel = plan['workers'] > 1 and analysis['workflow_id'] in study_workers.NATIVE_WORKFLOWS
                if not parallel and running:
                    break
                if parallel and running:
                    vehicle = _find(batch['vehicles'], case['vehicle_id'])['vehicle']
                    if native_preparation.missing(vehicle, 'run-' + analysis['workflow_id']):
                        # Compilation is synchronous. Publish completed cases before
                        # preparing another architecture or workflow's binaries.
                        break
                # Recheck headroom before launching another process as other apps grow.
                free = worker_budget(1)['available_memory_bytes'] if running else None
                if free is not None:
                    if free < plan['reserved_memory_bytes'] + plan['memory_per_worker_bytes']:
                        break
                pending.pop(0)
                case.update(status='running', started_at=time.time())
                started = time.monotonic()
                _write(_path(study['id']), study)
                if parallel:
                    vehicle = _find(batch['vehicles'], case['vehicle_id'])['vehicle']
                    try:
                        key = (json.dumps(vehicle.get('architecture', {}), sort_keys=True),
                               json.dumps(vehicle, sort_keys=True), analysis['workflow_id'])
                        if key not in prepared:
                            _prepare_binary(vehicle, analysis['workflow_id'], job_id)
                            prepared.add(key)
                        future = pool.submit(study_workers.execute, vehicle, analysis, job_id, case['label'])
                        running[future] = (case, started)
                    except Exception as exc:
                        finish(case, started, error=exc)
                else:
                    finish(case, started)
            if running:
                completed, _ = wait(running, return_when=FIRST_COMPLETED, timeout=.25)
                for future in completed:
                    case, started = running.pop(future)
                    finish(case, started, future=future)
    _write(_path(study['id']), study)


def _run(study: dict, batch: dict, job_id: str) -> None:
    backed_up = False
    batch["started_at"] = time.time()
    batch_clock = time.monotonic()
    try:
        actions.JOBS.update(job_id, status="running", started_at=time.time())
        _backup([data.ROOT / "vehicle.yml", *dict.fromkeys(_config_path(a) for a in batch["analyses"])])
        backed_up = True
        batch["status"] = "running"
        _run_cases(study, batch, job_id)
        batch["status"] = ("cancelled" if actions.JOBS.get(job_id).get("cancel_requested") else
                           "failed" if any(c["status"] == "failed" for c in batch["cases"]) else "succeeded")
    except Exception as exc:
        batch["status"] = "failed"
        batch["error"] = str(exc)
        for case in batch["cases"]:
            if case["status"] in {"queued", "running"}:
                case["status"] = "failed"
                case["error"] = "Batch aborted: " + str(exc)
        actions.JOBS.append_log(job_id, str(exc) + "\n")
    finally:
        try:
            if backed_up:
                recover_inputs()
        except Exception as exc:
            batch["status"] = "failed"
            batch["error"] = "Input restoration failed: " + str(exc)
        finally:
            batch["ended_at"] = time.time()
            batch["duration_s"] = time.monotonic() - batch_clock
            actions.JOBS.finish_execution(job_id)
            try:
                # Observers may read the batch as soon as the job reports completion.
                try:
                    _write(_path(study["id"]), study)
                except Exception as exc:
                    batch["status"] = "failed"
                    batch["error"] = "Saving the completed study failed: " + str(exc)
                    actions.JOBS.append_log(job_id, batch["error"] + "\n")
                actions.JOBS.update(job_id, status=batch["status"], ended_at=time.time(),
                                    returncode=0 if batch["status"] == "succeeded" else 1)
            finally:
                execution.LOCK.release()


def comparison(identity: str, batch_id: str) -> dict:
    """Return case metrics and archived CSV choices for cross-vehicle overlays."""
    batch = _find(_read(identity)["batches"], batch_id)
    result = []
    for case in batch["cases"]:
        row = {k: v for k, v in case.items() if k != "result"}
        row.update(metrics={}, metric_details={}, sources=[], reports=[], model=case.get("result", {}).get("model", {}))
        for output in case.get("result", {}).get("files", []):
            path = data._safe_repo_path(output["path"])
            if not path.exists():
                continue
            if output["kind"] == "pdf":
                row["reports"].append(output)
            if output["kind"] == "json" and output["label"] == "Summary":
                from bobsim.studies.study_metrics import definition
                summary = json.loads(path.read_text(encoding='utf-8'))
                for key, value in summary.items():
                    if value is None or isinstance(value, (int, float, str, bool)):
                        row['metrics'].setdefault(key, data._float_or_none(value))
                        row['metric_details'].setdefault(key, definition(key, value))
            if output["kind"] == "csv":
                row["sources"].append(data._csv_source_summary(path))
                if "metric" in output["label"].lower():
                    with path.open(newline="", encoding="utf-8") as stream:
                        records = list(itertools.islice(csv.DictReader(stream), 10000))
                    from bobsim.studies.study_metrics import definition
                    counts: dict[str | None, int] = {}
                    for record in records:
                        metric = record.get('metric')
                        counts[metric] = counts.get(metric, 0) + 1
                    for record in records:
                        if "metric" in record and "value" in record:
                            metric = record['metric']
                            key = (f"{record['group']}:{metric}"
                                   if counts[metric] > 1 and record.get('group') else metric)
                            if key in row['metric_details']:
                                suffix = 2
                                while f'{key} #{suffix}' in row['metric_details']:
                                    suffix += 1
                                key = f'{key} #{suffix}'
                            row["metrics"][key] = data._float_or_none(record["value"])
                            row["metric_details"][key] = definition(metric, record["value"], record)
                        elif len(records) == 1:
                            row["metrics"].update({k: data._float_or_none(v) for k, v in record.items()})
                            row["metric_details"].update({k: definition(k, v) for k, v in record.items()})
        result.append(row)
    from app.server.study_insights import parameter_comparison
    return {"cases": result, "sensitivity": parameter_comparison(batch)}


def series(payload: dict) -> dict:
    """Read matched archived signals for a selected analysis and vehicle set."""
    cases = comparison(payload["id"], payload["batch"])["cases"]
    vehicles = payload.get("vehicles", [])
    if not 1 <= len(vehicles) <= 12:
        raise ValueError("Select between one and twelve vehicles to overlay")
    traces = []
    x_axis, signal = payload.get("x_axis", "__index__"), payload.get("signal", "")
    for case in cases:
        if case["analysis_id"] != payload["analysis_id"] or case["vehicle_id"] not in vehicles:
            continue
        source = next((s for s in case["sources"] if s["label"] == payload["source"]), None)
        if not source or signal not in source["numeric_columns"]:
            continue
        result = data.result_series_payload(source["path"], x_axis=x_axis, signals=[signal], max_points=1800)
        traces.append({"label": case["label"], "x": result["x"], "y": result["series"][0]["values"]})
    if not traces:
        raise ValueError("No matching archived signals are available")
    def label(name):
        unit = data._signal_unit(name)
        return name.replace("_", " ") + (f" ({unit})" if unit else "")
    return {"traces": traces, "x_label": "Sample index" if x_axis == "__index__" else label(x_axis),
            "y_label": label(signal)}


def export_pdf(payload: dict) -> dict:
    """Export scalar comparison tables and the selected overlay as a PDF report."""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_pdf import PdfPages

    study = _read(payload["id"])
    batch = _find(study["batches"], payload["batch"])
    cases = [c for c in comparison(study["id"], batch["id"])["cases"]
             if c["analysis_id"] == payload["analysis_id"] and c["status"] == "succeeded"]
    if not cases:
        raise ValueError("No successful results to export")
    target = root() / study["id"] / f"comparison-{batch['id']}.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(target) as pdf:
        cover = Figure(figsize=(11.7, 8.3))
        cover.text(.08, .86, study["name"], fontsize=24)
        cover.text(.08, .77, "Vehicle comparison", fontsize=16)
        cover.text(.08, .69, time.strftime("%Y-%m-%d %H:%M", time.localtime(batch["created_at"])), fontsize=12)
        cover.text(.08, .60, f"{len(cases)} successful cases · Batch {batch['id'][:8]}", fontsize=12)
        cover.text(.08, .48, "Saved vehicle and analysis snapshots accompany each archived run.\n"
                   "Signal overlays use extrema-preserving sampling; consult individual reports for full analysis.",
                   fontsize=11)
        pdf.savefig(cover)
        metrics = sorted({key for case in cases for key in case["metrics"]})
        for start in range(0, len(cases), 4):
            group = cases[start:start + 4]
            for offset in range(0, len(metrics), 18):
                keys = metrics[offset:offset + 18]
                figure = Figure(figsize=(11.7, 8.3))
                axes = figure.add_subplot(111)
                axes.axis("off")
                axes.set_title("Scalar metrics", loc="left", pad=20)
                table = axes.table(cellText=[[key] + [f"{c['metrics'][key]:.5g}" if c["metrics"].get(key) is not None
                                                      else "—" for c in group] for key in keys],
                                   colLabels=["Metric"] + [c["label"][:42] for c in group],
                                   loc="center", cellLoc="left")
                table.auto_set_font_size(False)
                table.set_fontsize(7)
                table.scale(1, 1.8)
                pdf.savefig(figure)
        if payload.get("signal") and payload.get("vehicles"):
            curves = series(payload)
            figure = Figure(figsize=(11.7, 8.3))
            axes = figure.add_subplot(111)
            for trace in curves["traces"]:
                axes.plot(trace["x"], [float("nan") if y is None else y for y in trace["y"]], label=trace["label"])
            axes.set(xlabel=curves["x_label"], ylabel=curves["y_label"], title="Vehicle response comparison")
            axes.grid(alpha=.2)
            axes.legend(fontsize=7)
            figure.tight_layout()
            pdf.savefig(figure)
    return {"path": target.relative_to(data.ROOT).as_posix()}
