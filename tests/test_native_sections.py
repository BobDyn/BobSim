"""The signed sweep accepts only complete, audited sections in deterministic order."""

import csv
import json
from pathlib import Path

import pytest

from simulations.envelope.native import sections


def sample(side, step=0.5, n=2):
    result = {"1": {}, "-1": {}}
    for i in range(n + 1):
        for direction in (1, -1):
            result[str(direction)][str(i)] = dict(
                kind="stationary", curvature=-direction, ax=direction * 10.0 + side * i / 10,
                ay=i * side * step, residual=3e-7, post=5e-8,
            )
    return result


@pytest.mark.parametrize("key,value", [
    ("kind", "feasible_only"), ("ax", float("nan")), ("ay", 1.0),
    ("post", 1e-6), ("residual", -1.0), ("curvature", 0.2),
])
def test_sections_reject_wrong_extremum_or_unverified_point(key, value):
    rows = sample(-1)
    rows["1"]["1"][key] = value
    with pytest.raises(ValueError):
        sections.validate(rows, -1, 0.5, 2)


def test_section_requires_both_branches_and_physical_order():
    rows = sample(1)
    rows["1"]["2"]["ax"] = -12.0
    with pytest.raises(ValueError, match="Reversed"):
        sections.validate(rows, 1, 0.5, 2)
    del rows["1"]["2"]
    with pytest.raises(ValueError, match="Missing drive"):
        sections.validate(rows, 1, 0.5, 2)


def test_signed_section_cache_is_independent_of_worker_order(tmp_path, monkeypatch):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        speed, side, step, n, path = cmd[-5:]
        assert kwargs["env"]["OPENBLAS_NUM_THREADS"] == "1"
        Path(path).write_text(json.dumps(sample(int(side), float(step), int(n))))

    monkeypatch.setattr(sections.subprocess, "run", run)
    args = tmp_path, tmp_path / "cache", tmp_path, [10.0, 15.0], 1.0, 5
    first = sections.solve(*args, workers=2, refresh=False)
    actual = list(csv.reader((tmp_path / "ggv.csv").read_text().splitlines()))
    assert [float(row[1]) for row in actual[1:6]] == [-1, -0.5, 0, 0.5, 1]
    assert float(actual[1][2]) != float(actual[5][2])
    assert len(actual) == 11 and len(calls) == 4
    second = sections.solve(*args, workers=1, refresh=False)
    assert second["cached_half_slices"] == 4 and len(calls) == 4
    third = sections.solve(*args, workers=1, refresh=True)
    assert len(calls) == 8
    assert first["csv_sha256"] == second["csv_sha256"] == third["csv_sha256"]
    assert first["lateral_limit_solved"] is False


def test_missing_point_prevents_publication(tmp_path, monkeypatch):
    def run(cmd, **kwargs):
        rows = sample(int(cmd[-4]))
        del rows["-1"]["1"]
        Path(cmd[-1]).write_text(json.dumps(rows))

    monkeypatch.setattr(sections.subprocess, "run", run)
    with pytest.raises(ValueError, match="Missing brake"):
        sections.solve(tmp_path, tmp_path / "cache", tmp_path, [12.0], 1.0, 5, 1, False)
    assert not (tmp_path / "ggv.csv").exists()


@pytest.mark.parametrize("direction", [1, -1])
def test_stationary_point_has_correct_curvature_at_fixed_ay(direction):
    """For ax = direction * (1 - q²), the maximum and minimum have opposite signs."""
    import numpy as np
    from scipy.sparse import csc_matrix

    from simulations.envelope.native.section_worker import audit

    class Parabola:
        gauge = 0
        n = 2
        scale = np.ones(2)

        def fun(self, y):
            return np.array([y[1] - direction * (1 - y[0] ** 2)])

        def jac(self, y):
            return csc_matrix([[2 * direction * y[0], 1.0]])

    point = np.array([0.0, direction])
    kind, curvature = audit(Parabola(), point, direction)
    assert kind == "stationary"
    assert curvature == pytest.approx(-2 * direction)
    with pytest.raises(ValueError, match="curvature"):
        audit(Parabola(), point, -direction)


@pytest.mark.parametrize("args", [
    ["ggv", "--ay-points", "11"],
    ["ggv", "--ay-max", "1", "--ay-points", "8"],
    ["ggv", "--ay-max", "nan"],
    ["ggv", "--ay-max", "12", "--allow-inner"],
    ["lap", "--ay-max", "14", "--width", "1.42"],
])
def test_section_cli_rejects_invalid_or_truncated_lap_inputs(monkeypatch, args):
    import sys
    from simulations.envelope.native import __main__ as cli

    monkeypatch.delenv("BOBSIM_VEHICLE", raising=False)
    monkeypatch.setattr(sys, "argv", ["native", args[0], "test", "--speeds", "10", "15", *args[1:]])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def test_adjacent_peak_rechecks_the_requested_direction(monkeypatch):
    import numpy as np

    monkeypatch.syspath_prepend(str(sections.WORKER.parent))
    from simulations.envelope.native import ray_retry

    solved = []

    def ray(package, speed, angle, *args, **kwargs):
        if angle == 46:
            return {"status": "verified_local_peak", "boundary": {"ay": 8.0}}
        return {"status": "unresolved_solver_limit"}

    def peak(trim, seed, radius, unit, package):
        solved.append(np.rad2deg(np.arctan2(unit[1], unit[0])))
        return {"radius": 10.0, "ay": 10 * unit[1]}

    monkeypatch.setattr(ray_retry, "ray", ray)
    monkeypatch.setattr(ray_retry, "start", lambda *args, **kwargs: (None, None, 6.0))
    monkeypatch.setattr(ray_retry, "audited_peak", peak)
    result = ray_retry.adjacent_peak(None, None, None, 10.0, 45.0, 9.5)
    assert solved == pytest.approx([45.5, 45.0])
    assert result["ay"] == pytest.approx(10 / np.sqrt(2))
    assert ray_retry.adjacent_peak(None, None, None, 10.0, 45.0, 10.1) is None
