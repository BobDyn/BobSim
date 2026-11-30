"""Extract metric observations from recorded study outputs without rerunning physics."""
from __future__ import annotations

from collections import defaultdict

from common.reporting.metrics import Metrics, finite, scalar


def _scalars(values):
    return ((k, v) for k, v in values.items() if v is None or isinstance(v, (int, float, str, bool)))


def recorded_metrics(metrics: Metrics, tables: list, summaries: list, reports: list) -> None:
    """Preserve report summaries, velocity groups and individual frequency results."""
    definitions: dict[str, list[dict]] = defaultdict(list)
    represented = set()
    if not tables:
        tables = [(source + '#/result/metrics', data['result']['metrics']) for source, data in reports
                  if isinstance(data.get('result', {}).get('metrics'), list)]
    for source, rows in tables:
        for index, row in enumerate(rows):
            if 'metric' in row and 'value' in row:
                name = row['metric']
                metadata = {k: row[k] for k in ('units', 'description', 'group', 'standard') if k in row}
                if metadata not in definitions[name]:
                    definitions[name].append(metadata)
                metrics.add(name, row['value'], metadata=metadata, source=f'{source}#/rows/{index}')
                represented.add(name)
            elif len(rows) == 1:
                for name, value in _scalars(row):
                    metrics.add(name, value, source=f'{source}#/{name}')
                    represented.add(name)
    for source, report in reports:
        summaries.append((source + '#/result/summary', report.get('result', {}).get('summary', {})))
    for source, summary in summaries:
        for name, value in _scalars(summary):
            if name in {'schema', 'signature', 'track', 'track_profile', 'ggv_csv', 'engine', 'runtime',
                        'model_dof', 'scenario', 'event', 'line_mode', 'racing_line_source', 'mode'}:
                metrics.document['context'].setdefault('producer_metadata', {}).setdefault(source, {})[name] = value
                continue
            if name not in represented:
                metrics.add(name, value, metadata=_definition(definitions, name), source=f'{source}/{name}')
                represented.add(name)
        # Explicit scalar diagnostics, not arbitrary flattening of nested models.
        for name, value in _scalars(summary.get('envelope_usage', {})):
            metrics.add('envelope_usage.' + name, value, source=f'{source}/envelope_usage/{name}')
    for source, report in reports:
        result = report.get('result', {})
        for index, summary in enumerate(result.get('velocity_summaries', [])):
            speed = scalar(summary.get('velocity_mps'))
            if not finite(speed):
                metrics.document['warnings'].append(f'{source}: velocity group {index} has no finite velocity')
                continue
            for name, value in _scalars(summary):
                if name in {'velocity_mps', 'testVel'}:
                    continue
                metrics.add(name, value, metadata=_definition(definitions, name), scope='velocity',
                            conditions={'speed_mps': speed},
                            source=f'{source}#/result/velocity_summaries/{index}/{name}')
        _frequency(metrics, result.get('series', {}), source)


def _definition(definitions, name):
    candidates = definitions.get(name, [])
    if len(candidates) == 1:
        return candidates[0]
    # Shared names in step/frequency groups are not interchangeable definitions.
    return None


def _frequency(metrics, series, source):
    frequencies = series.get('freq', {})
    if not isinstance(frequencies, dict):
        return
    channels = {
        'ay_gain': ('m/s²/rad', 'Fitted lateral acceleration amplitude / steering-wheel angle amplitude'),
        'yaw_gain': ('1/s', 'Fitted yaw velocity amplitude / steering-wheel angle amplitude'),
        'ay_phase': ('deg', 'Lateral acceleration phase relative to steering-wheel angle'),
        'yaw_phase': ('deg', 'Yaw velocity phase relative to steering-wheel angle'),
        'ay_fit_error': ('normalized error', 'Normalized residual of the lateral acceleration sinusoid fit'),
        'yaw_fit_error': ('normalized error', 'Normalized residual of the yaw velocity sinusoid fit'),
    }
    for velocity, frequencies_at_speed in frequencies.items():
        speed = scalar(velocity)
        if not finite(speed):
            continue
        for name, (units, description) in channels.items():
            values = series.get(name, {})
            values = values.get(velocity, []) if isinstance(values, dict) else []
            if values and len(values) != len(frequencies_at_speed):
                metrics.document['warnings'].append(f'{source}: mismatched {name} frequency grid at {speed} m/s')
                continue
            for index, value in enumerate(values):
                frequency = scalar(frequencies_at_speed[index])
                if not finite(frequency):
                    continue
                metrics.add(name, value, metadata=dict(units=units, description=description, group='frequency'),
                            scope='frequency', conditions=dict(speed_mps=speed, frequency_hz=frequency),
                            method='producer sine fit', source=f'{source}#/result/series/{name}/{velocity}/{index}')


def ggv_metrics(metrics: Metrics, rows: list[dict], source: str) -> None:
    """Record feasible sampled extrema per speed; do not interpolate missing limits."""
    slices = defaultdict(list)
    for row in rows:
        row = {k: scalar(v) for k, v in row.items()}
        if finite(row.get('speed_mps')):
            slices[row['speed_mps']].append(row)
    for speed, samples in sorted(slices.items()):
        def add(name, value, unit, description, **extra):
            metrics.add(name, value, scope='sampled_slice', conditions=dict(speed_mps=speed),
                        source=source, method='recorded boundary samples',
                        metadata=dict(units=unit, description=description, group='envelope'), **extra)
        add('sample_count', len(samples), 'count', 'Recorded lateral-grid rows at this speed')
        accepted = []
        for branch, operation in [('accel', max), ('brake', min)]:
            valid = [r for r in samples if r.get(branch + '_feasible', 1) == 1
                     and finite(r.get('ay_mps2')) and finite(r.get(f'ax_{branch}_mps2'))]
            accepted.extend(valid)
            add(branch + '_accepted_count', len(valid), 'count', 'Feasible finite boundary samples')
            add(branch + '_rejected_count', len(samples) - len(valid), 'count',
                'Rejected or nonfinite boundary samples')
            key = f'ax_{branch}_mps2'
            selected = operation(valid, key=lambda r: r[key]) if valid else None
            add('sampled_' + key, selected[key] if selected else None, 'm/s²',
                'Maximum sampled acceleration' if branch == 'accel' else 'Minimum sampled longitudinal acceleration',
                validation='source_feasibility' if selected and branch + '_feasible' in selected else 'unassessed')
            add('sampled_' + branch + '_extremum_ay_mps2', selected['ay_mps2'] if selected else None,
                'm/s²', 'Lateral acceleration at the selected longitudinal extremum')
        for suffix, operation in [('min', min), ('max', max)]:
            add('sampled_ay_' + suffix + '_mps2',
                operation((r['ay_mps2'] for r in accepted), default=None),
                'm/s²', f'{suffix.capitalize()}imum feasible sampled lateral acceleration')


def native_ymd_metrics(metrics: Metrics, run: dict) -> None:
    """Retain accepted/rejected YMD observations and conditional sampled extrema."""
    for speed in run['speeds']:
        rows = [r for r in run['cells'].values() if r.get('speed') == speed]
        accepted = [r for r in rows if r.get('accepted') is True]
        for name, value, description in [
            ('requested_count', 117, 'Requested steering × sideslip grid cells'),
            ('accepted_count', len(accepted), 'Cells passing native residual and physical acceptance'),
            ('rejected_count', sum(r.get('accepted') is False for r in rows), 'Explicitly rejected cells'),
            ('unresolved_count', 117 - sum(isinstance(r.get('accepted'), bool) for r in rows),
             'Requested cells with no terminal acceptance decision'),
        ]:
            metrics.add(name, value, scope='sampled_slice', conditions=dict(speed_mps=speed),
                        source='resolved-native-cells',
                        metadata=dict(units='count', description=description, group='quality'))
        for field, name, units in [('ay', 'lateral_acceleration', 'm/s²'), ('yaw_moment_Nm', 'yaw_moment', 'N·m')]:
            values = [r[field] for r in accepted if finite(r.get(field))]
            for direction, op in [('min', min), ('max', max)]:
                metrics.add(f'sampled_{name}_{direction}', op(values, default=None), scope='sampled_slice',
                            conditions=dict(speed_mps=speed), source='resolved-native-cells',
                            method='accepted grid extrema',
                            validation='source_acceptance', metadata=dict(units=units, group='envelope',
                            description=f'{direction.capitalize()}imum over accepted sampled {name.replace("_", " ")}'))
    for key, row in run['cells'].items():
        conditions = {k: row.get(source) for k, source in
                      [('speed_mps', 'speed'), ('sideslip_deg', 'beta_deg'), ('steering_deg', 'steering_deg')]}
        if not all(finite(v) for v in conditions.values()):
            continue
        validation = ('source_acceptance' if row.get('accepted') is True else
                      'rejected' if row.get('accepted') is False else 'unassessed')
        for field, units, description in [
            ('ay', 'm/s²', 'Recorded lateral acceleration at the constrained operating point'),
            ('yaw_moment_Nm', 'N·m', 'Recorded unbalanced yaw moment at the constrained operating point'),
            ('residual_max', 'solver-scaled', 'Maximum residual reported by the native equation solver'),
            ('accepted', 'boolean', 'Native residual and physical acceptance result'),
            ('locked', 'boolean', 'Reported differential locking state'),
        ]:
            metrics.add(field, row.get(field), scope='operating_point', conditions=conditions,
                        source='resolved-native-cell:' + key, validation=validation,
                        reason=row.get('error', ''),
                        metadata=dict(units=units, description=description, group='operating_point'))
    metrics.add('wall_time_s', run.get('wall_s'), source='run.json#/wall_s',
                metadata=dict(units='s', description='Elapsed wall time for the native sweep', group='runtime'))
