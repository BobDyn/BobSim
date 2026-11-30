"""Default damper tables remain passive, symmetric, and digressive."""
from pathlib import Path

import numpy as np
import pytest
import yaml


@pytest.mark.parametrize('path', sorted((Path(__file__).parents[1] / 'common/vehicle_templates').glob('*.yml')))
def test_default_damper_curves(path):
    vehicle = yaml.safe_load(path.read_text())
    for side, limit in [('front', 850), ('rear', 1300)]:
        curve = np.asarray(vehicle[side]['actuation']['shock']['damper_table']['table'])
        speed, force = curve.T
        assert len(speed) <= 64
        assert np.all(np.diff(speed) > 0)
        assert np.all(np.diff(force) > 0)
        assert np.all(force * speed >= 0)
        np.testing.assert_allclose(curve, -curve[::-1], atol=1e-9)
        assert curve[-1].tolist() == [1, limit]
        positive = curve[speed >= 0]
        slopes = np.diff(positive[:, 1]) / np.diff(positive[:, 0])
        assert slopes[0] > 10 * slopes[-1]
        assert np.all(np.diff(slopes) <= 1e-4)
