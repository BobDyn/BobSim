"""Rigid double-wishbone geometry independent of any vehicle dynamics engine."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import math
from typing import Any, Self

import numpy as np
from scipy.optimize import root_scalar

from bobsim.vehicle.corner_solver import CornerSolution, CornerSolver


@dataclass(frozen=True)
class CornerPointSet:
    lower_o: Any
    upper_o: Any
    tie_o: Any
    wheel_center: Any
    contact_patch: Any
    tire_front: Any


def corner_point_set(solved: CornerSolution) -> CornerPointSet:
    """Return the hardpoints of a solved corner as a ``CornerPointSet``."""
    contact, wheel_center, tire_front, tie_o = solved.points
    return CornerPointSet(
        lower_o=solved.lower_o,
        upper_o=solved.upper_o,
        tie_o=tie_o,
        wheel_center=wheel_center,
        contact_patch=contact,
        tire_front=tire_front,
    )


@dataclass
class CornerGeometry:
    """Left-side geometry used by replay and the suspension sweeps."""

    axle: str
    lower_fore_i: Any
    lower_aft_i: Any
    upper_fore_i: Any
    upper_aft_i: Any
    lower_o_initial: Any
    upper_o_initial: Any
    tie_o_initial: Any
    rack_pickup_initial: Any
    wheel_center_initial: Any
    contact_patch_initial: Any
    tire_front_initial: Any

    @classmethod
    def from_vehicle(cls, vehicle: dict[str, Any], axle: str) -> Self:
        side = vehicle.get(axle, {})
        if not isinstance(side, dict):
            raise ValueError(f"{axle} vehicle section is missing")
        suspension = side.get("suspension", {})
        steering = side.get("steering", {})
        wheel = side.get("wheel", {})
        if not isinstance(suspension, dict) or not isinstance(steering, dict):
            raise ValueError(f"{axle} suspension and steering sections are required")
        if not isinstance(wheel, dict):
            wheel = {}

        wheel_center = _vector(suspension.get("wheel_center_m"), f"{axle}.suspension.wheel_center_m")
        radius_m = _finite_number(wheel.get("radius_m"), f"{axle}.wheel.radius_m", default=0.2)
        camber_rad = math.radians(_finite_number(wheel.get("camber_deg"), f"{axle}.wheel.camber_deg", default=0.0))
        toe_rad = math.radians(_finite_number(wheel.get("toe_deg"), f"{axle}.wheel.toe_deg", default=0.0))
        contact_patch = wheel_center - np.array([0.0, radius_m * math.sin(camber_rad), radius_m * math.cos(camber_rad)])
        tire_front = wheel_center + np.array([radius_m * math.cos(toe_rad), radius_m * math.sin(toe_rad), 0.0])

        return cls(
            axle=axle,
            lower_fore_i=_vector(suspension.get("lower_fore_i_m"), f"{axle}.suspension.lower_fore_i_m"),
            lower_aft_i=_vector(suspension.get("lower_aft_i_m"), f"{axle}.suspension.lower_aft_i_m"),
            upper_fore_i=_vector(suspension.get("upper_fore_i_m"), f"{axle}.suspension.upper_fore_i_m"),
            upper_aft_i=_vector(suspension.get("upper_aft_i_m"), f"{axle}.suspension.upper_aft_i_m"),
            lower_o_initial=_vector(suspension.get("lower_o_m"), f"{axle}.suspension.lower_o_m"),
            upper_o_initial=_vector(suspension.get("upper_o_m"), f"{axle}.suspension.upper_o_m"),
            tie_o_initial=_vector(suspension.get("tie_o_m"), f"{axle}.suspension.tie_o_m"),
            rack_pickup_initial=_vector(steering.get("rack_pickup_m"), f"{axle}.steering.rack_pickup_m"),
            wheel_center_initial=wheel_center,
            contact_patch_initial=contact_patch,
            tire_front_initial=tire_front,
        )

    @cached_property
    def solver(self) -> CornerSolver:
        """## Corner Solver

        Returns
        -------
        CornerSolver
            Flat solver for the ``QuarterCar`` constraints, with an exact Jacobian.
        """
        return CornerSolver(
            lower_fore_i=self.lower_fore_i,
            lower_aft_i=self.lower_aft_i,
            upper_fore_i=self.upper_fore_i,
            upper_aft_i=self.upper_aft_i,
            lower_o=self.lower_o_initial,
            upper_o=self.upper_o_initial,
            tie_i=self.rack_pickup_initial,
            tie_o=self.tie_o_initial,
            contact_patch=self.contact_patch_initial,
            wheel_center=self.wheel_center_initial,
            tire_front=self.tire_front_initial,
        )

    def solve_jounce(
        self, jounce_m: float, guess: Any, *, rack_displacement_m: float = 0.0,
    ) -> tuple[Any, CornerPointSet, float]:
        """## Solve Corner Position

        Parameters
        ----------
        jounce_m : float
            Contact-patch travel from the initial pose in meters.
        guess : array_like
            Initial lower-arm, upper-arm and upright rotation guesses in radians.
        rack_displacement_m : float
            Lateral rack displacement in meters.

        Returns
        -------
        tuple
            Corner rotations, an independent snapshot of the points, and residual norm.
        """
        solved = self.solver.solve(float(jounce_m), float(rack_displacement_m), guess)
        return solved.rotations, corner_point_set(solved), solved.residual_norm

    def rack_from_steering(self, steering_rad: float) -> float:
        """Solve mean roadwheel heading at zero jounce for lateral rack travel."""
        if not math.isfinite(steering_rad):
            raise ValueError("Steering angle must be finite.")
        if steering_rad == 0.0:
            return 0.0

        def residual(rack: float) -> float:
            headings = []
            for sign in (1.0, -1.0):
                _, points, _ = self.solve_jounce(
                    0.0, np.zeros(3), rack_displacement_m=sign * rack,
                )
                forward = np.asarray(points.tire_front) - np.asarray(points.wheel_center)
                headings.append(sign * math.atan2(float(forward[1]), float(forward[0])))
            return float(np.mean(headings)) - steering_rad

        result = root_scalar(residual, x0=0.0, x1=1e-4, xtol=1e-11)
        if not result.converged or abs(residual(result.root)) > 1e-8:
            raise ValueError("Could not solve rack displacement for requested steering.")
        return float(result.root)


def _vector(value: Any, label: str) -> Any:
    if np is None:
        raise RuntimeError("NumPy is required for kinematics previews")
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{label} must be a 3D coordinate")
    vector = np.array([float(item) for item in value], dtype=float)
    if not np.all(np.isfinite(vector)):
        raise ValueError(f"{label} must contain finite numbers")
    return vector


def _finite_number(value: Any, label: str, *, default: float) -> float:
    if value is None:
        return default
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    return number
