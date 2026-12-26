"""Stable study variant names and archived configuration differences."""
from __future__ import annotations

import re
import math


def _groups(study: dict) -> list[list[dict]]:
    return [*[batch.get('vehicles', []) for batch in study.get('batches', [])], study.get('vehicles', [])]


def next_number(study: dict) -> int:
    """Allocate beyond retained variants, including those kept only in archives."""
    numbers = []
    for group in _groups(study):
        for vehicle in group:
            match = re.fullmatch(r'Variant (\d+)', vehicle['name'])
            numbers.append(vehicle.get('variant_number') or (int(match[1]) if match else 0))
    return max(numbers, default=0) + 1


def normalize(study: dict) -> dict:
    """Label legacy generated variants consistently without changing vehicle inputs.

    Custom names remain intact. Names are resolved by stable vehicle ID across
    current setup and archived batches, and persist on the next document save.
    """
    groups = _groups(study)
    assigned = {v['id']: v['variant_number'] for group in groups for v in group if v.get('variant_number')}
    number = next_number(study)
    for group in groups:
        for vehicle in group:
            name = vehicle['name']
            if not re.search(r' · [A-Za-z_]\w*(?:\.[\w\[\]-]+)+=', name):
                continue
            if vehicle['id'] not in assigned:
                assigned[vehicle['id']] = number
                number += 1
            if 'parent_id' not in vehicle:
                parents = [v for v in group if v['id'] != vehicle['id'] and name.startswith(v['name'] + ' · ')]
                if len(parents) == 1:
                    vehicle['parent_id'] = parents[0]['id']
            vehicle.update(name=f"Variant {assigned[vehicle['id']]}", variant_number=assigned[vehicle['id']])
    for batch in study.get('batches', []):
        vehicles = {v['id']: v['name'] for v in batch.get('vehicles', [])}
        analyses = {a['id']: a['name'] for a in batch.get('analyses', [])}
        for case in batch.get('cases', []):
            if case.get('vehicle_id') in vehicles and case.get('analysis_id') in analyses:
                case['label'] = vehicles[case['vehicle_id']] + ' / ' + analyses[case['analysis_id']]
    return study


def configurations(vehicles: list[dict]) -> list[dict]:
    """Summarize each archived vehicle relative to its captured source setup."""
    result = []
    for vehicle in vehicles:
        baseline = vehicle.get('baseline', vehicle['vehicle'])
        source = next((v['name'] for v in vehicles if v['id'] != vehicle['id'] and equivalent(v['vehicle'], baseline)),
                      'Captured source')
        result.append(dict(id=vehicle['id'], name=vehicle['name'], source=source,
                           changes=changes(baseline, vehicle['vehicle'])))
    return result


def equivalent(before, after) -> bool:
    """Ignore equivalent numeric YAML spellings when describing configurations."""
    if isinstance(before, dict) and isinstance(after, dict):
        return before.keys() == after.keys() and all(equivalent(before[k], after[k]) for k in before)
    if isinstance(before, list) and isinstance(after, list):
        return len(before) == len(after) and all(equivalent(a, b) for a, b in zip(before, after))
    if (type(before) in (int, float) and isinstance(after, str)
            or type(after) in (int, float) and isinstance(before, str)):
        try:
            return math.isfinite(float(before)) and float(before) == float(after)
        except ValueError:
            return False
    return before == after


def changes(before: dict, after: dict) -> list[dict]:
    """Return actual configuration differences, excluding serialization changes."""
    from app.server import data_services as data
    return [c for c in data._snapshot_changes(before, after, 'vehicle') if not equivalent(c['before'], c['after'])]
