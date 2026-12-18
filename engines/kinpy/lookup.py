"""Lookup and direct evaluators backed by KinPy's QuarterCar assembly."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
import math
from typing import Any, Literal, Mapping, Protocol

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import root_scalar

from engines.kinpy.corner_solver import CornerSolution
from engines.kinpy.kinematics import CornerKinematics, CornerPointSet, corner_point_set


FloatArray = NDArray[np.float64]

# Anchor spacing for Newton guesses. Finer anchors save little: two Jacobians per solve is the floor.
_ANCHOR_JOUNCE_STEP_M = 0.0025
_ANCHOR_RACK_STEP_M = 0.001

KinematicsMode = Literal["lookup", "nonlinear"]


@dataclass(frozen=True)
class CornerInstantLink:
    """Reciprocal force slopes for one suspension corner."""

    longitudinal_jacking_coefficient: float
    lateral_jacking_coefficient: float

    def geometric_vertical_force(self, fx_n: float, fy_n: float) -> float:
        return (
            self.longitudinal_jacking_coefficient * float(fx_n)
            + self.lateral_jacking_coefficient * float(fy_n)
        )


@dataclass(frozen=True)
class DoubleWishboneInstantLinks:
    """Instantaneous force links ordered FL, FR, RL, RR."""

    corners: tuple[
        CornerInstantLink,
        CornerInstantLink,
        CornerInstantLink,
        CornerInstantLink,
    ]

    @property
    def coefficient_matrix(self) -> FloatArray:
        return np.asarray(
            [
                (
                    corner.longitudinal_jacking_coefficient,
                    corner.lateral_jacking_coefficient,
                )
                for corner in self.corners
            ],
            dtype=float,
        )

    def geometric_vertical_forces(
        self,
        fx_n: ArrayLike,
        fy_n: ArrayLike,
    ) -> FloatArray:
        fx = np.asarray(fx_n, dtype=float)
        fy = np.asarray(fy_n, dtype=float)
        if fx.shape != (4,) or fy.shape != (4,):
            raise ValueError(
                "Instant-link force inputs must be four-vectors ordered FL, FR, RL, RR."
            )
        coefficients = self.coefficient_matrix
        return coefficients[:, 0] * fx + coefficients[:, 1] * fy

    @property
    def axle_longitudinal_coefficients(self) -> tuple[float, float]:
        coefficients = self.coefficient_matrix
        return float(np.mean(coefficients[:2, 0])), float(np.mean(coefficients[2:, 0]))

    @property
    def axle_net_lateral_coefficients(self) -> tuple[float, float]:
        coefficients = self.coefficient_matrix
        return float(np.mean(coefficients[:2, 1])), float(np.mean(coefficients[2:, 1]))


@dataclass(frozen=True)
class AxleKinematicState:
    """One left-corner state evaluated at a requested jounce."""

    contact_patch_offset_m: tuple[float, float, float]
    wheel_center_offset_m: tuple[float, float, float]
    contact_patch_tangent: tuple[float, float, float]
    camber_rad: float
    toe_rad: float
    caster_rad: float
    kpi_rad: float
    mechanical_trail_m: float
    scrub_radius_m: float

    @property
    def longitudinal_jacking_coefficient(self) -> float:
        return -self.contact_patch_tangent[0] / self.contact_patch_tangent[2]

    @property
    def lateral_jacking_coefficient(self) -> float:
        return -self.contact_patch_tangent[1] / self.contact_patch_tangent[2]


@dataclass(frozen=True)
class VehicleKinematicState:
    """Interpolated or exactly solved kinematics ordered FL, FR, RL, RR."""

    jounce_m: FloatArray
    contact_patch_offsets_m: FloatArray
    wheel_center_offsets_m: FloatArray
    contact_patch_tangents: FloatArray
    camber_rad: FloatArray
    toe_rad: FloatArray
    caster_rad: FloatArray
    kpi_rad: FloatArray
    mechanical_trail_m: FloatArray
    scrub_radius_m: FloatArray
    instant_links: DoubleWishboneInstantLinks


class VehicleKinematics(Protocol):
    """Common interface for lookup and in-loop nonlinear kinematics."""

    @property
    def mode(self) -> KinematicsMode: ...

    def at(self, jounce_m: ArrayLike, rack_displacement_m: float = 0.0) -> VehicleKinematicState: ...

    def rack_from_steering(self, steering_rad: float) -> float: ...

    def instant_links_at(
        self, jounce_m: ArrayLike, rack_displacement_m: float = 0.0,
    ) -> DoubleWishboneInstantLinks: ...


@dataclass(frozen=True)
class AxleKinematicLookup:
    """Jounce-indexed left-corner curves for one axle."""

    jounce_m: tuple[float, ...]
    contact_patch_offset_m: tuple[tuple[float, float, float], ...]
    wheel_center_offset_m: tuple[tuple[float, float, float], ...]
    contact_patch_tangent: tuple[tuple[float, float, float], ...]
    camber_rad: tuple[float, ...]
    toe_rad: tuple[float, ...]
    caster_rad: tuple[float, ...]
    kpi_rad: tuple[float, ...]
    mechanical_trail_m: tuple[float, ...]
    scrub_radius_m: tuple[float, ...]

    def at(self, jounce_m: float) -> AxleKinematicState:
        lower, upper, fraction = _interpolation_bracket(self.jounce_m, jounce_m)
        contact, tangent = _hermite_contact(
            np.asarray(self.contact_patch_offset_m[lower]), np.asarray(self.contact_patch_offset_m[upper]),
            np.asarray(self.contact_patch_tangent[lower]), np.asarray(self.contact_patch_tangent[upper]),
            self.jounce_m[upper] - self.jounce_m[lower], fraction,
        )
        return AxleKinematicState(
            contact_patch_offset_m=_tuple3(contact),
            wheel_center_offset_m=_lerp_vector(
                self.wheel_center_offset_m, lower, upper, fraction
            ),
            contact_patch_tangent=_tuple3(tangent),
            camber_rad=_lerp_scalar(self.camber_rad, lower, upper, fraction),
            toe_rad=_lerp_scalar(self.toe_rad, lower, upper, fraction),
            caster_rad=_lerp_scalar(self.caster_rad, lower, upper, fraction),
            kpi_rad=_lerp_scalar(self.kpi_rad, lower, upper, fraction),
            mechanical_trail_m=_lerp_scalar(
                self.mechanical_trail_m, lower, upper, fraction
            ),
            scrub_radius_m=_lerp_scalar(
                self.scrub_radius_m, lower, upper, fraction
            ),
        )


@dataclass(frozen=True)
class DoubleWishboneKinematicLookup:
    """Precomputed front/rear kinematic curves consumed by vehicle dynamics."""

    front: AxleKinematicLookup
    rear: AxleKinematicLookup
    nonlinear: NonlinearDoubleWishboneKinematics
    steering: _SteeredCornerLookup
    mode: KinematicsMode = "lookup"

    @classmethod
    def from_vehicle(
        cls,
        vehicle: Mapping[str, Any],
        *,
        travel_limit_m: float = 0.06,
        sample_count: int = 49,
    ) -> DoubleWishboneKinematicLookup:
        if travel_limit_m <= 0.0 or not np.isfinite(travel_limit_m):
            raise ValueError("travel_limit_m must be finite and positive.")
        if sample_count < 5 or sample_count % 2 == 0:
            raise ValueError("sample_count must be an odd integer of at least five.")
        grid = np.linspace(-travel_limit_m, travel_limit_m, sample_count)
        nonlinear = NonlinearDoubleWishboneKinematics(vehicle)
        return cls(
            front=_derive_axle_lookup(vehicle, "front", grid),
            rear=_derive_axle_lookup(vehicle, "rear", grid),
            nonlinear=nonlinear,
            steering=_SteeredCornerLookup(nonlinear, tuple(float(value) for value in grid)),
        )

    def at(self, jounce_m: ArrayLike, rack_displacement_m: float = 0.0) -> VehicleKinematicState:
        """Evaluate corner geometry at individual travel and shared front rack input.

        Parameters
        ----------
        jounce_m : ArrayLike
            Corner travel ordered FL, FR, RL, RR, in meters.
        rack_displacement_m : float
            Front rack displacement along the vehicle lateral axis, in meters.

        Returns
        -------
        VehicleKinematicState
            Wheel poses and contact-patch tangents at fixed rack displacement.
        """
        if not math.isfinite(rack_displacement_m):
            raise ValueError("Rack displacement must be finite.")
        jounce = _validate_jounce(jounce_m)
        return _assemble_vehicle_state(
            jounce,
            self.steering.at(float(jounce[0]), rack_displacement_m),
            self.steering.at(float(jounce[1]), -rack_displacement_m),
            self._rear_at(float(jounce[2])),
            self._rear_at(float(jounce[3])),
        )

    def _rear_at(self, jounce_m: float) -> AxleKinematicState:
        if not self.rear.jounce_m[0] <= jounce_m <= self.rear.jounce_m[-1]:
            return self.nonlinear._solve("rear", jounce_m)
        return self.rear.at(jounce_m)

    def rack_from_steering(self, steering_rad: float) -> float:
        """Convert nominal mean front-wheel steer using the KinPy assembly.

        Parameters
        ----------
        steering_rad : float
            Mean front-wheel heading at zero jounce, in radians.

        Returns
        -------
        float
            Lateral rack displacement in meters.
        """
        return self.steering.rack_from_steering(steering_rad)

    def instant_links_at(
        self, jounce_m: ArrayLike, rack_displacement_m: float = 0.0,
    ) -> DoubleWishboneInstantLinks:
        return self.at(jounce_m, rack_displacement_m).instant_links


class NonlinearDoubleWishboneKinematics:
    """Solve the rigid suspension constraints inside every dynamics evaluation.

    Each corner is one Newton solve on an exact Jacobian. The guess is
    predicted from a cached cold solve at the nearest anchor on a fixed jounce
    and rack grid, so results do not depend on call order. The same Jacobian
    gives the contact-patch tangent, and so the reciprocal instant-link slopes
    used by the force balance, without extra solves.
    """

    mode: KinematicsMode = "nonlinear"

    def __init__(self, vehicle: Mapping[str, Any]) -> None:
        data = dict(vehicle)
        self.front = CornerKinematics.from_vehicle(data, "front")
        self.rear = CornerKinematics.from_vehicle(data, "rear")

    def at(self, jounce_m: ArrayLike, rack_displacement_m: float = 0.0) -> VehicleKinematicState:
        """Evaluate corner geometry at individual travel and shared front rack input.

        Parameters
        ----------
        jounce_m : ArrayLike
            Corner travel ordered FL, FR, RL, RR, in meters.
        rack_displacement_m : float
            Front rack displacement along the vehicle lateral axis, in meters.

        Returns
        -------
        VehicleKinematicState
            Wheel poses and contact-patch tangents at fixed rack displacement.
        """
        if not math.isfinite(rack_displacement_m):
            raise ValueError("Rack displacement must be finite.")
        jounce = _validate_jounce(jounce_m)
        return _assemble_vehicle_state(
            jounce,
            self._solve("front", float(jounce[0]), rack_displacement_m),
            self._solve("front", float(jounce[1]), -rack_displacement_m),
            self._solve("rear", float(jounce[2])),
            self._solve("rear", float(jounce[3])),
        )

    @lru_cache(maxsize=512)
    def rack_from_steering(self, steering_rad: float) -> float:
        """Convert nominal mean front-wheel steer to rack displacement.

        Parameters
        ----------
        steering_rad : float
            Mean front-wheel heading at zero jounce, in radians.

        Returns
        -------
        float
            Lateral rack displacement in meters.
        """
        if not math.isfinite(steering_rad):
            raise ValueError("Steering angle must be finite.")
        if steering_rad == 0.0:
            return 0.0

        def residual(rack: float) -> float:
            headings = []
            for sign in (1.0, -1.0):
                _, points, _ = self.front.solve_jounce(
                    0.0, np.zeros(3), rack_displacement_m=sign * rack,
                )
                forward = np.asarray(points.tire_front) - np.asarray(points.wheel_center)
                headings.append(sign * math.atan2(float(forward[1]), float(forward[0])))
            return float(np.mean(headings)) - steering_rad

        result = root_scalar(residual, x0=0.0, x1=1e-4, xtol=1e-11)
        if not result.converged or abs(residual(result.root)) > 1e-8:
            raise ValueError("Could not solve rack displacement for requested steering.")
        return float(result.root)

    def instant_links_at(
        self, jounce_m: ArrayLike, rack_displacement_m: float = 0.0,
    ) -> DoubleWishboneInstantLinks:
        return self.at(jounce_m, rack_displacement_m).instant_links

    @lru_cache(maxsize=512)
    def _solve(
        self, axle: Literal["front", "rear"], jounce_m: float, rack_displacement_m: float = 0.0,
    ) -> AxleKinematicState:
        corner = self.front if axle == "front" else self.rear
        try:
            guess = self._seed(axle, jounce_m, rack_displacement_m)
            solved = corner.solver.solve(jounce_m, rack_displacement_m, guess)
        except ValueError:
            # A cold start from the static pose is the reference branch.
            solved = corner.solver.solve(jounce_m, rack_displacement_m, (0.0, 0.0, 0.0))
        return _state_from_solution(corner, corner_point_set(solved), solved.contact_patch_tangent)

    def _seed(self, axle: Literal["front", "rear"], jounce_m: float, rack_m: float) -> FloatArray:
        """Predict rotations from the nearest anchor solve.

        The guess depends only on the inputs, never on earlier calls, so a
        result does not change with call order or between processes.
        """
        jounce_index = round(jounce_m / _ANCHOR_JOUNCE_STEP_M)
        rack_index = round(rack_m / _ANCHOR_RACK_STEP_M)
        anchor = self._anchor(axle, jounce_index, rack_index)
        return anchor.rotations + anchor.rotation_rates @ (
            jounce_m - jounce_index * _ANCHOR_JOUNCE_STEP_M,
            rack_m - rack_index * _ANCHOR_RACK_STEP_M,
        )

    @lru_cache(maxsize=4096)
    def _anchor(self, axle: Literal["front", "rear"], jounce_index: int, rack_index: int) -> CornerSolution:
        corner = self.front if axle == "front" else self.rear
        return corner.solver.solve(
            jounce_index * _ANCHOR_JOUNCE_STEP_M, rack_index * _ANCHOR_RACK_STEP_M, (0.0, 0.0, 0.0),
        )


class _SteeredCornerLookup:
    """Lazy front-corner grid with exact fallback for unverified cells.

    Parameters
    ----------
    nonlinear : NonlinearDoubleWishboneKinematics
        Exact geometry solver used for grid samples and cell checks.
    jounce : tuple[float, ...]
        Increasing travel samples, including zero, in meters.
    """

    def __init__(self, nonlinear: NonlinearDoubleWishboneKinematics, jounce: tuple[float, ...]) -> None:
        self.nonlinear = nonlinear
        self.jounce = jounce
        self.rack_step_m = 0.0005
        self._node = lru_cache(maxsize=4096)(self._solve_node)
        self._cell_valid = lru_cache(maxsize=2048)(self._validate_cell)
        self.rack_from_steering = lru_cache(maxsize=512)(self._rack_from_steering)

    def _rack_from_steering(self, steering_rad: float) -> float:
        if not math.isfinite(steering_rad):
            raise ValueError("Steering angle must be finite.")
        if steering_rad == 0.0:
            return 0.0

        def residual(rack: float) -> float:
            return 0.5 * (self.at(0.0, rack).toe_rad - self.at(0.0, -rack).toe_rad) - steering_rad

        result = root_scalar(residual, x0=0.0, x1=1e-4, xtol=1e-11)
        if not result.converged or abs(residual(result.root)) > 1e-8:
            raise ValueError("Could not solve rack displacement for requested steering.")
        return float(result.root)

    def _solve_node(self, jounce_index: int, rack_index: int) -> FloatArray:
        return _state_array(self.nonlinear._solve(
            "front", self.jounce[jounce_index], rack_index * self.rack_step_m,
        ))

    def _validate_cell(self, lower: int, upper: int, rack_index: int) -> bool:
        try:
            estimate = self._interpolate(lower, upper, rack_index, 0.5, 0.5)
            exact = _state_array(self.nonlinear._solve(
                "front", 0.5 * (self.jounce[lower] + self.jounce[upper]),
                (rack_index + 0.5) * self.rack_step_m,
            ))
        except ValueError:
            return False
        # Validate positions, tangents, angles and lever arms in their native SI units.
        tolerance = np.array([1e-5] * 6 + [1e-4] * 3 + [2e-5] * 4 + [1e-5] * 2)
        return bool(np.all(np.abs(estimate - exact) <= tolerance))

    def at(self, jounce_m: float, rack_m: float) -> AxleKinematicState:
        """Evaluate one corner from a checked cell or the exact solver.

        Parameters
        ----------
        jounce_m : float
            Corner jounce in meters.
        rack_m : float
            Rack displacement in meters, signed for the left-corner geometry.

        Returns
        -------
        AxleKinematicState
            Corner pose and contact-motion tangent at fixed rack displacement.
        """
        if not self.jounce[0] <= jounce_m <= self.jounce[-1]:
            return self.nonlinear._solve("front", jounce_m, rack_m)
        lower, upper, fraction = _interpolation_bracket(self.jounce, jounce_m)
        if fraction == 0.0:
            upper = lower
        rack_index = math.floor(rack_m / self.rack_step_m)
        rack_fraction = rack_m / self.rack_step_m - rack_index
        if not self._cell_valid(lower, upper, rack_index):
            return self.nonlinear._solve("front", jounce_m, rack_m)
        return _array_state(self._interpolate(lower, upper, rack_index, fraction, rack_fraction))

    def _interpolate(
        self, lower: int, upper: int, rack_index: int, fraction: float, rack_fraction: float,
    ) -> FloatArray:
        low = self._node(lower, rack_index) * (1.0 - rack_fraction) + self._node(lower, rack_index + 1) * rack_fraction
        high = self._node(upper, rack_index) * (1.0 - rack_fraction) + self._node(upper, rack_index + 1) * rack_fraction
        result = low * (1.0 - fraction) + high * fraction
        result[:3], result[6:9] = _hermite_contact(
            low[:3], high[:3], low[6:9], high[6:9], self.jounce[upper] - self.jounce[lower], fraction,
        )
        return result


def _hermite_contact(
    lower: FloatArray, upper: FloatArray, lower_tangent: FloatArray, upper_tangent: FloatArray,
    width: float, fraction: float,
) -> tuple[FloatArray, FloatArray]:
    """Interpolate contact position and its consistent jounce derivative.

    Parameters
    ----------
    lower, upper : FloatArray
        Contact positions at the bounding jounce samples, in meters.
    lower_tangent, upper_tangent : FloatArray
        Contact-position derivatives with respect to jounce at those samples.
    width : float
        Separation of the jounce samples, in meters.
    fraction : float
        Position between the samples, from zero to one.

    Returns
    -------
    tuple[FloatArray, FloatArray]
        Contact position and its derivative with respect to jounce.
    """
    if width == 0.0:
        return lower, lower_tangent
    t = fraction
    position = (
        (2*t**3 - 3*t**2 + 1)*lower + (t**3 - 2*t**2 + t)*width*lower_tangent
        + (-2*t**3 + 3*t**2)*upper + (t**3 - t**2)*width*upper_tangent
    )
    tangent = (
        (6*t**2 - 6*t)*(lower - upper)/width
        + (3*t**2 - 4*t + 1)*lower_tangent + (3*t**2 - 2*t)*upper_tangent
    )
    return position, tangent


def _state_array(state: AxleKinematicState) -> FloatArray:
    return np.asarray((
        *state.contact_patch_offset_m, *state.wheel_center_offset_m, *state.contact_patch_tangent,
        state.camber_rad, state.toe_rad, state.caster_rad, state.kpi_rad,
        state.mechanical_trail_m, state.scrub_radius_m,
    ))


def _array_state(values: FloatArray) -> AxleKinematicState:
    return AxleKinematicState(
        _tuple3(values[:3]), _tuple3(values[3:6]), _tuple3(values[6:9]),
        *(float(value) for value in values[9:]),
    )


def create_kinematics(
    vehicle: Mapping[str, Any],
    *,
    mode: KinematicsMode = "lookup",
    travel_limit_m: float = 0.06,
    sample_count: int = 49,
) -> VehicleKinematics:
    """Build a selectable lookup or in-loop nonlinear evaluator."""

    if mode == "lookup":
        return DoubleWishboneKinematicLookup.from_vehicle(
            vehicle,
            travel_limit_m=travel_limit_m,
            sample_count=sample_count,
        )
    if mode == "nonlinear":
        return NonlinearDoubleWishboneKinematics(vehicle)
    raise ValueError(f"Unsupported kinematics mode: {mode!r}")


def _derive_axle_lookup(
    vehicle: Mapping[str, Any],
    axle: str,
    jounce_grid: FloatArray,
) -> AxleKinematicLookup:
    corner = CornerKinematics.from_vehicle(dict(vehicle), axle)
    point_sets: list[CornerPointSet] = []
    guess = np.zeros(3)
    for jounce in jounce_grid:
        guess, points, _ = corner.solve_jounce(float(jounce), guess)
        point_sets.append(points)

    contact = np.asarray([points.contact_patch for points in point_sets], dtype=float)
    tangent = np.gradient(contact, jounce_grid, axis=0, edge_order=2)
    if not np.all(np.isfinite(tangent)) or np.any(np.abs(tangent[:, 2]) < 1e-9):
        raise ValueError(f"Could not derive finite {axle} contact-patch tangents.")

    states = [
        _state_from_solution(corner, points, derivative)
        for points, derivative in zip(point_sets, tangent)
    ]
    return AxleKinematicLookup(
        jounce_m=tuple(float(value) for value in jounce_grid),
        contact_patch_offset_m=tuple(state.contact_patch_offset_m for state in states),
        wheel_center_offset_m=tuple(state.wheel_center_offset_m for state in states),
        contact_patch_tangent=tuple(state.contact_patch_tangent for state in states),
        camber_rad=tuple(state.camber_rad for state in states),
        toe_rad=tuple(state.toe_rad for state in states),
        caster_rad=tuple(state.caster_rad for state in states),
        kpi_rad=tuple(state.kpi_rad for state in states),
        mechanical_trail_m=tuple(state.mechanical_trail_m for state in states),
        scrub_radius_m=tuple(state.scrub_radius_m for state in states),
    )


def _state_from_solution(
    corner: CornerKinematics,
    points: CornerPointSet,
    tangent: ArrayLike,
) -> AxleKinematicState:
    initial = corner.initial_point_set()
    radial = np.asarray(points.wheel_center) - np.asarray(points.contact_patch)
    forward = np.asarray(points.tire_front) - np.asarray(points.wheel_center)
    return AxleKinematicState(
        contact_patch_offset_m=_tuple3(
            np.asarray(points.contact_patch) - np.asarray(initial.contact_patch)
        ),
        wheel_center_offset_m=_tuple3(
            np.asarray(points.wheel_center) - np.asarray(initial.wheel_center)
        ),
        contact_patch_tangent=_tuple3(tangent),
        camber_rad=math.atan2(float(radial[1]), float(radial[2])),
        toe_rad=math.atan2(float(forward[1]), float(forward[0])),
        caster_rad=math.radians(corner.caster_deg(points)),
        kpi_rad=math.radians(corner.kpi_deg(points)),
        mechanical_trail_m=corner.mech_trail_m(points),
        scrub_radius_m=corner.scrub_m(points),
    )


def _assemble_vehicle_state(
    jounce_m: FloatArray,
    front_left: AxleKinematicState,
    front_right_left_geometry: AxleKinematicState,
    rear_left: AxleKinematicState,
    rear_right_left_geometry: AxleKinematicState,
) -> VehicleKinematicState:
    left_states = (
        front_left,
        front_right_left_geometry,
        rear_left,
        rear_right_left_geometry,
    )
    side_sign = np.array([1.0, -1.0, 1.0, -1.0])

    contact_offsets = np.asarray(
        [state.contact_patch_offset_m for state in left_states], dtype=float
    )
    wheel_offsets = np.asarray(
        [state.wheel_center_offset_m for state in left_states], dtype=float
    )
    tangents = np.asarray(
        [state.contact_patch_tangent for state in left_states], dtype=float
    )
    contact_offsets[:, 1] *= side_sign
    wheel_offsets[:, 1] *= side_sign
    tangents[:, 1] *= side_sign

    longitudinal = -tangents[:, 0] / tangents[:, 2]
    lateral = -tangents[:, 1] / tangents[:, 2]
    instant_links = DoubleWishboneInstantLinks(
        corners=tuple(
            CornerInstantLink(float(longitudinal[index]), float(lateral[index]))
            for index in range(4)
        )  # type: ignore[arg-type]
    )
    return VehicleKinematicState(
        jounce_m=jounce_m.copy(),
        contact_patch_offsets_m=contact_offsets,
        wheel_center_offsets_m=wheel_offsets,
        contact_patch_tangents=tangents,
        camber_rad=np.asarray(
            [state.camber_rad for state in left_states], dtype=float
        )
        * side_sign,
        toe_rad=np.asarray([state.toe_rad for state in left_states], dtype=float)
        * side_sign,
        caster_rad=np.asarray(
            [state.caster_rad for state in left_states], dtype=float
        ),
        kpi_rad=np.asarray([state.kpi_rad for state in left_states], dtype=float),
        mechanical_trail_m=np.asarray(
            [state.mechanical_trail_m for state in left_states], dtype=float
        ),
        scrub_radius_m=np.asarray(
            [state.scrub_radius_m for state in left_states], dtype=float
        ),
        instant_links=instant_links,
    )


def _validate_jounce(jounce_m: ArrayLike) -> FloatArray:
    jounce = np.asarray(jounce_m, dtype=float)
    if jounce.shape != (4,) or not np.all(np.isfinite(jounce)):
        raise ValueError("Corner jounce must be a finite FL, FR, RL, RR four-vector.")
    return jounce


def _interpolation_bracket(
    grid: tuple[float, ...],
    value: float,
) -> tuple[int, int, float]:
    if value <= grid[0]:
        return 0, 0, 0.0
    if value >= grid[-1]:
        last = len(grid) - 1
        return last, last, 0.0
    upper = bisect_right(grid, value)
    lower = upper - 1
    fraction = (value - grid[lower]) / (grid[upper] - grid[lower])
    return lower, upper, fraction


def _lerp_scalar(
    samples: tuple[float, ...],
    lower: int,
    upper: int,
    fraction: float,
) -> float:
    return samples[lower] + fraction * (samples[upper] - samples[lower])


def _lerp_vector(
    samples: tuple[tuple[float, float, float], ...],
    lower: int,
    upper: int,
    fraction: float,
) -> tuple[float, float, float]:
    return tuple(
        samples[lower][axis]
        + fraction * (samples[upper][axis] - samples[lower][axis])
        for axis in range(3)
    )  # type: ignore[return-value]


def _tuple3(values: ArrayLike) -> tuple[float, float, float]:
    array = np.asarray(values, dtype=float)
    if array.shape != (3,):
        raise ValueError(f"Expected a three-vector, got {array.shape}.")
    return float(array[0]), float(array[1]), float(array[2])
