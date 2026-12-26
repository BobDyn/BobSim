"""Series styles shared by the report layouts."""

import numpy as np


def draw_series(ax, x, y, item, style, label, group_colors):
    """Draw isolated samples explicitly when a line would have no visible length."""
    options = {key: item[key] for key in ("marker", "alpha", "markersize", "color", "linestyle")
               if item.get(key) is not None}
    group = item.get("group")
    if item.get("match_color") and group in group_colors:
        options.setdefault("color", group_colors[group])
    scatter = item.get("style", style) == "scatter"
    if scatter:
        options.setdefault("linestyle", "none")
    if scatter or np.count_nonzero(np.isfinite(x) & np.isfinite(y)) == 1:
        options.setdefault("marker", "o")
    line, = ax.plot(x, y, linewidth=item.get("linewidth", 2), label=label, **options)
    if group is not None and not item.get("match_color"):
        group_colors.setdefault(group, line.get_color())
    return line
