"""Speed-dependent GGV interpolation and QSS lap-time propagation."""

from __future__ import annotations

from bisect import bisect_right
import csv
import math
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray

from bobsim.analyses.lap.core.track import RacingLine


FloatArray = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class _Boundary:
    """Finite knots for one speed, turn direction and pedal."""

    ay: list[float]
    ax: list[float]

    def sample(self, target: float) -> float:
        if not self.ay or target > self.ay[-1] + 1e-9:
            return math.nan
        right = bisect_right(self.ay, target)
        if not right:
            return self.ax[0]
        left = right - 1
        if right == len(self.ay) or target == self.ay[left]:
            return self.ax[left]
        slope = (self.ax[right] - self.ax[left]) / (self.ay[right] - self.ay[left])
        return self.ax[left] + slope * (target - self.ay[left])


@dataclass(frozen=True)
class _GGVSlice:
    speed_mps: float
    ay_mps2: FloatArray
    ax_accel_mps2: FloatArray
    ax_brake_mps2: FloatArray


@dataclass(frozen=True)
class GGVMap:
    """Speed-indexed QSS acceleration envelope used by the lap solver."""

    slices: tuple[_GGVSlice, ...]

    def __post_init__(self) -> None:
        if not self.slices:
            raise ValueError("A GGV map needs at least one speed slice.")
        speeds = np.asarray([item.speed_mps for item in self.slices])
        if np.any(np.diff(speeds) <= 0.0):
            raise ValueError("GGV speed slices must be strictly increasing.")

    @cached_property
    def _speeds(self) -> FloatArray:
        return np.asarray([item.speed_mps for item in self.slices])

    @cached_property
    def _branches(self) -> dict[tuple[float, str], list[_Boundary]]:
        # Keep scalar queries in Python floats. The speed sweeps issue
        # thousands of dependent queries where array setup dominates.
        branches = {}
        for direction in (-1., 1.):
            rows = [_directional_slice(item, direction) for item in self.slices]
            for mode in ("drive", "brake"):
                boundaries = []
                for item in rows:
                    ax = item.ax_accel_mps2 if mode == "drive" else item.ax_brake_mps2
                    valid = np.isfinite(item.ay_mps2) & np.isfinite(ax)
                    boundaries.append(_Boundary(item.ay_mps2[valid].tolist(), ax[valid].tolist()))
                branches[direction, mode] = boundaries
        return branches

    @cached_property
    def _speed_knots(self) -> list[float]:
        return self._speeds.tolist()

    @cached_property
    def _limit_knots(self) -> dict[float, list[float]]:
        return {sign: limits.tolist() for sign, limits in self._lateral_limits.items()}

    @cached_property
    def _lateral_limits(self) -> dict[float, FloatArray]:
        return {direction: np.asarray([_slice_lateral_limit(item, direction) for item in self.slices])
                for direction in (-1., 1.)}

    @classmethod
    def from_csv(cls, path: str | Path) -> GGVMap:
        """Load the CSV written by ``GGV.save_ggv_csv``."""

        rows: dict[float, list[tuple[float, float, float]]] = {}
        with Path(path).open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                speed = float(row["speed_mps"])
                ay = float(row["ay_mps2"])
                rows.setdefault(speed, []).append(
                    (ay, float(row["ax_accel_mps2"]), float(row["ax_brake_mps2"]))
                )
        slices: list[_GGVSlice] = []
        for speed, raw in sorted(rows.items()):
            # Repeated rows retain the conservative capability at the same signed ay.
            grouped: dict[float, list[tuple[float, float]]] = {}
            for ay, accel, brake in raw:
                grouped.setdefault(ay, []).append((accel, brake))
            ay_values: list[float] = []
            accel_values: list[float] = []
            brake_values: list[float] = []
            for ay, values in sorted(grouped.items()):
                accel_finite = [value[0] for value in values if np.isfinite(value[0])]
                brake_finite = [value[1] for value in values if np.isfinite(value[1])]
                ay_values.append(ay)
                accel_values.append(min(accel_finite) if accel_finite else float("nan"))
                brake_values.append(max(brake_finite) if brake_finite else float("nan"))
            slices.append(
                _GGVSlice(
                    speed_mps=speed,
                    ay_mps2=np.asarray(ay_values),
                    ax_accel_mps2=np.asarray(accel_values),
                    ax_brake_mps2=np.asarray(brake_values),
                )
            )
        return cls(tuple(slices))

    @classmethod
    def from_arrays(
        cls,
        speed_mps: ArrayLike,
        ay_mps2: ArrayLike,
        ax_accel_mps2: ArrayLike,
        ax_brake_mps2: ArrayLike,
    ) -> GGVMap:
        """Construct a rectangular map, primarily for programmatic studies/tests."""

        speed = np.asarray(speed_mps, dtype=float)
        ay = np.asarray(ay_mps2, dtype=float)
        accel = np.asarray(ax_accel_mps2, dtype=float)
        brake = np.asarray(ax_brake_mps2, dtype=float)
        expected = (speed.size, ay.size)
        if accel.shape != expected or brake.shape != expected:
            raise ValueError(f"GGV acceleration arrays must have shape {expected}.")
        return cls(
            tuple(
                _GGVSlice(float(value), ay.copy(), accel[index].copy(), brake[index].copy())
                for index, value in enumerate(speed)
            )
        )

    @property
    def min_speed_mps(self) -> float:
        return self.slices[0].speed_mps

    @property
    def max_speed_mps(self) -> float:
        return self.slices[-1].speed_mps

    def longitudinal_limit(
        self,
        speed_mps: float,
        lateral_acceleration_mps2: float,
        mode: Literal["drive", "brake"],
    ) -> float:
        """## Longitudinal Boundary

        Interpolate drive or braking at ``(speed, |ay|)`` using equal fractions
        of each speed slice's lateral limit. Infeasible queries return NaN.
        """

        speed = float(speed_mps)
        lateral = abs(float(lateral_acceleration_mps2))
        if math.isnan(speed) or not math.isfinite(lateral):
            return math.nan
        direction = -1. if lateral_acceleration_mps2 < 0. else 1.
        speeds = self._speed_knots
        limits = self._limit_knots[direction]
        rows = self._branches[direction, mode]
        upper = bisect_right(speeds, speed)
        lower = max(upper - 1, 0)
        # An exact knot must remain usable even if an adjacent slice is missing.
        single = upper == 0 or upper == len(speeds) or speeds[lower] == speed
        limit = limits[lower]
        if not single:
            span = speeds[upper] - speeds[lower]
            offset = speed - speeds[lower]
            limit += (limits[upper] - limit) / span * offset
        if lateral > limit + 1e-9:
            return math.nan
        fraction = lateral / limit if limit > 0.0 else 0.0
        left = rows[lower].sample(fraction * limits[lower])
        if single:
            return left
        right = rows[upper].sample(fraction * limits[upper])
        return left + (right - left) / span * offset

    def lateral_limit(self, speed_mps: float, *, direction: float = 1.) -> float:
        """Interpolate maximum sustainable absolute lateral acceleration."""

        return float(np.interp(speed_mps, self._speeds, self._lateral_limits[-1. if direction < 0. else 1.]))


@dataclass(frozen=True)
class QSSLapResult:
    """QSS speed and acceleration history around one closed racing line."""

    line: RacingLine
    speed_mps: FloatArray
    longitudinal_acceleration_mps2: FloatArray
    lateral_acceleration_mps2: FloatArray
    segment_time_s: FloatArray
    lap_time_s: float
    converged: bool
    sweeps: int


def solve_qss_lap(
    line: RacingLine,
    ggv: GGVMap,
    *,
    max_speed_mps: float | None = None,
    max_sweeps: int = 200,
    tolerance_mps: float = 1e-5,
) -> QSSLapResult:
    """Solve a closed-lap speed profile with alternating forward/backward passes."""

    speed_ceiling = min(
        ggv.max_speed_mps,
        float(max_speed_mps) if max_speed_mps is not None else ggv.max_speed_mps,
    )
    curvature = np.abs(line.curvature_per_m)
    lo = np.full(curvature.shape, 0.1)
    hi = np.full(curvature.shape, speed_ceiling)
    for _ in range(40):
        midpoint = 0.5 * (lo + hi)
        limits = np.where(line.curvature_per_m < 0.,
                          np.interp(midpoint, ggv._speeds, ggv._lateral_limits[-1.]),
                          np.interp(midpoint, ggv._speeds, ggv._lateral_limits[1.]))
        feasible = midpoint**2 * curvature <= limits
        lo = np.where(feasible, midpoint, lo)
        hi = np.where(feasible, hi, midpoint)
    speed = np.where(curvature <= 1e-10, speed_ceiling, lo)
    converged = False
    completed_sweeps = 0
    count = speed.size
    velocity = speed.tolist()
    signed_curvature = line.curvature_per_m.tolist()
    length = line.segment_length_m.tolist()
    for sweep in range(1, max_sweeps + 1):
        previous = velocity.copy()
        for index in range(count):
            next_index = (index + 1) % count
            ay = velocity[index] ** 2 * signed_curvature[index]
            ax = ggv.longitudinal_limit(velocity[index], ay, "drive")
            if math.isfinite(ax):
                reachable = math.sqrt(max(velocity[index] ** 2 + 2.0 * ax * length[index], 0.0))
                velocity[next_index] = min(velocity[next_index], reachable, speed_ceiling)
        for index in range(count - 1, -1, -1):
            next_index = (index + 1) % count
            ay_next = velocity[next_index] ** 2 * signed_curvature[next_index]
            ax_brake = ggv.longitudinal_limit(velocity[next_index], ay_next, "brake")
            if math.isfinite(ax_brake):
                reachable = math.sqrt(
                    max(velocity[next_index] ** 2 + 2.0 * max(-ax_brake, 0.0) * length[index], 0.0)
                )
                velocity[index] = min(velocity[index], reachable, speed_ceiling)
        completed_sweeps = sweep
        if all(abs(v - old) <= tolerance_mps for v, old in zip(velocity, previous)):
            converged = True
            break

    speed = np.asarray(velocity)
    next_speed = np.roll(speed, -1)
    ds = line.segment_length_m
    segment_time = 2.0 * ds / np.maximum(speed + next_speed, 1e-6)
    ax = (next_speed**2 - speed**2) / np.maximum(2.0 * ds, 1e-9)
    ay = speed**2 * line.curvature_per_m
    return QSSLapResult(
        line=line,
        speed_mps=speed,
        longitudinal_acceleration_mps2=ax,
        lateral_acceleration_mps2=ay,
        segment_time_s=segment_time,
        lap_time_s=float(np.sum(segment_time)),
        converged=converged,
        sweeps=completed_sweeps,
    )


def _directional_slice(item: _GGVSlice, direction: float) -> _GGVSlice:
    # Nonnegative legacy maps explicitly represent both turn directions.
    if not np.any(item.ay_mps2 < 0.):
        return item
    mask = item.ay_mps2 * direction >= 0.
    order = np.argsort(item.ay_mps2[mask] * direction)
    return _GGVSlice(item.speed_mps, (item.ay_mps2[mask] * direction)[order],
                     item.ax_accel_mps2[mask][order], item.ax_brake_mps2[mask][order])


def _slice_lateral_limit(item: _GGVSlice, direction: float = 1.) -> float:
    item = _directional_slice(item, direction)
    finite = np.isfinite(item.ax_accel_mps2) | np.isfinite(item.ax_brake_mps2)
    if not np.any(finite):
        return 0.0
    return float(np.max(item.ay_mps2[finite]))


