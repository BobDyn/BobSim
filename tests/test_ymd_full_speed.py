"""Full-speed YMD coverage and sampled bounds must preserve missing solutions."""

import numpy as np

from simulations.envelope.ymd.surface import lateral_moment_limits, save_limit_surface
from simulations.envelope.ymd.ymd_generation import YMDResult, YMDSpeedSweepResult, summarize_ymd_speed_sweep


def test_surface_bounds_and_rejected_gap():
    ay = np.tile(np.arange(5.)[:, None], (1, 2))
    mz = np.tile([-10., 10.], (5, 1))
    valid = np.ones((5, 2), dtype=bool)
    valid[2] = False
    stations, low, high = lateral_moment_limits(ay, mz, valid, samples=9)
    np.testing.assert_allclose(stations, np.arange(0., 4.1, .5))
    assert np.isnan(low[3:6]).all()
    assert np.isnan(high[3:6]).all()
    np.testing.assert_allclose(low[[0, 1, 2, 6, 7, 8]], -10.)
    np.testing.assert_allclose(high[[0, 1, 2, 6, 7, 8]], 10.)


def test_empty_speed_retained_in_metrics_and_export(tmp_path):
    result = YMDResult(40., np.array([0., 1.]), np.array([0., 1.]),
                       np.zeros((2, 2)), np.ones((2, 2)), np.zeros((2, 2), dtype=bool))
    sweep = YMDSpeedSweepResult(np.array([40.]), [result])
    summary, rows = summarize_ymd_speed_sweep(sweep)
    assert summary['speed_sweep_max_speed_mps'] == 40.
    assert rows[0]['converged_fraction'] == 0.
    assert np.isnan(rows[0]['peak_lateral_accel_abs_g'])
    path = tmp_path/'surface.csv'
    save_limit_surface(sweep, path)
    assert '40.0,nan,nan,nan,nan,0' in path.read_text()
