"""The signed sweep accepts only complete, audited sections in deterministic order."""

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from bobsim.interfaces.equations import sections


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

    from bobsim.interfaces.equations.section_worker import audit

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
    from bobsim.interfaces.equations import __main__ as cli

    monkeypatch.delenv("BOBSIM_VEHICLE", raising=False)
    monkeypatch.setattr(sys, "argv", ["native", args[0], "test", "--speeds", "10", "15", *args[1:]])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


@pytest.mark.parametrize("anchor", [46, 60, 30])
def test_adjacent_peak_rechecks_the_requested_direction(monkeypatch, anchor):
    """The only ray with a verified peak can be far away. It must still lead back to the requested one."""
    monkeypatch.syspath_prepend(str(sections.WORKER.parent))
    from bobsim.interfaces.equations import ray_retry

    solved = []

    def ray(package, speed, angle, *args, **kwargs):
        if angle == anchor:
            return {"status": "verified_local_peak", "boundary": {"ay": 8.0}}
        return {"status": "unresolved_solver_limit"}

    def peak(trim, seed, radius, unit, package):
        solved.append(np.rad2deg(np.arctan2(unit[1], unit[0])))
        return {"radius": 10.0, "ay": 10 * unit[1]}

    monkeypatch.setattr(ray_retry, "ray", ray)
    monkeypatch.setattr(ray_retry, "start", lambda *args, **kwargs: (None, None, 6.0))
    monkeypatch.setattr(ray_retry, "audited_peak", peak)
    result = ray_retry.adjacent_peak(None, None, None, 10.0, 45.0, 9.5)
    assert solved[-1] == pytest.approx(45.0)
    assert max(abs(np.diff([anchor, *solved]))) <= 1, "walk back in small steps"
    assert result["ay"] == pytest.approx(10 / np.sqrt(2))
    assert ray_retry.adjacent_peak(None, None, None, 10.0, 45.0, 10.1) is None


class CoastingCar:
    """A car that coasts at 3.4 m/s², where Newton cannot step from drive to brake, and slides at 24."""

    def __init__(self, brake_works=True):
        self.brake_works = brake_works
        self.mode = "clean"
        self.radius = 3.4

    def frozen_checkpoint(self):
        assert self.mode == "clean"
        return self.radius

    def restore_frozen(self, radius):
        self.mode, self.radius = "clean", radius

    def residual(self, state):
        assert self.mode == "clean"

    def solve(self, trim, guess, ax, ay, package):
        assert self.mode == "clean", "restore the last equilibrium before each solve"
        radius = np.hypot(ax, ay)
        braking = guess[-3] < 0 and self.brake_works
        accepted = braking and 3.7 < radius < 24 and radius - self.radius <= 4
        self.mode, self.radius = ("clean", radius) if accepted else ("failed", None)
        state = np.r_[guess[:-3], -radius / 30, guess[-2:]]
        return self, state, {"accepted": accepted}

    def peak(self, trim, seed, radius, unit, package):
        assert (self.ax, self.ay) == pytest.approx(tuple(radius * unit))
        assert seed[-3] == pytest.approx(-radius / 30)
        if radius < 23.6:
            raise RuntimeError("Too far from the peak")
        return {"radius": 24.0}


@pytest.mark.parametrize("angle,works,expected", [(180.0, True, 24.0), (170.0, True, 24.0),
                                                  (180.0, False, None), (0.0, True, None)])
def test_deceleration_continues_past_the_coasting_point(monkeypatch, angle, works, expected):
    """A ray that stops between drive and brake must reach the audited peak, or stay unresolved."""
    monkeypatch.syspath_prepend(str(sections.WORKER.parent))
    from bobsim.interfaces.equations import ray_retry

    car = CoastingCar(works)
    seed = np.r_[np.zeros(4), 0.026, 0.0, 0.0]
    unit = ray_retry.direction(angle)
    monkeypatch.setattr(ray_retry, "start", lambda *args: (car, seed, 3.4 * unit[0]))
    monkeypatch.setattr(ray_retry, "solve_with_modes", car.solve)
    monkeypatch.setattr(ray_retry, "audited_peak", car.peak)
    result = dict(speed=35.0, angle=angle, best_feasible=dict(ay=3.4 * unit[1], controls=[0.026, 0.0, 0.0]))
    boundary = ray_retry.coast_through(car, 3.4, None, result)
    assert (boundary and boundary["radius"]) == expected
    assert ray_retry.coast_through(car, 3.4, None, dict(speed=35.0, angle=angle)) is None


@pytest.mark.parametrize("stalls,expected", [(0, 9.42), (1, 9.42), (2, 9.42), (3, None)])
def test_sliding_peak_tries_another_first_step_after_a_stall(monkeypatch, stalls, expected):
    """A Newton stall on roundoff must not lose a peak that another first step can verify."""
    monkeypatch.syspath_prepend(str(sections.WORKER.parent))
    from bobsim.interfaces.equations import ray_retry

    class Car:
        locked = False
        checkpoints = 0

        def frozen_checkpoint(self):
            return "best feasible"

        def restore_frozen(self, checkpoint):
            self.checkpoints += checkpoint == "best feasible"

    car = Car()
    steps = []

    def slip_peak(trim, seed, radius, unit, package, *, first, gauge):
        assert gauge == 41
        steps.append(first)
        assert car.checkpoints == len(steps), "each try starts from the same equilibrium"
        if len(steps) <= stalls:
            raise RuntimeError("Boundary Newton line search failed")
        return {"radius": 9.42}

    def no_section(*args):
        raise RuntimeError("Only the sliding search can solve this ray")

    unit = ray_retry.direction(315.0)
    monkeypatch.setattr(ray_retry, "start", lambda *args: (car, np.zeros(7), 9.4 * unit[0]))
    monkeypatch.setattr(ray_retry, "slip_peak", slip_peak)
    monkeypatch.setattr(ray_retry, "RayEquations", no_section)
    result = dict(speed=6.0, angle=315.0, best_feasible=dict(ay=9.4 * unit[1]))
    if expected:
        assert ray_retry.continue_peak(car, None, None, result)["radius"] == expected
        assert len(set(steps)) == stalls + 1
    else:
        with pytest.raises(RuntimeError, match="Only the sliding search"):
            ray_retry.continue_peak(car, None, None, result)


@pytest.mark.parametrize("neighbor_locked", [True, False])
def test_traction_limit_is_found_with_the_driven_wheel_speed(monkeypatch, neighbor_locked):
    """At a drive-force peak the pedal is stationary too, so it cannot be the coordinate."""
    monkeypatch.syspath_prepend(str(sections.WORKER.parent))
    from bobsim.interfaces.equations import ray_retry

    peak_wheel, peak_radius = 1.02, 6.66

    class Car:
        locked = True

        def frozen_checkpoint(self):
            return None

        def restore_frozen(self, checkpoint):
            pass

    car = Car()
    car.s = car

    class Equations:
        """Acceleration and pedal both have their maximum at one speed of the driven wheel."""

        def __init__(self, trim, seed, radius, unit):
            self.n = len(seed) + 1
            self.scale = np.ones(self.n)
            self.center = np.r_[seed, radius]
            self.gauge = self.n - 4

        def section(self, y, target):
            if self.gauge != 29:
                raise RuntimeError("Singular coordinate")
            y = y.copy()
            y[29] = target
            y[-1] = peak_radius - 5 * (target - peak_wheel) ** 2
            y[self.n - 4] = 0.55 - (target - peak_wheel) ** 2
            return y, 1

    def solve(trim, state, ax, ay, package):
        other = Car()
        other.locked = neighbor_locked
        return other, state, {"accepted": True, "ax": ax}

    seed = np.zeros(60)
    seed[29] = peak_wheel - 0.002
    monkeypatch.setattr(ray_retry, "start", lambda *args: (car, seed, peak_radius - 2e-5))
    monkeypatch.setattr(ray_retry, "RayEquations", Equations)
    monkeypatch.setattr(ray_retry, "solve_with_modes", solve)
    monkeypatch.setattr(ray_retry, "audited_peak", None)
    result = dict(speed=10.0, angle=0.0, best_feasible=dict(ay=0.0))
    peak = ray_retry.continue_peak(car, None, None, result)
    if neighbor_locked:
        assert peak["radius"] == pytest.approx(peak_radius, abs=1e-9)
    else:
        assert peak is None, "a peak in another clutch mode is not this car's limit"


@pytest.mark.parametrize("pedal,kind", [(0.6, "stationary"), (1.0, "pedal")])
def test_drive_sections_start_from_the_limit_that_applies(monkeypatch, pedal, kind):
    """Without grip for full pedal, the drive limit is a fold. One lost branch restarts from an earlier point."""
    monkeypatch.syspath_prepend(str(sections.WORKER.parent))
    monkeypatch.syspath_prepend(str(sections.WORKER.parents[3] / "external/BobLib/Tools/native"))
    from bobsim.interfaces.equations import section_worker as worker

    curves = []

    class System:
        def frozen_checkpoint(self):
            return None

        def restore_frozen(self, checkpoint):
            pass

    class Trim:
        s, locked = System(), True

        def solve(self, state, ax, ay):
            return self, dict(accepted=True, residual_max=0.0, controls=[pedal, 0, 0], state=[], outputs={})

    class Curve:
        def __init__(self, trim, seed, ax, ay, active=False):
            self.trim, self.ay, self.active = trim, ay, active
            self.checkpoint, self.history, self.n, self.post = None, [], len(seed) + 1, 0.0
            self.drive = ax > 0
            curves.append(self)

        def take(self, ay):
            if self.drive and len(curves) == 1 and abs(ay) > 1:
                raise ValueError("Line search failed")
            self.history = [(ay, np.zeros(self.n))]
            return np.r_[np.zeros(self.n - 1), 6.0 if self.drive else -7.0], 1

    def ray(package, speed, angle, *args, **kwargs):
        if angle not in (0.0, 180.0):
            return dict(status="unresolved_solver_limit", boundary=None)
        point = dict(ax=6.0 if angle == 0 else -7.0, ay=0.0)
        if angle == 0 and pedal < 1:
            return dict(status="unresolved_solver_limit", boundary=None, best_feasible=point)
        return dict(status="verified_local_peak", boundary=point)

    def start(system, speed, result, package, **kwargs):
        ax = result["boundary"]["ax"]
        return Trim(), np.r_[np.zeros(49), pedal if ax > 0 else -0.3, 0, 0], ax

    monkeypatch.setattr(worker, "load_system", lambda *args: System())
    monkeypatch.setattr(worker, "Curve", Curve)
    monkeypatch.setattr(worker, "ray", ray)
    monkeypatch.setattr(worker, "start", start)
    monkeypatch.setattr(worker, "audit", lambda eq, p, direction: ("stationary", -float(direction)))
    rows = worker.sweep(None, 15.0, 1, 0.5, 4)
    assert curves[0].active is (kind == "pedal")
    assert sorted(rows[1]) == sorted(rows[-1]) == [0, 1, 2, 3, 4]
    assert [rows[1][k]["kind"] for k in range(3)] == [kind] * 3
    assert rows[1][4]["kind"] == "stationary", "the restart after the lost branch is always a fold"
