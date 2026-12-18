"""Quasi-steady constraints solved on the shared transient equations."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal, Mapping, Sequence

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares

from engines.dynpy.models import (
    ModelInputs, ModelOutput, ReducedVehicleModel, _body_to_world_rotation,
)
from engines.dynpy.parameters import G
from engines.dynpy.vector import cross


FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class QSSResult:
    """A quasi-steady operating point.

    Success requires equation and wheel-force closure within the tire slip fits.
    Workflows separately enforce load, steering and sideslip limits.
    """

    success: bool
    message: str
    residual_norm: float
    state: FloatArray
    inputs: ModelInputs
    output: ModelOutput
    unknowns: Mapping[str, float]
    speed_mps: float
    yaw_rate_radps: float
    equilibrium_converged: bool | None = None
    tire_state_valid: bool | None = None
    solver_attempts: int = 1

    @property
    def lateral_acceleration_mps2(self) -> float:
        return float(_physical_body_acceleration(self.state, self.output)[1])

    @property
    def longitudinal_acceleration_mps2(self) -> float:
        return float(_physical_body_acceleration(self.state, self.output)[0])

    @property
    def path_longitudinal_acceleration_mps2(self) -> float:
        return float(_physical_path_acceleration(self.state, self.output)[0])

    @property
    def path_lateral_acceleration_mps2(self) -> float:
        return float(_physical_path_acceleration(self.state, self.output)[1])


def _physical_path_acceleration(state: FloatArray, output: ModelOutput) -> FloatArray:
    """## Path Acceleration

    Parameters
    ----------
    state : FloatArray
        Vehicle coordinates and body-frame velocities.
    output : ModelOutput
        Evaluated accelerations at that state.

    Returns
    -------
    FloatArray
        Horizontal acceleration tangent to velocity and normal to its left.
    """
    dof = output.generalized_acceleration.size
    rotation = _body_to_world_rotation(state[3:6]) if dof >= 6 else np.eye(3)
    body_acceleration = _physical_body_acceleration(state, output)
    acceleration = rotation @ np.pad(body_acceleration, (0, 3 - len(body_acceleration)))
    velocity = rotation[:2, :2] @ state[dof:dof + 2] if dof == 3 else (rotation @ state[dof:dof + 3])[:2]
    tangent = velocity / np.linalg.norm(velocity)
    return np.array([np.dot(acceleration[:2], tangent),
                     -acceleration[0] * tangent[1] + acceleration[1] * tangent[0]])


def _physical_body_acceleration(state: FloatArray, output: ModelOutput) -> FloatArray:
    dof = output.generalized_acceleration.size
    velocity = state[dof:]
    if dof == 3:
        return output.generalized_acceleration[:2] + np.array(
            [-velocity[2] * velocity[1], velocity[2] * velocity[0]]
        )
    return output.generalized_acceleration[:3] + cross(velocity[3:6], velocity[:3])


def steady_state_residual(
    model: ReducedVehicleModel,
    state: FloatArray,
    inputs: ModelInputs,
) -> FloatArray:
    """Return all generalized accelerations constrained by QSS trim.

    At constant body-frame velocities, suspension positions, unsprung positions,
    and wheel speeds, every generalized acceleration is zero. Centripetal
    acceleration is retained by the body-frame ``omega x velocity`` term in the
    transient equations; it must not be manually added to this residual.
    """

    return model.evaluate(state, inputs).generalized_acceleration.copy()


def solve_steady_state(
    model: ReducedVehicleModel,
    *,
    speed_mps: float,
    yaw_rate_radps: float = 0.0,
    initial_beta_rad: float | None = None,
    initial_steering_rad: float | None = None,
    initial_unknowns: Mapping[str, float] | None = None,
    max_nfev: int = 400,
    tolerance: float = 1e-8,
) -> QSSResult:
    """Solve a constant-speed, constant-radius QSS operating point.

    The unknown set grows with fidelity while the constraint is unchanged:
    all generalized accelerations from the transient model are zero.
    """

    return _solve_trim(
        model,
        speed_mps=speed_mps,
        yaw_rate_radps=yaw_rate_radps,
        target_acceleration_mps2=None,
        initial_beta_rad=initial_beta_rad,
        initial_steering_rad=initial_steering_rad,
        initial_unknowns=initial_unknowns,
        max_nfev=max_nfev,
        tolerance=tolerance,
    )


def solve_acceleration_trim(
    model: ReducedVehicleModel,
    *,
    speed_mps: float,
    longitudinal_acceleration_mps2: float,
    lateral_acceleration_mps2: float,
    yaw_rate_radps: float = 0.0,
    acceleration_frame: Literal["body", "path"] = "body",
    initial_beta_rad: float | None = None,
    initial_steering_rad: float | None = None,
    initial_unknowns: Mapping[str, float] | None = None,
    max_nfev: int = 400,
    tolerance: float = 1e-8,
) -> QSSResult:
    """## Acceleration Trim

    Solve prescribed acceleration using the transient equations.

    Parameters
    ----------
    acceleration_frame : {"body", "path"}, optional
        Body axes by default. Path axes follow the velocity direction, with
        longitudinal acceleration tangent to the path and lateral to its left.
    initial_beta_rad : float, optional
        Initial sideslip. When omitted, use rear-axle rolling geometry.

    Returns
    -------
    QSSResult
        Trim state and convergence diagnostics. Speed and yaw rate describe
        level-road motion. Reported accelerations remain
        in body axes.
    """

    return _solve_trim(
        model,
        speed_mps=speed_mps,
        yaw_rate_radps=yaw_rate_radps,
        target_acceleration_mps2=(
            float(longitudinal_acceleration_mps2),
            float(lateral_acceleration_mps2),
        ),
        acceleration_frame=acceleration_frame,
        initial_beta_rad=initial_beta_rad,
        initial_steering_rad=initial_steering_rad,
        initial_unknowns=initial_unknowns,
        max_nfev=max_nfev,
        tolerance=tolerance,
    )


def _solve_trim(
    model: ReducedVehicleModel,
    *,
    speed_mps: float,
    yaw_rate_radps: float,
    target_acceleration_mps2: tuple[float, float] | None,
    initial_beta_rad: float | None,
    initial_steering_rad: float | None,
    initial_unknowns: Mapping[str, float] | None,
    max_nfev: int,
    tolerance: float,
    acceleration_frame: Literal["body", "path"] = "body",
) -> QSSResult:
    if speed_mps <= 0.0:
        raise ValueError("QSS speed must be positive.")
    if acceleration_frame not in ("body", "path"):
        raise ValueError("Acceleration frame must be 'body' or 'path'.")
    rear_x = float(np.mean(model.parameters.corner_positions[2:, 0]))
    beta_guess = (
        float(initial_beta_rad) if initial_beta_rad is not None
        else float(np.arcsin(np.clip(-rear_x * yaw_rate_radps / speed_mps, -1.0, 1.0)))
    )
    wheelbase = model.parameters.wheelbase_m
    steer_guess = (
        float(initial_steering_rad)
        if initial_steering_rad is not None
        else float(np.arctan2(wheelbase * yaw_rate_radps, speed_mps * np.cos(beta_guess)))
    )
    dynamic_pressure = 0.5 * model.parameters.rho_air_kg_m3 * speed_mps**2
    drag_force = dynamic_pressure * model.parameters.cd_area_m2
    mean_radius = float(np.mean(model.parameters.wheel_radius_m))
    torque_guess = drag_force * mean_radius

    names = ["beta_rad", "steering_rad", "total_wheel_torque_nm"]
    guess = [beta_guess, steer_guess, torque_guess]
    lower = [-0.6, -0.7, -20_000.0]
    upper = [0.6, 0.7, 20_000.0]
    if model.dof >= 6:
        names.extend(("heave_m", "roll_rad", "pitch_rad"))
        guess.extend((0.0, 0.0, 0.0))
        lower.extend((-0.20, -0.5, -0.5))
        upper.extend((0.20, 0.5, 0.5))
    if model.dof >= 10:
        names.extend(("slip_fl", "slip_fr", "slip_rl", "slip_rr"))
        guess.extend((0.0, 0.0, 0.0, 0.0))
        lower.extend((-1.0, -1.0, -1.0, -1.0))
        upper.extend((1.0, 1.0, 1.0, 1.0))
    if model.dof == 14:
        names.extend(("unsprung_z_fl_m", "unsprung_z_fr_m", "unsprung_z_rl_m", "unsprung_z_rr_m"))
        guess.extend((0.0, 0.0, 0.0, 0.0))
        lower.extend((-0.20, -0.20, -0.20, -0.20))
        upper.extend((0.20, 0.20, 0.20, 0.20))

    if initial_unknowns is not None:
        for index, name in enumerate(names):
            if name in initial_unknowns:
                guess[index] = float(initial_unknowns[name])

    kinematics = model.parameters.kinematics
    # Convert steering seeds and bounds once, then solve rack travel directly.
    guess[1] = kinematics.rack_from_steering(float(np.clip(guess[1], lower[1], upper[1])))
    try:
        rack_bounds = sorted(kinematics.rack_from_steering(angle) for angle in (lower[1], upper[1]))
    except (ValueError, RuntimeError):
        # Unreachable steering endpoints must not reject a reachable trim.
        rack_bounds = [-np.inf, np.inf]
    lower[1], upper[1] = rack_bounds
    names[1] = "rack_displacement_m"
    if model.dof < 14:
        names.extend(("load_fl_n", "load_fr_n", "load_rl_n", "load_rr_n"))
        guess.extend(model.parameters.static_wheel_loads_n)
        lower.extend((0.0,) * 4)
        upper.extend((np.inf,) * 4)
    if model.dof < 10:
        names.extend(("slip_fl", "slip_fr", "slip_rl", "slip_rr"))
        guess.extend((0.0,) * 4)
        lower.extend(tire.coefficients["KPUMIN"] for tire in model.parameters.tires)
        upper.extend(tire.coefficients["KPUMAX"] for tire in model.parameters.tires)
    if initial_unknowns is not None:
        for index in range(model.dof, len(names)):
            guess[index] = float(initial_unknowns.get(names[index], guess[index]))

    scales = _residual_scales(model)
    force_scale = model.parameters.mass_kg * G / 4.0

    def evaluate(values: FloatArray) -> tuple[FloatArray, ModelInputs, ModelOutput]:
        state, controls = _trim_state_and_inputs(
            model, values[:model.dof], speed_mps=speed_mps,
            yaw_rate_radps=yaw_rate_radps, rack_input=True,
        )
        output = model.evaluate(
            state, controls,
            normal_loads_n=values[model.dof:model.dof + 4] if model.dof < 14 else None,
            algebraic_slips=values[-4:] if model.dof < 10 else None,
        )
        return state, controls, output

    def residual(values: FloatArray) -> FloatArray:
        state, controls, output = evaluate(values)
        acceleration = output.generalized_acceleration.copy()
        if target_acceleration_mps2 is not None:
            acceleration -= _generalized_acceleration_target(
                model, state, output,
                longitudinal_mps2=target_acceleration_mps2[0],
                lateral_mps2=target_acceleration_mps2[1],
                acceleration_frame=acceleration_frame,
            )
        return np.concatenate((acceleration / scales, _algebraic_residual(model, controls, output) / force_scale))

    lower_array = np.asarray(lower, dtype=float)
    upper_array = np.asarray(upper, dtype=float)
    bounded_guess = np.clip(np.asarray(guess, dtype=float), lower_array, upper_array)
    solution = least_squares(  # type: ignore[operator]
        residual, bounded_guess, jac="2-point",
        bounds=(lower_array, upper_array),
        xtol=tolerance, ftol=tolerance, gtol=tolerance,
        max_nfev=max_nfev, x_scale="jac",
    )
    state, inputs, output = evaluate(solution.x)
    physical_residual = output.generalized_acceleration.copy()
    if target_acceleration_mps2 is not None:
        physical_residual -= _generalized_acceleration_target(
            model, state, output,
            longitudinal_mps2=target_acceleration_mps2[0],
            lateral_mps2=target_acceleration_mps2[1],
            acceleration_frame=acceleration_frame,
        )
    steering = float(np.mean(kinematics.at(np.zeros(4), float(solution.x[1])).toe_rad[:2]))
    inputs = replace(inputs, steering_rad=steering)
    tire_error = _tire_state_error(model, inputs, output)
    return QSSResult(
        success=bool(solution.success and np.linalg.norm(solution.fun) <= 1e-5
                     and abs(steering) <= 0.7 + 1e-8 and not tire_error),
        message=f"{solution.message} {tire_error}".strip(),
        residual_norm=float(np.linalg.norm(physical_residual)),
        state=state, inputs=inputs, output=output,
        unknowns={**{name: float(value) for name, value in zip(names, solution.x)}, "steering_rad": steering},
        speed_mps=float(speed_mps), yaw_rate_radps=float(yaw_rate_radps),
    )


def _algebraic_residual(model: ReducedVehicleModel, inputs: ModelInputs, output: ModelOutput) -> FloatArray:
    """## Algebraic Closure

    Parameters
    ----------
    model : ReducedVehicleModel
        Shared transient force model.
    inputs : ModelInputs
        Applied wheel torques.
    output : ModelOutput
        Evaluation at trial loads and slips.

    Returns
    -------
    NDArray
        Corner load and massless wheel force residuals, in newtons.
    """
    return model.algebraic_residual(inputs, output)


def solve_moment_state(
    model: ReducedVehicleModel,
    *,
    speed_mps: float,
    beta_rad: float,
    steering_rad: float,
    yaw_rate_radps: float = 0.0,
    initial_unknowns: Mapping[str, float] | None = None,
    max_nfev: int = 300,
    tolerance: float = 1e-8,
    neutral_cache: dict[tuple, QSSResult] | None = None,
) -> QSSResult:
    """Solve a moment state with bounded, independent starting points.

    Parameters
    ----------
    model : ReducedVehicleModel
        Shared vehicle equations; no fit limits are relaxed during retries.
    speed_mps, beta_rad, steering_rad, yaw_rate_radps : float
        Imposed operating condition.
    initial_unknowns : Mapping or None
        Optional continuation seed. Rejected states also try a cold seed and
        a solved neutral state at the same speed and prescribed yaw rate.
    max_nfev : int
        Evaluation limit per solve.
    tolerance : float
        Initial optimizer tolerance; retries use at most 1e-8.
    neutral_cache : dict or None
        Optional sweep-local cache for identical cold neutral retries. Discard
        when vehicle parameters change. Cached retries do not count as solves.

    Returns
    -------
    QSSResult
        First admissible solution, or best rejected attempt. ``solver_attempts``
        includes the neutral seed solve (at most four equation solves).
    """
    def attempt(beta: float, steer: float, seed: Mapping[str, float] | None, tol: float) -> QSSResult:
        return _solve_moment_state_once(
            model, speed_mps=speed_mps, beta_rad=beta, steering_rad=steer,
            yaw_rate_radps=yaw_rate_radps, max_nfev=max_nfev, initial_unknowns=seed, tolerance=tol,
        )

    result = attempt(beta_rad, steering_rad, initial_unknowns, tolerance)
    if result.success:
        return result
    candidates = [result]
    attempts = 1
    tighter = min(tolerance, 1e-8)
    if initial_unknowns is not None or tolerance > tighter:
        result = attempt(beta_rad, steering_rad, None, tighter)
        candidates.append(result)
        attempts += 1
        if result.success:
            return replace(result, solver_attempts=attempts)
    if beta_rad != 0.0 or steering_rad != 0.0:
        key = (id(model), speed_mps, yaw_rate_radps, max_nfev, tighter)
        neutral = neutral_cache.get(key) if neutral_cache is not None else None
        if neutral is None:
            neutral = attempt(0.0, 0.0, None, tighter)
            attempts += 1
            if neutral_cache is not None:
                neutral_cache[key] = neutral
        if neutral.success:
            result = attempt(beta_rad, steering_rad, neutral.unknowns, tighter)
            candidates.append(result)
            attempts += 1
            if result.success:
                return replace(result, solver_attempts=attempts)
    best = max(candidates, key=lambda item: (bool(item.equilibrium_converged),
                                            bool(item.tire_state_valid), -item.residual_norm))
    return replace(best, solver_attempts=attempts)


def _solve_moment_state_once(
    model: ReducedVehicleModel,
    *,
    speed_mps: float,
    beta_rad: float,
    steering_rad: float,
    yaw_rate_radps: float = 0.0,
    initial_unknowns: Mapping[str, float] | None = None,
    max_nfev: int = 300,
    tolerance: float = 1e-8,
) -> QSSResult:
    """Solve vertical/longitudinal QSS while leaving lateral force and yaw moment free.

    This is the operating condition needed by a yaw-moment diagram: sideslip
    and steer are imposed, heave/roll/pitch and the rotating/unsprung states are
    equilibrated, and lateral acceleration plus yaw moment are outputs.
    """

    if speed_mps <= 0.0:
        raise ValueError("Moment-state speed must be positive.")
    dynamic_pressure = 0.5 * model.parameters.rho_air_kg_m3 * speed_mps**2
    drag_force = dynamic_pressure * model.parameters.cd_area_m2
    torque_guess = drag_force * float(np.mean(model.parameters.wheel_radius_m))
    names = ["total_wheel_torque_nm"]
    guess = [torque_guess]
    lower = [-20_000.0]
    upper = [20_000.0]
    if model.dof >= 6:
        names.extend(("heave_m", "roll_rad", "pitch_rad"))
        guess.extend((0.0, 0.0, 0.0))
        lower.extend((-0.20, -0.5, -0.5))
        upper.extend((0.20, 0.5, 0.5))
    if model.dof >= 10:
        names.extend(("slip_fl", "slip_fr", "slip_rl", "slip_rr"))
        guess.extend((0.0, 0.0, 0.0, 0.0))
        lower.extend((-1.0, -1.0, -1.0, -1.0))
        upper.extend((1.0, 1.0, 1.0, 1.0))
    if model.dof == 14:
        names.extend(("unsprung_z_fl_m", "unsprung_z_fr_m", "unsprung_z_rl_m", "unsprung_z_rr_m"))
        guess.extend((0.0, 0.0, 0.0, 0.0))
        lower.extend((-0.20, -0.20, -0.20, -0.20))
        upper.extend((0.20, 0.20, 0.20, 0.20))

    if initial_unknowns is not None:
        for index, name in enumerate(names):
            if name in initial_unknowns:
                guess[index] = float(initial_unknowns[name])

    def build(values: FloatArray) -> tuple[FloatArray, ModelInputs]:
        full_values = np.empty(model.dof, dtype=float)
        full_values[:3] = (beta_rad, steering_rad, values[0])
        full_values[3:] = values[1:]
        return _trim_state_and_inputs(
            model,
            full_values,
            speed_mps=speed_mps,
            yaw_rate_radps=yaw_rate_radps,
        )

    indices = _moment_state_residual_indices(model)
    scales = _residual_scales(model)[indices]

    def moment_residual(state: FloatArray, output: ModelOutput) -> FloatArray:
        acceleration = output.generalized_acceleration.copy()
        if model.dof >= 6:
            rotation = _body_to_world_rotation(state[3:6])
            acceleration[:3] = rotation @ acceleration[:3]
            acceleration[3:6] = rotation @ acceleration[3:6]
        return acceleration[indices]

    def residual(values: FloatArray) -> FloatArray:
        state, controls = build(values)
        return moment_residual(state, model.evaluate(state, controls)) / scales

    solution = least_squares(  # type: ignore[operator]
        residual,
        np.asarray(guess, dtype=float),
        bounds=(np.asarray(lower), np.asarray(upper)),
        xtol=tolerance,
        ftol=tolerance,
        gtol=tolerance,
        max_nfev=max_nfev,
        x_scale="jac",
    )
    state, inputs = build(solution.x)
    output = model.evaluate(state, inputs)
    physical_residual = moment_residual(state, output)
    tire_error = _tire_state_error(model, inputs, output)
    result = QSSResult(
        success=bool(solution.success and np.linalg.norm(solution.fun) <= 1e-5
                     and not tire_error),
        equilibrium_converged=bool(solution.success and np.linalg.norm(solution.fun) <= 1e-5),
        tire_state_valid=not bool(tire_error),
        message=f"{solution.message} {tire_error}".strip(),
        residual_norm=float(np.linalg.norm(physical_residual)),
        state=state,
        inputs=inputs,
        output=output,
        unknowns={
            "beta_rad": float(beta_rad),
            "steering_rad": float(steering_rad),
            **{name: float(value) for name, value in zip(names, solution.x)},
        },
        speed_mps=float(speed_mps),
        yaw_rate_radps=float(yaw_rate_radps),
    )

    return result


def _trim_state_and_inputs(
    model: ReducedVehicleModel,
    values: FloatArray,
    *,
    speed_mps: float,
    yaw_rate_radps: float,
    rack_input: bool = False,
) -> tuple[FloatArray, ModelInputs]:
    cursor = 0
    beta, steering, total_torque = values[cursor : cursor + 3]
    cursor += 3
    rack = float(steering) if rack_input else None
    if rack_input:
        steering = (float(np.mean(model.parameters.kinematics.at(np.zeros(4), float(steering)).toe_rad[:2]))
                    if model.dof >= 10 else 0.0)
    state = model.initial_state(speed_mps)
    coordinates = state[: model.dof]
    velocities = state[model.dof :]
    velocities[0] = speed_mps * np.cos(beta)
    velocities[1] = speed_mps * np.sin(beta)
    if model.dof == 3:
        velocities[2] = yaw_rate_radps
    else:
        velocities[5] = yaw_rate_radps

    if model.dof >= 6:
        coordinates[2:5] = values[cursor : cursor + 3]
        cursor += 3
        rotation = _body_to_world_rotation(coordinates[3:6])
        # QSS holds world height and Euler roll/pitch fixed. Body-frame rates
        # must include the solved attitude when describing level-road motion.
        velocities[:3] = rotation.T @ np.array(
            [speed_mps * np.cos(beta), speed_mps * np.sin(beta), 0.0]
        )
        velocities[3:6] = rotation.T @ np.array([0.0, 0.0, yaw_rate_radps])

    if model.dof >= 10:
        slips = np.asarray(values[cursor : cursor + 4], dtype=float)
        cursor += 4
        positions = model.parameters.corner_positions
        body_velocity = velocities[:3]
        body_omega = velocities[3:6]
        corner_velocity = body_velocity + cross(body_omega, positions
        )
        steering_angles = np.array([steering, steering, 0.0, 0.0])
        longitudinal_speed = (
            corner_velocity[:, 0] * np.cos(steering_angles)
            + corner_velocity[:, 1] * np.sin(steering_angles)
        )
        wheel_speed = longitudinal_speed * (1.0 + slips) / np.asarray(
            model.parameters.wheel_radius_m
        )
        if model.dof == 10:
            velocities[6:10] = wheel_speed
        else:
            velocities[10:14] = wheel_speed

    if model.dof == 14:
        coordinates[6:10] = values[cursor : cursor + 4]

    front_fraction = (
        model.parameters.drive_distribution_front
        if total_torque >= 0.0
        else model.parameters.brake_distribution_front
    )
    torques = total_torque * np.array(
        [front_fraction / 2.0, front_fraction / 2.0, (1.0 - front_fraction) / 2.0, (1.0 - front_fraction) / 2.0]
    )
    return state, ModelInputs(
        steering_rad=float(steering),
        rack_displacement_m=rack,
        wheel_torques_nm=(
            float(torques[0]),
            float(torques[1]),
            float(torques[2]),
            float(torques[3]),
        ),
    )


def _residual_scales(model: ReducedVehicleModel) -> FloatArray:
    if model.dof == 3:
        return np.array([G, G, 10.0])
    scales = [G, G, G, 10.0, 10.0, 10.0]
    if model.dof == 10:
        scales.extend((500.0, 500.0, 500.0, 500.0))
    elif model.dof == 14:
        scales.extend((G, G, G, G, 500.0, 500.0, 500.0, 500.0))
    return np.asarray(scales, dtype=float)


def _generalized_acceleration_target(
    model: ReducedVehicleModel,
    state: FloatArray,
    output: ModelOutput,
    *,
    longitudinal_mps2: float,
    lateral_mps2: float,
    acceleration_frame: Literal["body", "path"] = "body",
) -> FloatArray:
    velocity = state[model.dof :]
    rotation = (
        _body_to_world_rotation(state[3:6]) if model.dof >= 6 else np.eye(3)
    )
    body_velocity = velocity[:3].copy()
    omega = velocity[3:6] if model.dof >= 6 else np.array([0.0, 0.0, velocity[2]])
    if model.dof == 3:
        body_velocity[2] = 0.0
    if acceleration_frame == "path":
        world_velocity = rotation @ body_velocity
        beta = np.arctan2(world_velocity[1], world_velocity[0])
        physical = rotation.T @ np.array([
            longitudinal_mps2 * np.cos(beta) - lateral_mps2 * np.sin(beta),
            longitudinal_mps2 * np.sin(beta) + lateral_mps2 * np.cos(beta),
            0.0,
        ])
    else:
        # Body x/y acceleration with zero world vertical acceleration.
        vertical = -(rotation[2, 0] * longitudinal_mps2
                     + rotation[2, 1] * lateral_mps2) / rotation[2, 2]
        physical = np.array([longitudinal_mps2, lateral_mps2, vertical])
    linear_target = physical - cross(omega, body_velocity)
    target = np.zeros(model.dof, dtype=float)
    target[:2 if model.dof == 3 else 3] = linear_target[:2 if model.dof == 3 else 3]
    if model.dof >= 10:
        # With fixed yaw rate and wheel headings, rolling speed changes with
        # body-frame velocity components. Centripetal acceleration rotates the
        # wheel frame without accelerating wheel spin.
        steering = output.toe_rad
        wheel_longitudinal_acceleration = (
            target[0] * np.cos(steering)
            + target[1] * np.sin(steering)
        )
        if acceleration_frame == "path":
            corner_velocity = body_velocity + cross(omega, output.contact_patch_positions_body_m)
            longitudinal_speed = (corner_velocity[:, 0] * np.cos(steering)
                                  + corner_velocity[:, 1] * np.sin(steering))
            # Hold the fitted slip ratio fixed as rolling speed changes.
            wheel_longitudinal_acceleration *= 1.0 + output.slip_ratios * np.where(
                np.abs(longitudinal_speed) > 1.0, np.sign(longitudinal_speed), 0.,
            )
        wheel_acceleration = wheel_longitudinal_acceleration / np.asarray(
            model.parameters.wheel_radius_m
        )
        if model.dof == 10:
            target[6:10] = wheel_acceleration
        else:
            target[10:14] = wheel_acceleration
    return target


def _moment_state_residual_indices(model: ReducedVehicleModel) -> FloatArray:
    if model.dof == 3:
        return np.array([0], dtype=int)
    indices = [0, 2, 3, 4]
    if model.dof == 10:
        indices.extend((6, 7, 8, 9))
    elif model.dof == 14:
        indices.extend((6, 7, 8, 9, 10, 11, 12, 13))
    return np.asarray(indices, dtype=int)


def _wheel_force_balance_valid(
    model: ReducedVehicleModel, inputs: ModelInputs, output: ModelOutput,
) -> bool:
    if model.dof >= 10:
        return True
    headings = output.toe_rad
    forces = output.wheel_forces_body_n
    actual = forces[:, 0]*np.cos(headings)+forces[:, 1]*np.sin(headings)
    requested = (
        np.asarray(inputs.wheel_torques_nm) + output.wheel_moments_tire_nm[:, 1]
    ) / np.asarray(model.parameters.wheel_radius_m)
    return bool(np.allclose(actual, requested, rtol=2e-3, atol=1.0))


def _algebraic_slip_slopes(model: ReducedVehicleModel, output: ModelOutput) -> FloatArray:
    """## Longitudinal Slip Stability

    Parameters
    ----------
    model : ReducedVehicleModel
        Front and rear tire fits.
    output : ModelOutput
        Corner loads, slip angles, slips and camber.

    Returns
    -------
    NDArray
        Longitudinal force slopes in newtons per unit slip, ordered FL to RR.
    """
    slopes = np.empty(4)
    for axle, tire in enumerate((model.parameters.front_tire, model.parameters.rear_tire)):
        corners = slice(2 * axle, 2 * axle + 2)
        fx = tire.forces(
            output.normal_loads_n[corners, None], output.slip_angles_rad[corners, None],
            output.slip_ratios[corners, None] + np.array([-1e-5, 1e-5]),
            output.camber_rad[corners, None],
        )[0]
        slopes[corners] = (fx[:, 1] - fx[:, 0]) / 2e-5
    return slopes



def _algebraic_slip_slopes_batch(model: ReducedVehicleModel, outputs: Sequence[ModelOutput]) -> FloatArray:
    """Row-wise ``_algebraic_slip_slopes`` for many outputs in one tire call per axle."""
    loads = np.array([output.normal_loads_n for output in outputs])
    alphas = np.array([output.slip_angles_rad for output in outputs])
    slips = np.array([output.slip_ratios for output in outputs])
    cambers = np.array([output.camber_rad for output in outputs])
    slopes = np.empty((len(outputs), 4))
    for axle, tire in enumerate((model.parameters.front_tire, model.parameters.rear_tire)):
        corners = slice(2 * axle, 2 * axle + 2)
        fx = tire.forces(
            loads[:, corners, None], alphas[:, corners, None],
            slips[:, corners, None] + np.array([-1e-5, 1e-5]), cambers[:, corners, None],
        )[0]
        slopes[:, corners] = (fx[..., 1] - fx[..., 0]) / 2e-5
    return slopes

def _tire_state_error(
    model: ReducedVehicleModel, inputs: ModelInputs, output: ModelOutput,
) -> str:
    outside = [
        corner for corner, tire, alpha, slip in zip(
            ("FL", "FR", "RL", "RR"), model.parameters.tires,
            output.slip_angles_rad, output.slip_ratios,
        ) if not bool(tire.slip_in_fit_range(alpha, slip))
    ]
    if outside:
        return f"Outside tire slip fit at {', '.join(outside)}."
    if model.dof < 10 and np.any(_algebraic_slip_slopes(model, output) < -1e-4):
        return "Massless wheel equilibrium lies on a falling tire-force branch."
    if not _wheel_force_balance_valid(model, inputs, output):
        return "Wheel force does not balance applied torque and rolling moment."
    return ""
