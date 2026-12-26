"""Study dependency ownership and per-vehicle execution ordering."""
from __future__ import annotations

from uuid import uuid4

INPUTS = (("ggv_source_id", "ggv", "GGV"), ("racing_line_source_id", "racing-line", "Racing line"))


def ensure_inputs(items: list[dict], lap: dict, vehicles: list[dict] | None = None) -> None:
    """Attach existing dedicated inputs, creating owned inputs when necessary."""
    from app.server import data_services as data
    if lap["workflow_id"] != "lap-qss":
        return
    for field, workflow, label in INPUTS:
        if lap.get(field):
            continue
        candidates = [entry for entry in items if entry["workflow_id"] == workflow
                      and not entry.get("parent_analysis_id")]
        if len(candidates) == 1:
            source = candidates[0]
        else:
            source = {"id": uuid4().hex, "workflow_id": workflow, "name": label,
                      "parent_analysis_id": lap["id"],
                      "config_text": data._config_file_path(data._sim_config_spec(workflow)).read_text(),
                      "model": data.workflow_model(data._workflow_by_id(workflow), root=data.ROOT)}
            from bobsim.analyses.envelope.compiled_case import select
            select(source, vehicles or [])
            if workflow == "racing-line":
                import yaml
                from bobsim.analyses.envelope.compiled_case import ENGINE
                envelope = next((entry for entry in items if entry["id"] == lap.get("ggv_source_id")), None)
                if envelope and yaml.safe_load(envelope["config_text"]).get("engine") == ENGINE:
                    config = yaml.safe_load(source["config_text"])
                    config["gate_sampling"] = "track_rows"
                    source["config_text"] = yaml.safe_dump(config, sort_keys=False)
            items.append(source)
        lap[field] = source["id"]


def ordered_cases(study: dict, selected: set[tuple[str, str]] | None = None, *, strict: bool = False) -> list:
    """Order dependencies before consumers, once per vehicle, without using old results."""
    analyses = {entry["id"]: entry for entry in study["analyses"]}
    result: list = []
    visited: set = set()
    visiting: set = set()

    def eligible(vehicle, analysis):
        return analysis.get("vehicle_ids") is None or vehicle["id"] in analysis["vehicle_ids"]

    def visit(vehicle, analysis):
        key = (vehicle["id"], analysis["id"])
        if key in visited:
            return
        if key in visiting:
            raise ValueError("Simulation dependency cycle")
        visiting.add(key)
        if analysis.get("workflow_id") == "lap-qss":
            for field, workflow, label in INPUTS:
                source = analyses.get(analysis.get(field))
                if source is None or source["workflow_id"] != workflow:
                    if strict:
                        raise ValueError(f"{analysis['name']}: connect a {label} simulation before running")
                    continue
                if not eligible(vehicle, source):
                    if strict:
                        raise ValueError(f"{source['name']} must include {vehicle['name']} for {analysis['name']}")
                    continue
                visit(vehicle, source)
        visiting.remove(key)
        visited.add(key)
        result.append((vehicle, analysis))

    for analysis in study["analyses"]:
        # Owned inputs run when their lap needs them, or when explicitly selected.
        if selected is None and analysis.get("parent_analysis_id") in analyses:
            continue
        for vehicle in study["vehicles"]:
            if eligible(vehicle, analysis) and (selected is None or (vehicle["id"], analysis["id"]) in selected):
                visit(vehicle, analysis)
    return result
