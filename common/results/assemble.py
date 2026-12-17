"""Adapt recorded scientific observations to the common results contract."""
from __future__ import annotations

import hashlib
import json

from common.results.calculations import derive
from common.results.catalog import method, presentation, registered
from common.results.schema import Definition, SCHEMA, validate
from common.results.view_catalog import describe


def assemble(metrics: dict, pages: list[dict] | None = None) -> dict:
    """Build validated results once, retaining provenance and original observations."""
    workflow = metrics['workflow']
    context = metrics.get('context', {})
    recipes = (context.get('result_definitions') or {}).get('derived', [])
    records = metrics['records'] + derive(metrics['records'], recipes)
    definitions, display, results = {}, {}, []
    for row in records:
        # Units and producer group are part of the identity: no silent aliasing
        # between step/DC gain, frequency gain or different stored units.
        public = registered(row['name'], row['units'])
        description = public[1] if public else row['description'] or \
            'Producer output; physical definition was not recorded.'
        identity = [workflow, row['name'], row['group'], row['units'], description, row.get('calculation', {})]
        digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:16]
        key = workflow + '.' + row['name'] + ':' + digest
        user = row['name'].startswith('user.')
        definitions[key] = Definition(
            key, 'scalar', row['units'], description,
            calculation=row['method'] if user else 'producer.recorded',
            status='user_defined' if user else 'registered' if public else 'producer_defined').record()
        display[key] = presentation(row['name'], description, row['group'])
        if not public:
            display[key]['primary'] = False
        if user:
            display[key].update(label=row['presentation_label'], group='User results', primary=True, priority=20)
        rejected = row['validation'] == 'rejected'
        conditions = dict(row['conditions'])
        if row['scope'] == 'summary' and not conditions:
            reference = 'reference_speed_mps' if workflow == 'ggv' and '_ref_' in row['name'] else \
                'metric_source_velocity_mps' if workflow in {'ramp-steer', 'steady-state', 'transient'} else None
            speeds = [r['value'] for r in records if r['name'] == reference and r['scope'] == 'summary'
                      and isinstance(r['value'], (int, float)) and not isinstance(r['value'], bool)]
            if len(speeds) == 1:
                conditions['speed_mps'] = speeds[0]
        results.append({**row, 'definition': key, 'conditions': conditions,
                        'frame': row.get('frame', 'unrecorded'),
                        'reference_point': row.get('reference_point', 'unrecorded'),
                        'sign_convention': row.get('sign_convention', 'unrecorded'),
                        'value': None if rejected else row['value'],
                        'diagnostic_value': row['value'] if rejected else None,
                        'availability': 'unavailable' if rejected else row['availability']})
    return validate(dict(schema=SCHEMA, workflow=workflow, definitions=definitions, results=results,
                         presentation=display, method=method(workflow, metrics.get('model', {})),
                         views=[view_definition(workflow, page) for page in pages or []],
                         context=context, sources=metrics.get('sources', []), warnings=metrics.get('warnings', [])))


def view_definition(workflow: str, page: dict) -> dict:
    """Describe an archived curve/surface without inventing physical axis units.

    Notes
    -----
    The existing plot adapter resolves processed values and display conversions.
    This declaration identifies that boundary explicitly. Its axis labels and
    transformations remain with the archived plot definition.
    """
    name = page['id']
    kind = 'surface' if name == 'ggv_envelope' else 'curve'
    group, meaning, dimensions = describe(workflow, name)
    definition = Definition(workflow + '.view.' + name, kind, 'per-axis', meaning,
                            dimensions=dimensions,
                            calculation='archive.processed_curves', status='producer_defined').record()
    return dict(definition=definition,
                presentation=dict(label=page['title'], group=group),
                conditions=page.get('conditions', {}),
                source=dict(kind='report_page', page=name),
                axis_metadata='Archived plot axes; conversions applied by the plot adapter')


def project(document: dict, scope: str = 'all') -> dict:
    """Keep pointwise observations out of summary requests; retain the full archive."""
    if scope == 'all':
        return document
    if scope != 'summary':
        raise ValueError('Result scope must be all or summary')
    rows = [r for r in document['results'] if r['scope'] != 'operating_point']
    keys = {r['definition'] for r in rows}
    return validate({**document, 'results': rows,
                     'definitions': {k: v for k, v in document['definitions'].items() if k in keys},
                     'presentation': {k: v for k, v in document['presentation'].items() if k in keys},
                     'context': {**document['context'], 'projection': 'summary',
                                 'omitted_operating_point_records': len(document['results']) - len(rows)}})
