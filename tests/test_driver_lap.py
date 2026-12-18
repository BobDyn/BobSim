"""Regression checks for the flying lap and the swept vehicle envelope."""

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from simulations.lap.driver.clearance import evaluate, footprint
from simulations.lap.driver.study import speed_cap


def test_marker_envelopes() -> None:
    xy = np.array([[0.0, 0.0], [0.24, 0.0]])
    heading = np.tile([1.0, 0.0], (2, 1))
    hubs = np.repeat(xy[:, None], 4, axis=1)
    wheels = np.repeat(heading[:, None], 4, axis=1)
    course = SimpleNamespace(cones=np.array([[0.0, 1.0], [0.0, 1.04]]), pointers=np.array([False, True]))
    margin, nearest = footprint(course, xy, heading, hubs, wheels)
    assert nearest == 1
    np.testing.assert_allclose(margin, 0.006, atol=1e-12)
    hubs[:, 0, 1] = 0.76
    assert footprint(course, xy, heading, hubs, wheels)[0].min() < 0
    with pytest.raises(ValueError, match="discontinuous"):
        footprint(course, xy * 12, heading, hubs, wheels)


def test_speed_caps_use_measured_tracking_error(tmp_path: Path) -> None:
    path = tmp_path / "baseline.npz"
    samples = np.zeros((120, 6))
    samples[:, 0] = np.linspace(2020, 4040, 120)
    samples[60, 5] = 1.0
    np.savez(path, stats=samples, D=2020.0, cross=[0.0, 1.0], k=np.full(120, 0.1))
    x, limit = speed_cap(path)
    assert len(limit) == len(x)
    assert limit[round((samples[60, 0] - 2020) * 8)] < limit[0]
    assert limit[300 * 8] == pytest.approx(np.sqrt(15.5 / 0.1))
    _, generic = speed_cap(path, michigan_2019=False)
    assert generic[300 * 8] == pytest.approx(np.sqrt(17.0 / 0.1))


@pytest.mark.parametrize("crossings", [[0.0], [4.0, 2.0]])
def test_timing_requires_two_crossings(tmp_path: Path, crossings: list[float]) -> None:
    path = tmp_path / "lap.npz"
    np.savez(path, cross=crossings)
    with pytest.raises(ValueError, match="two consecutive"):
        evaluate(None, path, tmp_path)
