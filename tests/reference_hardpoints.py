"""Static rigid-corner geometry for hardpoint comparisons, including SHARK imports."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from bobsim.vehicle.wishbone import CornerGeometry, CornerPointSet

from bobsim.vehicle.kinematic_curves import (
    DEFAULT_ROLL_DEG as DEFAULT_ROLL_DEG,
    DEFAULT_STEER_M as DEFAULT_STEER_M,
    DEFAULT_SWEEP_M as DEFAULT_SWEEP_M,
    KINEMATIC_CURVE_META as KINEMATIC_CURVE_META,
)

BUMP_CURVE_SOURCES = {
    "bump_camber_deg": "camber_deg",
    "bump_toe_deg": "toe_deg",
    "bump_caster_deg": "caster_deg",
    "bump_kpi_deg": "kpi_deg",
    "bump_mech_trail_mm": "mech_trail_mm",
    "bump_scrub_mm": "scrub_mm",
    "bump_rc_y_mm": "rc_y_mm",
    "bump_rc_z_mm": "rc_z_mm",
    "bump_front_ic_y_mm": "front_ic_y_mm",
    "bump_front_ic_z_mm": "front_ic_z_mm",
    "bump_front_swing_arm_mm": "front_swing_arm_mm",
    "bump_rc_height_mm": "roll_center_height_mm",
    "bump_rc_migration_mm": "roll_center_migration_mm",
}

ROLL_CURVE_SOURCES = {
    "roll_camber_deg": "camber_deg",
    "roll_toe_deg": "toe_deg",
    "roll_caster_deg": "caster_deg",
    "roll_kpi_deg": "kpi_deg",
    "roll_mech_trail_mm": "mech_trail_mm",
    "roll_scrub_mm": "scrub_mm",
    "roll_rc_y_mm": "rc_y_mm",
    "roll_rc_z_mm": "rc_z_mm",
    "roll_front_ic_y_mm": "front_ic_y_mm",
    "roll_front_ic_z_mm": "front_ic_z_mm",
    "roll_front_swing_arm_mm": "front_swing_arm_mm",
    "roll_rc_height_mm": "roll_center_height_mm",
    "roll_rc_migration_mm": "roll_center_migration_mm",
}

STEER_CURVE_SOURCES = {
    "steer_toe_deg": "toe_deg",
    "steer_rc_height_mm": "roll_center_height_mm",
    "steer_camber_deg": "camber_deg",
    "steer_scrub_mm": "scrub_mm",
    "steer_mech_trail_mm": "mech_trail_mm",
    "steer_rc_y_mm": "rc_y_mm",
    "steer_rc_z_mm": "rc_z_mm",
    "steer_kpi_deg": "kpi_deg",
    "steer_caster_deg": "caster_deg",
}


class HardpointSweep(CornerGeometry):
    """Compute engineering sweeps from the shared hardpoint constraints."""

    def solve_sweep(
        self,
        sweep_m: tuple[float, ...],
        roll_deg: tuple[float, ...] = DEFAULT_ROLL_DEG,
        steer_m: tuple[float, ...] = (),
    ) -> dict[str, Any]:
        curves: dict[str, list[float | None]] = {str(item["id"]): [] for item in KINEMATIC_CURVE_META}
        points: list[dict[str, Any]] = []
        warnings: list[str] = []
        steer_x_deg: list[float | None] = []
        guess = np.array([0.0, 0.0, 0.0])
        solved_count = 0
        roll_solved_count = 0

        for jounce in sweep_m:
            try:
                solution, point_set, residual_norm = self.solve_jounce(jounce, guess)
                guess = solution
                solved_count += 1
                curve_values = self.curve_values(point_set, solution, residual_norm)
                for key, source in BUMP_CURVE_SOURCES.items():
                    curves[key].append(_json_optional_float(curve_values.get(source)))
                points.append(
                    {
                        "jounce_m": _json_float(jounce),
                        "lower_o_m": _json_point(point_set.lower_o),
                        "upper_o_m": _json_point(point_set.upper_o),
                        "wheel_center_m": _json_point(point_set.wheel_center),
                        "contact_patch_m": _json_point(point_set.contact_patch),
                        "tie_o_m": _json_point(point_set.tie_o),
                        "kingpin_ground_m": _json_point(self.kingpin_ground_intersection(point_set)),
                        "residual_norm_m": _json_float(residual_norm),
                    }
                )
            except Exception as exc:
                for key in BUMP_CURVE_SOURCES:
                    curves[key].append(None)
                points.append({"jounce_m": _json_float(jounce), "error": str(exc)})
                warnings.append(f"{self.axle} {jounce * 1000:.0f} mm: {exc}")

        right_guess = np.array([0.0, 0.0, 0.0])
        left_guess = np.array([0.0, 0.0, 0.0])
        for roll_angle in roll_deg:
            try:
                right_jounce = self.roll_jounce_m(roll_angle)
                left_jounce = -right_jounce
                right_solution, right_points, right_residual = self.solve_jounce(right_jounce, right_guess)
                left_solution, left_points, _left_residual = self.solve_jounce(left_jounce, left_guess)
                right_guess = right_solution
                left_guess = left_solution
                roll_solved_count += 1
                curve_values = self.curve_values(right_points, right_solution, right_residual)
                roll_center = self.roll_center_pair_yz(right_points, left_points)
                curve_values["rc_y_mm"] = _scale_optional(roll_center[0] if roll_center else None, 1000.0)
                curve_values["rc_z_mm"] = _scale_optional(roll_center[1] if roll_center else None, 1000.0)
                curve_values["roll_center_height_mm"] = _scale_optional(
                    roll_center[1] - float((right_points.contact_patch[2] + left_points.contact_patch[2]) / 2)
                    if roll_center else None,
                    1000.0,
                )
                for key, source in ROLL_CURVE_SOURCES.items():
                    curves[key].append(_json_optional_float(curve_values.get(source)))
            except Exception as exc:
                for key in ROLL_CURVE_SOURCES:
                    curves[key].append(None)
                warnings.append(f"{self.axle} roll {roll_angle:+.2f} deg: {exc}")

        steer_guess = np.array([0.0, 0.0, 0.0])
        steer_solved_count = 0
        for rack_m in steer_m:
            try:
                solution, point_set, residual_norm = self.solve_jounce(0.0, steer_guess, rack_displacement_m=rack_m)
                steer_guess = solution
                steer_solved_count += 1
                curve_values = self.curve_values(point_set, solution, residual_norm)
                for key, source in STEER_CURVE_SOURCES.items():
                    curves[key].append(_json_optional_float(curve_values.get(source)))
                steer_x_deg.append(_json_optional_float(curve_values.get("steer_angle_deg")))
            except Exception as exc:
                for key in STEER_CURVE_SOURCES:
                    curves[key].append(None)
                steer_x_deg.append(None)
                warnings.append(f"{self.axle} steer rack {rack_m * 1000.0:+.1f} mm: {exc}")

        return {
            "ok": solved_count == len(sweep_m) and roll_solved_count == len(roll_deg)
            and steer_solved_count == len(steer_m),
            "solved_count": solved_count,
            "roll_solved_count": roll_solved_count,
            "steer_solved_count": steer_solved_count,
            "curves": curves,
            "points": points,
            "steer_x_deg": steer_x_deg,
            "warnings": warnings[:6],
        }

    def curve_values(self, point_set: CornerPointSet, solution: Any, residual_norm: float) -> dict[str, float | None]:
        radial = point_set.wheel_center - point_set.contact_patch
        forward = point_set.tire_front - point_set.wheel_center
        kingpin_ground = self.kingpin_ground_intersection(point_set)
        initial = self.initial_point_set()
        initial_radial = initial.wheel_center - initial.contact_patch
        initial_forward = initial.tire_front - initial.wheel_center
        initial_kingpin_ground = self.kingpin_ground_intersection(initial)
        # Camber sign: inward wheel tilt is negative.
        # simulation_toolkit `gamma` is inclination, with the opposite sign on the left side.
        camber_deg = math.degrees(math.atan2(float(radial[1]), float(radial[2])))
        toe_deg = math.degrees(math.atan2(float(forward[1]), float(forward[0])))
        caster_deg = self.caster_deg(point_set)
        kpi_deg = self.kpi_deg(point_set)
        initial_camber_deg = math.degrees(math.atan2(float(initial_radial[1]), float(initial_radial[2])))
        initial_toe_deg = math.degrees(math.atan2(float(initial_forward[1]), float(initial_forward[0])))
        initial_caster_deg = self.caster_deg(initial)
        initial_kpi_deg = self.kpi_deg(initial)
        mech_trail_mm = 1000.0 * self.mech_trail_m(point_set, kingpin_ground)
        scrub_mm = 1000.0 * self.scrub_m(point_set, kingpin_ground)
        initial_mech_trail_mm = 1000.0 * self.mech_trail_m(initial, initial_kingpin_ground)
        initial_scrub_mm = 1000.0 * self.scrub_m(initial, initial_kingpin_ground)
        front_ic = self.front_view_instant_center(point_set)
        initial_front_ic = self.front_view_instant_center(initial)
        side_ic = self.side_view_instant_center(point_set)
        roll_center = self.roll_center(point_set, front_ic)
        initial_roll_center = self.roll_center(initial, initial_front_ic)
        values: dict[str, float | None] = {
            "camber_deg": camber_deg,
            "camber_change_deg": camber_deg - initial_camber_deg,
            "toe_deg": toe_deg,
            "toe_change_deg": toe_deg - initial_toe_deg,
            "caster_deg": caster_deg,
            "caster_change_deg": caster_deg - initial_caster_deg,
            "kpi_deg": kpi_deg,
            "kpi_change_deg": kpi_deg - initial_kpi_deg,
            "mech_trail_mm": mech_trail_mm,
            "mech_trail_change_mm": mech_trail_mm - initial_mech_trail_mm,
            "scrub_mm": scrub_mm,
            "scrub_change_mm": scrub_mm - initial_scrub_mm,
            "track_width_mm": 2000.0 * abs(float(point_set.contact_patch[1])),
            "track_change_mm": 2000.0 * float(point_set.contact_patch[1] - self.contact_patch_initial[1]),
            "wheel_center_track_change_mm": 2000.0 * float(point_set.wheel_center[1] - self.wheel_center_initial[1]),
            "wheel_center_x_mm": 1000.0 * float(point_set.wheel_center[0] - self.wheel_center_initial[0]),
            "wheel_center_y_mm": 1000.0 * float(point_set.wheel_center[1] - self.wheel_center_initial[1]),
            "wheel_center_z_mm": 1000.0 * float(point_set.wheel_center[2] - self.wheel_center_initial[2]),
            "contact_patch_x_mm": 1000.0 * float(point_set.contact_patch[0] - self.contact_patch_initial[0]),
            "contact_patch_y_mm": 1000.0 * float(point_set.contact_patch[1] - self.contact_patch_initial[1]),
            "contact_patch_z_mm": 1000.0 * float(point_set.contact_patch[2] - self.contact_patch_initial[2]),
            "contact_patch_scrub_mm": 1000.0 * float(point_set.contact_patch[1] - self.contact_patch_initial[1]),
            "kingpin_ground_x_mm": 1000.0 * float(kingpin_ground[0] - initial_kingpin_ground[0]),
            "kingpin_ground_y_mm": 1000.0 * float(kingpin_ground[1] - initial_kingpin_ground[1]),
            "kingpin_ground_z_mm": 1000.0 * float(kingpin_ground[2] - initial_kingpin_ground[2]),
            "lower_o_x_mm": 1000.0 * float(point_set.lower_o[0] - self.lower_o_initial[0]),
            "lower_o_y_mm": 1000.0 * float(point_set.lower_o[1] - self.lower_o_initial[1]),
            "lower_o_z_mm": 1000.0 * float(point_set.lower_o[2] - self.lower_o_initial[2]),
            "upper_o_x_mm": 1000.0 * float(point_set.upper_o[0] - self.upper_o_initial[0]),
            "upper_o_y_mm": 1000.0 * float(point_set.upper_o[1] - self.upper_o_initial[1]),
            "upper_o_z_mm": 1000.0 * float(point_set.upper_o[2] - self.upper_o_initial[2]),
            "tie_o_x_mm": 1000.0 * float(point_set.tie_o[0] - self.tie_o_initial[0]),
            "tie_o_y_mm": 1000.0 * float(point_set.tie_o[1] - self.tie_o_initial[1]),
            "tie_o_z_mm": 1000.0 * float(point_set.tie_o[2] - self.tie_o_initial[2]),
            "front_ic_y_mm": _scale_optional(front_ic[0] if front_ic else None, 1000.0),
            "front_ic_z_mm": _scale_optional(front_ic[1] if front_ic else None, 1000.0),
            "front_swing_arm_mm": self.front_view_swing_arm_mm(point_set, front_ic),
            "rc_y_mm": 0.0 if roll_center is not None else None,
            "rc_z_mm": _scale_optional(roll_center, 1000.0),
            "roll_center_z_mm": _scale_optional(roll_center, 1000.0),
            "roll_center_height_mm": _scale_optional(
                None if roll_center is None else roll_center - float(point_set.contact_patch[2]),
                1000.0,
            ),
            "roll_center_migration_mm": _scale_optional(
                None if roll_center is None or initial_roll_center is None else roll_center - initial_roll_center,
                1000.0,
            ),
            "side_ic_x_mm": _scale_optional(side_ic[0] if side_ic else None, 1000.0),
            "side_ic_z_mm": _scale_optional(side_ic[1] if side_ic else None, 1000.0),
            "side_swing_arm_mm": self.side_view_swing_arm_mm(point_set, side_ic),
            "side_view_angle_deg": self.side_view_swing_arm_angle_deg(point_set, side_ic),
            "lower_arm_rotation_deg": math.degrees(float(solution[0])),
            "upper_arm_rotation_deg": math.degrees(float(solution[1])),
            "steer_angle_deg": math.degrees(float(solution[2])),
            "constraint_residual_mm": 1000.0 * residual_norm,
        }
        return values

    def roll_jounce_m(self, roll_deg: float) -> float:
        return math.tan(math.radians(float(roll_deg))) * abs(float(self.contact_patch_initial[1]))

    def add_gradient_curves(self, curves: dict[str, list[float | None]], sweep_m: tuple[float, ...]) -> None:
        gradient_sources = {
            "camber_gain_deg_per_m": "camber_deg",
            "toe_gain_deg_per_m": "toe_deg",
            "caster_gain_deg_per_m": "caster_deg",
            "kpi_gain_deg_per_m": "kpi_deg",
            "trail_gain_mm_per_m": "mech_trail_mm",
            "scrub_gain_mm_per_m": "scrub_mm",
            "track_change_gain_mm_per_m": "track_change_mm",
        }
        for target, source in gradient_sources.items():
            if target in curves and source in curves:
                curves[target] = _curve_gradient(curves[source], sweep_m)

    def initial_point_set(self) -> CornerPointSet:
        return CornerPointSet(
            lower_o=self.lower_o_initial,
            upper_o=self.upper_o_initial,
            tie_o=self.tie_o_initial,
            wheel_center=self.wheel_center_initial,
            contact_patch=self.contact_patch_initial,
            tire_front=self.tire_front_initial,
        )

    def front_view_instant_center(self, point_set: CornerPointSet) -> tuple[float, float] | None:
        lower_i = (self.lower_fore_i + self.lower_aft_i) / 2.0
        upper_i = (self.upper_fore_i + self.upper_aft_i) / 2.0
        return _line_intersection_2d(
            (float(lower_i[1]), float(lower_i[2])),
            (float(point_set.lower_o[1]), float(point_set.lower_o[2])),
            (float(upper_i[1]), float(upper_i[2])),
            (float(point_set.upper_o[1]), float(point_set.upper_o[2])),
        )

    def side_view_instant_center(self, point_set: CornerPointSet) -> tuple[float, float] | None:
        lower_i = (self.lower_fore_i + self.lower_aft_i) / 2.0
        upper_i = (self.upper_fore_i + self.upper_aft_i) / 2.0
        return _line_intersection_2d(
            (float(lower_i[0]), float(lower_i[2])),
            (float(point_set.lower_o[0]), float(point_set.lower_o[2])),
            (float(upper_i[0]), float(upper_i[2])),
            (float(point_set.upper_o[0]), float(point_set.upper_o[2])),
        )

    def roll_center(self, point_set: CornerPointSet, front_ic: tuple[float, float] | None) -> float | None:
        if front_ic is None:
            return None
        contact_y = float(point_set.contact_patch[1])
        contact_z = float(point_set.contact_patch[2])
        ic_y, ic_z = front_ic
        if abs(ic_y - contact_y) < 1e-12:
            return None
        t = -contact_y / (ic_y - contact_y)
        return contact_z + t * (ic_z - contact_z)

    def roll_center_pair_yz(
        self,
        right_point_set: CornerPointSet,
        left_point_set: CornerPointSet,
    ) -> tuple[float, float] | None:
        right_ic = self.front_view_instant_center(right_point_set)
        left_ic = self.front_view_instant_center(left_point_set)
        if right_ic is None or left_ic is None:
            return None
        right_contact = (
            float(right_point_set.contact_patch[1]),
            float(right_point_set.contact_patch[2]),
        )
        left_contact = (
            -float(left_point_set.contact_patch[1]),
            float(left_point_set.contact_patch[2]),
        )
        return _line_intersection_2d(
            right_contact,
            right_ic,
            left_contact,
            (-left_ic[0], left_ic[1]),
        )

    def front_view_swing_arm_mm(self, point_set: CornerPointSet, front_ic: tuple[float, float] | None) -> float | None:
        if front_ic is None:
            return None
        return 1000.0 * math.hypot(
            front_ic[0] - float(point_set.contact_patch[1]),
            front_ic[1] - float(point_set.contact_patch[2]),
        )

    def side_view_swing_arm_mm(self, point_set: CornerPointSet, side_ic: tuple[float, float] | None) -> float | None:
        if side_ic is None:
            return None
        return 1000.0 * math.hypot(
            side_ic[0] - float(point_set.contact_patch[0]),
            side_ic[1] - float(point_set.contact_patch[2]),
        )

    def side_view_swing_arm_angle_deg(
        self,
        point_set: CornerPointSet,
        side_ic: tuple[float, float] | None,
    ) -> float | None:
        if side_ic is None:
            return None
        return math.degrees(math.atan2(
            side_ic[1] - float(point_set.contact_patch[2]),
            side_ic[0] - float(point_set.contact_patch[0]),
        ))

    def caster_deg(self, point_set: CornerPointSet) -> float:
        dx = float(point_set.lower_o[0] - point_set.upper_o[0])
        dz = float(point_set.upper_o[2] - point_set.lower_o[2])
        return math.degrees(math.atan2(dx, dz))

    def kpi_deg(self, point_set: CornerPointSet) -> float:
        dy = float(point_set.lower_o[1] - point_set.upper_o[1])
        dz = float(point_set.upper_o[2] - point_set.lower_o[2])
        side_sign = 1.0 if float(point_set.contact_patch[1]) >= 0.0 else -1.0
        return math.degrees(math.atan2(dy, dz)) * side_sign

    def kingpin_ground_intersection(self, point_set: CornerPointSet) -> Any:
        kingpin = point_set.lower_o - point_set.upper_o
        if abs(float(kingpin[2])) < 1e-12:
            raise ValueError("kingpin is parallel to the ground plane")
        t = float((point_set.contact_patch[2] - point_set.upper_o[2]) / kingpin[2])
        return point_set.upper_o + kingpin * t

    def mech_trail_m(self, point_set: CornerPointSet, kingpin_ground: Any | None = None) -> float:
        intersection = kingpin_ground if kingpin_ground is not None else self.kingpin_ground_intersection(point_set)
        magnitude = abs(float(point_set.contact_patch[0] - intersection[0]))
        direction = 1.0 if float(intersection[0]) > float(point_set.contact_patch[0]) else -1.0
        return magnitude * direction

    def scrub_m(self, point_set: CornerPointSet, kingpin_ground: Any | None = None) -> float:
        intersection = kingpin_ground if kingpin_ground is not None else self.kingpin_ground_intersection(point_set)
        magnitude = math.hypot(
            float(point_set.contact_patch[1] - intersection[1]),
            float(point_set.contact_patch[2] - intersection[2]),
        )
        scrub_direction = 1.0 if float(point_set.contact_patch[1]) > float(intersection[1]) else -1.0
        side_sign = 1.0 if float(point_set.contact_patch[1]) >= 0.0 else -1.0
        return magnitude * scrub_direction * side_sign

    @property
    def lower_axis(self) -> Any:
        return np.asarray(self.solver.lower_axis)

    @property
    def upper_axis(self) -> Any:
        return np.asarray(self.solver.upper_axis)


def kinematic_curves_payload(
    vehicle: dict[str, Any],
    sweep_m: list[float] | tuple[float, ...] | None = None,
    roll_deg: list[float] | tuple[float, ...] | None = None,
    steer_m: list[float] | tuple[float, ...] | None = None,
) -> dict[str, Any]:
    sweep = _clean_sweep(sweep_m)
    roll = tuple(float(value) for value in roll_deg) if roll_deg else DEFAULT_ROLL_DEG
    steer = tuple(float(value) for value in steer_m) if steer_m else DEFAULT_STEER_M
    payload: dict[str, Any] = {
        "model": "Rigid double-wishbone hardpoints",
        "basis": "Active plot deck mirrors simulation_toolkit/src/simulations/kin/kin_inputs/kin.yml",
        "available": True,
        "sweep_m": [_json_float(value) for value in sweep],
        "roll_deg": [_json_float(value) for value in roll],
        "steer_m": [_json_float(value) for value in steer],
        "x_axes": {
            "jounce_mm": [_json_float(value * 1000.0) for value in sweep],
            "roll_deg": [_json_float(value) for value in roll],
            "rack_mm": [_json_float(value * 1000.0) for value in steer],
        },
        "curve_meta": KINEMATIC_CURVE_META,
        "axles": {},
        "warnings": [],
    }
    # Front rack motion leaves the unsteered rear axle at its nominal pose.
    for axle, axle_steer in (("front", steer), ("rear", (0.0,))):
        try:
            solver = HardpointSweep.from_vehicle(vehicle, axle)
            axle_payload = solver.solve_sweep(sweep, roll, axle_steer)
            if axle == "rear":
                for key in STEER_CURVE_SOURCES:
                    axle_payload["curves"][key] *= len(steer)
                axle_payload["steer_x_deg"] *= len(steer)
                axle_payload["steer_solved_count"] *= len(steer)
            payload["axles"][axle] = axle_payload
            payload["warnings"].extend(axle_payload.get("warnings", []))
        except Exception as exc:
            payload["axles"][axle] = {
                "ok": False,
                "solved_count": 0,
                "curves": {},
                "points": [],
                "warnings": [str(exc)],
            }
            payload["warnings"].append(f"{axle}: {exc}")
    return payload


def _clean_sweep(sweep_m: list[float] | tuple[float, ...] | None) -> tuple[float, ...]:
    if not sweep_m:
        return DEFAULT_SWEEP_M
    values: list[float] = []
    for value in sweep_m:
        number = float(value)
        if math.isfinite(number):
            values.append(max(-0.15, min(0.15, number)))
    values = values[:41]
    if values and min(values) < 0.0 < max(values) and 0.0 not in values:
        values.append(0.0)
        values.sort()
    return tuple(values or DEFAULT_SWEEP_M)


def _scale_optional(value: float | None, scale: float) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return value * scale


def _line_intersection_2d(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
) -> tuple[float, float] | None:
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    denominator = (ax - bx) * (cy - dy) - (ay - by) * (cx - dx)
    if abs(denominator) < 1e-12:
        return None
    det_ab = ax * by - ay * bx
    det_cd = cx * dy - cy * dx
    x = (det_ab * (cx - dx) - (ax - bx) * det_cd) / denominator
    y = (det_ab * (cy - dy) - (ay - by) * det_cd) / denominator
    return x, y


def _curve_gradient(values: list[float | None], sweep_m: tuple[float, ...]) -> list[float | None]:
    gradients: list[float | None] = []
    if len(values) != len(sweep_m):
        return [None for _ in values]
    for index, _ in enumerate(values):
        if len(values) < 2:
            gradients.append(None)
            continue
        left_index = max(0, index - 1)
        right_index = min(len(values) - 1, index + 1)
        if left_index == right_index:
            gradients.append(None)
            continue
        left_value = values[left_index]
        right_value = values[right_index]
        dx = sweep_m[right_index] - sweep_m[left_index]
        if left_value is None or right_value is None or abs(dx) < 1e-12:
            gradients.append(None)
            continue
        gradients.append(_json_optional_float((float(right_value) - float(left_value)) / dx))
    return gradients


def _json_float(value: Any) -> float:
    return round(float(value), 8)


def _json_optional_float(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return _json_float(number)


def _json_point(point: Any) -> list[float]:
    return [_json_float(value) for value in point.tolist()]
