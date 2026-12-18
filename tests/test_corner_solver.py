"""The flat corner solver must reproduce KinPy's QuarterCar constraints exactly."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml

from engines.kinpy import CornerKinematics, create_kinematics
from engines.kinpy.corner_solver import CornerSolver


ROOT = Path(__file__).resolve().parents[1]
VEHICLE = yaml.safe_load((ROOT / "vehicle.yml").read_text(encoding="utf-8"))


def _corner(axle: str) -> CornerKinematics:
    return CornerKinematics.from_vehicle(VEHICLE, axle)


def _quarter_car_residual(corner: CornerKinematics, x: np.ndarray, jounce: float, rack: float) -> np.ndarray:
    quarter_car = corner.quarter_car
    quarter_car.wheel_jounce = quarter_car.tire.contact_patch.initial_position[2] + jounce
    inboard = quarter_car.tie_rod.inboard_node
    inboard.position[1] = inboard.initial_position[1] + rack
    return np.asarray(quarter_car._geometry_resid_func([float(value) for value in x]), dtype=float)


@pytest.mark.parametrize("axle", ("front", "rear"))
def test_residual_matches_quarter_car(axle: str) -> None:
    corner = _corner(axle)
    rng = np.random.default_rng(3)
    for _ in range(20):
        x = rng.uniform(-0.3, 0.3, 3)
        jounce, rack = rng.uniform(-0.06, 0.06), rng.uniform(-0.03, 0.03)
        np.testing.assert_allclose(
            corner.solver.residual(x, jounce, rack),
            _quarter_car_residual(corner, x, jounce, rack),
            rtol=0.0, atol=1e-15,
        )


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
def test_solution_matches_quarter_car_fsolve(axle: str, jounce: float, rack: float) -> None:
    corner = _corner(axle)
    solved = corner.solver.solve(jounce, rack)
    reference, _ = corner.quarter_car.solve_position(jounce, rack, (0.0, 0.0, 0.0))
    quarter_car = corner.quarter_car
    np.testing.assert_allclose(solved.rotations, reference, atol=1e-9)
    np.testing.assert_allclose(solved.points[0], quarter_car.tire.contact_patch.position, atol=1e-10)
    np.testing.assert_allclose(solved.points[1], quarter_car.tire.center_node.position, atol=1e-10)
    np.testing.assert_allclose(solved.points[2], quarter_car.tire.front_node.position, atol=1e-10)
    np.testing.assert_allclose(solved.points[3], quarter_car.tie_rod.outboard_node.position, atol=1e-10)
    np.testing.assert_allclose(
        solved.lower_o, quarter_car.lower_wishbone.fore_link.outboard_node.position, atol=1e-10,
    )
    assert solved.residual_norm < 1e-12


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


def test_warm_started_nonlinear_state_matches_cold_solves() -> None:
    warm = create_kinematics(VEHICLE, mode="nonlinear")
    rng = np.random.default_rng(5)
    for _ in range(10):
        jounce = rng.uniform(-0.05, 0.05, 4)
        rack = float(rng.uniform(-0.02, 0.02))
        state = warm.at(jounce, rack)
        cold = create_kinematics(VEHICLE, mode="nonlinear").at(jounce, rack)
        np.testing.assert_allclose(state.contact_patch_offsets_m, cold.contact_patch_offsets_m, atol=1e-12)
        np.testing.assert_allclose(state.toe_rad, cold.toe_rad, atol=1e-11)
        np.testing.assert_allclose(state.contact_patch_tangents, cold.contact_patch_tangents, atol=1e-6)
