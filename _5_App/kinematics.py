"""Compatibility imports for the shared suspension kinematics model.

New code should import from ``_0_Utils.kin_py``.
"""

from _0_Utils.kin_py.kinematics import (
    BUMP_CURVE_SOURCES,
    DEFAULT_ROLL_DEG,
    DEFAULT_SWEEP_M,
    KINEMATIC_CURVE_META,
    ROLL_CURVE_SOURCES,
    CornerKinematics,
    CornerPointSet,
    kinematic_curves_payload,
)

__all__ = [
    "BUMP_CURVE_SOURCES",
    "DEFAULT_ROLL_DEG",
    "DEFAULT_SWEEP_M",
    "KINEMATIC_CURVE_META",
    "ROLL_CURVE_SOURCES",
    "CornerKinematics",
    "CornerPointSet",
    "kinematic_curves_payload",
]
