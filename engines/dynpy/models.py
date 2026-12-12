"""Nested reduced-order vehicle models.

Read this file in two parts:

1. :class:`VehicleDynamicsSystem` owns the force-assembly pipeline shared by every
   fidelity (contact-patch velocity, tires, aero, Newton-Euler equations).
2. The four concrete classes near the bottom explicitly declare their state
   vectors and the equations released at that fidelity::

       VehicleModel3DOF   planar body motion
         -> VehicleModel6DOF   + heave, roll, pitch, suspension
           -> VehicleModel10DOF  + four rotating wheels
             -> VehicleModel14DOF  + four unsprung vertical masses

The inheritance is intentional: each higher-fidelity model adds physics to the
previous one instead of duplicating a second force implementation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import ClassVar, Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import least_squares

from engines.dynpy.parameters import G, ReducedVehicleParameters
from engines.dynpy.vector import cross
from engines.kinpy import VehicleKinematicState


FloatArray = NDArray[np.float64]
DOFModel = Literal[3, 6, 10, 14]


@dataclass(frozen=True)
class ModelInputs:
    """Driver and road inputs, ordered FL, FR, RL, RR where applicable.

    Parameters
    ----------
    steering_rad : float
        Mean front-wheel heading at nominal ride height, in radians. KinPy
        converts it to rack travel before solving the current corner poses.
    wheel_torques_nm : tuple[float, float, float, float]
        Applied wheel torques in newton meters.
    road_heights_m : tuple[float, float, float, float]
        Road heights in meters.
    road_vertical_speeds_mps : tuple[float, float, float, float]
        Road vertical speeds in meters per second.
    rack_displacement_m : float or None
        Explicit front rack displacement in meters. Overrides steering_rad.
    """

    steering_rad: float = 0.0
    wheel_torques_nm: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    road_heights_m: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    road_vertical_speeds_mps: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    rack_displacement_m: float | None = None


@dataclass(frozen=True)
class ModelOutput:
    """One evaluation of a reduced-order vehicle model."""
    derivative: FloatArray
    generalized_acceleration: FloatArray
    body_force_n: FloatArray
    body_moment_nm: FloatArray
    wheel_forces_body_n: FloatArray
    wheel_moments_tire_nm: FloatArray
    wheel_moments_body_nm: FloatArray
    normal_loads_n: FloatArray
    slip_angles_rad: FloatArray
    slip_ratios: FloatArray
    suspension_forces_n: FloatArray
    geometric_vertical_forces_n: FloatArray
    algebraic_load_transfer_n: FloatArray
    jounce_m: FloatArray
    jounce_speed_mps: FloatArray
    contact_patch_positions_body_m: FloatArray
    contact_patch_tangents: FloatArray
    wheel_center_offsets_m: FloatArray
    camber_rad: FloatArray
    toe_rad: FloatArray
    caster_rad: FloatArray
    kpi_rad: FloatArray
    mechanical_trail_m: FloatArray
    scrub_radius_m: FloatArray
    instant_link_coefficients: FloatArray


@dataclass(frozen=True)
class VerticalForceState:
    """Corner vertical state passed into the dynamic instant-link closure."""

    normal_loads_n: FloatArray
    suspension_forces_n: FloatArray
    unsprung_acceleration_mps2: FloatArray
    jounce_m: FloatArray
    jounce_speed_mps: FloatArray
    aero_wrench: tuple[FloatArray, FloatArray] | None = None


@dataclass
class VehicleDynamicsSystem(ABC):
    """Dynamic system shared by transient integration and QSS constraint solvers."""

    parameters: ReducedVehicleParameters
    dof: ClassVar[DOFModel]
    coordinate_names: ClassVar[tuple[str, ...]]
    velocity_names: ClassVar[tuple[str, ...]]
    added_physics: ClassVar[str]
    _force_path_iterations: ClassVar[int] = 1
    _last_output: ModelOutput | None = field(default=None, init=False, repr=False)

    @property
    def state_size(self) -> int:
        return 2 * self.dof

    @property
    def state_names(self) -> tuple[str, ...]:
        return self.coordinate_names + self.velocity_names

    def initial_state(self, speed_mps: float = 0.0) -> FloatArray:
        state = np.zeros(self.state_size, dtype=float)
        velocity = state[self.dof :]
        velocity[0] = float(speed_mps)
        self._initialize_added_velocities(velocity, speed_mps)
        return state

    def _initialize_added_velocities(
        self,
        velocities: FloatArray,
        speed_mps: float,
    ) -> None:
        """Initialize fidelity-specific rates; planar/body models add none."""

    def derivative(self, time_s: float, state: ArrayLike, inputs: ModelInputs) -> FloatArray:
        del time_s
        return self.evaluate(state, inputs).derivative

    def evaluate(
        self, state: ArrayLike, inputs: ModelInputs = ModelInputs(), *,
        normal_loads_n: ArrayLike | None = None,
        algebraic_slips: ArrayLike | None = None,
    ) -> ModelOutput:
        """## Vehicle Force Evaluation

        Parameters
        ----------
        state : ArrayLike
            Generalized coordinates and velocities.
        inputs : ModelInputs
            Driver and road inputs.
        normal_loads_n : ArrayLike or None
            Trial corner loads for simultaneous QSS closure in 3/6/10 DOF.
        algebraic_slips : ArrayLike or None
            Trial wheel slips for simultaneous torque balance in 3/6 DOF.

        Returns
        -------
        ModelOutput
            Forces and accelerations. Supplied trial loads and slips require
            external load and wheel torque balance constraints.

        Raises
        ------
        RuntimeError
            Internal tire and load constraints cannot be closed.
        """
        x = np.asarray(state, dtype=float)
        if x.shape != (self.state_size,):
            raise ValueError(
                f"{self.dof}DOF state must have shape ({self.state_size},), got {x.shape}."
            )
        if not np.all(np.isfinite(x)):
            raise ValueError("Vehicle state contains non-finite values.")

        coordinates = x[: self.dof]
        velocities = x[self.dof :]
        body_coordinates, body_velocities = self._body_state(coordinates, velocities)
        rotation = _body_to_world_rotation(body_coordinates[3:6])
        vertical = self._vertical_forces(
            coordinates,
            velocities,
            body_coordinates,
            body_velocities,
            rotation,
            inputs,
        )
        evaluator = self.parameters.kinematics
        rack = inputs.rack_displacement_m
        if rack is None:
            rack = evaluator.rack_from_steering(inputs.steering_rad)
        kinematics = evaluator.at(vertical.jounce_m, rack)
        corner_positions = (
            self.parameters.corner_positions + kinematics.contact_patch_offsets_m
        )
        rigid_corner_velocities = body_velocities[:3] + cross(
            body_velocities[3:6],
            corner_positions,
        )
        articulation_velocities = (
            kinematics.contact_patch_tangents * vertical.jounce_speed_mps[:, None]
        )
        corner_velocities = rigid_corner_velocities + articulation_velocities

        steering = kinematics.toe_rad
        cos_delta = np.cos(steering)
        sin_delta = np.sin(steering)
        wheel_longitudinal_speed = (
            corner_velocities[:, 0] * cos_delta + corner_velocities[:, 1] * sin_delta
        )
        wheel_lateral_speed = (
            -corner_velocities[:, 0] * sin_delta + corner_velocities[:, 1] * cos_delta
        )
        slip_angles = -np.arctan2(
            wheel_lateral_speed,
            np.maximum(np.abs(wheel_longitudinal_speed), 0.25),
        )

        normal_loads = np.maximum(vertical.normal_loads_n, 0.0)
        suspension_forces = vertical.suspension_forces_n
        unsprung_accel = vertical.unsprung_acceleration_mps2
        wheel_speeds = self._wheel_speeds(velocities, wheel_longitudinal_speed)
        radii = np.asarray(self.parameters.wheel_radius_m, dtype=float)
        slip_denominator = np.maximum(np.abs(wheel_longitudinal_speed), 1.0)
        slip_ratios = (radii * wheel_speeds - wheel_longitudinal_speed) / slip_denominator

        if normal_loads_n is not None:
            normal_loads = np.asarray(normal_loads_n, dtype=float)
            if (self.dof == 14 or normal_loads.shape != (4,)
                    or not np.all(np.isfinite(normal_loads)) or np.any(normal_loads < 0.0)):
                raise ValueError("Trial loads require four nonnegative finite values in 3/6/10 DOF.")
        if algebraic_slips is not None:
            slip_ratios = np.asarray(algebraic_slips, dtype=float)
            if self.dof >= 10 or slip_ratios.shape != (4,) or not np.all(np.isfinite(slip_ratios)):
                raise ValueError("Trial slips require four finite values in 3/6 DOF.")

        # Tire force and algebraic corner load depend on each other in 3/6/10 DOF.
        for _iteration in range(self._force_path_iterations if normal_loads_n is None else 0):
            fx_tire, fy_tire, slip_ratios, tire_moments = self._tire_wrench(
                normal_loads,
                slip_angles,
                slip_ratios,
                kinematics.camber_rad,
                inputs,
                wheel_longitudinal_speed,
                prescribed_slip=algebraic_slips is not None,
            )
            wheel_moments_body = np.column_stack((
                tire_moments[:, 0]*cos_delta-tire_moments[:, 1]*sin_delta,
                tire_moments[:, 0]*sin_delta+tire_moments[:, 1]*cos_delta,
                tire_moments[:, 2],
            ))
            fx_body = fx_tire * cos_delta - fy_tire * sin_delta
            fy_body = fx_tire * sin_delta + fy_tire * cos_delta
            geometric_vertical = self._geometric_vertical_forces(
                fx_body,
                fy_body,
                kinematics,
            )
            algebraic_load_transfer = self._algebraic_load_transfer(
                fx_body,
                fy_body,
                wheel_moments_body,
                corner_positions,
                suspension_forces,
            )
            closed_loads = np.maximum(
                self._closed_normal_loads(
                    normal_loads,
                    suspension_forces,
                    geometric_vertical,
                    algebraic_load_transfer,
                ),
                0.0,
            )
            if np.allclose(closed_loads, normal_loads, rtol=1e-9, atol=1e-9):
                normal_loads = closed_loads
                break
            normal_loads = closed_loads

        # Recompute the wrench before checking both load and wheel torque closure.
        fx_tire, fy_tire, slip_ratios, tire_moments = self._tire_wrench(
            normal_loads,
            slip_angles,
            slip_ratios,
            kinematics.camber_rad,
            inputs,
            wheel_longitudinal_speed,
            prescribed_slip=algebraic_slips is not None,
        )
        wheel_moments_body = np.column_stack((
            tire_moments[:, 0]*cos_delta-tire_moments[:, 1]*sin_delta,
            tire_moments[:, 0]*sin_delta+tire_moments[:, 1]*cos_delta,
            tire_moments[:, 2],
        ))
        fx_body = fx_tire * cos_delta - fy_tire * sin_delta
        fy_body = fx_tire * sin_delta + fy_tire * cos_delta
        geometric_vertical = self._geometric_vertical_forces(
            fx_body,
            fy_body,
            kinematics,
        )
        algebraic_load_transfer = self._algebraic_load_transfer(
            fx_body,
            fy_body,
            wheel_moments_body,
            corner_positions,
            suspension_forces,
        )
        unsprung_accel = self._unsprung_acceleration_with_geometry(
            unsprung_accel,
            geometric_vertical,
        )
        wheel_forces_body = np.column_stack((fx_body, fy_body, normal_loads))
        body_wheel_forces = self._forces_transmitted_to_body(
            wheel_forces_body,
            suspension_forces,
            geometric_vertical,
        )

        body_mass, body_inertia = self._body_mass_properties()
        gravity_body = self._gravity_force_body(rotation, body_mass)
        aero_force, aero_moment = (
            vertical.aero_wrench if vertical.aero_wrench is not None
            else self._aero_load(body_velocities, body_coordinates)
        )
        body_force = np.sum(body_wheel_forces, axis=0) + gravity_body + aero_force
        body_moment = (
            np.sum(cross(corner_positions, body_wheel_forces) + wheel_moments_body, axis=0)
            + aero_moment
            + self._gravity_moment_body(rotation)
        )

        if self.dof >= 10:
            # Subtract the moment accelerating wheel spin from the chassis balance.
            spin_torque = self._wheel_angular_acceleration(fx_tire, inputs, tire_moments[:, 1]) * np.asarray(
                self.parameters.wheel_inertia_kg_m2
            )
            spin_axes = np.column_stack((-sin_delta, cos_delta, np.zeros(4)))
            body_moment -= np.sum(spin_torque[:, None] * spin_axes, axis=0)

        omega = body_velocities[3:6]
        body_linear_accel = (
            body_force / self._body_translational_masses(body_mass)
            - cross(omega, body_velocities[:3])
        )
        body_angular_accel = np.linalg.solve(
            body_inertia,
            body_moment - cross(omega, body_inertia @ omega),
        )
        body_accel = np.concatenate((body_linear_accel, body_angular_accel))

        generalized_acceleration = self._generalized_acceleration(
            body_accel,
            velocities,
            wheel_speeds,
            fx_tire,
            tire_moments[:, 1],
            unsprung_accel,
            inputs,
        )
        coordinate_derivative = self._coordinate_derivative(
            coordinates,
            velocities,
            body_coordinates,
            body_velocities,
            rotation,
        )
        derivative = np.concatenate((coordinate_derivative, generalized_acceleration))
        output = ModelOutput(
            derivative=derivative,
            generalized_acceleration=generalized_acceleration,
            body_force_n=body_force,
            body_moment_nm=body_moment,
            wheel_forces_body_n=wheel_forces_body,
            wheel_moments_tire_nm=tire_moments,
            wheel_moments_body_nm=wheel_moments_body,
            normal_loads_n=normal_loads,
            slip_angles_rad=slip_angles,
            slip_ratios=slip_ratios,
            suspension_forces_n=suspension_forces,
            geometric_vertical_forces_n=geometric_vertical,
            algebraic_load_transfer_n=algebraic_load_transfer,
            jounce_m=kinematics.jounce_m,
            jounce_speed_mps=vertical.jounce_speed_mps,
            contact_patch_positions_body_m=corner_positions,
            contact_patch_tangents=kinematics.contact_patch_tangents,
            wheel_center_offsets_m=kinematics.wheel_center_offsets_m,
            camber_rad=kinematics.camber_rad,
            toe_rad=kinematics.toe_rad,
            caster_rad=kinematics.caster_rad,
            kpi_rad=kinematics.kpi_rad,
            mechanical_trail_m=kinematics.mechanical_trail_m,
            scrub_radius_m=kinematics.scrub_radius_m,
            instant_link_coefficients=kinematics.instant_links.coefficient_matrix,
        )
        if normal_loads_n is None and self.dof < 14:
            residual = self.algebraic_residual(inputs, output)
            if algebraic_slips is not None:
                residual = residual[:4]
            force_scale = self.parameters.mass_kg * G / 4.0
            if not np.all(np.isfinite(residual)) or np.linalg.norm(residual) / force_scale > 1e-8:
                output = self._solve_algebraic_forces(x, inputs, output, algebraic_slips)
        self._last_output = output
        return output

    def evaluate_batch(
        self, states: ArrayLike, inputs: Sequence[ModelInputs], *,
        normal_loads_n: ArrayLike | None = None,
        algebraic_slips: ArrayLike | None = None,
    ) -> list[ModelOutput]:
        """## Batched Force Evaluation

        Evaluate many independent points, such as the columns of a
        finite-difference Jacobian, in one call. Fidelities that vectorize a
        case override this; the rest evaluate each point in turn.

        Parameters
        ----------
        states : ArrayLike
            One state per row, shape ``(n, state_size)``.
        inputs : Sequence[ModelInputs]
            One input set per row.
        normal_loads_n, algebraic_slips : ArrayLike or None
            Trial loads and slips per row, shape ``(n, 4)``, as in ``evaluate``.

        Returns
        -------
        list[ModelOutput]
            ``[evaluate(state, inputs, ...) for each row]``, to rounding.

        Raises
        ------
        ValueError, RuntimeError
            Any row that ``evaluate`` would reject.
        """
        x = np.asarray(states, dtype=float)
        if x.ndim != 2 or len(inputs) != len(x):
            raise ValueError("Batched states need shape (n, state_size) and one ModelInputs per row.")
        loads = None if normal_loads_n is None else np.asarray(normal_loads_n, dtype=float)
        slips = None if algebraic_slips is None else np.asarray(algebraic_slips, dtype=float)
        return [
            self.evaluate(
                state, row_inputs,
                normal_loads_n=None if loads is None else loads[row],
                algebraic_slips=None if slips is None else slips[row],
            )
            for row, (state, row_inputs) in enumerate(zip(x, inputs, strict=True))
        ]

    def algebraic_residual(self, inputs: ModelInputs, output: ModelOutput) -> FloatArray:
        """## Algebraic Force Balance

        Parameters
        ----------
        inputs : ModelInputs
            Applied wheel torques.
        output : ModelOutput
            Evaluated corner loads and tire wrench.

        Returns
        -------
        FloatArray
            Upright load and massless-wheel torque residuals, in newtons.
        """
        residuals: list[float] = []
        if self.dof < 14:
            loads = self._closed_normal_loads(
                output.normal_loads_n, output.suspension_forces_n,
                output.geometric_vertical_forces_n, output.algebraic_load_transfer_n,
            )
            residuals.extend(output.normal_loads_n - np.maximum(loads, 0.0))
        if self.dof < 10:
            headings = output.toe_rad
            forces = output.wheel_forces_body_n
            fx = forces[:, 0] * np.cos(headings) + forces[:, 1] * np.sin(headings)
            demand = (np.asarray(inputs.wheel_torques_nm) + output.wheel_moments_tire_nm[:, 1]) / np.asarray(
                self.parameters.wheel_radius_m
            )
            residuals.extend(fx - demand)
        return np.asarray(residuals, dtype=float)

    def _solve_algebraic_forces(
        self, state: FloatArray, inputs: ModelInputs, initial: ModelOutput,
        prescribed_slips: ArrayLike | None,
    ) -> ModelOutput:
        """## Coupled Tire and Load Closure

        Parameters
        ----------
        state : FloatArray
            Fixed vehicle state.
        inputs : ModelInputs
            Applied controls and road inputs.
        initial : ModelOutput
            Candidate from the fast load iteration.
        prescribed_slips : ArrayLike or None
            External slip constraints, if supplied.

        Returns
        -------
        ModelOutput
            Wrench satisfying the algebraic constraints.

        Raises
        ------
        RuntimeError
            No consistent load and tire-force solution was found.
        """
        scale = self.parameters.mass_kg * G / 4.0
        solve_slips = self.dof < 10 and prescribed_slips is None
        guess = initial.normal_loads_n / scale
        lower, upper = np.zeros(4), np.full(4, np.inf)
        if solve_slips:
            # Start at rolling slip to avoid retaining the saturated iteration's branch.
            guess = np.r_[guess, np.zeros(4)]
            lower = np.r_[lower, [tire.coefficients["KPUMIN"] for tire in self.parameters.tires]]
            upper = np.r_[upper, [tire.coefficients["KPUMAX"] for tire in self.parameters.tires]]

        def evaluate(values: FloatArray, *, invert_slips: bool = False) -> ModelOutput:
            return self.evaluate(
                state, inputs, normal_loads_n=values[:4] * scale,
                algebraic_slips=values[4:] if solve_slips and not invert_slips else prescribed_slips,
            )

        def residual(values: FloatArray) -> FloatArray:
            balance = self.algebraic_residual(inputs, evaluate(values))
            return (balance if solve_slips else balance[:4]) / scale

        solution = least_squares(
            residual, guess, bounds=(lower, upper), max_nfev=100,
            ftol=1e-11, xtol=1e-11, gtol=1e-11,
        )
        output = evaluate(solution.x, invert_slips=True)
        balance = self.algebraic_residual(inputs, output)
        if not solve_slips:
            balance = balance[:4]
        if not solution.success or not np.all(np.isfinite(balance)) or np.linalg.norm(balance) / scale > 1e-8:
            detail = (" The requested wheel torques may exceed the massless-wheel model's capacity."
                      if solve_slips else "")
            raise RuntimeError(f"{self.dof} DOF algebraic tire/load balance did not converge.{detail}")
        return output

    @abstractmethod
    def _body_state(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
    ) -> tuple[FloatArray, FloatArray]:
        """Project this model's state into 6DOF body coordinates and rates."""

    def _wheel_speeds(
        self,
        velocities: FloatArray,
        wheel_longitudinal_speed: FloatArray,
    ) -> FloatArray:
        """Return rolling speeds when wheel rotation is not an independent DOF."""

        del velocities
        return wheel_longitudinal_speed / np.asarray(self.parameters.wheel_radius_m)

    def _tire_wrench(
        self,
        normal_loads: FloatArray,
        slip_angles: FloatArray,
        slip_ratios: FloatArray,
        camber_rad: FloatArray,
        inputs: ModelInputs,
        wheel_speed_mps: FloatArray | None = None,
        *, prescribed_slip: bool = False,
    ) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray]:
        """## Tire Wrench

        Evaluate the same MF5.2 curves for every model fidelity.

        Parameters
        ----------
        normal_loads : NDArray
            Corner loads in newtons, ordered FL, FR, RL, RR.
        slip_angles : NDArray
            Wheel-frame slip angles in radians.
        slip_ratios : NDArray
            Slips from wheel rotation for 10 and 14 DOF.
        camber_rad : NDArray
            Corner inclination angles in radians.
        inputs : ModelInputs
            Applied wheel torques for the algebraic 3 and 6 DOF wheels.

        wheel_speed_mps : NDArray or None
            Wheel-frame longitudinal speeds for rolling resistance. Defaults to zero.
        prescribed_slip : bool
            Evaluate supplied massless-wheel slips for external torque closure.

        Returns
        -------
        tuple[NDArray, NDArray, NDArray, NDArray]
            Longitudinal forces, lateral forces, evaluated slips and wheel-frame moments.
        """
        fx, fy = np.empty(4), np.empty(4)
        moments = np.empty((4, 3))
        slip_ratios = slip_ratios.copy()
        speed = np.zeros(4) if wheel_speed_mps is None else wheel_speed_mps
        torques = np.asarray(inputs.wheel_torques_nm)
        radii = np.asarray(self.parameters.wheel_radius_m)
        for axle, tire in enumerate((self.parameters.front_tire, self.parameters.rear_tire)):
            corners = slice(2 * axle, 2 * axle + 2)
            if self.dof < 10:
                my_zero = tire.rolling_moment(normal_loads[corners], 0.0, speed[corners])
                my_slope = tire.rolling_moment(normal_loads[corners], 1.0, speed[corners]) - my_zero
                lever = radii[corners] - my_slope
                if np.any(lever <= 0):
                    raise ValueError("Tire rolling moment gives a nonpositive wheel torque lever.")
                if not prescribed_slip:
                    requested_fx = (torques[corners] + my_zero) / lever
                    slip_ratios[corners] = tire.slip_for_force(
                        normal_loads[corners], slip_angles[corners], camber_rad[corners], requested_fx,
                    )
            fx[corners], fy[corners], mx, my, mz = tire.evaluate(
                normal_loads[corners], slip_angles[corners], slip_ratios[corners], camber_rad[corners], speed[corners],
            )
            moments[corners] = np.column_stack((mx, my, mz))
        return fx, fy, slip_ratios, moments

    def _geometric_vertical_forces(
        self,
        fx_body: FloatArray,
        fy_body: FloatArray,
        kinematics: VehicleKinematicState,
    ) -> FloatArray:
        """Return instant-link jacking forces; the planar model has none."""

        del fx_body, fy_body, kinematics
        return np.zeros(4)

    def _closed_normal_loads(
        self,
        normal_loads: FloatArray,
        suspension_forces: FloatArray,
        geometric_vertical: FloatArray,
        algebraic_load_transfer: FloatArray,
    ) -> FloatArray:
        """Close an algebraic upright force balance when the fidelity has one."""

        del suspension_forces, geometric_vertical, algebraic_load_transfer
        return normal_loads

    def _algebraic_load_transfer(
        self,
        fx_body: FloatArray,
        fy_body: FloatArray,
        tire_moments_body: FloatArray,
        corner_positions: FloatArray,
        suspension_forces: FloatArray,
    ) -> FloatArray:
        """Return planar pitch/roll load transfer when suspension DOFs are absent."""

        del fx_body, fy_body, tire_moments_body, corner_positions, suspension_forces
        return np.zeros(4)

    def _unsprung_acceleration_with_geometry(
        self,
        unsprung_accel: FloatArray,
        geometric_vertical: FloatArray,
    ) -> FloatArray:
        """Apply instant-link reaction to explicit unsprung vertical states."""

        del geometric_vertical
        return unsprung_accel

    @abstractmethod
    def _vertical_forces(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
        inputs: ModelInputs,
    ) -> VerticalForceState:
        """Return tire loads, suspension loads, unsprung acceleration, and jounce."""

    def _suspension_kinematics(
        self,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
    ) -> tuple[FloatArray, FloatArray]:
        """Return corner vertical displacement and speed from rigid-body pose."""

        corner_positions = self.parameters.corner_positions
        rotated_positions = (rotation @ corner_positions.T).T
        corner_world_z = body_coordinates[2] + rotated_positions[:, 2]
        nominal_corner_z = corner_positions[:, 2]
        corner_vertical_displacement = corner_world_z - nominal_corner_z
        corner_velocity_body = body_velocities[:3] + cross(
            body_velocities[3:6],
            corner_positions,
        )
        corner_vertical_speed = (rotation @ corner_velocity_body.T).T[:, 2]
        return corner_vertical_displacement, corner_vertical_speed

    def _suspension_force_from_compression(
        self,
        compression: FloatArray,
        compression_speed: FloatArray,
        spring_preload: FloatArray,
    ) -> FloatArray:
        """Apply linearized springs, nonlinear shaft damping, and anti-roll coupling."""

        spring_rates = np.asarray(self.parameters.suspension_stiffness_n_per_m)
        if self.parameters.damper_curves:
            # v_shock = v_wheel / MR and F_wheel = F_shock / MR preserve power.
            damper_force = np.array([
                curve.force(float(speed) / ratio) / ratio
                for curve, speed, ratio in zip(
                    self.parameters.damper_curves, compression_speed,
                    self.parameters.damper_motion_ratios, strict=True,
                )
            ])
        else:
            # Compatibility with explicitly constructed reduced parameter sets.
            damper_force = np.asarray(self.parameters.suspension_damping_n_s_per_m) * compression_speed
        suspension_forces = (
            spring_preload + spring_rates * compression + damper_force
        )
        suspension_forces += self._antiroll_forces(compression)
        return suspension_forces

    def _body_mass_properties(self) -> tuple[float, FloatArray]:
        """Use total vehicle properties until unsprung masses become independent."""

        return self.parameters.mass_kg, self.parameters.inertia

    def _gravity_moment_body(self, rotation: FloatArray) -> FloatArray:
        """Gravity acts at the origin when the body carries the whole car."""

        del rotation
        return np.zeros(3)

    def _body_translational_masses(self, body_mass: float) -> FloatArray:
        """Effective masses for body-frame x/y/z translation."""
        return np.full(3, body_mass, dtype=float)

    def _gravity_force_body(
        self,
        rotation: FloatArray,
        body_mass: float,
    ) -> FloatArray:
        """Gravity projected into the body equations."""
        return rotation.T @ np.array([0.0, 0.0, -body_mass * G])

    def _forces_transmitted_to_body(
        self,
        wheel_forces_body: FloatArray,
        suspension_forces: FloatArray,
        geometric_vertical: FloatArray,
    ) -> FloatArray:
        """Without unsprung DOFs, contact-patch forces act directly on the body."""

        del suspension_forces, geometric_vertical
        return wheel_forces_body.copy()

    def _antiroll_forces(self, compression: FloatArray) -> FloatArray:
        forces = np.zeros(4, dtype=float)
        tracks = (self.parameters.track_front_m, self.parameters.track_rear_m)
        for axle, (left, right) in enumerate(((0, 1), (2, 3))):
            track = tracks[axle]
            stiffness = self.parameters.antiroll_stiffness_nm_per_rad[axle]
            delta_force = stiffness * (compression[left] - compression[right]) / track**2
            forces[left] += delta_force
            forces[right] -= delta_force
        return forces

    def _aero_load(
        self, body_velocities: FloatArray, body_coordinates: FloatArray | None = None,
    ) -> tuple[FloatArray, FloatArray]:
        """## Aero Wrench

        Parameters
        ----------
        body_velocities : FloatArray
            Body linear and angular velocity. Air is stationary in the world frame.
        body_coordinates : FloatArray, optional
            Chassis position and attitude relative to the nominal pose.

        Returns
        -------
        tuple[FloatArray, FloatArray]
            Body-frame force and moment about the CG from the current ride heights.
        """
        aero = self.parameters.aero
        if aero is None:
            return np.zeros(3), np.zeros(3)
        pose = np.zeros(6) if body_coordinates is None else body_coordinates
        heights = aero.ride_heights(float(pose[2]), _body_to_world_rotation(pose[3:6]))
        return aero.wrench(heights, body_velocities[:3], self.parameters.rho_air_kg_m3)

    @abstractmethod
    def _generalized_acceleration(
        self,
        body_accel: FloatArray,
        velocities: FloatArray,
        wheel_speeds: FloatArray,
        fx_tire: FloatArray,
        my_tire: FloatArray,
        unsprung_accel: FloatArray,
        inputs: ModelInputs,
    ) -> FloatArray:
        """Pack body, wheel, and unsprung accelerations in model state order."""

    def _wheel_angular_acceleration(
        self,
        fx_tire: FloatArray,
        inputs: ModelInputs,
        my_tire: FloatArray,
    ) -> FloatArray:
        """Apply J*omega_dot = drive torque + My - Fx*radius."""

        wheel_torque = np.asarray(inputs.wheel_torques_nm, dtype=float)
        wheel_radius = np.asarray(self.parameters.wheel_radius_m)
        wheel_inertia = np.asarray(self.parameters.wheel_inertia_kg_m2)
        return (wheel_torque + my_tire - fx_tire * wheel_radius) / wheel_inertia

    @abstractmethod
    def _coordinate_derivative(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
    ) -> FloatArray:
        """Map body-frame velocities into generalized-coordinate rates."""

    def _six_dof_coordinate_derivative(
        self,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
    ) -> FloatArray:
        """Return world translation and Euler-angle rates for the rigid body."""

        body_coordinate_rate = np.empty(6, dtype=float)
        body_coordinate_rate[:3] = rotation @ body_velocities[:3]
        body_coordinate_rate[3:6] = _euler_rates(
            body_coordinates[3],
            body_coordinates[4],
            body_velocities[3:6],
        )
        return body_coordinate_rate


class VehicleModel3DOF(VehicleDynamicsSystem):
    """Planar body model: longitudinal, lateral, and yaw motion.

    State order::

        q     = [x, y, yaw]
        qdot* = [u, v, yaw_rate]  # body-frame u/v

    Vertical loads are algebraic: static weight, the full aerodynamic wrench,
    and quasi-static longitudinal/lateral load transfer.
    Wheel torque is converted directly to a friction-limited longitudinal force.
    """

    dof: ClassVar[DOFModel] = 3
    coordinate_names: ClassVar[tuple[str, ...]] = ("x", "y", "yaw")
    velocity_names: ClassVar[tuple[str, ...]] = ("u", "v", "yaw_rate")
    added_physics: ClassVar[str] = "planar longitudinal, lateral, and yaw motion"
    _force_path_iterations: ClassVar[int] = 30

    def _body_state(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
    ) -> tuple[FloatArray, FloatArray]:
        body_coordinates = np.array(
            [coordinates[0], coordinates[1], 0.0, 0.0, 0.0, coordinates[2]],
            dtype=float,
        )
        body_velocities = np.array(
            [velocities[0], velocities[1], 0.0, 0.0, 0.0, velocities[2]],
            dtype=float,
        )
        return body_coordinates, body_velocities

    def evaluate_batch(
        self, states: ArrayLike, inputs: Sequence[ModelInputs], *,
        normal_loads_n: ArrayLike | None = None,
        algebraic_slips: ArrayLike | None = None,
    ) -> list[ModelOutput]:
        """## Batched Planar QSS Evaluation

        Vectorizes the QSS case, where trial loads and slips are both given and
        no inner load or slip iteration runs. Every other case, and the 6DOF
        and higher subclasses, evaluate row by row. See the base method.
        """
        if self.dof != 3 or normal_loads_n is None or algebraic_slips is None:
            return VehicleDynamicsSystem.evaluate_batch(
                self, states, inputs, normal_loads_n=normal_loads_n, algebraic_slips=algebraic_slips,
            )
        return self._evaluate_planar_qss_batch(
            np.asarray(states, dtype=float), inputs,
            np.asarray(normal_loads_n, dtype=float), np.asarray(algebraic_slips, dtype=float),
        )

    def _evaluate_planar_qss_batch(
        self, x: FloatArray, inputs: Sequence[ModelInputs], loads: FloatArray, slips: FloatArray,
    ) -> list[ModelOutput]:
        """Row-for-row vectorization of ``evaluate`` with trial loads and slips.

        Each step mirrors the scalar path and its 3DOF hooks; the batch test
        holds the two together.
        """
        rows = len(x)
        if (x.shape != (rows, self.state_size) or len(inputs) != rows
                or loads.shape != (rows, 4) or slips.shape != (rows, 4)):
            raise ValueError("Batched 3DOF QSS needs (n, 6) states, n inputs and (n, 4) loads and slips.")
        if not np.all(np.isfinite(x)):
            raise ValueError("Vehicle state contains non-finite values.")
        if not np.all(np.isfinite(loads)) or np.any(loads < 0.0):
            raise ValueError("Trial loads require four nonnegative finite values in 3/6/10 DOF.")
        if not np.all(np.isfinite(slips)):
            raise ValueError("Trial slips require four finite values in 3/6 DOF.")
        p = self.parameters
        coordinates, velocities = x[:, :3], x[:, 3:]
        zeros = np.zeros(rows)
        body_coordinates = np.column_stack((coordinates[:, 0], coordinates[:, 1], zeros, zeros, zeros,
                                            coordinates[:, 2]))
        body_velocities = np.column_stack((velocities[:, 0], velocities[:, 1], zeros, zeros, zeros,
                                           velocities[:, 2]))
        rotation = _body_to_world_rotation_batch(body_coordinates[:, 3:6])

        # _vertical_forces: weight, the aero wrench and its off-centerline roll moment.
        aero_force, aero_moment = self._aero_load_batch(body_velocities, body_coordinates, rotation)
        positions = p.corner_positions
        front_x = float(np.mean(positions[:2, 0]))
        rear_x = float(np.mean(positions[2:, 0]))
        downforce = -aero_force[:, 2]
        front_aero = (-rear_x * downforce + aero_moment[:, 1]) / (front_x - rear_x)
        rear_aero = downforce - front_aero
        suspension_forces = np.asarray(p.static_wheel_loads_n, dtype=float) + np.column_stack(
            (front_aero / 2.0, front_aero / 2.0, rear_aero / 2.0, rear_aero / 2.0)
        )
        front_share = self._front_roll_stiffness_fraction()
        # Stacked matmul reproduces the scalar path's BLAS dot products bit for bit.
        roll = aero_moment[:, 0] + (positions[:, 1] @ suspension_forces[:, :, None])[:, 0]
        front_left = -front_share * roll / p.track_front_m
        rear_left = -(1.0 - front_share) * roll / p.track_rear_m
        suspension_forces += np.column_stack((front_left, -front_left, rear_left, -rear_left))
        roll_basis = self._roll_moment_load_transfer(1.0, front_share)

        evaluator = p.kinematics
        states_by_rack: dict[float, VehicleKinematicState] = {}
        kinematics = []
        for row_inputs in inputs:
            rack = row_inputs.rack_displacement_m
            if rack is None:
                rack = evaluator.rack_from_steering(row_inputs.steering_rad)
            if rack not in states_by_rack:
                states_by_rack[rack] = evaluator.at(np.zeros(4), rack)
            kinematics.append(states_by_rack[rack])
        offsets = np.stack([k.contact_patch_offsets_m for k in kinematics])
        steering = np.stack([k.toe_rad for k in kinematics])
        camber = np.stack([k.camber_rad for k in kinematics])
        corner_positions = positions + offsets
        # 3DOF jounce speed is zero, so articulation adds no contact-patch velocity.
        corner_velocities = body_velocities[:, None, :3] + np.cross(body_velocities[:, None, 3:6], corner_positions)
        cos_delta, sin_delta = np.cos(steering), np.sin(steering)
        wheel_longitudinal_speed = corner_velocities[..., 0] * cos_delta + corner_velocities[..., 1] * sin_delta
        wheel_lateral_speed = -corner_velocities[..., 0] * sin_delta + corner_velocities[..., 1] * cos_delta
        slip_angles = -np.arctan2(wheel_lateral_speed, np.maximum(np.abs(wheel_longitudinal_speed), 0.25))

        # _tire_wrench with prescribed slip.
        fx_tire, fy_tire = np.empty((rows, 4)), np.empty((rows, 4))
        tire_moments = np.empty((rows, 4, 3))
        radii = np.asarray(p.wheel_radius_m, dtype=float)
        for axle, tire in enumerate((p.front_tire, p.rear_tire)):
            corners = slice(2 * axle, 2 * axle + 2)
            speed = wheel_longitudinal_speed[:, corners]
            my_zero = tire.rolling_moment(loads[:, corners], 0.0, speed)
            my_slope = tire.rolling_moment(loads[:, corners], 1.0, speed) - my_zero
            if np.any(radii[corners] - my_slope <= 0):
                raise ValueError("Tire rolling moment gives a nonpositive wheel torque lever.")
            fx_tire[:, corners], fy_tire[:, corners], mx, my, mz = tire.evaluate(
                loads[:, corners], slip_angles[:, corners], slips[:, corners], camber[:, corners], speed,
            )
            tire_moments[:, corners] = np.stack((mx, my, mz), axis=-1)
        wheel_moments_body = np.stack((
            tire_moments[..., 0] * cos_delta - tire_moments[..., 1] * sin_delta,
            tire_moments[..., 0] * sin_delta + tire_moments[..., 1] * cos_delta,
            tire_moments[..., 2],
        ), axis=-1)
        fx_body = fx_tire * cos_delta - fy_tire * sin_delta
        fy_body = fx_tire * sin_delta + fy_tire * cos_delta

        # _algebraic_load_transfer: planar pitch and roll closure at the moved contact patches.
        wheelbase = np.mean(corner_positions[:, :2, 0], axis=1) - np.mean(corner_positions[:, 2:, 0], axis=1)
        pitch_moment = np.sum(corner_positions[..., 2] * fx_body + wheel_moments_body[..., 1], axis=1)
        roll_moment = np.sum(-corner_positions[..., 2] * fy_body + wheel_moments_body[..., 0], axis=1)
        offset = corner_positions - positions
        pitch_moment -= (offset[:, None, :, 0] @ suspension_forces[:, :, None])[:, 0, 0]
        roll_moment += (offset[:, None, :, 1] @ suspension_forces[:, :, None])[:, 0, 0]
        pitch_basis = np.array([0.5, 0.5, -0.5, -0.5]) / wheelbase[:, None]
        roll_bases = np.tile(roll_basis, (rows, 1))
        roll_bases[:, :2] *= (p.track_front_m / (corner_positions[:, 0, 1] - corner_positions[:, 1, 1]))[:, None]
        roll_bases[:, 2:] *= (p.track_rear_m / (corner_positions[:, 2, 1] - corner_positions[:, 3, 1]))[:, None]
        basis = np.stack((pitch_basis, roll_bases), axis=-1)
        moments = np.concatenate((
            corner_positions[:, None, :, 1] @ basis, -corner_positions[:, None, :, 0] @ basis,
        ), axis=1)
        reactions = np.linalg.solve(moments, np.column_stack((-roll_moment, -pitch_moment))[..., None])
        algebraic_load_transfer = (basis @ reactions)[..., 0]

        wheel_forces_body = np.stack((fx_body, fy_body, loads), axis=-1)
        gravity_body = (rotation.transpose(0, 2, 1) @ np.array([0.0, 0.0, -p.mass_kg * G]))
        body_force = np.sum(wheel_forces_body, axis=1) + gravity_body + aero_force
        body_moment = (
            np.sum(np.cross(corner_positions, wheel_forces_body) + wheel_moments_body, axis=1) + aero_moment
        )
        omega = body_velocities[:, 3:6]
        body_linear_accel = body_force / p.mass_kg - np.cross(omega, body_velocities[:, :3])
        inertia = p.inertia
        body_angular_accel = np.linalg.solve(
            inertia, (body_moment - np.cross(omega, (inertia @ omega[..., None])[..., 0]))[..., None],
        )[..., 0]
        generalized_acceleration = np.column_stack((
            body_linear_accel[:, 0], body_linear_accel[:, 1], body_angular_accel[:, 2],
        ))
        yaw = coordinates[:, 2]
        coordinate_derivative = np.column_stack((
            np.cos(yaw) * velocities[:, 0] - np.sin(yaw) * velocities[:, 1],
            np.sin(yaw) * velocities[:, 0] + np.cos(yaw) * velocities[:, 1],
            velocities[:, 2],
        ))
        derivative = np.concatenate((coordinate_derivative, generalized_acceleration), axis=1)
        zero_corners = np.zeros(4)
        outputs = [
            ModelOutput(
                derivative=derivative[row],
                generalized_acceleration=generalized_acceleration[row],
                body_force_n=body_force[row],
                body_moment_nm=body_moment[row],
                wheel_forces_body_n=wheel_forces_body[row],
                wheel_moments_tire_nm=tire_moments[row],
                wheel_moments_body_nm=wheel_moments_body[row],
                normal_loads_n=loads[row].copy(),
                slip_angles_rad=slip_angles[row],
                slip_ratios=slips[row].copy(),
                suspension_forces_n=suspension_forces[row],
                geometric_vertical_forces_n=zero_corners.copy(),
                algebraic_load_transfer_n=algebraic_load_transfer[row],
                jounce_m=state.jounce_m,
                jounce_speed_mps=zero_corners.copy(),
                contact_patch_positions_body_m=corner_positions[row],
                contact_patch_tangents=state.contact_patch_tangents,
                wheel_center_offsets_m=state.wheel_center_offsets_m,
                camber_rad=state.camber_rad,
                toe_rad=state.toe_rad,
                caster_rad=state.caster_rad,
                kpi_rad=state.kpi_rad,
                mechanical_trail_m=state.mechanical_trail_m,
                scrub_radius_m=state.scrub_radius_m,
                instant_link_coefficients=state.instant_links.coefficient_matrix,
            )
            for row, state in enumerate(kinematics)
        ]
        if outputs:
            self._last_output = outputs[-1]
        return outputs

    def _aero_load_batch(
        self, body_velocities: FloatArray, body_coordinates: FloatArray, rotation: FloatArray,
    ) -> tuple[FloatArray, FloatArray]:
        """Row-wise ``_aero_load`` for stacked states and their rotations."""
        aero = self.parameters.aero
        rows = len(body_velocities)
        if aero is None:
            return np.zeros((rows, 3)), np.zeros((rows, 3))
        heights = (aero.nominal_cg_height_m + body_coordinates[:, 2:3]
                   + (rotation @ aero.height_points_m.T)[:, 2])
        return aero.wrench_batch(heights, body_velocities[:, :3], self.parameters.rho_air_kg_m3)


    def _vertical_forces(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
        inputs: ModelInputs,
    ) -> VerticalForceState:
        """Distribute weight and the full aero wrench to the four contact patches."""

        del coordinates, velocities, rotation, inputs
        static_loads = np.asarray(self.parameters.static_wheel_loads_n, dtype=float)
        aero_force, aero_moment = self._aero_load(body_velocities, body_coordinates)
        downforce = -float(aero_force[2])
        positions = self.parameters.corner_positions
        front_x = float(np.mean(positions[:2, 0]))
        rear_x = float(np.mean(positions[2:, 0]))
        wheelbase = front_x - rear_x
        front_aero = (-rear_x * downforce + aero_moment[1]) / wheelbase
        rear_aero = downforce - front_aero
        aero_loads = np.array([front_aero / 2.0, front_aero / 2.0, rear_aero / 2.0, rear_aero / 2.0])
        loads = static_loads + aero_loads

        # Include the axle reactions' roll moment when the CG is off the centerline.
        front_share = self._front_roll_stiffness_fraction()
        loads += self._roll_moment_load_transfer(
            float(aero_moment[0] + np.dot(positions[:, 1], loads)),
            front_share,
        )
        return VerticalForceState(
            loads,
            loads.copy(),
            np.zeros(4),
            np.zeros(4),
            np.zeros(4),
            (aero_force, aero_moment),
        )

    def _algebraic_load_transfer(
        self,
        fx_body: FloatArray,
        fy_body: FloatArray,
        tire_moments_body: FloatArray,
        corner_positions: FloatArray,
        suspension_forces: FloatArray,
    ) -> FloatArray:
        """Close planar pitch and roll moments with contact-patch reactions."""

        positions = corner_positions if self.dof == 3 else self.parameters.corner_positions
        wheelbase = float(np.mean(positions[:2, 0]) - np.mean(positions[2:, 0]))
        pitch_moment = float(np.sum(positions[:, 2] * fx_body + tire_moments_body[:, 1]))
        roll_moment = float(np.sum(-positions[:, 2] * fy_body + tire_moments_body[:, 0]))
        pitch_basis = np.array([0.5, 0.5, -0.5, -0.5]) / wheelbase
        roll_basis = self._roll_moment_load_transfer(1.0, self._front_roll_stiffness_fraction())
        if self.dof != 3:
            return pitch_moment * pitch_basis + roll_moment * roll_basis

        # The base weight/aero reactions were balanced at nominal contact positions.
        offset = positions - self.parameters.corner_positions
        pitch_moment -= float(np.dot(offset[:, 0], suspension_forces))
        roll_moment += float(np.dot(offset[:, 1], suspension_forces))
        roll_basis[:2] *= self.parameters.track_front_m / (positions[0, 1] - positions[1, 1])
        roll_basis[2:] *= self.parameters.track_rear_m / (positions[2, 1] - positions[3, 1])
        basis = np.column_stack((pitch_basis, roll_basis))
        moments = np.vstack((positions[:, 1] @ basis, -positions[:, 0] @ basis))
        return basis @ np.linalg.solve(moments, [-roll_moment, -pitch_moment])

    def _front_roll_stiffness_fraction(self) -> float:
        spring_rates = np.asarray(self.parameters.suspension_stiffness_n_per_m)
        front_spring = 0.25 * float(np.sum(spring_rates[:2])) * self.parameters.track_front_m**2
        rear_spring = 0.25 * float(np.sum(spring_rates[2:])) * self.parameters.track_rear_m**2
        front_total = front_spring + self.parameters.antiroll_stiffness_nm_per_rad[0]
        rear_total = rear_spring + self.parameters.antiroll_stiffness_nm_per_rad[1]
        total = front_total + rear_total
        return front_total / total if total > 0.0 else 0.5

    def _roll_moment_load_transfer(
        self,
        external_roll_moment_nm: float,
        front_fraction: float,
    ) -> FloatArray:
        front_left_delta = (
            -front_fraction * external_roll_moment_nm / self.parameters.track_front_m
        )
        rear_left_delta = (
            -(1.0 - front_fraction)
            * external_roll_moment_nm
            / self.parameters.track_rear_m
        )
        return np.array(
            [front_left_delta, -front_left_delta, rear_left_delta, -rear_left_delta]
        )

    def _closed_normal_loads(
        self,
        normal_loads: FloatArray,
        suspension_forces: FloatArray,
        geometric_vertical: FloatArray,
        algebraic_load_transfer: FloatArray,
    ) -> FloatArray:
        del normal_loads, geometric_vertical
        return suspension_forces + algebraic_load_transfer

    def _generalized_acceleration(
        self,
        body_accel: FloatArray,
        velocities: FloatArray,
        wheel_speeds: FloatArray,
        fx_tire: FloatArray,
        my_tire: FloatArray,
        unsprung_accel: FloatArray,
        inputs: ModelInputs,
    ) -> FloatArray:
        del velocities, wheel_speeds, fx_tire, my_tire, unsprung_accel, inputs
        return body_accel[[0, 1, 5]]

    def _coordinate_derivative(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
    ) -> FloatArray:
        del body_coordinates, body_velocities, rotation
        yaw = coordinates[2]
        cosine = np.cos(yaw)
        sine = np.sin(yaw)
        return np.array(
            [
                cosine * velocities[0] - sine * velocities[1],
                sine * velocities[0] + cosine * velocities[1],
                velocities[2],
            ]
        )


class VehicleModel6DOF(VehicleModel3DOF):
    """Release rigid-body heave, roll, and pitch plus suspension load transfer.

    State order::

        q     = [x, y, z, roll, pitch, yaw]
        qdot* = [u, v, w, roll_rate, pitch_rate, yaw_rate]

    Linearized corner springs, dampers, and anti-roll bars act between the body
    and an algebraically fixed road plane. Wheel rotation remains kinematic.
    """

    dof: ClassVar[DOFModel] = 6
    coordinate_names: ClassVar[tuple[str, ...]] = (
        "x",
        "y",
        "z",
        "roll",
        "pitch",
        "yaw",
    )
    velocity_names: ClassVar[tuple[str, ...]] = (
        "u",
        "v",
        "w",
        "roll_rate",
        "pitch_rate",
        "yaw_rate",
    )
    added_physics: ClassVar[str] = "heave, roll, pitch, suspension, and aero pitch"
    _force_path_iterations: ClassVar[int] = 30

    def _body_state(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
    ) -> tuple[FloatArray, FloatArray]:
        return coordinates[:6], velocities[:6]

    def _vertical_forces(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
        inputs: ModelInputs,
    ) -> VerticalForceState:
        """Resolve body-to-ground spring/damper/anti-roll load transfer."""

        del coordinates, velocities, inputs
        displacement, speed = self._suspension_kinematics(
            body_coordinates,
            body_velocities,
            rotation,
        )
        static_loads = np.asarray(self.parameters.static_wheel_loads_n, dtype=float)
        compression = -displacement
        suspension_forces = self._suspension_force_from_compression(
            compression=compression,
            compression_speed=-speed,
            spring_preload=static_loads,
        )
        return VerticalForceState(
            suspension_forces.copy(),
            suspension_forces,
            np.zeros(4),
            compression,
            -speed,
        )

    def _geometric_vertical_forces(
        self,
        fx_body: FloatArray,
        fy_body: FloatArray,
        kinematics: VehicleKinematicState,
    ) -> FloatArray:
        """Transmit tire forces through nominal double-wishbone instant links."""

        return kinematics.instant_links.geometric_vertical_forces(fx_body, fy_body)

    def _closed_normal_loads(
        self,
        normal_loads: FloatArray,
        suspension_forces: FloatArray,
        geometric_vertical: FloatArray,
        algebraic_load_transfer: FloatArray,
    ) -> FloatArray:
        """Massless upright balance: tire Fz = elastic Fz + geometric Fz."""

        del normal_loads, algebraic_load_transfer
        return suspension_forces + geometric_vertical

    def _generalized_acceleration(
        self,
        body_accel: FloatArray,
        velocities: FloatArray,
        wheel_speeds: FloatArray,
        fx_tire: FloatArray,
        my_tire: FloatArray,
        unsprung_accel: FloatArray,
        inputs: ModelInputs,
    ) -> FloatArray:
        del velocities, wheel_speeds, fx_tire, my_tire, unsprung_accel, inputs
        return body_accel

    def _coordinate_derivative(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
    ) -> FloatArray:
        del coordinates, velocities
        return self._six_dof_coordinate_derivative(
            body_coordinates,
            body_velocities,
            rotation,
        )


class VehicleModel10DOF(VehicleModel6DOF):
    """Add four independent wheel rotations to the 6DOF rigid body.

    State order::

        q     = [body_6, wheel_angle_fl, wheel_angle_fr, wheel_angle_rl, wheel_angle_rr]
        qdot* = [body_rate_6, wheel_speed_fl, wheel_speed_fr, wheel_speed_rl, wheel_speed_rr]

    Longitudinal force comes from tire slip ratio. Each wheel obeys
    ``J*wheel_accel = applied_torque + My - Fx*radius``.
    """

    dof: ClassVar[DOFModel] = 10
    coordinate_names: ClassVar[tuple[str, ...]] = VehicleModel6DOF.coordinate_names + (
        "wheel_angle_fl",
        "wheel_angle_fr",
        "wheel_angle_rl",
        "wheel_angle_rr",
    )
    velocity_names: ClassVar[tuple[str, ...]] = VehicleModel6DOF.velocity_names + (
        "wheel_speed_fl",
        "wheel_speed_fr",
        "wheel_speed_rl",
        "wheel_speed_rr",
    )
    added_physics: ClassVar[str] = "individual wheel speed, slip ratio, and torque balance"

    def _initialize_added_velocities(
        self,
        velocities: FloatArray,
        speed_mps: float,
    ) -> None:
        radii = np.asarray(self.parameters.wheel_radius_m, dtype=float)
        velocities[6:10] = speed_mps / radii

    def _wheel_speeds(
        self,
        velocities: FloatArray,
        wheel_longitudinal_speed: FloatArray,
    ) -> FloatArray:
        del wheel_longitudinal_speed
        return velocities[6:10]


    def _generalized_acceleration(
        self,
        body_accel: FloatArray,
        velocities: FloatArray,
        wheel_speeds: FloatArray,
        fx_tire: FloatArray,
        my_tire: FloatArray,
        unsprung_accel: FloatArray,
        inputs: ModelInputs,
    ) -> FloatArray:
        del velocities, wheel_speeds, unsprung_accel
        wheel_accel = self._wheel_angular_acceleration(fx_tire, inputs, my_tire)
        return np.concatenate((body_accel, wheel_accel))

    def _coordinate_derivative(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
    ) -> FloatArray:
        del coordinates
        body_rate = self._six_dof_coordinate_derivative(
            body_coordinates,
            body_velocities,
            rotation,
        )
        return np.concatenate((body_rate, velocities[6:10]))


class VehicleModel14DOF(VehicleModel10DOF):
    """Add four unsprung vertical masses and tire vertical compliance.

    State order::

        q     = [body_6, unsprung_z_fl..rr, wheel_angle_fl..rr]
        qdot* = [body_rate_6, unsprung_speed_fl..rr, wheel_speed_fl..rr]

    The sprung body receives suspension force while each unsprung mass obeys
    ``m_u*z_u_accel = tire_vertical_force - suspension_force - m_u*g``.
    Road height and vertical road speed enter through the vertical tire model.
    """

    dof: ClassVar[DOFModel] = 14
    coordinate_names: ClassVar[tuple[str, ...]] = VehicleModel6DOF.coordinate_names + (
        "unsprung_z_fl",
        "unsprung_z_fr",
        "unsprung_z_rl",
        "unsprung_z_rr",
        "wheel_angle_fl",
        "wheel_angle_fr",
        "wheel_angle_rl",
        "wheel_angle_rr",
    )
    velocity_names: ClassVar[tuple[str, ...]] = VehicleModel6DOF.velocity_names + (
        "unsprung_speed_fl",
        "unsprung_speed_fr",
        "unsprung_speed_rl",
        "unsprung_speed_rr",
        "wheel_speed_fl",
        "wheel_speed_fr",
        "wheel_speed_rl",
        "wheel_speed_rr",
    )
    added_physics: ClassVar[str] = "unsprung vertical motion, tire compliance, and road input"
    _force_path_iterations: ClassVar[int] = 1

    def _initialize_added_velocities(
        self,
        velocities: FloatArray,
        speed_mps: float,
    ) -> None:
        radii = np.asarray(self.parameters.wheel_radius_m, dtype=float)
        velocities[10:14] = speed_mps / radii

    def _wheel_speeds(
        self,
        velocities: FloatArray,
        wheel_longitudinal_speed: FloatArray,
    ) -> FloatArray:
        del wheel_longitudinal_speed
        return velocities[10:14]

    def _vertical_forces(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
        inputs: ModelInputs,
    ) -> VerticalForceState:
        """Separate suspension force, vertical tire force, and wheel-hop acceleration."""

        displacement, speed = self._suspension_kinematics(
            body_coordinates,
            body_velocities,
            rotation,
        )
        static_loads = np.asarray(self.parameters.static_wheel_loads_n, dtype=float)
        unsprung_masses = np.asarray(self.parameters.unsprung_mass_kg)
        unsprung_z = coordinates[6:10]
        unsprung_speed = velocities[6:10]
        compression = unsprung_z - displacement
        suspension_forces = self._suspension_force_from_compression(
            compression=compression,
            compression_speed=unsprung_speed - speed,
            spring_preload=static_loads - unsprung_masses * G,
        )

        road_height = np.asarray(inputs.road_heights_m, dtype=float)
        road_speed = np.asarray(inputs.road_vertical_speeds_mps, dtype=float)
        tire_rates = np.asarray(self.parameters.tire_vertical_stiffness_n_per_m)
        tire_damping = np.asarray(self.parameters.tire_vertical_damping_n_s_per_m)
        tire_forces = (
            static_loads
            + tire_rates * (road_height - unsprung_z)
            + tire_damping * (road_speed - unsprung_speed)
        )
        unsprung_accel = (
            tire_forces - suspension_forces - unsprung_masses * G
        ) / unsprung_masses
        return VerticalForceState(
            tire_forces,
            suspension_forces,
            unsprung_accel,
            compression,
            unsprung_speed - speed,
        )

    def _body_mass_properties(self) -> tuple[float, FloatArray]:
        return self.parameters.sprung_mass_kg, self.parameters.sprung_inertia

    def _body_translational_masses(self, body_mass: float) -> FloatArray:
        del body_mass
        return np.array(
            [
                self.parameters.mass_kg,
                self.parameters.mass_kg,
                self.parameters.sprung_mass_kg,
            ]
        )

    def _gravity_force_body(
        self,
        rotation: FloatArray,
        body_mass: float,
    ) -> FloatArray:
        del body_mass
        total_gravity = rotation.T @ np.array(
            [0.0, 0.0, -self.parameters.mass_kg * G]
        )
        sprung_gravity = rotation.T @ np.array(
            [0.0, 0.0, -self.parameters.sprung_mass_kg * G]
        )
        return np.array([total_gravity[0], total_gravity[1], sprung_gravity[2]])

    def _gravity_moment_body(self, rotation: FloatArray) -> FloatArray:
        """Sprung weight hangs at the sprung CG, not at the total-CG origin."""

        sprung_gravity = rotation.T @ np.array(
            [0.0, 0.0, -self.parameters.sprung_mass_kg * G]
        )
        offset = np.asarray(self.parameters.sprung_cg_offset_m, dtype=float)
        return np.cross(offset, sprung_gravity)

    def _forces_transmitted_to_body(
        self,
        wheel_forces_body: FloatArray,
        suspension_forces: FloatArray,
        geometric_vertical: FloatArray,
    ) -> FloatArray:
        body_forces = wheel_forces_body.copy()
        body_forces[:, 2] = suspension_forces + geometric_vertical
        return body_forces

    def _closed_normal_loads(
        self,
        normal_loads: FloatArray,
        suspension_forces: FloatArray,
        geometric_vertical: FloatArray,
        algebraic_load_transfer: FloatArray,
    ) -> FloatArray:
        """Tire vertical compliance already determines 14DOF contact load."""

        del suspension_forces, geometric_vertical, algebraic_load_transfer
        return normal_loads

    def _unsprung_acceleration_with_geometry(
        self,
        unsprung_accel: FloatArray,
        geometric_vertical: FloatArray,
    ) -> FloatArray:
        """The chassis link force has an equal-and-opposite unsprung reaction."""

        unsprung_masses = np.asarray(self.parameters.unsprung_mass_kg, dtype=float)
        return unsprung_accel - geometric_vertical / unsprung_masses

    def _generalized_acceleration(
        self,
        body_accel: FloatArray,
        velocities: FloatArray,
        wheel_speeds: FloatArray,
        fx_tire: FloatArray,
        my_tire: FloatArray,
        unsprung_accel: FloatArray,
        inputs: ModelInputs,
    ) -> FloatArray:
        del velocities, wheel_speeds
        wheel_accel = self._wheel_angular_acceleration(fx_tire, inputs, my_tire)
        return np.concatenate((body_accel, unsprung_accel, wheel_accel))

    def _coordinate_derivative(
        self,
        coordinates: FloatArray,
        velocities: FloatArray,
        body_coordinates: FloatArray,
        body_velocities: FloatArray,
        rotation: FloatArray,
    ) -> FloatArray:
        del coordinates
        body_rate = self._six_dof_coordinate_derivative(
            body_coordinates,
            body_velocities,
            rotation,
        )
        return np.concatenate((body_rate, velocities[6:10], velocities[10:14]))


# Alias kept for existing envelope callers.
ReducedVehicleModel = VehicleDynamicsSystem


def create_model(dof: DOFModel, parameters: ReducedVehicleParameters) -> VehicleDynamicsSystem:
    model_types = {
        3: VehicleModel3DOF,
        6: VehicleModel6DOF,
        10: VehicleModel10DOF,
        14: VehicleModel14DOF,
    }
    try:
        return model_types[dof](parameters)
    except KeyError as exc:
        raise ValueError(f"Unsupported reduced-order model: {dof}DOF.") from exc


def _body_to_world_rotation(euler_rad: ArrayLike) -> FloatArray:
    euler = np.asarray(euler_rad, dtype=float)
    roll, pitch, yaw = float(euler[0]), float(euler[1]), float(euler[2])
    cr, sr = np.cos(roll), np.sin(roll)
    cp, sp = np.cos(pitch), np.sin(pitch)
    cy, sy = np.cos(yaw), np.sin(yaw)
    return np.array(
        [
            [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
            [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
            [-sp, cp * sr, cp * cr],
        ],
        dtype=float,
    )


def _euler_rates(roll: float, pitch: float, body_rates: FloatArray) -> FloatArray:
    cosine_pitch = np.cos(pitch)
    if abs(cosine_pitch) < 1e-6:
        raise ValueError("Pitch is too close to the Euler-angle singularity.")
    sine_roll, cosine_roll = np.sin(roll), np.cos(roll)
    tangent_pitch = np.tan(pitch)
    transform = np.array(
        [
            [1.0, sine_roll * tangent_pitch, cosine_roll * tangent_pitch],
            [0.0, cosine_roll, -sine_roll],
            [0.0, sine_roll / cosine_pitch, cosine_roll / cosine_pitch],
        ]
    )
    return transform @ body_rates


def _body_to_world_rotation_batch(euler_rad: FloatArray) -> FloatArray:
    """Row-wise ``_body_to_world_rotation`` for an ``(n, 3)`` array of roll, pitch, yaw."""
    roll, pitch, yaw = euler_rad[:, 0], euler_rad[:, 1], euler_rad[:, 2]
    cr, sr = np.cos(roll), np.sin(roll)
    cp, sp = np.cos(pitch), np.sin(pitch)
    cy, sy = np.cos(yaw), np.sin(yaw)
    return np.stack((
        np.stack((cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr), axis=-1),
        np.stack((sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr), axis=-1),
        np.stack((-sp, cp * sr, cp * cr), axis=-1),
    ), axis=1)
