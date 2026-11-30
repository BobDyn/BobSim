"""Serializable browser plots from the same definitions used for PDF reports."""
from __future__ import annotations

import math
import numpy as np

from common.plotting.plot_types.signal_plot import SignalPlot


def plot_data(page: dict, result: dict) -> dict:
    """Resolve processed curves, units, references and linear fits without rendering.

    Returns
    -------
    dict
        Panels containing finite recorded coordinates in displayed axis units.
        Explicitly segmented curves remain separate; no resampling is applied.
    """
    panels = []
    plotter = SignalPlot()
    for sub in page.get('subplots', [page]):
        traces = []
        for item in plotter.get_xy(result, sub):
            if not len(item['x']):
                continue
            trace = dict(label=item.get('label') or 'Data', vehicle_label=item.get('vehicle_label'),
                         x=item['x'].tolist(), y=item['y'].tolist(),
                         color=item.get('color'), dash=item.get('linestyle'),
                         markers=item.get('style') == 'scatter' or bool(item.get('marker')),
                         lines=item.get('style') != 'scatter', fit=False,
                         width=item.get('linewidth'), opacity=item.get('alpha'))
            if item.get('envelope'):
                trace['envelope'] = item['envelope']
            speed = item.get('speed_mps')
            if isinstance(speed, (float, int)) and math.isfinite(speed):
                trace['speed_mps'] = speed
            traces.append(trace)
            if item.get('fit') and len(item['x']) > 1 and np.std(item['x']) > 1e-12:
                slope, intercept = np.polyfit(item['x'], item['y'], 1)
                x = [float(min(item['x'])), float(max(item['x']))]
                traces.append(dict(trace, x=x, y=[float(slope * v + intercept) for v in x],
                                   label=f"{trace['label']} · Fit: y = {slope:.4g} x {intercept:+.4g}",
                                   markers=False, lines=True, dash='--', fit=True))
        panels.append(dict(title=sub.get('title', page.get('title', '')),
                           x_label=sub['x'].get('label', sub['x']['key']),
                           y_label=sub['y'].get('label', sub['y']['key']),
                           xscale=sub.get('xscale', page.get('xscale', 'linear')),
                           yscale=sub.get('yscale', page.get('yscale', 'linear')),
                           xlim=sub.get('xlim', page.get('xlim')), ylim=sub.get('ylim', page.get('ylim')),
                           grid=sub.get('grid', page.get('grid', True)),
                           aspect=sub.get('aspect', page.get('aspect')),
                           legend=sub.get('legend', page.get('legend', True)),
                           references=sub.get('reference') or [], traces=traces))
    for axis in ('x', 'y'):
        if page.get('share' + axis) and len(panels) > 1:
            bounds = [v for panel in panels for v in (panel[axis + 'lim'] or
                      [v for trace in panel['traces'] for v in trace[axis]])]
            if bounds:
                for panel in panels:
                    panel[axis + 'lim'] = [min(bounds), max(bounds)]
    return dict(title=page.get('title', ''), panels=panels,
                spatial=bool(panels and panels[0]['traces'] and
                             all('speed_mps' in t for t in panels[0]['traces'])))
