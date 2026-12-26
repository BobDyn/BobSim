"""Compact parameter comparisons from immutable study batch inputs."""
from __future__ import annotations

import json
import math


def _leaves(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _leaves(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _leaves(child, (*path, index))
    else:
        yield path, value


def parameter_comparison(batch: dict) -> dict:
    """Expose varying numeric inputs and all changed fields without full vehicles.

    Parameters
    ----------
    batch : dict
        Archived vehicle definitions used by this batch, rather than current edits.

    Returns
    -------
    dict
        Numeric axes and compact input differences for confounding checks.
    """
    from app.server.studies import fields

    vehicles = batch.get('vehicles', [])
    if not vehicles:
        return {'vehicles': [], 'parameters': [], 'inputs': {}}
    maps = {v['id']: dict(_leaves(v['vehicle'])) for v in vehicles}
    # Legacy YAML loaders preserved scientific notation as strings. Native
    # calibration reads these numeric fields as floats; compare their values,
    # not the serializer's spelling (e.g. -1e-07 versus "-1e-07").
    for path in set().union(*(values.keys() for values in maps.values())):
        if not any(isinstance(values.get(path), (int, float)) and not isinstance(values.get(path), bool)
                   for values in maps.values()):
            continue
        for values in maps.values():
            if isinstance(values.get(path), str):
                try:
                    number = float(values[path])
                except ValueError:
                    continue
                if math.isfinite(number):
                    values[path] = number
    paths = set().union(*(values.keys() for values in maps.values()))
    # Names identify variants; changing a label does not confound a physics comparison.
    paths.discard(('vehicle', 'name'))
    paths = {path for path in paths if len({json.dumps(values.get(path), sort_keys=True)
                                          for values in maps.values()}) > 1}
    metadata = {tuple(field['path']): field for field in fields(vehicles[0]['vehicle'])}
    parameters, inputs = [], {}
    for path in sorted(paths, key=str):
        key = json.dumps(path)
        values = {identity: value.get(path) for identity, value in maps.items()}
        inputs[key] = values
        numeric = {identity: value if isinstance(value, (int, float)) and not isinstance(value, bool)
                   and math.isfinite(value) else None for identity, value in values.items()}
        if len({value for value in numeric.values() if value is not None}) < 2:
            continue
        field = metadata.get(path, {})
        context = [str(part).replace('_', ' ').title() for part in path[:-1]
                   if part not in {'masses', 'actuation', 'suspension'} and not isinstance(part, int)]
        prefix = ' · '.join(context)
        label = field.get('label', str(path[-1]).replace('_', ' ').title())
        if path[-1] == 'mass_kg':
            label = 'Mass'
        parameters.append({'key': key, 'path': list(path), 'label': prefix + ' · ' + label,
                           'unit': field.get('unit', ''), 'values': numeric})
    return {'vehicles': [{'id': v['id'], 'name': v['name'], 'parent_id': v.get('parent_id')} for v in vehicles],
            'parameters': parameters, 'inputs': inputs}
