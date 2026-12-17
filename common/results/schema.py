"""Versioned scientific result contract, independent of UI and solver channels."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math

SCHEMA = 'bobsim.study-results.v1'


@dataclass(frozen=True)
class Definition:
    """Meaning and calculation identity of a scalar, curve or surface.

    Notes
    -----
    Units describe stored data. Display conversion belongs to the presentation
    layer. A producer-defined result is retained without claiming its formula
    or reference frame has been independently verified.
    """

    id: str
    kind: str
    units: str
    description: str
    dimensions: tuple[str, ...] = ()
    calculation: str = 'producer.recorded'
    calculation_version: int = 1
    status: str = 'registered'
    version: int = 1

    def record(self) -> dict:
        """Return the portable definition with explicit dimension ordering."""
        if self.kind not in {'scalar', 'curve', 'surface'}:
            raise ValueError('Unsupported result kind')
        if not all(isinstance(v, str) and v for v in (self.id, self.description, self.calculation)) or \
                not isinstance(self.units, str) or any(type(v) is not int or v < 1 for v in
                                                     (self.version, self.calculation_version)):
            raise ValueError('Result definitions require identity, meaning and positive versions')
        if not isinstance(self.dimensions, (list, tuple)) or \
                any(not isinstance(d, str) or not d for d in self.dimensions) or \
                len(set(self.dimensions)) != len(self.dimensions):
            raise ValueError('Result dimensions must be unique names')
        if self.status not in {'registered', 'producer_defined', 'user_defined'}:
            raise ValueError('Unknown definition status')
        if self.kind != 'scalar' and not self.dimensions:
            raise ValueError('Curves and surfaces require named dimensions')
        return {**asdict(self), 'dimensions': list(self.dimensions)}


def _conditions(value: dict) -> None:
    """Reject non-scalar coordinates without guessing their physical meaning."""
    if not isinstance(value, dict) or any(
            not isinstance(k, str) or not isinstance(v, (float, int, str, bool)) or
            isinstance(v, float) and not math.isfinite(v) for k, v in value.items()):
        raise ValueError('Operating conditions must be finite scalars')


def _strings(value: dict, fields: tuple[str, ...]) -> None:
    """Require the named textual metadata consumed by every result viewer."""
    if not isinstance(value, dict) or any(not isinstance(value.get(k), str) for k in fields):
        raise ValueError('Missing or invalid result metadata: ' + ', '.join(fields))


def validate(document: dict) -> dict:
    """Validate relationships and finite transport data before storage or display.

    Returns
    -------
    dict
        The unchanged document; invalid definitions and dangling observations
        raise ValueError rather than silently dropping results.
    """
    if not isinstance(document, dict) or document.get('schema') != SCHEMA:
        raise ValueError('Unsupported study results schema')
    required = {'workflow', 'definitions', 'results', 'presentation', 'method', 'views',
                'context', 'sources', 'warnings'}
    if not required <= document.keys():
        raise ValueError('Incomplete study results document')
    _strings(document, ('workflow',))
    for field in ('definitions', 'presentation', 'method', 'context'):
        if not isinstance(document[field], dict):
            raise ValueError('Expected result object: ' + field)
    for field in ('results', 'views', 'sources', 'warnings'):
        if not isinstance(document[field], list):
            raise ValueError('Expected result list: ' + field)
    _strings(document['method'], ('label', 'basis', 'interpretation', 'assumptions'))
    if not isinstance(document['method'].get('model'), dict):
        raise ValueError('Expected recorded model metadata')
    correlation = document['method'].get('correlation', {})
    _strings(correlation, ('status', 'label', 'observable'))
    if not isinstance(correlation.get('match_conditions'), list) or \
            any(not isinstance(v, str) for v in correlation['match_conditions']):
        raise ValueError('Expected measured-correlation conditions')
    definitions = document['definitions']
    for key, spec in definitions.items():
        if key != spec['id']:
            raise ValueError('Result definition identity mismatch')
        Definition(**spec).record()
    ids = set()
    for result in document['results']:
        _strings(result, ('id', 'definition', 'name', 'units', 'scope', 'reason', 'frame',
                          'reference_point', 'sign_convention', 'method'))
        required_result = {'id', 'definition', 'value', 'units', 'conditions', 'availability', 'validation'}
        if not required_result <= result.keys() or result['definition'] not in definitions:
            raise ValueError('Incomplete result or unknown definition')
        if result['id'] in ids:
            raise ValueError('Duplicate result identity')
        ids.add(result['id'])
        spec = definitions[result['definition']]
        if spec['kind'] != 'scalar' or (result['value'] is not None and
                                        not isinstance(result['value'], (float, int, str, bool))):
            raise ValueError('Scalar observations require scalar values')
        _conditions(result['conditions'])
        if result['units'] != spec['units']:
            raise ValueError('Result units must match its definition')
        if result['availability'] not in {'available', 'unavailable'}:
            raise ValueError('Unknown result availability')
        if result['value'] is None and result['availability'] == 'available':
            raise ValueError('Missing values cannot be available')
        if result['value'] is not None and result['availability'] == 'unavailable':
            raise ValueError('Unavailable results must use null, with rejected values in diagnostics')
        if result['validation'] not in {'unassessed', 'source_acceptance', 'source_feasibility', 'rejected'}:
            raise ValueError('Unknown result acceptance')
        if result['validation'] == 'rejected' and result['availability'] == 'available':
            raise ValueError('Rejected values belong in diagnostics')
    if set(document['presentation']) != set(definitions):
        raise ValueError('Every definition requires a presentation entry')
    for display in document['presentation'].values():
        _strings(display, ('label', 'group'))
        if type(display.get('primary')) is not bool or type(display.get('priority')) is not int:
            raise ValueError('Result presentation requires priority and primary status')
    view_ids = set()
    for view in document['views']:
        spec = Definition(**view['definition']).record()
        if spec['id'] in view_ids:
            raise ValueError('Duplicate view identity')
        view_ids.add(spec['id'])
        _strings(view.get('presentation', {}), ('label', 'group'))
        _conditions(view.get('conditions', {}))
        if spec['kind'] == 'scalar' or view['source']['kind'] != 'report_page' or not view['source']['page']:
            raise ValueError('Curve/surface views require an archived data reference')
    json.dumps(document, allow_nan=False)
    return document
