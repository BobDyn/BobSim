"""Isolated samples in exported vehicle reports."""

from types import SimpleNamespace

import matplotlib.pyplot as plt
import pytest

from bobsim.plotting.layouts.dual import DualLayout
from bobsim.plotting.layouts.quad import QuadLayout
from bobsim.plotting.layouts.single import SingleLayout
from bobsim.plotting.layouts.triple import TripleLayout


@pytest.mark.parametrize("layout", [SingleLayout, DualLayout, TripleLayout, QuadLayout])
@pytest.mark.filterwarnings("error:Attempting to set identical")
def test_single_sample_remains_visible(layout):
    plotter = SimpleNamespace(get_xy=lambda *_: [{"x": [15], "y": [1]}])
    axes = {"title": "Response", "x": {"key": "speed"}, "y": {"key": "yaw"}}
    fig = layout().render(plotter, {}, {**axes, "subplots": [axes]})
    try:
        ax = fig.axes[0]
        assert ax.lines[0].get_marker() == "o"
        assert ax.get_xlim()[0] < 15 < ax.get_xlim()[1]
    finally:
        plt.close(fig)
