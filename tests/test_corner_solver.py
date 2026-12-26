"""Verify suspension closure, analytical derivatives and warm starts."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml

from tests.reference_hardpoints import HardpointSweep
from bobsim.vehicle.corner_solver import CornerSolver


ROOT = Path(__file__).resolve().parents[1]
VEHICLE = yaml.safe_load((ROOT / "vehicle.yml").read_text(encoding="utf-8"))


def _corner(axle: str) -> HardpointSweep:
    return HardpointSweep.from_vehicle(VEHICLE, axle)


@pytest.mark.parametrize("axle", ("front", "rear"))
def test_jacobian_matches_central_differences(axle: str) -> None:
    solver = _corner(axle).solver
    rng = np.random.default_rng(4)
    step = 1e-6
    for _ in range(20):
        x = rng.uniform(-0.3, 0.3, 3)
        jounce, rack = rng.uniform(-0.06, 0.06), rng.uniform(-0.03, 0.03)
        numeric = np.column_stack([
            (solver.residual(x + step * e, jounce, rack) - solver.residual(x - step * e, jounce, rack)) / (2 * step)
            for e in np.eye(3)
        ])
        np.testing.assert_allclose(solver.jacobian(x, jounce, rack), numeric, rtol=0.0, atol=1e-9)


@pytest.mark.parametrize("axle", ("front", "rear"))
@pytest.mark.parametrize(("jounce", "rack"), ((-0.05, 0.0), (0.0, 0.02), (0.04, -0.015)))
def test_tangent_and_rates_match_solve_differences(axle: str, jounce: float, rack: float) -> None:
    solver = _corner(axle).solver
    solved = solver.solve(jounce, rack)
    step = 1e-5

    def solve(j: float, r: float) -> tuple[np.ndarray, np.ndarray]:
        result = solver.solve(j, r, solved.rotations)
        return result.points[0], result.rotations

    (cp_up, x_up), (cp_down, x_down) = solve(jounce + step, rack), solve(jounce - step, rack)
    np.testing.assert_allclose(solved.contact_patch_tangent, (cp_up - cp_down) / (2 * step), atol=1e-7)
    np.testing.assert_allclose(solved.rotation_rates[:, 0], (x_up - x_down) / (2 * step), atol=1e-6)
    (_, x_right), (_, x_left) = solve(jounce, rack + step), solve(jounce, rack - step)
    np.testing.assert_allclose(solved.rotation_rates[:, 1], (x_right - x_left) / (2 * step), atol=1e-6)
    # The contact patch tracks the requested jounce one for one.
    assert solved.contact_patch_tangent[2] == pytest.approx(1.0, abs=1e-12)


def test_predicted_warm_start_needs_one_jacobian(monkeypatch: pytest.MonkeyPatch) -> None:
    solver = _corner("front").solver
    previous = solver.solve(0.010, 0.005)
    calls = []
    evaluate = CornerSolver._evaluate

    def counted(self: CornerSolver, *args: float) -> object:
        calls.append(args)
        return evaluate(self, *args)  # type: ignore[arg-type]

    monkeypatch.setattr(CornerSolver, "_evaluate", counted)
    guess = previous.rotations + previous.rotation_rates @ (0.0001, -0.00005)
    solved = solver.solve(0.0101, 0.00495, guess)
    assert len(calls) == 1
    assert solved.residual_norm < 1e-12


def test_newton_failure_falls_back_to_trust_region(monkeypatch: pytest.MonkeyPatch) -> None:
    solver = _corner("rear").solver
    reference = solver.solve(0.02, 0.0)
    monkeypatch.setattr(CornerSolver, "_newton", lambda self, x, jounce, rack: None)
    solved = solver.solve(0.02, 0.0)
    assert solved.residual_norm < 1e-8
    np.testing.assert_allclose(solved.points, reference.points, atol=1e-9)
    np.testing.assert_allclose(solved.contact_patch_tangent, reference.contact_patch_tangent, atol=1e-6)


def test_far_guess_returns_a_closed_assembly_or_raises() -> None:
    solver = _corner("rear").solver
    solved = solver.solve(0.02, 0.0, (1.2, -1.0, 2.0))
    # A far guess can close the linkage in another assembly mode, as fsolve can.
    assert solved.residual_norm < 1e-8
    assert solved.points[0][2] == pytest.approx(solver.contact_patch_z + 0.02, abs=1e-8)


def test_rejects_nonfinite_inputs_and_bad_guess_shape() -> None:
    solver = _corner("front").solver
    with pytest.raises(ValueError, match="finite"):
        solver.solve(float("nan"))
    with pytest.raises(ValueError, match="three rotations"):
        solver.solve(0.0, 0.0, (0.0, 0.0))
