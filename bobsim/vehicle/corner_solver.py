"""Flat double-wishbone corner solver with an analytic Jacobian.

``QuarterCar`` solves the same three constraints through Node and Link
objects. Each residual call there builds dozens of objects, and ``fsolve``
estimates the Jacobian by finite differences. This module keeps the same
unknowns and the same residual, written on plain floats, and solves it with
Newton's method on an exact Jacobian. The Jacobian also gives the contact-patch
motion per unit jounce through the implicit function theorem, so callers do
not need extra solves to differentiate the geometry.

Unknowns are ``(lower arm rotation, upper arm rotation, upright rotation)`` in
radians, the same vector that ``QuarterCar.solve_position`` returns.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

import numpy as np
from scipy.optimize import fsolve  # type: ignore[import-untyped]

Vec = tuple[float, float, float]

# Upright points carried by the solver, in this order.
CONTACT_PATCH, WHEEL_CENTER, TIRE_FRONT, TIE_ROD_OUTBOARD = range(4)

_NEWTON_TOL_M = 1e-14
_NEWTON_MAX_ITER = 30
_STALL_TOL_M = 1e-12
_FINAL_STEP_RAD = 1e-7
_ACCEPT_TOL_M = 1e-8


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a: Vec, s: float) -> Vec:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec, b: Vec) -> Vec:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a: Vec) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _vec(values: Sequence[float]) -> Vec:
    return (float(values[0]), float(values[1]), float(values[2]))


def _rotate(axis: Vec, angle: float, v: Vec) -> Vec:
    """Rotate ``v`` about the unit ``axis`` by Rodrigues' formula."""
    c = math.cos(angle)
    s = math.sin(angle)
    k = _dot(axis, v) * (1.0 - c)
    w = _cross(axis, v)
    return (
        v[0] * c + w[0] * s + axis[0] * k,
        v[1] * c + w[1] * s + axis[1] * k,
        v[2] * c + w[2] * s + axis[2] * k,
    )


def _kingpin_frame(d: Vec) -> tuple[float, float, float, float]:
    """Return ``(alpha, beta, length, sign)`` of the kingpin frame angles.

    ``Link.rotation_angles`` defines the frame: ``alpha`` about x and ``beta``
    about y turn the kingpin vector onto +z.
    """
    length = _norm(d)
    sign = (d[2] > 0.0) - (d[2] < 0.0)
    return math.atan(d[1] / d[2]), sign * math.asin(d[0] / length), length, float(sign)


def _frame_apply(alpha: float, beta: float, v: Vec) -> Vec:
    """Apply ``Rx(-alpha) @ Ry(beta)`` to ``v``."""
    cb, sb = math.cos(beta), math.sin(beta)
    x = cb * v[0] + sb * v[2]
    z = -sb * v[0] + cb * v[2]
    ca, sa = math.cos(alpha), math.sin(alpha)
    return (x, ca * v[1] + sa * z, -sa * v[1] + ca * z)


def _frame_inverse(alpha: float, beta: float, v: Vec) -> Vec:
    """Apply ``Ry(-beta) @ Rx(alpha)``, the inverse of ``_frame_apply``."""
    ca, sa = math.cos(alpha), math.sin(alpha)
    y = ca * v[1] - sa * v[2]
    z = sa * v[1] + ca * v[2]
    cb, sb = math.cos(beta), math.sin(beta)
    return (cb * v[0] - sb * z, y, sb * v[0] + cb * z)


@dataclass(frozen=True)
class CornerSolution:
    """One solved corner pose.

    Attributes
    ----------
    rotations : numpy.ndarray
        Lower arm, upper arm and upright rotations in radians.
    lower_o, upper_o : numpy.ndarray
        Outboard ball joints in meters.
    points : numpy.ndarray
        Contact patch, wheel center, tire front and tie-rod outboard point,
        one row each, in meters.
    residual_norm : float
        Euclidean norm of the constraint residual in meters.
    contact_patch_tangent : numpy.ndarray
        Contact-patch motion per meter of jounce at fixed rack displacement.
    rotation_rates : numpy.ndarray
        Rotation change per meter of jounce (column 0) and per meter of rack
        displacement (column 1), in radians per meter. A caller can predict the
        next guess from it.
    """

    rotations: np.ndarray
    lower_o: np.ndarray
    upper_o: np.ndarray
    points: np.ndarray
    residual_norm: float
    contact_patch_tangent: np.ndarray
    rotation_rates: np.ndarray


class CornerSolver:
    """Solve one double-wishbone corner for jounce and rack displacement.

    Parameters
    ----------
    lower_fore_i, lower_aft_i, upper_fore_i, upper_aft_i : Sequence[float]
        Inboard wishbone pickups in meters.
    lower_o, upper_o : Sequence[float]
        Initial outboard ball joints in meters.
    tie_i, tie_o : Sequence[float]
        Initial inboard (rack) and outboard tie-rod points in meters.
    contact_patch, wheel_center, tire_front : Sequence[float]
        Initial wheel points in meters.
    """

    def __init__(
        self,
        *,
        lower_fore_i: Sequence[float],
        lower_aft_i: Sequence[float],
        upper_fore_i: Sequence[float],
        upper_aft_i: Sequence[float],
        lower_o: Sequence[float],
        upper_o: Sequence[float],
        tie_i: Sequence[float],
        tie_o: Sequence[float],
        contact_patch: Sequence[float],
        wheel_center: Sequence[float],
        tire_front: Sequence[float],
    ) -> None:
        self.lower_pivot = _vec(lower_fore_i)
        self.upper_pivot = _vec(upper_fore_i)
        lower_axis = _sub(self.lower_pivot, _vec(lower_aft_i))
        upper_axis = _sub(self.upper_pivot, _vec(upper_aft_i))
        self.lower_axis = _scale(lower_axis, 1.0 / _norm(lower_axis))
        self.upper_axis = _scale(upper_axis, 1.0 / _norm(upper_axis))
        lower_o0 = _vec(lower_o)
        upper_o0 = _vec(upper_o)
        self.lower_arm = _sub(lower_o0, self.lower_pivot)
        self.upper_arm = _sub(upper_o0, self.upper_pivot)

        alpha, beta, self.kingpin_length, _ = _kingpin_frame(_sub(upper_o0, lower_o0))
        # Upright points in the kingpin frame, relative to the lower ball joint.
        self.local_points = tuple(
            _frame_inverse(alpha, beta, _sub(_vec(point), lower_o0))
            for point in (contact_patch, wheel_center, tire_front, tie_o)
        )
        self.tie_i = _vec(tie_i)
        self.tie_length = _norm(_sub(_vec(tie_o), self.tie_i))
        self.contact_patch_z = float(contact_patch[2])

    def _upright(self, x: Sequence[float] | np.ndarray) -> tuple[Vec, Vec, Vec, float, float, float, float]:
        """Return ball joints, kingpin axis, frame angles and kingpin length."""
        lower = _add(self.lower_pivot, _rotate(self.lower_axis, x[0], self.lower_arm))
        upper = _add(self.upper_pivot, _rotate(self.upper_axis, x[1], self.upper_arm))
        d = _sub(upper, lower)
        alpha, beta, length, sign = _kingpin_frame(d)
        return lower, upper, _scale(d, 1.0 / length), alpha, beta, length, sign

    def _point(self, index: int, lower: Vec, axis: Vec, alpha: float, beta: float, psi: float) -> Vec:
        return _add(lower, _rotate(axis, psi, _frame_apply(alpha, beta, self.local_points[index])))

    def residual(self, x: Sequence[float] | np.ndarray, jounce_m: float, rack_m: float) -> np.ndarray:
        """Return kingpin length, tie-rod length and contact height errors in meters."""
        lower, _, axis, alpha, beta, length, _ = self._upright(x)
        contact = self._point(CONTACT_PATCH, lower, axis, alpha, beta, x[2])
        tie = _sub(self._point(TIE_ROD_OUTBOARD, lower, axis, alpha, beta, x[2]), self.tie_i)
        return np.array((
            length - self.kingpin_length,
            math.sqrt(tie[0] * tie[0] + (tie[1] - rack_m) ** 2 + tie[2] * tie[2]) - self.tie_length,
            contact[2] - (self.contact_patch_z + jounce_m),
        ))

    def _evaluate(self, x: Sequence[float] | np.ndarray, jounce_m: float, rack_m: float) -> tuple[
        Vec, tuple[Vec, Vec, Vec], tuple[Vec, Vec, Vec], Vec, float,
    ]:
        """Return residual, Jacobian rows, contact-patch derivatives, contact patch, tie-rod y direction.

        The kingpin frame turns with the ball joints. Its angular velocity is
        the sum of the frame-angle rates, and the upright rotation about the
        moving kingpin adds ``sin(psi) dn + (1 - cos(psi)) n x dn``.
        """
        lower, upper, n, alpha, beta, length, sign = self._upright(x)
        psi = x[2]
        contact = self._point(CONTACT_PATCH, lower, n, alpha, beta, psi)
        tie_o = self._point(TIE_ROD_OUTBOARD, lower, n, alpha, beta, psi)
        tie = (tie_o[0] - self.tie_i[0], tie_o[1] - self.tie_i[1] - rack_m, tie_o[2] - self.tie_i[2])
        tie_length = _norm(tie)
        tie_dir = _scale(tie, 1.0 / tie_length)
        contact_arm = _sub(contact, lower)
        tie_arm = _sub(tie_o, lower)

        cos_psi, sin_psi = math.cos(psi), math.sin(psi)
        d = _scale(n, length)
        yz2 = d[1] * d[1] + d[2] * d[2]
        n0_root = math.sqrt(max(1.0 - n[0] * n[0], 1e-300))
        cos_a, sin_a = math.cos(alpha), math.sin(alpha)

        # Column 0: lower arm moves the lower ball joint; column 1: upper arm moves the upper one.
        d_lower = _cross(self.lower_axis, _sub(lower, self.lower_pivot))
        d_upper = _cross(self.upper_axis, _sub(upper, self.upper_pivot))
        contact_cols = []
        jac_cols = []
        for d_base, d_d in ((d_lower, _scale(d_lower, -1.0)), ((0.0, 0.0, 0.0), d_upper)):
            along = _dot(n, d_d)
            inv = 1.0 / length
            dn = ((d_d[0] - n[0] * along) * inv, (d_d[1] - n[1] * along) * inv, (d_d[2] - n[2] * along) * inv)
            d_alpha = (d[2] * d_d[1] - d[1] * d_d[2]) / yz2
            d_beta = sign * dn[0] / n0_root
            frame_omega = _rotate(n, psi, (-d_alpha, d_beta * cos_a, -d_beta * sin_a))
            n_dn = _cross(n, dn)
            k = 1.0 - cos_psi
            omega = (
                dn[0] * sin_psi + n_dn[0] * k + frame_omega[0],
                dn[1] * sin_psi + n_dn[1] * k + frame_omega[1],
                dn[2] * sin_psi + n_dn[2] * k + frame_omega[2],
            )
            d_contact = _add(d_base, _cross(omega, contact_arm))
            d_tie = _add(d_base, _cross(omega, tie_arm))
            contact_cols.append(d_contact)
            jac_cols.append((along, _dot(tie_dir, d_tie), d_contact[2]))
        # Column 2: the upright turns about the kingpin.
        d_contact = _cross(n, contact_arm)
        contact_cols.append(d_contact)
        jac_cols.append((0.0, _dot(tie_dir, _cross(n, tie_arm)), d_contact[2]))

        residual = (
            length - self.kingpin_length,
            tie_length - self.tie_length,
            contact[2] - (self.contact_patch_z + jounce_m),
        )
        c0, c1, c2 = jac_cols
        rows = ((c0[0], c1[0], c2[0]), (c0[1], c1[1], c2[1]), (c0[2], c1[2], c2[2]))
        return residual, rows, (contact_cols[0], contact_cols[1], contact_cols[2]), contact, tie_dir[1]

    def jacobian(self, x: Sequence[float] | np.ndarray, jounce_m: float, rack_m: float) -> np.ndarray:
        """Return the exact residual Jacobian with respect to the rotations."""
        return np.array(self._evaluate(x, jounce_m, rack_m)[1])

    def solve(
        self,
        jounce_m: float,
        rack_m: float = 0.0,
        guess: Sequence[float] | np.ndarray = (0.0, 0.0, 0.0),
    ) -> CornerSolution:
        """Solve the corner pose.

        Parameters
        ----------
        jounce_m : float
            Contact-patch vertical travel from the initial pose in meters.
        rack_m : float
            Lateral rack displacement in meters.
        guess : Sequence[float]
            Initial rotations in radians. A guess predicted from a nearby
            solution and its ``rotation_rates`` converges in one Newton step.

        Returns
        -------
        CornerSolution
            Pose, residual norm, contact-patch tangent and rotation rates.

        Raises
        ------
        ValueError
            Inputs are nonfinite or the constraints have no solution near the guess.
        """
        if len(guess) != 3:
            raise ValueError("Corner position guess must contain three rotations")
        x = [float(guess[0]), float(guess[1]), float(guess[2])]
        jounce_m = float(jounce_m)
        rack_m = float(rack_m)
        if not all(map(math.isfinite, (jounce_m, rack_m, *x))):
            raise ValueError("Corner position inputs must be finite")
        evaluated = self._newton(x, jounce_m, rack_m)
        if evaluated is None:
            # MINPACK's trust region recovers from guesses where plain Newton diverges.
            def fallback_residual(v: np.ndarray) -> np.ndarray:
                return self.residual(v, jounce_m, rack_m)

            def fallback_jacobian(v: np.ndarray) -> np.ndarray:
                return self.jacobian(v, jounce_m, rack_m)

            # A near-zero step can signal either convergence or an unreachable
            # pose. The physical closure test below decides which is acceptable.
            solution, _, _, _ = fsolve(
                fallback_residual, np.array(guess, dtype=float), fprime=fallback_jacobian, full_output=True,
            )
            x = [float(value) for value in solution]
            evaluated = self._evaluate(x, jounce_m, rack_m)
        rows, contact_cols, tie_dir_y = evaluated[1], evaluated[2], evaluated[4]

        lower, upper, n, alpha, beta, length, _ = self._upright(x)
        points = [self._point(index, lower, n, alpha, beta, x[2]) for index in range(4)]
        tie = _sub(points[TIE_ROD_OUTBOARD], (self.tie_i[0], self.tie_i[1] + rack_m, self.tie_i[2]))
        residual = (
            length - self.kingpin_length,
            _norm(tie) - self.tie_length,
            points[CONTACT_PATCH][2] - (self.contact_patch_z + jounce_m),
        )
        residual_norm = math.sqrt(_dot(residual, residual))
        if not math.isfinite(residual_norm) or residual_norm > _ACCEPT_TOL_M:
            raise ValueError(f"Corner geometry constraint residual {residual_norm:.3g} m")

        # Implicit function theorem: J dx/dp = -dr/dp. Jounce enters only the
        # height residual (-1); rack enters the tie-rod residual (-tie_dir_y).
        # The Jacobian may come from the last Newton iterate, at most 1e-7 rad away.
        jounce_rate = _solve3(rows, (0.0, 0.0, 1.0))
        rack_rate = _solve3(rows, (0.0, tie_dir_y, 0.0))
        if jounce_rate is None or rack_rate is None:
            raise ValueError("Corner geometry is at a singular linkage position")
        tangent = tuple(
            sum(contact_cols[k][axis] * jounce_rate[k] for k in range(3)) for axis in range(3)
        )
        return CornerSolution(
            rotations=np.array(x),
            lower_o=np.array(lower),
            upper_o=np.array(upper),
            points=np.array(points),
            residual_norm=residual_norm,
            contact_patch_tangent=np.array(tangent),
            rotation_rates=np.array((jounce_rate, rack_rate)).T,
        )

    def _newton(
        self, x: list[float], jounce_m: float, rack_m: float,
    ) -> tuple[Vec, tuple[Vec, Vec, Vec], tuple[Vec, Vec, Vec], Vec, float] | None:
        """Run Newton from ``x`` in place.

        Returns the evaluation at the last iterate, or None on failure. Newton
        converges quadratically, so a step below ``_FINAL_STEP_RAD`` leaves an
        error far below rounding and the solve stops without another evaluation.
        The caller checks the residual of the final ``x``.
        """
        previous = math.inf
        for _ in range(_NEWTON_MAX_ITER):
            try:
                evaluated = self._evaluate(x, jounce_m, rack_m)
            except (ValueError, ZeroDivisionError):
                return None
            residual = evaluated[0]
            norm = math.sqrt(_dot(residual, residual))
            if norm <= _NEWTON_TOL_M:
                return evaluated
            if not math.isfinite(norm) or norm > 4.0 * previous:
                return None
            if norm >= previous and norm <= _STALL_TOL_M:
                # Rounding stalls a converged solve.
                return evaluated
            step = _solve3(evaluated[1], residual)
            if step is None:
                return None
            x[0] -= step[0]
            x[1] -= step[1]
            x[2] -= step[2]
            if max(abs(step[0]), abs(step[1]), abs(step[2])) <= _FINAL_STEP_RAD:
                return evaluated
            previous = norm
        return None


def _solve3(a: tuple[Vec, Vec, Vec], b: Vec) -> Vec | None:
    """Solve a 3x3 system by Cramer's rule; None when singular."""
    (a00, a01, a02), (a10, a11, a12), (a20, a21, a22) = a
    c0 = a11 * a22 - a12 * a21
    c1 = a12 * a20 - a10 * a22
    c2 = a10 * a21 - a11 * a20
    det = a00 * c0 + a01 * c1 + a02 * c2
    if det == 0.0 or not math.isfinite(det):
        return None
    inv = 1.0 / det
    b0, b1, b2 = b
    return (
        (b0 * c0 + b1 * (a02 * a21 - a01 * a22) + b2 * (a01 * a12 - a02 * a11)) * inv,
        (b0 * c1 + b1 * (a00 * a22 - a02 * a20) + b2 * (a02 * a10 - a00 * a12)) * inv,
        (b0 * c2 + b1 * (a01 * a20 - a00 * a21) + b2 * (a00 * a11 - a01 * a10)) * inv,
    )
