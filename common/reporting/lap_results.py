"""Distance-based interpretation of saved line and lap outputs, without simulation."""
from __future__ import annotations

from common.reporting.recorded_curves import segments, curve, page, finite


def lap(tables: dict[str, list[dict]]) -> tuple[dict, dict]:
    """Build speed, acceleration and tracking plots with explicit reference frames.

    Notes
    -----
    Transient CSV acceleration is body-axis; QSS acceleration is path tangent /
    normal. They intentionally occupy distinct plots. Speed profiles share the
    recorded station coordinate; no measured-data alignment is inferred.
    """
    plots: dict = {}
    series: dict = {}

    def add(key, title, sources, x, y, xlabel, ylabel):
        curves = []
        for index, label in enumerate(sources):
            rows = tables.get(label, [])
            if x == 'station_m':
                unwrapped = []
                previous = None
                for row in rows:
                    value = row.get(x)
                    if finite(value) and previous is not None and value < previous:
                        unwrapped.append({})  # A station wrap is a break, not an interpolated lap segment.
                    unwrapped.append(row)
                    previous = value if finite(value) else None
                rows = unwrapped
            groups = segments(rows, x, y, lambda r: True)
            if groups:
                curves.append(curve(series, key + ':' + label, groups, x, y, label, color=f'C{index}'))
        if curves:
            plots[key] = page(title, curves, xlabel, ylabel)

    add('lap_speed', 'Speed versus distance', ['QSS lap', 'Transient lap'], 'station_m', 'speed_mps',
        'Recorded path station (m)', 'Speed (m/s)')
    add('recorded_path', 'Recorded path', ['QSS lap', 'Transient lap', 'Signals'], 'x_m', 'y_m',
        'Track X (m)', 'Track Y (m)')
    if 'recorded_path' in plots:
        plots['recorded_path']['aspect'] = 'equal'
    for key, title in [('ax_mps2', 'Longitudinal'), ('ay_mps2', 'Lateral')]:
        add('qss_' + key, f'QSS {title.lower()} acceleration · path axes', ['QSS lap'], 'station_m', key,
            'Recorded path station (m)', title + ' acceleration · path axes (m/s²)')
        add('transient_' + key, f'Transient {title.lower()} acceleration · body axes', ['Transient lap'],
            'station_m', key, 'Recorded path station (m)', title + ' acceleration · body axes (m/s²)')
    add('lateral_tracking', 'Lateral tracking error', ['Transient lap'], 'station_m', 'lateral_error_m',
        'Recorded path station (m)', 'Lateral path error (m)')
    add('heading_tracking', 'Heading tracking error', ['Transient lap'], 'station_m', 'heading_error_rad',
        'Recorded path station (m)', 'Heading error (rad)')
    add('line_curvature', 'Path curvature', ['QSS lap', 'Signals'], 'station_m', 'curvature_per_m',
        'Recorded path station (m)', 'Curvature (1/m)')
    return plots, {'series': series}
