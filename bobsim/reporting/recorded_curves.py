"""Shared plot primitives for recorded samples, preserving missing-data breaks."""
from __future__ import annotations

import math


def finite(value):
    """Return whether a recorded coordinate is a finite number."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def segments(rows, x, y, valid):
    """Keep missing or rejected samples as breaks, including isolated points."""
    groups, current = [], []
    for row in rows:
        if valid(row) and finite(row.get(x)) and finite(row.get(y)):
            current.append(row)
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def curve(series, key, groups, x, y, label, *, linestyle='-', color=None):
    """Store segmented coordinates; the plotter must not bridge missing rows."""
    grouped = {f'{label} · {i + 1}': rows for i, rows in enumerate(groups)}
    series[key + ':x'] = {name: [r[x] for r in rows] for name, rows in grouped.items()}
    series[key + ':y'] = {name: [r[y] for r in rows] for name, rows in grouped.items()}
    return dict(x={'key': key + ':x'}, y={'key': key + ':y'}, label=label,
                group_labels=False, linestyle=linestyle, color=color, markersize=3, marker='.', style='line')


def page(title, curves, xlabel, ylabel):
    """Describe a shared single-panel plot with explicit axis labels."""
    first, *overlays = curves
    return dict(first, title=title, layout='single', type='signal', overlay=overlays,
                x={**first['x'], 'label': xlabel}, y={**first['y'], 'label': ylabel})
