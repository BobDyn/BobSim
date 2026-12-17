"""Small, explicit derived-result recipes; no executable expressions in archives."""
from __future__ import annotations

import hashlib
import json

from common.reporting.metrics import finite

OPERATIONS = {'difference': lambda a, b: a - b, 'ratio': lambda a, b: a / b}


def derive(records: list[dict], recipes: list[dict]) -> list[dict]:
    """Calculate user-defined scalar results at exactly matching conditions.

    Parameters
    ----------
    records : list of dict
        Recorded observations with names, native units, scope and conditions.
    recipes : list of dict
        Named difference/ratio definitions. Each input explicitly declares its
        name, group and units. Input units must match; ratios are dimensionless.

    Returns
    -------
    list of dict
        New records. Ambiguous/missing/rejected inputs yield unavailable values.
        Recipes cannot overwrite producer results or depend on each other.
    """
    output = []
    names = {r['name'] for r in records}
    for recipe in recipes:
        name, operation = recipe['id'], recipe['operation']
        if not name.startswith('user.') or name in names:
            raise ValueError('Derived result IDs must be unique and start with user.')
        names.add(name)
        inputs = recipe['inputs']
        if operation not in OPERATIONS or len(inputs) != 2 or recipe.get('version') != 1:
            raise ValueError('Derived results require a version 1 difference or ratio with two inputs')
        if not recipe.get('description') or not recipe.get('label'):
            raise ValueError('Derived results require a label and definition')
        for spec in inputs:
            if not all(key in spec for key in ('name', 'group', 'units')) or not spec['units']:
                raise ValueError('Derived inputs require explicit names, groups and units')
        unit = inputs[0]['units']
        expected = unit if operation == 'difference' else 'ratio'
        if inputs[1]['units'] != unit or recipe['units'] != expected:
            raise ValueError('Difference requires matching units; ratio requires matching inputs and ratio output')
        candidates = [[r for r in records if r['name'] == s['name'] and r['group'] == s['group']]
                      for s in inputs]

        def key(row):
            return json.dumps([row['scope'], row['conditions']], sort_keys=True)

        coordinates = {key(r) for rows in candidates for r in rows} or {'["summary", {}]'}
        for coordinate in sorted(coordinates):
            scope, conditions = json.loads(coordinate)
            matched = [[r for r in rows if key(r) == coordinate] for rows in candidates]
            reason = ''
            value = None
            selected = [rows[0] for rows in matched if len(rows) == 1]
            if len(selected) != 2:
                reason = 'Missing or ambiguous inputs at these conditions'
            elif any(r['units'] != unit for r in selected):
                reason = 'Input units differ from the recipe'
            elif any(not finite(r['value']) or r['validation'] == 'rejected' for r in selected):
                reason = 'Input unavailable or rejected'
            elif any(selected[0].get(k) != selected[1].get(k)
                     for k in ('frame', 'reference_point', 'sign_convention')):
                reason = 'Input frame, reference point or sign conventions differ'
            else:
                try:
                    value = OPERATIONS[operation](*(r['value'] for r in selected))
                    if not finite(value):
                        reason, value = 'Nonfinite calculation', None
                except ZeroDivisionError:
                    reason = 'Zero denominator'
            identity = hashlib.sha256((name + coordinate).encode()).hexdigest()[:20]
            conventions = {k: selected[0].get(k, 'unrecorded') for k in
                           ('frame', 'reference_point', 'sign_convention')} if selected else {}
            output.append(dict(id=name + ':' + identity, name=name, value=value, units=recipe['units'],
                               description=recipe['description'], group='User results', scope=scope,
                               conditions=conditions, source=[r['id'] for r in selected],
                               method='derived.' + operation, calculation=recipe, **conventions,
                               validation='unassessed',
                               availability='available' if value is not None else 'unavailable',
                               reason=reason, unit_source='recipe', presentation_label=recipe['label']))
    return output
