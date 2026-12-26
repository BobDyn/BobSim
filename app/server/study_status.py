"""Saved-input coverage for the current study, independent of run history."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache

import yaml


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


@lru_cache(maxsize=128)
def _config(text: str):
    return yaml.safe_load(text)


def _signatures(document: dict) -> tuple[dict, dict]:
    vehicles = {v['id']: _digest(v['vehicle']) for v in document.get('vehicles', []) if 'vehicle' in v}
    analyses = {a['id']: a for a in document.get('analyses', [])}
    resolved: dict[str, str] = {}

    def signature(identity, visiting=()):
        if identity in resolved:
            return resolved[identity]
        if identity not in analyses or identity in visiting:
            return None
        analysis = analyses[identity]
        if 'config_text' not in analysis:
            return None
        try:
            config = _config(analysis['config_text'])
        except yaml.YAMLError:
            return None
        dependencies = {key: signature(analysis[key], (*visiting, identity))
                        for key in ('ggv_source_id', 'racing_line_source_id') if analysis.get(key)}
        if any(value is None for value in dependencies.values()):
            return None
        resolved[identity] = _digest([analysis.get('workflow_id'), analysis.get('model'), config, dependencies])
        return resolved[identity]

    return vehicles, {identity: signature(identity) for identity in analyses}


def coverage(study: dict, cases: list[dict]) -> dict:
    """Compare captured inputs, without claiming solver or physical validation.

    Parameters
    ----------
    study : dict
        Current vehicles, simulation definitions and immutable batch snapshots.
    cases : list of dict
        Dependency-resolved current vehicle/simulation pairs.

    Returns
    -------
    dict
        Per-case saved-input status and the number with successful matching runs.
        Source-code and binary changes are not assessed by this comparison.
    """
    vehicles, analyses = _signatures(study)
    history: dict[tuple[str, str], list] = {}
    for batch in reversed(study.get('batches', [])):
        saved_vehicles, saved_analyses = _signatures(batch)
        for case in batch.get('cases', []):
            key = (case.get('vehicle_id'), case.get('analysis_id'))
            history.setdefault(key, []).append(
                (case, batch['id'], saved_vehicles.get(key[0]), saved_analyses.get(key[1])))
    rows = []
    for case in cases:
        key = (case['vehicle_id'], case['analysis_id'])
        entries = history.get(key, [])
        match = next((entry for entry in entries if entry[2] is not None and entry[3] is not None
                      and entry[2] == vehicles.get(key[0]) and entry[3] == analyses.get(key[1])), None)
        if match:
            status = 'matching' if match[0]['status'] == 'succeeded' else match[0]['status']
        elif not entries:
            status = 'not_run'
        else:
            status = 'changed' if any(e[2] is not None and e[3] is not None for e in entries) else 'unavailable'
        rows.append({**case, 'status': status, 'run_id': match[1] if match else None})
    return {'cases': rows, 'matching': sum(c['status'] == 'matching' for c in rows), 'total': len(rows)}
