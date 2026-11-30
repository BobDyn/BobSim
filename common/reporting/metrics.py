"""Versioned study metrics, independent of plotting, storage and simulation engines."""
from __future__ import annotations

import hashlib
import json
import math

from common.reporting.metric_catalog import STANDARD, calculation, supplement, terminology

SCHEMA = 'bobsim.study-metrics.v1'

# Native units only. Report display scales must never alter archived values.
UNITS = {
    'Nm_per_rad': 'N·m/rad', 'rad_per_mps2': 'rad/(m/s²)', 'deg_per_g': 'deg/g',
    'rad_per_s': 'rad/s', 'deg_per_s': 'deg/s', 'm_per_s': 'm/s',
    'rad_per_rad': 'rad/rad', 'rad_per_m': 'rad/m', 'm_per_rad': 'm/rad', 'm_per_m': 'm/m',
    'g2_mps': 'g²·m/s', 'mps2': 'm/s²', 'mps': 'm/s', 'pct': '%', 'frac': 'fraction',
    'Nm': 'N·m', 'g2': 'g²', 'g': 'g', 'hz': 'Hz', 'deg': 'deg', 'rad': 'rad',
    'n': 'N', 'm': 'm', 's': 's',
}


def definition(key: str, value, record: dict | None = None) -> dict:
    """Retain producer metadata; infer native units only from known suffixes."""
    record = record or {}
    suffix = next((suffix for suffix in UNITS if key.endswith('_' + suffix)), '')
    inferred = UNITS.get(suffix, '')
    if '_per_' in key and '_per_' not in suffix:
        inferred = ''
    units = record.get('units', inferred)
    if key == 'avg_antiroll_geometry_lltd_delta_pct' and 'units' not in record:
        units = 'percentage points'
    return dict(value=value, units=units, description=record.get('description', ''),
                group=record.get('group', ''), unit_source='recorded' if 'units' in record else
                'metric identifier' if units else 'unrecorded')


def scalar(value):
    """Normalize scalar CSV/JSON values without converting booleans into scores."""
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in {'', 'nan', 'none', 'null', 'inf', '-inf', 'infinity', '-infinity'}:
            return None
        if text.lower() in {'true', 'false'}:
            return text.lower() == 'true'
        try:
            value = float(text)
        except ValueError:
            return value
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value if value is None or isinstance(value, (float, int, str, bool)) else None


def finite(value) -> bool:
    """Return whether a value is a finite number, excluding boolean statuses."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class Metrics:
    """Accumulate stable metric identities and explicit operating conditions."""

    def __init__(self, workflow: str, *, model: dict | None = None, context: dict | None = None):
        self.document: dict = dict(schema=SCHEMA, definition_version=1, workflow=workflow,
                             terminology_reference=STANDARD,
                             model=model or {}, context=context or {}, records=[], sources=[], warnings=[])
        self._ids: dict[str, int] = {}

    def add(self, name: str, value, *, metadata: dict | None = None, scope: str = 'summary',
            conditions: dict | None = None, source: str = '', method: str = 'producer',
            validation: str = 'unassessed', reason: str = '') -> dict:
        """Record one observation with a stable key, preserving unavailable values.

        Notes
        -----
        Availability is distinct from physical acceptance. A finite result is
        not automatically validated. Conditions use explicit unit-bearing keys.
        """
        value = scalar(value)
        metadata = metadata or {}
        catalog = supplement(self.document['workflow'], name)
        entry = definition(name, value, {**catalog, **metadata})
        if 'units' in catalog and 'units' not in metadata:
            entry['unit_source'] = 'metric catalog'
        if not entry['units']:
            entry['unit_source'] = 'unrecorded'
            if isinstance(value, (bool, str)):
                entry.update(units='boolean' if isinstance(value, bool) else 'text', unit_source='value type')
        conditions = conditions or {}
        if any(not finite(v) and not isinstance(v, (str, bool)) for v in conditions.values()):
            raise ValueError('Metric conditions must contain finite numbers or explicit labels')
        identity = json.dumps([self.document['workflow'], scope, entry['group'], name, conditions],
                              sort_keys=True, separators=(',', ':'))
        key = name + ':' + hashlib.sha256(identity.encode()).hexdigest()[:20]
        occurrence = self._ids.get(key, 0) + 1
        self._ids[key] = occurrence
        if occurrence > 1:
            key += f':{occurrence}'
        entry.update(id=key, name=name, scope=scope, conditions=conditions, source=source, method=method,
                     availability='available' if value is not None else 'unavailable',
                     validation=validation, reason=reason or ('' if value is not None else 'Not reported or nonfinite'))
        entry.update(frame=metadata.get('frame', catalog.get('frame', 'unrecorded')),
                     reference_point=metadata.get('reference_point', catalog.get('reference_point', 'unrecorded')),
                     sign_convention=metadata.get('sign_convention', 'producer-native; not audited'),
                     producer_standard=metadata.get('standard'), terminology=terminology(name),
                     calculation=calculation(self.document['workflow'], name))
        self.document['records'].append(entry)
        return entry

    def finish(self) -> dict:
        """Return a strict JSON document with explicit metadata coverage counts."""
        rows = self.document['records']
        self.document['coverage'] = dict(total=len(rows), unavailable=sum(r['value'] is None for r in rows),
                                         missing_units=sum(r['unit_source'] == 'unrecorded' for r in rows),
                                         missing_definitions=sum(not r['description'] for r in rows))
        json.dumps(self.document, allow_nan=False)
        return self.document
