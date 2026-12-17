"""Independent course geometry and path clearance checks."""

import json
from pathlib import Path

import numpy as np
import pytest

from simulations.lap.driver.geometry import Course
from simulations.lap.driver.line import optimize


def test_periodic_line(tmp_path: Path) -> None:
    angles = np.arange(32) * (2 * np.pi / 32)
    direction = np.column_stack((np.cos(angles), np.sin(angles)))

    def point(p):
        return {"x": p[0], "y": p[1]}

    course = tmp_path / "circle.json"
    track = {
        "closed": True,
        "schema": "bobdil.markers.v1",
        "coordinate_system": "bobsim_xy_metres",
        "guide": [point(p) for p in direction * 15],
        "markers": [{"position": point(p), "pointer": False} for radius in (12, 18) for p in direction * radius],
        "timing": [{"x": 12, "y": 0}, {"x": 18, "y": 0}],
    }
    course.write_text(json.dumps(track))
    geometry = Course(course)
    assert set(geometry.side) == {-1, 1}
    optimize(geometry, tmp_path / "line.npz")
    with np.load(tmp_path / "line.npz") as line:
        assert line["gap"].min() > 1.2
        assert str(line["course_sha256"]) == geometry.sha256
        assert np.linalg.norm(line["p"][0] - line["p"][-1]) < 0.3
    track["closed"] = False
    course.write_text(json.dumps(track))
    with pytest.raises(ValueError, match="closed"):
        Course(course)
