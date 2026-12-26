from __future__ import annotations

from pathlib import Path
from typing import Any

from bobsim.vehicle.differentials import DEFAULTS as DIFFERENTIAL_DEFAULTS

from app.server.contracts import (
    ActionSpec,
    BuildTargetSpec,
    ConfigSpec,
    FieldSpec,
    OutputSpec,
    WorkflowSpec,
)


def _field(
    path: str,
    label: str,
    *,
    kind: str = "auto",
    group: str | None = None,
    unit: str | None = None,
    choices: tuple[str, ...] = (),
    disabled: bool = False,
    placeholder: str | None = None,
    help_text: str | None = None,
) -> FieldSpec:
    return FieldSpec(
        path=tuple(path.split(".")),
        label=label,
        kind=kind,
        group=group,
        unit=unit,
        choices=choices,
        disabled=disabled,
        placeholder=placeholder,
        help_text=help_text,
    )


# Historical outputs need their original workflow and steering metadata.
LEGACY_RESPONSE_WORKFLOWS = frozenset({"lap-transient", "maneuver", "reduced-ramp-steer", "reduced-step-steer"})
LEGACY_RESPONSE_ACTIONS = frozenset({"run-lap-transient", "run-maneuver",
                                     "run-reduced-ramp-steer", "run-reduced-step-steer"})
MODELICA_RESPONSE_REASON = "Vehicle response uses Modelica. Create a new maneuver with handwheel-angle inputs."

ARCHITECTURE_CHOICES = ("direct", "bellcrank", "bellcrank_stabar")
SOLVER_CHOICES = ("dassl", "ida", "cvode", "euler")
DIRECTION_CHOICES = ("left", "right")
ROD_TARGET_CHOICES = ("lower", "upper")
BELLCRANK_ORDER_CHOICES = ("rod", "shock")
STABAR_BELLCRANK_ORDER_CHOICES = ("rod", "shock", "stabar")
POWERTRAIN_IMPLEMENTATIONS = (
    {
        "id": "EVBatInvMotDiff",
        "label": "SingleMotorTransmission",
        "status": "implemented",
        "components": ("Battery", "VCU", "Inverter", "Motor", "Differential"),
    },
)
POWERTRAIN_DEFAULTS: dict[str, dict[str, Any]] = {
    "EVBatInvMotDiff": {
        "implementation": "EVBatInvMotDiff",
        "pBattery": {
            "Ns": 140,
            "Np": 4,
            "SOC_start": 1.0,
        },
        "pVCU": {
            "tau_max": 220,
            "regenTorqueLimit": 220,
            "w_eps": 1.0,
            "motorSpeedSign": 1,
        },
        "pInverter": {
            "P_max_mot": 124_000,
            "P_max_reg": 124_000,
            "V_dc_max": 588,
        },
        "pMotor": {
            "Vdc_max": 630,
            "rpm_max_peak": 6500,
            "T_peak": 220,
            "T_cont": 130,
            "I_peak_2min": 360,
            "I_cont": 180,
            "Kt_Nm_per_A": 0.61,
            "peakTime": 120,
            "P_mech_peak": 124_000,
            "P_cont_low": 75_000,
            "P_cont_high": 75_000,
            "eta_mot": 0.96,
            "eta_reg": 0.95,
            "w_eps": 1.0,
            "rotorJ": 0.02521,
        },
        "pDriveline": {
            "finalDriveRatio": 3.31,
            "diffInputRotorJ": 0.04,
            "diff_use_lsd": True,
            **DIFFERENTIAL_DEFAULTS,
            "halfshaftLeftC": 15_000,
            "halfshaftLeftD": 34.64101615137755,
            "halfshaftRightC": 15_000,
            "halfshaftRightD": 34.64101615137755,
        },
    },
}

COMMON_SIM_FIELDS = (
    _field("simulation.start_time", "Start time", kind="number", group="Simulation", unit="s"),
    _field("simulation.stop_time", "Stop time", kind="number", group="Simulation", unit="s"),
    _field("simulation.stepSize", "Step size", kind="number", group="Simulation", unit="s"),
    _field("simulation.solver", "Solver", kind="select", group="Numerics", choices=SOLVER_CHOICES),
    _field("simulation.tolerance", "Tolerance", kind="number", group="Numerics"),
    _field("simulation.case_timeout_s", "Case timeout", kind="number", group="Numerics", unit="s"),
    _field("simulation.no_grid", "No grid", kind="boolean", group="Numerics"),
    _field("simulation.no_event_emit", "No event emit", kind="boolean", group="Numerics"),
    _field("execution.parallel", "Parallel", kind="boolean", group="Execution"),
    _field("execution.max_workers", "Max workers", kind="integer", group="Execution"),
    _field("execution.cleanup", "Cleanup raw artifacts", kind="boolean", group="Execution"),
    _field("execution.stream_logs", "Stream logs", kind="boolean", group="Execution"),
    _field("execution.fail_fast", "Fail fast", kind="boolean", group="Execution"),
    _field("report.enabled", "Report enabled", kind="boolean", group="Report"),
    _field("report.title", "Title", kind="string", group="Report"),
    _field("report.subtitle", "Subtitle", kind="string", group="Report"),
    _field("report.metric_target_velocity_mps", "Metric target velocity", kind="number", group="Report", unit="m/s"),
)

VEHICLE_FIELDS: tuple[FieldSpec, ...] = (
    _field("vehicle.name", "Vehicle name", kind="string", group="Vehicle"),
    _field("vehicle.version", "Version", kind="string", group="Vehicle"),
    _field(
        "architecture.front", "Front architecture", kind="select", group="Architecture", choices=ARCHITECTURE_CHOICES
    ),
    _field("architecture.rear", "Rear architecture", kind="select", group="Architecture", choices=ARCHITECTURE_CHOICES),
    _field("architecture.differential", "Differential", kind="select", group="Architecture",
           choices=("ClutchLSD", "Open", "TorqueBiasing", "Locked")),
    _field("architecture.front_brakes", "Front brake placement", kind="select", group="Architecture",
           choices=("Outboard", "Inboard")),
    _field("architecture.rear_brakes", "Rear brake placement", kind="select", group="Architecture",
           choices=("Outboard", "Inboard", "DifferentialInput")),
    _field("native.halfshaft_inertia_kg_m2", "Halfshaft rotating inertia", kind="number",
           group="Native driveline", unit="kg m²",
           help_text="Real rotating inertia per shaft. Starts at the BobLib reference value; "
                     "the former equivalent damping inertia is not imported."),
    _field("sprung_mass.mass_kg", "Sprung mass", kind="number", group="Mass", unit="kg"),
    _field("sprung_mass.cg_m", "Sprung CG", kind="list", group="Mass", unit="m"),
    _field("driver_mass.mass_kg", "Driver mass", kind="number", group="Mass", unit="kg"),
    _field("driver_mass.cg_m", "Driver CG", kind="list", group="Mass", unit="m"),
    _field(
        "body.torsional_stiff_n_m_per_rad",
        "Torsional stiffness",
        kind="number",
        group="Chassis compliance",
        unit="N m/rad",
    ),
    _field(
        "powertrain.implementation",
        "Powertrain architecture",
        kind="select",
        group="Powertrain implementation",
        choices=tuple(str(item["id"]) for item in POWERTRAIN_IMPLEMENTATIONS),
    ),
    _field("powertrain.pBattery.Ns", "Series cells", kind="integer", group="Battery"),
    _field("powertrain.pBattery.Np", "Parallel cells", kind="integer", group="Battery"),
    _field("powertrain.pBattery.SOC_start", "Start SOC", kind="number", group="Battery"),
    _field("powertrain.pVCU.tau_max", "Max drive torque", kind="number", group="VCU", unit="N m"),
    _field("powertrain.pVCU.regenTorqueLimit", "Regen torque limit", kind="number", group="VCU", unit="N m"),
    _field("powertrain.pVCU.w_eps", "Speed epsilon", kind="number", group="VCU", unit="rad/s"),
    _field("powertrain.pVCU.motorSpeedSign", "Motor speed sign", kind="integer", group="VCU"),
    _field("powertrain.pInverter.P_max_mot", "Max motoring power", kind="number", group="Inverter", unit="W"),
    _field("powertrain.pInverter.P_max_reg", "Max regen power", kind="number", group="Inverter", unit="W"),
    _field("powertrain.pInverter.V_dc_max", "Max DC voltage", kind="number", group="Inverter", unit="V"),
    _field("powertrain.pMotor.Vdc_max", "Max DC voltage", kind="number", group="Motor", unit="V"),
    _field("powertrain.pMotor.rpm_max_peak", "Peak max speed", kind="number", group="Motor", unit="rpm"),
    _field("powertrain.pMotor.T_peak", "Peak torque", kind="number", group="Motor", unit="N m"),
    _field("powertrain.pMotor.T_cont", "Continuous torque", kind="number", group="Motor", unit="N m"),
    _field("powertrain.pMotor.I_peak_2min", "Peak current, 2 min", kind="number", group="Motor", unit="A"),
    _field("powertrain.pMotor.I_cont", "Continuous current", kind="number", group="Motor", unit="A"),
    _field(
        "powertrain.pMotor.Kt_Nm_per_A",
        "Torque constant",
        kind="number",
        group="Motor",
        unit="N m/A",
    ),
    _field("powertrain.pMotor.peakTime", "Peak duration", kind="number", group="Motor", unit="s"),
    _field("powertrain.pMotor.P_mech_peak", "Peak mechanical power", kind="number", group="Motor", unit="W"),
    _field("powertrain.pMotor.P_cont_low", "Continuous power low", kind="number", group="Motor", unit="W"),
    _field("powertrain.pMotor.P_cont_high", "Continuous power high", kind="number", group="Motor", unit="W"),
    _field("powertrain.pMotor.eta_mot", "Motoring efficiency", kind="number", group="Motor"),
    _field("powertrain.pMotor.eta_reg", "Regen efficiency", kind="number", group="Motor"),
    _field("powertrain.pMotor.w_eps", "Speed epsilon", kind="number", group="Motor", unit="rad/s"),
    _field("powertrain.pMotor.rotorJ", "Rotor inertia", kind="number", group="Motor", unit="kg m2"),
    _field("powertrain.pDriveline.finalDriveRatio", "Final drive ratio", kind="number", group="Driveline"),
    _field(
        "powertrain.pDriveline.diffInputRotorJ",
        "Differential input inertia",
        kind="number",
        group="Driveline",
        unit="kg m2",
    ),
    _field("powertrain.pDriveline.diff_driveTorqueBiasRatio", "Drive torque-bias ratio",
           kind="number", group="Driveline",
           help_text="Maximum high/low output torque ratio during drive; generic default 3:1."),
    _field("powertrain.pDriveline.diff_coastTorqueBiasRatio", "Coast torque-bias ratio",
           kind="number", group="Driveline",
           help_text="Maximum high/low output torque ratio during coast; 1:1 means no bias."),
    _field("powertrain.pDriveline.diff_use_lsd", "Use LSD", kind="boolean", group="Driveline"),
    _field(
        "powertrain.pDriveline.diff_driveSideTorqueSign",
        "Drive-side torque sign",
        kind="integer",
        group="Driveline",
    ),
    _field("powertrain.pDriveline.diff_T_preload", "Plate preload transfer torque",
           kind="number", group="Driveline", unit="N m",
           help_text="Zero-input clutch transfer torque; output torque difference is twice this value."),
    _field("powertrain.pDriveline.diff_lockFractionAccel", "Accel lock fraction", kind="number", group="Driveline"),
    _field("powertrain.pDriveline.diff_lockFractionDecel", "Decel lock fraction", kind="number", group="Driveline"),
    _field(
        "powertrain.pDriveline.diff_kineticFrictionRatio",
        "Kinetic friction ratio",
        kind="number",
        group="Driveline",
    ),
    _field(
        "powertrain.pDriveline.halfshaftLeftC",
        "Left halfshaft stiffness",
        kind="number",
        group="Driveline",
        unit="N m/rad",
    ),
    _field(
        "powertrain.pDriveline.halfshaftLeftD",
        "Left halfshaft damping",
        kind="number",
        group="Driveline",
        unit="N m s/rad",
    ),
    _field(
        "powertrain.pDriveline.halfshaftRightC",
        "Right halfshaft stiffness",
        kind="number",
        group="Driveline",
        unit="N m/rad",
    ),
    _field(
        "powertrain.pDriveline.halfshaftRightD",
        "Right halfshaft damping",
        kind="number",
        group="Driveline",
        unit="N m s/rad",
    ),
    _field("front.wheel.radius_m", "Front tire radius", kind="number", group="Front wheel", unit="m"),
    _field("front.wheel.toe_deg", "Front toe", kind="number", group="Front wheel", unit="deg"),
    _field("front.wheel.camber_deg", "Front camber", kind="number", group="Front wheel", unit="deg"),
    _field("front.tire.template", "Front tire template", kind="string", group="Front wheel"),
    _field(
        "front.actuation.rod_to", "Front rod target", kind="select", group="Front actuation", choices=ROD_TARGET_CHOICES
    ),
    _field(
        "front.actuation.shock.free_length_m",
        "Front spring free length",
        kind="number",
        group="Front actuation",
        unit="m",
    ),
    _field(
        "front.actuation.shock.spring_table.table",
        "Spring force curve",
        kind="list",
        group="Front spring",
        unit="m -> N",
        help_text="Rows map shock deflection to spring force.",
    ),
    _field(
        "front.actuation.shock.damper_table.table",
        "Damper force curve",
        kind="list",
        group="Front damper",
        unit="m/s -> N",
        help_text="Rows map shock shaft velocity to damper force.",
    ),
    _field(
        "front.actuation.stabar.rate_n_m_per_rad",
        "Front stabar rate",
        kind="number",
        group="Front actuation",
        unit="N m/rad",
    ),
    _field("rear.wheel.radius_m", "Rear tire radius", kind="number", group="Rear wheel", unit="m"),
    _field("rear.wheel.toe_deg", "Rear toe", kind="number", group="Rear wheel", unit="deg"),
    _field("rear.wheel.camber_deg", "Rear camber", kind="number", group="Rear wheel", unit="deg"),
    _field("rear.tire.template", "Rear tire template", kind="string", group="Rear wheel"),
    _field(
        "rear.actuation.rod_to", "Rear rod target", kind="select", group="Rear actuation", choices=ROD_TARGET_CHOICES
    ),
    _field(
        "rear.actuation.shock.free_length_m", "Rear spring free length", kind="number", group="Rear actuation", unit="m"
    ),
    _field(
        "rear.actuation.shock.spring_table.table",
        "Spring force curve",
        kind="list",
        group="Rear spring",
        unit="m -> N",
        help_text="Rows map shock deflection to spring force.",
    ),
    _field(
        "rear.actuation.shock.damper_table.table",
        "Damper force curve",
        kind="list",
        group="Rear damper",
        unit="m/s -> N",
        help_text="Rows map shock shaft velocity to damper force.",
    ),
    _field(
        "rear.actuation.stabar.rate_n_m_per_rad",
        "Rear stabar rate",
        kind="number",
        group="Rear actuation",
        unit="N m/rad",
    ),
)


def _wheel_compliance_fields(axle: str, label: str) -> tuple[FieldSpec, ...]:
    group = f"{label} wheel bearing"
    base = f"{axle}.wheel_compliance"
    return (
        _field(f"{base}.enabled", "Enable wheel-bearing compliance", kind="boolean", group=group,
               help_text="Six-axis elasticity between upright and wheel. Requires a compatible architecture binary."),
        *(_field(f"{base}.{kind}_tables.{axis}", f"{axis.upper()} {label}",
                 kind="auto", group=group,
                 help_text="Signed SI deflection/load table. Include (0,0); deflection and load must increase. "
                           "Linear interpolation and end-segment extrapolation; maximum 64 points.")
          for kind, label in (("translation", "force–displacement"), ("rotation", "moment–angle"))
          for axis in "xyz"),
    )



def _hardpoint_fields(axle: str, label: str) -> tuple[FieldSpec, ...]:
    hardpoint_group = f"{label} hardpoints"
    actuation_group = f"{label} actuation"
    return (
        _field(f"{axle}.suspension.upper_fore_i_m", "Upper fore inner", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.suspension.upper_aft_i_m", "Upper aft inner", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.suspension.upper_o_m", "Upper outer", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.suspension.lower_fore_i_m", "Lower fore inner", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.suspension.lower_aft_i_m", "Lower aft inner", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.suspension.lower_o_m", "Lower outer", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.suspension.tie_o_m", "Tie rod outer", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.suspension.wheel_center_m", "Wheel center", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.steering.rack_pickup_m", "Rack pickup", kind="list", group=hardpoint_group, unit="m"),
        _field(f"{axle}.actuation.rod_mount_m", "Rod mount", kind="list", group=actuation_group, unit="m"),
        _field(f"{axle}.actuation.shock.mount_m", "Shock mount", kind="list", group=actuation_group, unit="m"),
        _field(f"{axle}.actuation.bellcrank.pivot_m", "Bellcrank pivot", kind="list", group=actuation_group, unit="m"),
        _field(
            f"{axle}.actuation.bellcrank.pickups_m.rod",
            "Bellcrank rod pickup",
            kind="list",
            group=actuation_group,
            unit="m",
        ),
        _field(
            f"{axle}.actuation.bellcrank.pickups_m.shock",
            "Bellcrank shock pickup",
            kind="list",
            group=actuation_group,
            unit="m",
        ),
        _field(
            f"{axle}.actuation.bellcrank.pickups_m.stabar",
            "Bellcrank stabar pickup",
            kind="list",
            group=actuation_group,
            unit="m",
        ),
        _field(f"{axle}.actuation.bellcrank.order", "Bellcrank order", kind="list", group=actuation_group),
        _field(f"{axle}.actuation.stabar.arm_end_m", "Stabar arm end", kind="list", group=actuation_group, unit="m"),
        _field(f"{axle}.actuation.stabar.bar_end_m", "Stabar bar end", kind="list", group=actuation_group, unit="m"),
    )


VEHICLE_FIELDS = (
    VEHICLE_FIELDS
    + _wheel_compliance_fields("front", "Front")
    + _wheel_compliance_fields("rear", "Rear")
    + _hardpoint_fields("front", "Front")
    + _hardpoint_fields("rear", "Rear")
)

VISUAL_FIELDS = (
    _field("render.show_signals", "Show signals", kind="boolean", group="Render"),
    _field("render.speed", "Playback speed", kind="number", group="Render"),
    _field("render.input_stride", "Input stride", kind="integer", group="Render"),
    _field("style.joints.radius", "Joint radius", kind="number", group="Style"),
    _field("style.joints.color", "Joint color", kind="string", group="Style"),
    _field("camera.attach_to", "Camera target", kind="string", group="Camera"),
    _field("camera.origin_offset.x", "Camera origin x", kind="number", group="Camera", unit="m"),
    _field("camera.origin_offset.y", "Camera origin y", kind="number", group="Camera", unit="m"),
    _field("camera.origin_offset.z", "Camera origin z", kind="number", group="Camera", unit="m"),
    _field("camera.camera_offsets.back", "Camera back", kind="number", group="Camera", unit="m"),
    _field("camera.camera_offsets.height", "Camera height", kind="number", group="Camera", unit="m"),
    _field("camera.mode", "Camera mode", kind="string", group="Camera"),
)

BASE_CONFIG_SPECS: dict[str, ConfigSpec] = {
    "vehicle": ConfigSpec(
        id="vehicle",
        group="setup",
        label="Active Vehicle",
        path="vehicle.yml",
        fields=VEHICLE_FIELDS,
    ),
    "ramp-steer": ConfigSpec(
        id="ramp-steer",
        group="standard",
        label="RampSteerEval",
        path="bobsim/analyses/response/mbd/ramp_steer/ramp_steer_eval_config.yml",
        workflow_id="ramp-steer",
        relocatable=True,
        fields=COMMON_SIM_FIELDS
        + (
            _field("sweep.testVels", "Test velocities", kind="list", group="Sweep", unit="m/s"),
            _field("sweep.maxAy", "Max lateral acceleration", kind="number", group="Sweep", unit="m/s^2"),
            _field(
                "simulation.init_parameters.enableLinearityTermination",
                "Enable nonlinearity cutoff",
                kind="boolean",
                group="Ramp termination",
                help_text="End the ramp when steering gain loss reaches the configured cutoff.",
            ),
            _field(
                "simulation.init_parameters.linearityNonlinearityFraction",
                "Nonlinearity cutoff",
                kind="number",
                group="Ramp termination",
                unit="fraction",
                help_text="Fractional local lateral-gain loss that stops the ramp after the reference Ay.",
            ),
            _field(
                "simulation.init_parameters.linearityReferenceAy",
                "Reference lateral acceleration",
                kind="number",
                group="Ramp termination",
                unit="m/s^2",
            ),
            _field(
                "simulation.init_parameters.linearityEvaluationAyMargin",
                "Evaluation margin",
                kind="number",
                group="Ramp termination",
                unit="m/s^2",
            ),
            _field(
                "simulation.init_parameters.linearitySlopeSamplePeriod",
                "Slope sample period",
                kind="number",
                group="Ramp termination",
                unit="s",
            ),
            _field(
                "simulation.init_parameters.linearityHoldDuration",
                "Cutoff hold",
                kind="number",
                group="Ramp termination",
                unit="s",
            ),
            _field("fit.ay_linear_max", "Linear fit bound", kind="number", group="Fit", unit="m/s^2"),
        ),
    ),
    "steady-state": ConfigSpec(
        id="steady-state",
        group="standard",
        label="SteadyStateEval",
        path="bobsim/analyses/response/mbd/steady_state/steady_state_eval_config.yml",
        workflow_id="steady-state",
        relocatable=True,
        fields=COMMON_SIM_FIELDS
        + (
            _field("sweep.testVels", "Test velocities", kind="list", group="Sweep", unit="m/s"),
            _field("sweep.targetAys", "Target lateral accelerations", kind="list", group="Sweep", unit="m/s^2"),
            _field(
                "sweep.maxAyByVelocity",
                "Velocity Ay caps",
                kind="json",
                group="Sweep",
                unit="m/s^2",
                help_text="Optional per-velocity caps applied to the target grid before cases are generated.",
            ),
            _field("sweep.includeNegative", "Include negative sweep", kind="boolean", group="Sweep"),
            _field(
                "simulation.init_parameters.steadyStateSettleTimeout",
                "Settle timeout",
                kind="number",
                group="Closed loop",
                unit="s",
            ),
            _field(
                "simulation.init_parameters.steadyStateAyTolerance",
                "Ay tolerance",
                kind="number",
                group="Closed loop",
                unit="m/s^2",
            ),
            _field(
                "simulation.init_parameters.steadyStateAyRateTolerance",
                "Ay-rate tolerance",
                kind="number",
                group="Closed loop",
                unit="m/s^3",
            ),
            _field(
                "simulation.init_parameters.steadyStateSpeedTolerance",
                "Speed tolerance",
                kind="number",
                group="Closed loop",
                unit="m/s",
            ),
            _field("fit.nonlinearity_fraction", "Nonlinearity fraction", kind="number", group="Fit"),
        ),
    ),
    "transient": ConfigSpec(
        id="transient",
        group="standard",
        label="TransientEval",
        path="bobsim/analyses/response/mbd/transient/transient_eval_config.yml",
        workflow_id="transient",
        relocatable=True,
        fields=COMMON_SIM_FIELDS
        + (
            _field("test.testVel", "Test velocities", kind="list", group="Test", unit="m/s"),
            _field("test.run_step", "Run step steer", kind="boolean", group="Test"),
            _field("test.run_continuous_sine", "Run continuous sine", kind="boolean", group="Test"),
            _field("test.directions", "Directions", kind="list", group="Test", choices=DIRECTION_CHOICES),
            _field("test.steerStep_deg", "Step steer amplitudes", kind="list", group="Test", unit="deg"),
            _field("test.sweep_freq_hz", "Sine frequencies", kind="list", group="Test", unit="Hz"),
            _field("test.sweep_amp_deg", "Sine amplitudes", kind="list", group="Test", unit="deg"),
            _field("test.n_cycles", "Sine cycles", kind="integer", group="Test"),
        ),
    ),
    "four-post": ConfigSpec(
        id="four-post",
        group="standard",
        label="FourPostEval",
        path="bobsim/analyses/four_post/four_post_eval_config.yml",
        workflow_id="four-post",
        relocatable=True,
        fields=(
            _field("procedure.steerMagnitude", "Handwheel angle", kind="number", group="Procedure", unit="rad",
                   help_text="The vehicle’s rack C-factor converts handwheel rotation into rack travel."),
            _field("procedure.heaveMagnitude", "Heave", kind="number", group="Procedure", unit="m"),
            _field("procedure.rollMagnitude", "Roll", kind="number", group="Procedure", unit="rad"),
            _field("procedure.forceMagnitude", "Force magnitude", kind="number", group="Procedure", unit="N"),
        ) + tuple(field for field in COMMON_SIM_FIELDS if field.group == "Report"),
    ),
    "mbd-step-steer": ConfigSpec(
        id="mbd-step-steer", group="response", label="Step steer",
        path="bobsim/analyses/response/mbd/transient/step_steer_config.yml",
        workflow_id="mbd-step-steer", relocatable=True,
        fields=COMMON_SIM_FIELDS + (
            _field("test.testVel", "Test velocities", kind="list", group="Input", unit="m/s"),
            _field("test.steerStep_deg", "Steer step amplitudes", kind="list", group="Input", unit="deg"),
            _field("test.stepTime", "Step time", kind="number", group="Input", unit="s"),
            _field("test.stepDuration", "Rise time", kind="number", group="Input", unit="s"),
            _field("test.directions", "Directions", kind="list", group="Input", choices=DIRECTION_CHOICES),
        ),
    ),
    **{
        name: ConfigSpec(id=name, group="response", label="Maneuver",
            path="bobsim/analyses/maneuver/maneuver_config.yml", workflow_id=name, relocatable=True,
            fields=(
                *((_field("model_dof", "Fidelity", kind="select", group="Model",
                          choices=("3", "6", "10", "14")),) if name == "maneuver" else ()),
                _field("maneuver", "Maneuver", kind="select", group="Input", choices=("ramp", "step", "sine")),
                _field("speed_mps", "Target speed", kind="number", group="Run", unit="m/s"),
                _field("amplitude_deg", "Handwheel magnitude" if name == "mbd-maneuver" else "Roadwheel magnitude",
                       kind="number", group="Input", unit="deg"),
                _field("start_time_s", "Start time", kind="number", group="Input", unit="s"),
                _field("ramp_duration_s", "Ramp duration", kind="number", group="Input", unit="s"),
                _field("rise_time_s", "Rise time", kind="number", group="Input", unit="s"),
                _field("frequency_hz", "Frequency", kind="number", group="Input", unit="Hz"),
                _field("stop_time_s", "Simulation end", kind="number", group="Run", unit="s"),
                _field("sample_period_s", "Sample period", kind="number", group="Run", unit="s"),
            )) for name in ("maneuver", "mbd-maneuver")
    },
    "racing-line": ConfigSpec(
        id="racing-line", group="track", label="Racing line",
        path="bobsim/analyses/racing_line/racing_line_config.yml", workflow_id="racing-line", relocatable=True,
        fields=(
            _field("track.boundary_csv", "Track", kind="string", group="Track"),
            _field("track.safety_margin_m", "Edge clearance", kind="number", group="Track", unit="m"),
            _field("mode", "Line", kind="select", group="Track", choices=("minimum_curvature", "centerline")),
            _field("gate_sampling", "Gate sampling", kind="select", group="Track",
                   choices=("wheelbase", "track_rows"),
                   help_text="Track rows use each supplied gate pair, as in the compiled lap study. "
                             "Wheelbase places gates along interpolated boundaries. Clearance applies at gates."),
        ),
    ),
    "reduced-ramp-steer": ConfigSpec(
        id="reduced-ramp-steer", group="response", label="Ramp steer",
        path="bobsim/results/archives/ramp_steer_config.yml",
        workflow_id="reduced-ramp-steer", relocatable=True,
        fields=(
            _field("model_dof", "Model DOF", kind="select", group="Model", choices=("3", "6", "10", "14")),
            _field("speed_mps", "Target speed", kind="number", group="Input", unit="m/s"),
            _field("roadwheel_rate_deg_s", "Roadwheel steer rate", kind="number", group="Input", unit="deg/s"),
            _field("start_time_s", "Ramp start", kind="number", group="Input", unit="s"),
            _field("ramp_end_time_s", "Ramp end (then hold)", kind="number", group="Input", unit="s"),
            _field("stop_time_s", "Simulation end", kind="number", group="Run", unit="s"),
            _field("sample_period_s", "Sample period", kind="number", group="Run", unit="s"),
        ),
    ),
    "reduced-step-steer": ConfigSpec(
        id="reduced-step-steer",
        group="response",
        label="Step steer",
        path="bobsim/results/archives/reduced_order_eval_config.yml",
        workflow_id="reduced-step-steer",
        relocatable=True,
        fields=(
            _field("model_dof", "Model DOF", kind="select", group="Model", choices=("3", "6", "10", "14")),
            _field("speed_mps", "Target speed", kind="number", group="Input", unit="m/s"),
            _field("roadwheel_step_deg", "Roadwheel steer step", kind="number", group="Input", unit="deg"),
            _field("step_time_s", "Step time", kind="number", group="Input", unit="s"),
            _field("rise_time_s", "Rise time", kind="number", group="Input", unit="s"),
            _field("stop_time_s", "Duration", kind="number", group="Run", unit="s"),
            _field("sample_period_s", "Sample period", kind="number", group="Run", unit="s"),
        ),
    ),
    **{
        name: ConfigSpec(
            id=name,
            group="lap",
            label=label,
            path="bobsim/analyses/lap/lap_time_eval_config.yml",
            workflow_id=name,
            relocatable=True,
            fields=(
                _field("model_dof", "Model DOF", kind="select", group="Model", choices=("3", "6", "10", "14")),
                _field("track.boundary_csv", "Track CSV", kind="string", group="Track"),
                _field("track.safety_margin_m", "Edge clearance", kind="number", group="Track", unit="m"),
                _field("track.sample_step_m", "Track sample spacing", kind="number", group="Track", unit="m"),
                _field("racing_line.mode", "Racing line", kind="select", group="Track",
                       choices=("centerline", "minimum_curvature")),
                _field("event.drive_power_limit_w", "Power cap", kind="number", group="Run", unit="W"),
                _field("qss.regenerate", "Rebuild GGV", kind="boolean", group="Envelope"),
                *(
                    (
                        _field("transient.sample_period_s", "Sample period",
                               kind="number", group="Transient", unit="s"),
                        _field("transient.lookahead_m", "Driver lookahead", kind="number", group="Transient", unit="m"),
                    ) if name == "lap-transient" else ()
                ),
            ) if name == "lap-transient" else (),
        )
        for name, label in (("lap-qss", "QSS lap"), ("lap-transient", "Transient lap"))
    },
    "ggv": ConfigSpec(
        id="ggv",
        group="envelope",
        label="GGV",
        path="bobsim/analyses/ggv/ggv_config.yml",
        workflow_id="ggv",
        fields=(
            _field("generation.model_dof", "Model DOF", kind="select", group="Model",
                   choices=("3", "6", "10", "14"),
                   help_text="DynPy generalized coordinates: 3, 6, 10, or 14."),
            _field("report.reference_speed_mps", "Reference speed", kind="number", group="Summary", unit="m/s",
                   help_text="Speed for reference metrics; does not change the automatic speed grid."),
        ),
    ),
    "ymd": ConfigSpec(
        id="ymd",
        group="envelope",
        label="YMD",
        path="bobsim/analyses/ymd/ymd_config.yml",
        workflow_id="ymd",
        fields=(
            _field("generation.resolution", "Resolution", kind="select", group="Simulation",
                   choices=("quick", "standard", "fine", "custom"),
                   help_text="Full velocity range in every mode. Quick: 21 × 21; standard: 31 × 31; "
                             "fine: 61 × 61 angular samples per speed. Finer grids better resolve narrow features."),
            _field("generation.beta_min_deg", "Minimum sideslip", kind="number", group="Numerics", unit="deg"),
            _field("generation.beta_max_deg", "Maximum sideslip", kind="number", group="Numerics", unit="deg"),
            _field("generation.hwa_min_deg", "Minimum roadwheel steer", kind="number", group="Numerics", unit="deg"),
            _field("generation.hwa_max_deg", "Maximum roadwheel steer", kind="number", group="Numerics", unit="deg"),
            _field("generation.beta_points", "Custom sideslip samples", kind="integer", group="Numerics",
                   help_text="Used only with Custom resolution."),
            _field("generation.hwa_points", "Custom steering samples", kind="integer", group="Numerics",
                   help_text="Used only with Custom resolution."),
            _field("generation.speed_mps", "Report reference speed", kind="number", group="Report", unit="m/s",
                   help_text="Nearest solved slice in the PDF. Explore every speed with the Results slider."),
            _field("report.enabled", "Export report", kind="boolean", group="Report"),
            _field("report.title", "Title", kind="string", group="Report"),
        ),
    ),
    "vehicle-review": ConfigSpec(
        id="vehicle-review",
        group="report",
        label="VehicleReview",
        path="bobsim/analyses/envelope/vehicle_review/vehicle_review_config.yml",
        workflow_id="vehicle-review",
        fields=(
            _field("report.title", "Title", kind="string", group="Report"),
            _field("report.subtitle", "Subtitle", kind="string", group="Report"),
            _field("generation.regenerate_ggv", "Regenerate GGV", kind="boolean", group="Generation"),
            _field("generation.regenerate_ymd", "Regenerate YMD", kind="boolean", group="Generation"),
        ),
    ),
    "standard-sens": ConfigSpec(
        id="standard-sens",
        group="opt",
        label="StandardSens DOE",
        path="bobsim/optimization/response/configs/_doe_config.yaml",
        workflow_id="standard-sens",
        fields=(
            _field("architecture.vehicle", "Vehicle model", kind="string", group="Architecture"),
            _field("architecture.record", "Vehicle record", kind="string", group="Architecture"),
            _field(
                "sampling.method",
                "Sampling method",
                kind="select",
                choices=("interval_splice", "lhs", "response_surface_pairs"),
                group="Sampling",
            ),
            _field("sampling.intervals", "Intervals", kind="integer", group="Sampling"),
            _field("samples", "LHS samples", kind="integer", group="Sampling"),
            _field("seed", "Random seed", kind="integer", group="Sampling"),
        ),
    ),
    "standard-sens-compiler": ConfigSpec(
        id="standard-sens-compiler",
        group="opt",
        label="StandardSens Compiler",
        path="bobsim/optimization/response/configs/compiler_config.yaml",
        fields=(
            _field("max_workers", "Compiler workers", kind="integer", group="Compiler"),
            _field("batch.max_workers", "Batch workers", kind="integer", group="Batch"),
            _field("batch.timeout", "Batch timeout", kind="integer", group="Batch", unit="s"),
        ),
    ),
    "standard-sens-architecture": ConfigSpec(
        id="standard-sens-architecture",
        group="opt",
        label="StandardSens Architecture",
        path="bobsim/optimization/response/configs/vehicle_architecture.yaml",
        fields=(
            _field("sampling.method", "Sampling method", kind="string", group="Sampling"),
            _field("sampling.intervals", "Intervals", kind="integer", group="Sampling"),
            _field("samples", "Samples", kind="integer", group="Sampling"),
            _field("seed", "Seed", kind="integer", group="Sampling"),
        ),
    ),
    "envelope-sens": ConfigSpec(
        id="envelope-sens",
        group="opt",
        label="EnvelopeSens",
        path="bobsim/optimization/envelope/config.yml",
        workflow_id="envelope-sens",
        fields=(
            _field(
                "sampling.method",
                "Sampling method",
                kind="select",
                choices=("interval_splice",),
                group="Sampling",
            ),
            _field("sampling.intervals", "Intervals", kind="integer", group="Sampling"),
        ),
    ),
}



def _python_module_argv(python: str, python_module_arg: str, module: str) -> tuple[str, ...]:
    return (python, python_module_arg, module)


def build_action_specs(root: Path, python: str, python_module_arg: str) -> dict[str, ActionSpec]:
    maneuver = _python_module_argv(python, python_module_arg, "bobsim.analyses.maneuver.native")
    return {
        "build-vehicle": ActionSpec(
            id="build-vehicle",
            label="Build VehicleSim",
            argv=("omc", "bobsim/analyses/response/mbd/build_vehicle_sim.mos"),
            requires_external_toolchain=True,
        ),
        "build-four-post": ActionSpec(
            id="build-four-post",
            label="Build FourPostSim",
            argv=("omc", "bobsim/analyses/response/mbd/build_four_post_sim.mos"),
            requires_external_toolchain=True,
        ),
        "run-ramp-steer": ActionSpec(
            id="run-ramp-steer",
            label="Run ramp-steer",
            argv=(*maneuver, "ramp-steer"),
        ),
        "run-steady-state": ActionSpec(
            id="run-steady-state",
            label="Run steady-state",
            argv=(*maneuver, "steady-state"),
        ),
        "run-transient": ActionSpec(
            id="run-transient",
            label="Run transient",
            argv=(*maneuver, "transient"),
        ),
        "run-mbd-maneuver": ActionSpec(
            id="run-mbd-maneuver",
            label="Run maneuver",
            argv=(*_python_module_argv(python, python_module_arg, "app.server.python_simulations"), "mbd-maneuver"),
        ),
        "run-mbd-step-steer": ActionSpec(
            id="run-mbd-step-steer",
            label="Run MBD step steer",
            argv=(*_python_module_argv(python, python_module_arg, "app.server.python_simulations"), "mbd-step-steer"),
        ),
        "run-four-post": ActionSpec(
            id="run-four-post",
            label="Run FourPostEval",
            argv=_python_module_argv(python, python_module_arg, "bobsim.analyses.four_post.native"),
        ),
        **{
            f"run-{name}": ActionSpec(
                id=f"run-{name}",
                label=f"Run {name}",
                argv=(*_python_module_argv(python, python_module_arg, "app.server.python_simulations"), name),
            )
            for name in (
                "reduced-step-steer",
                "reduced-ramp-steer",
                "lap-qss",
                "lap-transient",
                "racing-line",
                "maneuver",
            )
        },
        "run-ggv": ActionSpec(
            id="run-ggv",
            label="Run GGV",
            argv=_python_module_argv(python, python_module_arg, "bobsim.analyses.ggv.ggv_generation"),
        ),
        "run-ymd": ActionSpec(
            id="run-ymd",
            label="Run YMD",
            argv=_python_module_argv(python, python_module_arg, "bobsim.analyses.ymd.ymd_generation"),
        ),
        "run-review": ActionSpec(
            id="run-review",
            label="Run VehicleReview",
            argv=_python_module_argv(
                python, python_module_arg, "bobsim.analyses.envelope.vehicle_review.vehicle_review_sim"
            ),
            requires_external_toolchain=True,
        ),
        "run-opt-standard": ActionSpec(
            id="run-opt-standard",
            label="Run StandardSens",
            argv=_python_module_argv(
                python, python_module_arg, "bobsim.optimization.response.pre_screen_sensitivities"
            ),
            requires_external_toolchain=True,
        ),
        "run-opt-envelope": ActionSpec(
            id="run-opt-envelope",
            label="Run EnvelopeSens",
            argv=_python_module_argv(python, python_module_arg, "bobsim.optimization.envelope.sensitivities"),
            requires_external_toolchain=True,
        ),
    }


def build_modelica_build_targets() -> dict[str, BuildTargetSpec]:
    return {
        "vehicle": BuildTargetSpec(
            id="vehicle",
            label="VehicleSim",
            action_id="build-vehicle",
            build_dir="bobsim/analyses/mbd/BuildBobLib/VehicleSim",
            exec_name="BobLib.Experiments.Standards.VehicleSim",
            script="bobsim/analyses/response/mbd/build_vehicle_sim.mos",
        ),
        "four_post": BuildTargetSpec(
            id="four_post",
            label="FourPostSim",
            action_id="build-four-post",
            build_dir="bobsim/analyses/mbd/BuildBobLib/FourPostSim",
            exec_name="BobLib.Experiments.Standards.FourPostSim",
            script="bobsim/analyses/response/mbd/build_four_post_sim.mos",
        ),
    }


BUILD_METADATA_FILENAME = ".bobsim_build.json"


def build_workflows() -> tuple[WorkflowSpec, ...]:
    return (
        WorkflowSpec(
            id="ramp-steer",
            engine="BobLib",
            fidelity="MBD",
            runtime="OpenModelica compiled executable",
            group="standard",
            label="RampSteerEval",
            config="bobsim/analyses/response/mbd/ramp_steer/ramp_steer_eval_config.yml",
            actions=("run-ramp-steer",),
            outputs=(
                OutputSpec("Report", "bobsim/analyses/mbd/generated_results/ramp_steer_eval_report.pdf", "pdf"),
                OutputSpec(
                    "Metrics", "bobsim/analyses/mbd/generated_results/ramp_steer_eval_report_metrics.csv", "csv"
                ),
            ),
        ),
        WorkflowSpec(
            id="steady-state",
            engine="BobLib",
            fidelity="MBD",
            runtime="OpenModelica compiled executable",
            group="standard",
            label="SteadyStateEval",
            config="bobsim/analyses/response/mbd/steady_state/steady_state_eval_config.yml",
            actions=("run-steady-state",),
            outputs=(
                OutputSpec("Report", "bobsim/analyses/mbd/generated_results/steady_state_eval_report.pdf", "pdf"),
                OutputSpec(
                    "Metrics", "bobsim/analyses/mbd/generated_results/steady_state_eval_report_metrics.csv", "csv"
                ),
            ),
        ),
        WorkflowSpec(
            id="transient",
            engine="BobLib",
            fidelity="MBD",
            runtime="OpenModelica compiled executable",
            group="standard",
            label="TransientEval",
            config="bobsim/analyses/response/mbd/transient/transient_eval_config.yml",
            actions=("run-transient",),
            outputs=(
                OutputSpec("Report", "bobsim/analyses/mbd/generated_results/transient_eval_report.pdf", "pdf"),
                OutputSpec("Metrics", "bobsim/analyses/mbd/generated_results/transient_eval_report_metrics.csv", "csv"),
            ),
        ),
        WorkflowSpec(
            id="four-post",
            engine="BobLib",
            fidelity="MBD",
            runtime="OpenModelica compiled executable",
            group="standard",
            label="FourPostEval",
            config="bobsim/analyses/four_post/four_post_eval_config.yml",
            actions=("run-four-post",),
            outputs=(
                OutputSpec("Report", "bobsim/analyses/mbd/generated_results/four_post_eval_report.pdf", "pdf"),
                OutputSpec("Metrics", "bobsim/analyses/mbd/generated_results/four_post_eval_report_metrics.csv", "csv"),
                OutputSpec("Signals", "app/user_data/results/four-post/signals.csv", "csv"),
                OutputSpec("Binary provenance", "app/user_data/results/four-post/provenance.json", "json"),
            ),
        ),
        WorkflowSpec(
            id="mbd-step-steer",
            group="response",
            label="Step steer",
            engine="BobLib",
            fidelity="MBD",
            runtime="OpenModelica compiled executable",
            config="bobsim/analyses/response/mbd/transient/step_steer_config.yml",
            actions=("run-mbd-step-steer",),
            outputs=(
                OutputSpec("Report", "bobsim/analyses/mbd/generated_results/step_steer_report.pdf", "pdf"),
                OutputSpec("Metrics", "bobsim/analyses/mbd/generated_results/step_steer_report_metrics.csv", "csv"),
            ),
        ),
        *(
            WorkflowSpec(
                id=name,
                group="response",
                label="Maneuver",
                engine="BobLib" if name == "mbd-maneuver" else "DynPy",
                fidelity="MBD" if name == "mbd-maneuver" else "Transient",
                runtime="OpenModelica compiled executable" if name == "mbd-maneuver" else "Python",
                config="bobsim/analyses/maneuver/maneuver_config.yml",
                actions=("run-mbd-maneuver",) if name == "mbd-maneuver" else ("run-maneuver",),
                outputs=(
                    OutputSpec("Report", f"app/user_data/results/{name}/report.pdf", "pdf"),
                    *(
                        (OutputSpec("Metrics", f"app/user_data/results/{name}/report_metrics.csv", "csv"),)
                        if name == "mbd-maneuver"
                        else (
                            OutputSpec("Signals", f"app/user_data/results/{name}/signals.csv", "csv"),
                            OutputSpec("Summary", f"app/user_data/results/{name}/summary.json", "json"),
                        )
                    ),
                ),
            )
            for name in ("maneuver", "mbd-maneuver")
        ),
        WorkflowSpec(
            id="racing-line",
            group="track",
            label="Racing line",
            engine="Track",
            fidelity="Geometry",
            runtime="Python",
            config="bobsim/analyses/racing_line/racing_line_config.yml",
            actions=("run-racing-line",),
            outputs=(
                OutputSpec("Report", "app/user_data/results/racing-line/report.pdf", "pdf"),
                OutputSpec("Racing line", "app/user_data/results/racing-line/line.json", "json"),
                OutputSpec("Signals", "app/user_data/results/racing-line/signals.csv", "csv"),
            ),
        ),
        WorkflowSpec(
            id="reduced-ramp-steer",
            group="response",
            label="Ramp steer",
            engine="DynPy",
            fidelity="Transient",
            runtime="Python",
            config="bobsim/results/archives/ramp_steer_config.yml",
            actions=("run-reduced-ramp-steer",),
            outputs=(
                OutputSpec("Report", "app/user_data/results/reduced-ramp-steer/report.pdf", "pdf"),
                OutputSpec("Signals", "app/user_data/results/reduced-ramp-steer/signals.csv", "csv"),
                OutputSpec("Summary", "app/user_data/results/reduced-ramp-steer/summary.json", "json"),
            ),
        ),
        WorkflowSpec(
            id="reduced-step-steer",
            engine="DynPy",
            fidelity="Transient",
            runtime="Python",
            group="response",
            label="Step steer",
            config="bobsim/results/archives/reduced_order_eval_config.yml",
            actions=("run-reduced-step-steer",),
            outputs=(
                OutputSpec("Report", "app/user_data/results/reduced-step-steer/report.pdf", "pdf"),
                OutputSpec("Signals", "app/user_data/results/reduced-step-steer/signals.csv", "csv"),
                OutputSpec("Summary", "app/user_data/results/reduced-step-steer/summary.json", "json"),
            ),
        ),
        *(
            WorkflowSpec(
                id=name,
                engine="BobLib.LiteDirect" if name == "lap-qss" else "DynPy",
                fidelity=method,
                runtime="Native envelope / Python QSS" if name == "lap-qss" else "Python",
                group="lap",
                label=label,
                config="bobsim/analyses/lap/lap_time_eval_config.yml",
                actions=(f"run-{name}",),
                outputs=(
                    OutputSpec("Report", f"bobsim/analyses/lap/results/{name.removeprefix('lap-')}_report.pdf", "pdf"),
                    OutputSpec("QSS lap", "bobsim/analyses/lap/results/qss_lap.csv", "csv"),
                    OutputSpec("GGV used", "bobsim/analyses/lap/results/usage_ggv.csv", "csv"),
                    *(
                        OutputSpec(label, f"bobsim/analyses/lap/results/{prefix}_{suffix}", kind)
                        for prefix in (("qss", "transient") if name == "lap-transient" else ("qss",))
                        for label, suffix, kind in (
                            (f"{prefix.upper()} GGV usage", "ggv_usage.png", "image"),
                            (f"{prefix.upper()} operating states", "operating_states.csv", "csv"),
                            (f"{prefix.upper()} state frequency", "state_frequency.csv", "csv"),
                        )
                    ),
                    OutputSpec("Summary", "bobsim/analyses/lap/results/summary.json", "json"),
                    *(
                        (
                            OutputSpec("Transient lap", "bobsim/analyses/lap/results/transient_lap.csv", "csv"),
                            OutputSpec("Signals", "bobsim/analyses/lap/results/transient_signals.csv", "csv"),
                        )
                        if name == "lap-transient"
                        else ()
                    ),
                ),
            )
            for name, label, method in (
                ("lap-qss", "QSS lap", "QSS"),
                ("lap-transient", "Transient lap", "Transient with QSS reference"),
            )
        ),
        WorkflowSpec(
            id="ggv",
            engine="BobLib.LiteDirect",
            fidelity="LiteDirect QSS",
            runtime="Native",
            group="envelope",
            label="GGV",
            config="bobsim/analyses/ggv/ggv_config.yml",
            actions=("run-ggv",),
            outputs=(
                OutputSpec("Report", "bobsim/analyses/envelope/results/ggv_report.pdf", "pdf"),
                OutputSpec("Metrics", "bobsim/analyses/envelope/results/ggv_report_metrics.csv", "csv"),
                OutputSpec("Qualification", "bobsim/analyses/envelope/results/ggv_compiled.json", "json"),
                OutputSpec("Raw CSV", "bobsim/analyses/envelope/Build/GGV/ggv_first_principles.csv", "csv"),
            ),
        ),
        WorkflowSpec(
            id="ymd",
            engine="BobLib.LiteDirect",
            fidelity="LiteDirect QSS",
            runtime="Native",
            group="envelope",
            label="YMD",
            config="bobsim/analyses/ymd/ymd_config.yml",
            actions=("run-ymd",),
            outputs=(
                OutputSpec("Report", "bobsim/analyses/envelope/results/ymd_report.pdf", "pdf"),
                OutputSpec("Metrics", "bobsim/analyses/envelope/results/ymd_report_metrics.csv", "csv"),
                OutputSpec("Qualification", "bobsim/analyses/envelope/results/ymd_compiled.json", "json"),
                OutputSpec("Raw CSV", "bobsim/analyses/envelope/Build/YMD/ymd_first_principles.csv", "csv"),
                OutputSpec("Limit surface", "bobsim/analyses/envelope/Build/YMD/ymd_limit_surface.csv", "csv"),
                OutputSpec("Limit surface plot", "bobsim/analyses/envelope/Build/YMD/ymd_limit_surface.png", "image"),
                OutputSpec("Zero-yaw trim", "bobsim/analyses/envelope/Build/YMD/ymd_trim_curve.csv", "csv"),
            ),
        ),
        WorkflowSpec(
            id="vehicle-review",
            engine="BobLib.LiteDirect + recorded BobLib",
            fidelity="QSS + MBD reports",
            runtime="Python report",
            group="report",
            label="VehicleReview",
            config="bobsim/analyses/envelope/vehicle_review/vehicle_review_config.yml",
            actions=("run-review",),
            outputs=(
                OutputSpec("Report", "bobsim/analyses/envelope/results/VehicleReview/vehicle_review_report.pdf", "pdf"),
                OutputSpec(
                    "Metrics", "bobsim/analyses/envelope/results/VehicleReview/vehicle_review_report_metrics.csv", "csv"
                ),
            ),
        ),
        WorkflowSpec(
            id="standard-sens",
            engine="BobLib",
            fidelity="MBD",
            runtime="OpenModelica compiled executable",
            group="opt",
            label="StandardSens",
            config="bobsim/optimization/response/configs/_doe_config.yaml",
            actions=("run-opt-standard",),
            outputs=(),
        ),
        WorkflowSpec(
            id="envelope-sens",
            engine="BobLib.LiteDirect",
            fidelity="Lite QSS",
            runtime="Native",
            group="opt",
            label="EnvelopeSens",
            config="bobsim/optimization/envelope/config.yml",
            actions=("run-opt-envelope",),
            outputs=(),
        ),
    )
