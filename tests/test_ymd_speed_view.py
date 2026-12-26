import numpy as np
import pytest

from app.server.ymd_view import speed_slices
from bobsim.analyses.ymd.ymd_generation import YMDResult, save_ymd_csv


def test_speed_export_retains_slices_and_breaks_invalid_grid_lines(tmp_path):
    def result(speed):
        return YMDResult(speed, np.array([0., .1]), np.array([0., .1]),
                         np.array([[0., 1.], [2., 3.]]) * speed,
                         np.array([[0., 10.], [20., 30.]]) * speed,
                         np.array([[True, True], [False, True]]))
    first, second = result(10), result(20)
    path = tmp_path / "sweep.csv"
    save_ymd_csv(first, path, speed_results=[first, second])
    view = speed_slices(path)
    assert [item["speed"] for item in view["slices"]] == [10, 20]
    assert np.genfromtxt(path, delimiter=",", names=True).size == 8
    assert view["y_extent"] == [0, 600]
    for item in view["slices"]:
        assert len(item["x"]) == 12 + 161  # carpet families plus sampled outer limits
        assert len(item["series"]) == 4
        assert sum(x is not None for x in item["x"][:12]) == 6
        assert all(len(series["values"]) == len(item["x"]) for series in item["series"])
        assert all(item["speed"] * 20 not in series["values"] for series in item["series"][:2])


def test_ymd_rejects_retired_model_selection():
    from bobsim.analyses.envelope.compiled_case import require_current
    for dof in (3, 6, 10, 14):
        with pytest.raises(ValueError, match="Archived DynPy"):
            require_current("ymd", {"generation": {"model_dof": dof}})
