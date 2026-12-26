"""Vehicle mass properties and body transformations shared by models and archived replays."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray

FloatArray = NDArray[np.float64]
MassComponent = tuple[str, float, tuple[float, float, float], FloatArray]


def mass_components(data: Mapping[str, Any]) -> list[MassComponent]:
    """Expand left-side axle masses into mirrored left and right components."""
    components: list[MassComponent] = []
    for name in ("sprung_mass", "driver_mass"):
        section = data[name]
        components.append(
            (name, float(section["mass_kg"]), _vec3(section["cg_m"]), _matrix(section["inertia_kg_m2"]))
        )

    mirror = np.diag([1.0, -1.0, 1.0])
    for axle in ("front", "rear"):
        for name, section in data[axle]["masses"].items():
            mass = float(section["mass_kg"])
            cg_left = _vec3(section["cg_m"])
            inertia_left = _matrix(section["inertia_kg_m2"])
            cg_right = (cg_left[0], -cg_left[1], cg_left[2])
            inertia_right = mirror @ inertia_left @ mirror
            components.append((f"{axle}.{name}", mass, cg_left, inertia_left))
            components.append((f"{axle}.{name}", mass, cg_right, inertia_right))
    return components


def combine_mass_properties(
    components: Iterable[MassComponent],
    *,
    reference_cg: Sequence[float] | None = None,
) -> tuple[float, tuple[float, float, float], FloatArray]:
    """Sum component masses and translate each inertia to the requested reference."""
    items = list(components)
    mass = float(sum(item[1] for item in items))
    if mass <= 0.0:
        raise ValueError("Reduced vehicle mass must be positive.")
    if reference_cg is None:
        cg_array = sum((item[1] * np.asarray(item[2]) for item in items), np.zeros(3)) / mass
    else:
        cg_array = np.asarray(reference_cg, dtype=float)

    inertia = np.zeros((3, 3), dtype=float)
    identity = np.eye(3)
    for _name, component_mass, component_cg, component_inertia in items:
        offset = np.asarray(component_cg, dtype=float) - cg_array
        inertia += component_inertia + component_mass * (
            float(offset @ offset) * identity - np.outer(offset, offset)
        )
    cg = (float(cg_array[0]), float(cg_array[1]), float(cg_array[2]))
    return mass, cg, inertia


def _vec3(values: Sequence[float]) -> tuple[float, float, float]:
    if len(values) != 3:
        raise ValueError(f"Expected a three-vector, got {values!r}.")
    return float(values[0]), float(values[1]), float(values[2])


def _matrix(values: Sequence[Sequence[float]]) -> FloatArray:
    matrix = np.asarray(values, dtype=float)
    if matrix.shape != (3, 3):
        raise ValueError(f"Expected a 3x3 inertia matrix, got shape {matrix.shape}.")
    return matrix


def body_to_world_rotation(euler_rad: ArrayLike) -> FloatArray:
    """Return the active roll, pitch and yaw rotation from chassis to world."""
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
