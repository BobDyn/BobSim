"""Time integration and BobLib-compatible signal comparison utilities."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.integrate import solve_ivp

from engines.dynpy.models import ModelInputs, ReducedVehicleModel, _body_to_world_rotation
from engines.dynpy.pedals import PedalInputs, PedalMap


FloatArray = NDArray[np.float64]
DriverInputs = ModelInputs | PedalInputs
ControlLaw = Callable[[float, FloatArray], DriverInputs]


@dataclass(frozen=True)
class DynamicControls:
    """## Controls With Integrated State

    Attributes
    ----------
    initial_state : FloatArray
        Initial controller state, integrated alongside the vehicle.
    inputs : callable
        Model or pedal inputs from time, vehicle state and controller state.
    derivative : callable
        Controller derivative from time, vehicle state and controller state.
    """

    initial_state: FloatArray
    inputs: Callable[[float, FloatArray, FloatArray], DriverInputs]
    derivative: Callable[[float, FloatArray, FloatArray], FloatArray]


@dataclass(frozen=True)
class TransientResult:
    time_s: FloatArray
    state: FloatArray
    state_names: tuple[str, ...]
    signals: Mapping[str, FloatArray]
    success: bool
    message: str
    damper_provenance: Mapping[str, Any] = field(default_factory=dict)


def _state_jacobian(rhs: Callable[[float, FloatArray], FloatArray], time: float, state: FloatArray) -> FloatArray:
    """## State Jacobian

    Use centered finite differences with a fresh scale for each evaluation.
    Unlike growing adaptive probes, zero-sensitivity columns stay bounded.

    Parameters
    ----------
    rhs : callable
        State derivative, including the current control law.
    time : float
        Evaluation time in seconds.
    state : FloatArray
        Finite state at which to linearize the derivative.

    Returns
    -------
    FloatArray
        Derivative with respect to each state component.
    """
    steps = np.cbrt(np.finfo(float).eps) * np.maximum(1.0, np.abs(state))
    jacobian = np.empty((state.size, state.size))
    for column, step in enumerate(steps):
        above, below = state.copy(), state.copy()
        above[column] += step
        below[column] -= step
        jacobian[:, column] = (rhs(time, above) - rhs(time, below)) / (above[column] - below[column])
    return jacobian


def simulate_transient(
    model: ReducedVehicleModel,
    *,
    initial_state: ArrayLike,
    controls: DriverInputs | ControlLaw | DynamicControls,
    time_s: ArrayLike,
    method: str = "RK45",
    rtol: float = 1e-6,
    atol: float = 1e-8,
) -> TransientResult:
    """Integrate any model in the family with a constant or callable input.

    Controls may give ``PedalInputs``. The vehicle's ``PedalMap`` resolves them
    to wheel torques at the current speed, and the result then carries
    ``acceleratorPedalCommand`` and ``brakePedalCommand``.
    """

    evaluation_times = np.asarray(time_s, dtype=float)
    if evaluation_times.ndim != 1 or evaluation_times.size < 2:
        raise ValueError("time_s must contain at least two samples.")
    if np.any(np.diff(evaluation_times) <= 0.0):
        raise ValueError("time_s must be strictly increasing.")
    initial = np.asarray(initial_state, dtype=float)
    if initial.shape != (model.state_size,):
        raise ValueError(
            f"Initial state must have shape ({model.state_size},), got {initial.shape}."
        )

    if isinstance(controls, DynamicControls):
        initial = np.concatenate((initial, controls.initial_state))

    pedal_maps: list[PedalMap] = []

    def driver_at(time: float, state: FloatArray) -> DriverInputs:
        if isinstance(controls, DynamicControls):
            return controls.inputs(time, state[:model.state_size], state[model.state_size:])
        if isinstance(controls, (ModelInputs, PedalInputs)):
            return controls
        return controls(time, state)

    def resolve(driver: DriverInputs, state: FloatArray) -> ModelInputs:
        if not isinstance(driver, PedalInputs):
            return driver
        if not pedal_maps:
            pedal_maps.append(PedalMap.from_parameters(model.parameters))
        velocity = state[model.dof:model.state_size]
        return pedal_maps[0].model_inputs(driver, float(np.hypot(velocity[0], velocity[1])))

    def input_at(time: float, state: FloatArray) -> ModelInputs:
        return resolve(driver_at(time, state), state)

    def rhs(time: float, state: FloatArray) -> FloatArray:
        derivative = model.derivative(time, state[:model.state_size], input_at(time, state))
        if isinstance(controls, DynamicControls):
            return np.concatenate((derivative, controls.derivative(
                time, state[:model.state_size], state[model.state_size:],
            )))
        return derivative

    def jacobian(time: float, state: FloatArray) -> FloatArray:
        return _state_jacobian(rhs, time, state)

    solver_options = {"jac": jacobian} if method in {"Radau", "BDF"} else {}
    solution = solve_ivp(  # type: ignore[call-overload]
        rhs,
        (float(evaluation_times[0]), float(evaluation_times[-1])),
        initial,
        t_eval=evaluation_times,
        method=method,
        rtol=rtol,
        atol=atol,
        **solver_options,
    )
    integrated_states = np.asarray(solution.y.T, dtype=float)
    states = integrated_states[:, :model.state_size]
    signals: dict[str, FloatArray] = {
        name: states[:, index] for index, name in enumerate(model.state_names)
    }
    body_acceleration = np.empty((len(solution.t), 3), dtype=float)
    steering = np.empty(len(solution.t), dtype=float)
    path_response = np.empty((len(solution.t), 3), dtype=float)
    tire_forces = np.empty((len(solution.t), 4, 2), dtype=float)
    normal_loads = np.empty((len(solution.t), 4), dtype=float)
    tire_moments = np.empty((len(solution.t), 4, 3), dtype=float)
    camber = np.empty((len(solution.t), 4), dtype=float)
    toe = np.empty((len(solution.t), 4), dtype=float)
    caster = np.empty((len(solution.t), 4), dtype=float)
    kpi = np.empty((len(solution.t), 4), dtype=float)
    mechanical_trail = np.empty((len(solution.t), 4), dtype=float)
    scrub_radius = np.empty((len(solution.t), 4), dtype=float)
    jounce = np.empty((len(solution.t), 4), dtype=float)
    jounce_speed = np.empty((len(solution.t), 4), dtype=float)
    contact_patch = np.empty((len(solution.t), 4, 3), dtype=float)
    contact_patch_tangent = np.empty((len(solution.t), 4, 3), dtype=float)
    wheel_center_offset = np.empty((len(solution.t), 4, 3), dtype=float)
    instant_link = np.empty((len(solution.t), 4, 2), dtype=float)
    pedals = np.full((len(solution.t), 2), np.nan)
    for index, (time, state) in enumerate(zip(solution.t, states)):
        driver = driver_at(float(time), integrated_states[index])
        model_inputs = resolve(driver, integrated_states[index])
        if isinstance(driver, PedalInputs):
            pedals[index] = np.clip((driver.accelerator_pedal, driver.brake_pedal), 0.0, 1.0)
        output = model.evaluate(state, model_inputs)
        velocity = state[model.dof :]
        if model.dof == 3:
            u, v, yaw_rate = velocity
        else:
            u, v, yaw_rate = velocity[0], velocity[1], velocity[5]
        body_acceleration[index] = (
            output.generalized_acceleration[0] - yaw_rate * v,
            output.generalized_acceleration[1] + yaw_rate * u,
            output.generalized_acceleration[2] if model.dof == 3 else output.generalized_acceleration[5],
        )
        path_response[index] = _path_response(model, state, output.generalized_acceleration)
        steering[index] = model_inputs.steering_rad
        heading = output.toe_rad
        body_forces = output.wheel_forces_body_n
        tire_forces[index, :, 0] = body_forces[:, 0]*np.cos(heading)+body_forces[:, 1]*np.sin(heading)
        tire_forces[index, :, 1] = -body_forces[:, 0]*np.sin(heading)+body_forces[:, 1]*np.cos(heading)
        normal_loads[index] = output.normal_loads_n
        tire_moments[index] = output.wheel_moments_tire_nm
        camber[index] = output.camber_rad
        toe[index] = output.toe_rad
        caster[index] = output.caster_rad
        kpi[index] = output.kpi_rad
        mechanical_trail[index] = output.mechanical_trail_m
        scrub_radius[index] = output.scrub_radius_m
        jounce[index] = output.jounce_m
        jounce_speed[index] = output.jounce_speed_mps
        contact_patch[index] = output.contact_patch_positions_body_m
        contact_patch_tangent[index] = output.contact_patch_tangents
        wheel_center_offset[index] = output.wheel_center_offsets_m
        instant_link[index] = output.instant_link_coefficients
    signals.update(
        {
            "pathSpeed": path_response[:, 0],
            "pathAccX": path_response[:, 1],
            "pathAccY": path_response[:, 2],
            "accX": body_acceleration[:, 0],
            "accY": body_acceleration[:, 1],
            "yawAccel": body_acceleration[:, 2],
            "roadwheelSteer": steering,
            "velX": signals["u"],
            "velY": signals["v"],
            "yawVel": signals["yaw_rate"],
            "sideslip": np.arctan2(signals["v"], np.maximum(np.abs(signals["u"]), 1e-9)),
            "roll": signals.get("roll", np.zeros(len(solution.t))),
        }
    )
    if not np.all(np.isnan(pedals)):
        signals["acceleratorPedalCommand"] = pedals[:, 0]
        signals["brakePedalCommand"] = pedals[:, 1]
    for corner_index, corner in enumerate(("FL", "FR", "RL", "RR")):
        if model.parameters.damper_curves:
            curve = model.parameters.damper_curves[corner_index]
            speed = jounce_speed[:, corner_index] / model.parameters.damper_motion_ratios[corner_index]
            low, high = curve.velocity_limits
            signals[f"damperCompressionVel{corner}"] = speed
            signals[f"damperExtrapolated{corner}"] = ((speed < low) | (speed > high)).astype(float)
        for component, label in enumerate(("Fx", "Fy")):
            signals[f"tire{label}{corner}"] = tire_forces[:, corner_index, component]
        signals[f"tireFz{corner}"] = normal_loads[:, corner_index]
        for component, label in enumerate(("Mx", "My", "Mz")):
            signals[f"tire{label}{corner}"] = tire_moments[:, corner_index, component]
        signals[f"camber{corner}"] = camber[:, corner_index]
        signals[f"toe{corner}"] = toe[:, corner_index]
        signals[f"caster{corner}"] = caster[:, corner_index]
        signals[f"kpi{corner}"] = kpi[:, corner_index]
        signals[f"mechanicalTrail{corner}"] = mechanical_trail[:, corner_index]
        signals[f"scrubRadius{corner}"] = scrub_radius[:, corner_index]
        signals[f"jounce{corner}"] = jounce[:, corner_index]
        signals[f"jounceVel{corner}"] = jounce_speed[:, corner_index]
        signals[f"contactPatchX{corner}"] = contact_patch[:, corner_index, 0]
        signals[f"contactPatchY{corner}"] = contact_patch[:, corner_index, 1]
        signals[f"contactPatchZ{corner}"] = contact_patch[:, corner_index, 2]
        signals[f"contactPatchTangentX{corner}"] = contact_patch_tangent[:, corner_index, 0]
        signals[f"contactPatchTangentY{corner}"] = contact_patch_tangent[:, corner_index, 1]
        signals[f"contactPatchTangentZ{corner}"] = contact_patch_tangent[:, corner_index, 2]
        signals[f"wheelCenterOffsetX{corner}"] = wheel_center_offset[:, corner_index, 0]
        signals[f"wheelCenterOffsetY{corner}"] = wheel_center_offset[:, corner_index, 1]
        signals[f"wheelCenterOffsetZ{corner}"] = wheel_center_offset[:, corner_index, 2]
        signals[f"instantLinkLongitudinal{corner}"] = instant_link[:, corner_index, 0]
        signals[f"instantLinkLateral{corner}"] = instant_link[:, corner_index, 1]
    return TransientResult(
        time_s=np.asarray(solution.t, dtype=float),
        state=states,
        state_names=model.state_names,
        signals=signals,
        success=bool(solution.success),
        message=str(solution.message),
        damper_provenance={
            corner: {**curve.provenance, "table": curve.table}
            for corner, curve in zip(("FL", "FR", "RL", "RR"), model.parameters.damper_curves)
        },
    )


def compare_transient_signals(
    reference_time_s: ArrayLike,
    reference_signals: Mapping[str, ArrayLike],
    candidate: TransientResult,
) -> dict[str, dict[str, float]]:
    """Compare reduced-model histories with BobLib result CSV channels."""

    reference_time = np.asarray(reference_time_s, dtype=float)
    if reference_time.ndim != 1 or reference_time.size < 2:
        raise ValueError("Reference time must contain at least two samples.")
    metrics: dict[str, dict[str, float]] = {}
    for name, raw_reference in reference_signals.items():
        if name not in candidate.signals:
            continue
        reference = np.asarray(raw_reference, dtype=float)
        if reference.shape != reference_time.shape:
            raise ValueError(f"Reference signal {name!r} does not match reference time.")
        predicted = np.interp(reference_time, candidate.time_s, candidate.signals[name])
        error = predicted - reference
        span = float(np.ptp(reference))
        rms = float(np.sqrt(np.mean(error**2)))
        metrics[name] = {
            "rmse": rms,
            "normalized_rmse": rms / max(span, 1e-12),
            "max_abs_error": float(np.max(np.abs(error))),
            "bias": float(np.mean(error)),
        }
    return metrics


def _path_response(model, state, generalized_acceleration):
    """Return horizontal speed and inertial acceleration along/across velocity."""
    pose, velocity = model._body_state(state[:model.dof], state[model.dof:])
    _, derivative = model._body_state(np.zeros(model.dof), generalized_acceleration)
    rotation = _body_to_world_rotation(pose[3:6])
    world_velocity = rotation @ velocity[:3]
    acceleration = rotation @ (derivative[:3] + np.cross(velocity[3:6], velocity[:3]))
    speed = float(np.linalg.norm(world_velocity[:2]))
    tangent = world_velocity[:2] / speed if speed > 1e-9 else np.array([np.cos(pose[5]), np.sin(pose[5])])
    return speed, np.dot(acceleration[:2], tangent), np.dot(acceleration[:2], [-tangent[1], tangent[0]])
