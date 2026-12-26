"""Axes and labels for the hardpoint geometry report and archived sweeps."""

DEFAULT_SWEEP_M = tuple(round(-0.04 + (0.08 / 20.0) * index, 6) for index in range(21))
DEFAULT_ROLL_DEG = tuple(round(-1.5 + (3.0 / 20.0) * index, 6) for index in range(21))
DEFAULT_STEER_M = tuple(round(-0.03 + (0.06 / 20.0) * index, 6) for index in range(21))


def _curve_meta(
    curve_id: str,
    label: str,
    unit: str,
    x_id: str,
    x_label: str,
    x_unit: str,
    y_label: str,
    source_plot: str,
) -> dict[str, str]:
    return {
        "id": curve_id,
        "label": label,
        "unit": unit,
        "x_id": x_id,
        "x_label": x_label,
        "x_unit": x_unit,
        "y_label": y_label,
        "source_plot": source_plot,
    }


KINEMATIC_CURVE_META = [
    _curve_meta("bump_camber_deg", "Bump Camber", "deg", "jounce_mm", "Jounce", "mm", "Camber", "Plot1"),
    _curve_meta("bump_toe_deg", "Bump Toe", "deg", "jounce_mm", "Jounce", "mm", "Toe", "Plot2"),
    _curve_meta("bump_caster_deg", "Bump Caster", "deg", "jounce_mm", "Jounce", "mm", "Caster", "Plot3"),
    _curve_meta(
        "bump_kpi_deg", "Bump KPI", "deg", "jounce_mm", "Jounce", "mm", "Kingpin inclination", "Plot4",
    ),
    _curve_meta(
        "bump_mech_trail_mm", "Bump Mechanical Trail", "mm", "jounce_mm", "Jounce", "mm",
        "Mechanical Trail", "Plot5",
    ),
    _curve_meta(
        "bump_scrub_mm", "Bump Scrub Radius", "mm", "jounce_mm", "Jounce", "mm", "Scrub Radius", "Plot6",
    ),
    _curve_meta(
        "bump_rc_y_mm", "Bump RC y-Position", "mm", "jounce_mm", "Jounce", "mm", "RC y-position",
        "Plot11",
    ),
    _curve_meta(
        "bump_rc_z_mm", "Bump RC z-Position", "mm", "jounce_mm", "Jounce", "mm", "RC z-position",
        "Plot12",
    ),
    _curve_meta("roll_camber_deg", "Roll Camber", "deg", "roll_deg", "Roll", "deg", "Camber", "Plot15"),
    _curve_meta("roll_toe_deg", "Roll Toe", "deg", "roll_deg", "Roll", "deg", "Toe", "Plot16"),
    _curve_meta("roll_caster_deg", "Roll Caster", "deg", "roll_deg", "Roll", "deg", "Caster", "Plot17"),
    _curve_meta(
        "roll_kpi_deg", "Roll KPI", "deg", "roll_deg", "Roll", "deg", "Kingpin inclination", "Plot18",
    ),
    _curve_meta(
        "roll_mech_trail_mm", "Roll Mechanical Trail", "mm", "roll_deg", "Roll", "deg",
        "Mechanical Trail", "Plot19",
    ),
    _curve_meta(
        "roll_scrub_mm", "Roll Scrub Radius", "mm", "roll_deg", "Roll", "deg", "Scrub Radius", "Plot20",
    ),
    _curve_meta(
        "roll_rc_y_mm", "Roll RC y-Position", "mm", "roll_deg", "Roll", "deg", "RC y-position",
        "Plot25",
    ),
    _curve_meta(
        "roll_rc_z_mm", "Roll RC z-Position", "mm", "roll_deg", "Roll", "deg", "RC z-position",
        "Plot26",
    ),
    # Side-view instant centres stay unpublished on purpose. See tests/test_kinematics.py.
    _curve_meta(
        "bump_front_ic_y_mm", "Bump Front-View IC y", "mm", "jounce_mm", "Jounce", "mm",
        "Front-View IC y", "Plot31",
    ),
    _curve_meta(
        "bump_front_ic_z_mm", "Bump Front-View IC z", "mm", "jounce_mm", "Jounce", "mm",
        "Front-View IC z", "Plot32",
    ),
    _curve_meta(
        "bump_front_swing_arm_mm", "Bump Front-View Swing Arm", "mm", "jounce_mm", "Jounce", "mm",
        "Swing Arm Length", "Plot33",
    ),
    _curve_meta(
        "bump_rc_height_mm", "Bump RC Height", "mm", "jounce_mm", "Jounce", "mm",
        "RC Height above Contact Patch", "Plot38",
    ),
    _curve_meta(
        "bump_rc_migration_mm", "Bump RC Migration", "mm", "jounce_mm", "Jounce", "mm",
        "RC Migration", "Plot39",
    ),
    _curve_meta(
        "roll_front_ic_y_mm", "Roll Front-View IC y", "mm", "roll_deg", "Roll", "deg",
        "Front-View IC y", "Plot41",
    ),
    _curve_meta(
        "roll_front_ic_z_mm", "Roll Front-View IC z", "mm", "roll_deg", "Roll", "deg",
        "Front-View IC z", "Plot42",
    ),
    _curve_meta(
        "roll_front_swing_arm_mm", "Roll Front-View Swing Arm", "mm", "roll_deg", "Roll", "deg",
        "Swing Arm Length", "Plot43",
    ),
    _curve_meta(
        "roll_rc_height_mm", "Roll RC Height", "mm", "roll_deg", "Roll", "deg",
        "RC Height above Contact Patch", "Plot47",
    ),
    _curve_meta(
        "roll_rc_migration_mm", "Roll RC Migration", "mm", "roll_deg", "Roll", "deg",
        "RC Migration", "Plot48",
    ),
    # Front axle only, swept by rack displacement.
    _curve_meta(
        "steer_camber_deg", "Steer Camber", "deg", "rack_mm", "Rack displacement", "mm", "Camber", "Plot51",
    ),
    _curve_meta(
        "steer_scrub_mm", "Steer Scrub Radius", "mm", "rack_mm", "Rack displacement", "mm", "Scrub Radius", "Plot52",
    ),
    _curve_meta(
        "steer_mech_trail_mm", "Steer Mechanical Trail", "mm", "rack_mm", "Rack displacement", "mm",
        "Mechanical Trail", "Plot53",
    ),
    _curve_meta(
        "steer_rc_y_mm", "Steer RC y-Position", "mm", "rack_mm", "Rack displacement", "mm", "RC y-position",
        "Plot54",
    ),
    _curve_meta(
        "steer_rc_z_mm", "Steer RC z-Position", "mm", "rack_mm", "Rack displacement", "mm", "RC z-position",
        "Plot55",
    ),
    _curve_meta(
        "steer_kpi_deg", "Steer KPI", "deg", "rack_mm", "Rack displacement", "mm", "Kingpin inclination", "Plot56",
    ),
    _curve_meta(
        "steer_caster_deg", "Steer Caster", "deg", "rack_mm", "Rack displacement", "mm", "Caster", "Plot57",
    ),
    _curve_meta(
        "steer_toe_deg", "Steer Toe", "deg", "rack_mm", "Rack displacement", "mm", "Toe", "",
    ),
    _curve_meta(
        "steer_rc_height_mm", "Steer RC Height", "mm", "rack_mm", "Rack displacement", "mm",
        "RC Height above Contact Patch", "",
    ),
]
