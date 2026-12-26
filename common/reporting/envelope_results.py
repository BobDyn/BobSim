"""Plot definitions derived from recorded envelope samples, without solving."""
from __future__ import annotations

import math

from common.reporting.recorded_curves import finite as _finite, segments as _segments, curve as _curve, page as _page


def ggv(rows: list[dict]) -> tuple[dict, dict]:
    """Describe recorded GGV boundaries in SI units, honoring feasibility flags."""
    speeds = sorted({r['speed_mps'] for r in rows if _finite(r.get('speed_mps'))})
    series: dict = {}
    pages, overview, topology = {}, [], {}
    for index, speed in enumerate(speeds):
        samples = [r for r in rows if r.get('speed_mps') == speed]
        curves = []
        for branch, linestyle in [('accel', '-'), ('brake', '--')]:
            y = f'ax_{branch}_mps2'
            segments = _segments(samples, 'ay_mps2', y,
                                 lambda r: r.get(f'{branch}_feasible', 1) == 1)
            if not segments:
                continue
            curve = _curve(series, f'ggv:{speed:g}:{branch}', segments, 'ay_mps2', y,
                           f'{speed:g} m/s · {"Acceleration" if branch == "accel" else "Braking"}',
                           linestyle=linestyle, color=f'C{index % 10}')
            curve["speed_mps"] = speed
            topology[curve['x']['key']] = dict(
                branch=branch, slice=index, slices=len(speeds), samples=len(samples),
                complete=len(segments) == 1 and len(segments[0]) == len(samples))
            curves.append(curve)
        if curves:
            pages[f'ggv_v{speed:g}'] = _page(f'GGV · {speed:g} m/s', curves,
                                            'Lateral acceleration (m/s²)', 'Longitudinal acceleration (m/s²)')
            pages[f'ggv_v{speed:g}']['conditions'] = {'speed_mps': speed}
            overview.extend(curves)
    if overview:
        pages = {'ggv_envelope': _page('GGV envelope', overview,
                                     'Lateral acceleration (m/s²)', 'Longitudinal acceleration (m/s²)'), **pages}
    # These are extrema of accepted recorded samples, not straight-line trims.
    capabilities = []
    for speed in speeds:
        samples = [r for r in rows if r.get('speed_mps') == speed]
        accel = [r for r in samples if r.get('accel_feasible', 1) == 1
                 and _finite(r.get('ay_mps2')) and _finite(r.get('ax_accel_mps2'))]
        brake = [r for r in samples if r.get('brake_feasible', 1) == 1
                 and _finite(r.get('ay_mps2')) and _finite(r.get('ax_brake_mps2'))]
        capabilities.append(dict(speed=speed,
                                 lateral=max((abs(r['ay_mps2']) for r in accel + brake), default=None),
                                 acceleration=max((r['ax_accel_mps2'] for r in accel), default=None),
                                 braking=max((-r['ax_brake_mps2'] for r in brake), default=None)))
    curves = []
    for index, (key, label) in enumerate([('lateral', 'Lateral magnitude'),
                                         ('acceleration', 'Acceleration'), ('braking', 'Braking magnitude')]):
        segments = _segments(capabilities, 'speed', key, lambda r: True)
        if segments:
            curves.append(_curve(series, 'capability:' + key, segments, 'speed', key, label, color=f'C{index}'))
    if curves:
        pages['ggv_capability'] = _page('GGV · Sampled limits versus velocity', curves,
                                        'Velocity (m/s)', 'Acceleration (m/s²)')
    return pages, {'series': series, 'envelope_topology': topology}


def compiled_ymd(rows: list[dict]) -> dict:
    """Recover native grid coordinates and validity from a published LiteDirect CSV."""
    from common.reporting.metrics import scalar

    cells = {}
    speeds = set()
    for source in rows:
        row = {key: scalar(value) for key, value in source.items()}
        speed, beta, steering = (row.get(k) for k in ("speed", "beta_deg", "steering_deg"))
        if not all(_finite(v) for v in (speed, beta, steering)):
            continue
        residual = row.get("residual_max")
        row["accepted"] = (_finite(residual) and 0 <= residual < 1e-6
                           and _finite(row.get("ay")) and _finite(row.get("yaw_moment_Nm")))
        speeds.add(speed)
        cells[f"{speed:g}/{beta:g}/{steering:g}"] = row
    return dict(cells=cells, speeds=sorted(speeds))


def ymd(run: dict) -> tuple[dict, dict]:
    """Describe accepted native YMD grid curves using the recorded grid adjacency."""
    series: dict = {}
    pages = {}
    accepted = [row for row in run['cells'].values() if row.get('accepted') is True
                and _finite(row.get('ay')) and _finite(row.get('yaw_moment_Nm'))]

    def limits(key):
        # Match the interactive view's shared bounds across velocity slices.
        maximum = max([abs(row[key]) for row in accepted] + [1e-6]) * 1.08
        unit = 10 ** math.floor(math.log10(maximum))
        bound = math.ceil(maximum / unit) * unit
        return [-bound, bound]

    for speed in run['speeds']:
        curves = []
        for family, values, other, positions, dash, color in [
            ('beta_deg', range(-4, 5), 'steering_deg', range(-30, 31, 5), '-', '#1f77b4'),
            ('steering_deg', range(-30, 31, 5), 'beta_deg', range(-4, 5), '--', '#ff7f0e'),
        ]:
            for value in values:
                rows = []
                for position in positions:
                    coordinates = {family: value, other: position}
                    key = f"{speed:g}/{coordinates['beta_deg']:g}/{coordinates['steering_deg']:g}"
                    rows.append(run['cells'].get(key, {}))
                segments = _segments(rows, 'ay', 'yaw_moment_Nm', lambda r: r.get('accepted') is True)
                if segments:
                    label = 'Constant sideslip (β)' if family == 'beta_deg' else 'Constant steering (δ)'
                    curves.append(_curve(series, f'ymd:{speed:g}:{family}:{value}', segments,
                                         'ay', 'yaw_moment_Nm', label, linestyle=dash, color=color))
        if curves:
            pages[f'ymd_v{speed:g}'] = _page(f'Yaw moment · {speed:g} m/s', curves,
                                            'Lateral acceleration (m/s²)', 'Yaw moment (N·m)')
            pages[f'ymd_v{speed:g}'].update(xlim=limits('ay'), ylim=limits('yaw_moment_Nm'))
    return pages, {'series': series}
