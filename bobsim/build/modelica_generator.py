"""Generate BobLib Modelica records and standard simulation wrappers from vehicle YAML."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import hashlib
from bobsim.vehicle.powertrain import gear_schedule, motor_curve
import json
import math
import re
import shutil
import sys
import tempfile

import numpy as np

from bobsim.vehicle.vehicle_io import load_yaml, parse_tir, tire_template_name
from bobsim.vehicle.damper_curves import resolve_damper_curve


@dataclass(frozen=True)
class ArchitectureSpec:
    token: str
    record_type: str
    model: str
    description: str
    has_bellcrank: bool = False
    has_stabar: bool = False


@dataclass(frozen=True)
class GeneratedModelicaFile:
    kind: str
    path: Path
    class_name: str
    package: str


@dataclass(frozen=True)
class ModelicaGenerationResult:
    vehicle_name: str
    record_name: str
    vehicle_template_name: str
    four_post_template_name: str
    files: tuple[GeneratedModelicaFile, ...]
    package_orders: tuple[tuple[Path, str], ...]


@dataclass(frozen=True)
class UnboundInput:
    """A vehicle.yml input that the generated records do not carry, and why."""

    path: str
    reason: str


@dataclass(frozen=True)
class ModelicaStackPlan:
    result: ModelicaGenerationResult
    contents: tuple[tuple[Path, str], ...]
    boblib_root: Path
    initialization_error: str | None = None
    front_brake_bias: float | None = None
    unbound: tuple[UnboundInput, ...] = ()


class BobLibRootError(ValueError):
    """paths.boblib does not name the BobLib package the builds load, or a write would leave it."""


# bobsim/analyses/response/mbd/build_*_sim.mos load this package.
BUILD_BOBLIB_DIR = "external/BobLib/BobLib"

FRONT_BRAKE_BIAS_UNSET_NOTE = (
    "brake.front_bias is not set. The VehicleSim template binds no front brake bias, "
    "so pVehicle.brakes.frontBrakeBias keeps the BobLib BrakeRecord default."
)

# Generated templates live here because BobLib removed its Templates packages.
TEMPLATE_PACKAGE = "BobSimTemplates"
TEMPLATE_PACKAGE_DIR = f"Experiments/Standards/{TEMPLATE_PACKAGE}"

# The record that BobLib's own VehicleSim uses when it does not redeclare VehicleRecord.
BOBLIB_DEFAULT_VEHICLE_RECORD = "EVBatInvMotDiff_DWBCStabar_DWBCStabarRecord"

# vehicle.yml has no brake placement input. These are the selections of BobLib's own VehicleSim.
FRONT_BRAKE_PLACEMENT = "Outboard"
REAR_BRAKE_PLACEMENT = "Inboard"
BRAKE_PLACEMENT_NOTE = (
    "vehicle.yml has no brake placement input. The VehicleSim template selects front Outboard and "
    "rear Inboard brakes, the BobLib VehicleSim default."
)


@dataclass(frozen=True)
class ModelicaExpression:
    text: str


@dataclass(frozen=True)
class ModelicaCall:
    type_name: str
    assignments: tuple[tuple[str, Any], ...] = ()


@dataclass(frozen=True)
class SemicolonMatrix:
    rows: Sequence[Sequence[Any]]


ARCHITECTURES: dict[str, ArchitectureSpec] = {
    "direct": ArchitectureSpec(
        token="DWDirect",
        record_type="BobLib.Records.VehicleRecord.Chassis.Suspension.DoubleWishboneDirectRecord",
        model="BobLib.Chassis.Suspension.DoubleWishboneDirect",
        description="direct-acting double wishbone suspension",
    ),
    "bellcrank": ArchitectureSpec(
        token="DWBC",
        record_type="BobLib.Records.VehicleRecord.Chassis.Suspension.DoubleWishboneBellcrankRecord",
        model="BobLib.Chassis.Suspension.DoubleWishboneBellcrank",
        description="bellcrank-actuated double wishbone suspension",
        has_bellcrank=True,
    ),
    "bellcrank_stabar": ArchitectureSpec(
        token="DWBCStabar",
        record_type="BobLib.Records.VehicleRecord.Chassis.Suspension.DoubleWishboneBellcrankStabarRecord",
        model="BobLib.Chassis.Suspension.DoubleWishboneBellcrankStabar",
        description="bellcrank-actuated double wishbone suspension with a stabilizer bar",
        has_bellcrank=True,
        has_stabar=True,
    ),
}

TIRE_RECORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "fxCombined",
        ("RBX1", "RBX2", "RCX1", "REX1", "REX2", "RHX1"),
    ),
    (
        "fxPure",
        (
            "LFZO",
            "LGAX",
            "PCX1",
            "PDX1",
            "PDX2",
            "PDX3",
            "PKX1",
            "PKX2",
            "PKX3",
            "PHX1",
            "PHX2",
            "PVX1",
            "PVX2",
            "PEX1",
            "PEX2",
            "PEX3",
            "PEX4",
            "LCX",
            "LMUX",
            "LKX",
            "LHX",
            "LVX",
            "LEX",
            "LXAL",
        ),
    ),
    (
        "fyCombined",
        (
            "RBY1",
            "RBY2",
            "RBY3",
            "RCY1",
            "REY1",
            "REY2",
            "RHY1",
            "RHY2",
            "RVY1",
            "RVY2",
            "RVY3",
            "RVY4",
            "RVY5",
            "RVY6",
        ),
    ),
    (
        "fyPure",
        (
            "LFZO",
            "LGAY",
            "PCY1",
            "PDY1",
            "PDY2",
            "PDY3",
            "PKY1",
            "PKY2",
            "PKY3",
            "PHY1",
            "PHY2",
            "PHY3",
            "PVY1",
            "PVY2",
            "PVY3",
            "PVY4",
            "PEY1",
            "PEY2",
            "PEY3",
            "PEY4",
            "LCY",
            "LMUY",
            "LEY",
            "LKY",
            "LHY",
            "LVY",
            "LYKA",
            "LVYKA",
        ),
    ),
    ("mxCombined", ()),
    ("mxPure", ("QSX1", "QSX2", "QSX3", "LMX", "LVMX")),
    ("myCombined", ()),
    ("myPure", ("QSY1", "QSY2", "QSY3", "QSY4", "Vref", "LMY")),
    (
        "mzCombined",
        ("SSZ1", "SSZ2", "SSZ3", "SSZ4", "RVY1", "RVY2", "RVY3", "RVY4", "RVY5", "RVY6", "LS", "LVYKA"),
    ),
    (
        "mzPure",
        (
            "QBZ1",
            "QBZ2",
            "QBZ3",
            "QBZ4",
            "QBZ5",
            "QCZ1",
            "QDZ1",
            "QDZ2",
            "QDZ3",
            "QDZ4",
            "QEZ1",
            "QEZ2",
            "QEZ3",
            "QEZ4",
            "QEZ5",
            "QHZ1",
            "QHZ2",
            "QHZ3",
            "QHZ4",
            "QBZ9",
            "QBZ10",
            "QDZ6",
            "QDZ7",
            "QDZ8",
            "QDZ9",
            "LTR",
            "LRES",
            "LKY",
            "LMUY",
            "LGAZ",
        ),
    ),
    (
        "relaxation",
        ("FNOMIN", "UNLOADED_RADIUS", "LFZO", "PTX1", "PTX2", "PTX3", "PTY1", "PTY2", "PKY3", "LSGKP", "LSGAL"),
    ),
    ("setup", ("FNOMIN", "FZMIN", "FZMAX", "UNLOADED_RADIUS")),
)

TIR_KEY_ALIASES = {
    "Vref": "LONGVL",
}

# vehicle.yml powertrain key, record type, record name in the BobLib vehicle record, and its description.
POWERTRAIN_RECORDS: tuple[tuple[str, str, str, str], ...] = (
    ("pBattery", "EnergyStorage.BatteryPackRecord", "battery",
     "Battery cell, pack and state-of-charge calibration"),
    ("pVCU", "Controllers.VCURecord", "controller",
     "Vehicle control unit limits and pedal-to-torque calibration"),
    ("pInverter", "PowerElectronics.InverterDCRecord", "inverter",
     "DC conversion, voltage, current and efficiency calibration"),
    ("pMotor", "ElectricDrives.MotorRecord", "motor",
     "Motor torque, power, loss and rotor calibration"),
)

# BobLib derives the controller ratio and the brake links from the other records. vehicle.yml must not set them.
CONTROLLER_FINAL_DRIVE_RATIO = "transmission.gearRatio*driveline.inputRatio"
BRAKE_RECORD_LINKS: tuple[tuple[str, str], ...] = (
    ("differentialBrakeRatio", "driveline.inputRatio"),
    ("maxTorque", "controller.mechanicalBrakeTorqueLimit"),
)

# Old RearFinalDriveDifferentialRecord field -> new field, from the driveline table in BobLib MIGRATION.md.
# finalDriveRatio maps to the gear ratio because driveline.inputRatio keeps its default of 1.
DRIVELINE_FIELD_MAP: dict[str, str] = {
    "finalDriveRatio": "transmission.gearRatio",
    "diffInputRotorJ": "driveline.inputInertia",
    "diff_T_preload": "driveline.differential.preloadTorque",
    "diff_driveSideTorqueSign": "driveline.differential.driveSideTorqueSign",
    "diff_lockFractionAccel": "driveline.differential.driveLockingFraction",
    "diff_lockFractionDecel": "driveline.differential.coastLockingFraction",
    "diff_kineticFrictionRatio": "driveline.differential.slidingFrictionRatio",
    "halfshaftLeftC": "driveline.halfshaft.stiffness",
    "halfshaftRightC": "driveline.halfshaft.stiffness",
    "halfshaftLeftD": "driveline.halfshaft.damping",
    "halfshaftRightD": "driveline.halfshaft.damping",
    "diff_use_lsd": "differentialArchitecture",
}

_NO_INERTIA_ALIAS = (
    "BobLib has no behavior-preserving alias. driveline.halfshaft.inertia is now real rotating inertia, "
    "not a damping input. It keeps the BobLib default."
)
_NO_CLUTCH_FIELD = (
    "The BobLib ClutchLSD law has no field for this input. Recalibrate the differential. No value was invented."
)
DRIVELINE_UNBOUND: dict[str, str] = {
    "diff_T_capacity_max": _NO_CLUTCH_FIELD,
    "diff_clutchEffectiveRadius": _NO_CLUTCH_FIELD,
    "diff_w_transition": _NO_CLUTCH_FIELD,
    "diff_c_viscous": _NO_CLUTCH_FIELD,
    "halfshaftLeftJEquivalent": _NO_INERTIA_ALIAS,
    "halfshaftRightJEquivalent": _NO_INERTIA_ALIAS,
}

DIFFERENTIAL_ARCHITECTURE = "BobLib.Drivelines.Types.DifferentialArchitecture"
BRAKE_PLACEMENT = "BobLib.Brakes.Types.Placement"

VEHICLE_OMC_OPTIONS = (
    "--matchingAlgorithm=PFPlusExt --indexReductionMethod=dynamicStateSelection "
    "-d=initialization,NLSanalyticJacobian,disableStartCalc "
    "--maxSizeLinearTearing=5000 --generateDynamicJacobian=none --homotopyApproach=equidistantLocal"
)

FOUR_POST_OMC_OPTIONS = (
    "--matchingAlgorithm=PFPlusExt --indexReductionMethod=dynamicStateSelection "
    "-d=initialization,NLSanalyticJacobian --maxSizeLinearTearing=5000 --generateDynamicJacobian=none"
)

VEHICLE_VARIABLE_FILTER = (
    "time|terminationStatus|frSteerCmd|accX|accY|handwheelAngle|steerExcess|handwheelTorque|Fz_.*|"
    "leftSteerAngle|rightSteerAngle|roll|sideslip|velX|velY|yawVel|steadyState.*|linearity.*|"
    "minTireNormalLoad|chassis.(front|rear)(Left|Right)SpringLength|chassis.damper(CompressionVelocity|Force).*"
)

TARGET_SIGNATURE_KINDS: dict[str, tuple[str, ...]] = {
    "vehicle": ("vehicle_record", "vehicle_template", "vehicle_entrypoint"),
    "four_post": ("vehicle_record", "four_post_template", "four_post_entrypoint"),
}


def generate_modelica_stack(vehicle_path: str | Path, *, root: str | Path | None = None) -> ModelicaGenerationResult:
    return write_modelica_plan(plan_modelica_stack(vehicle_path, root=root))


def write_modelica_plan(
    plan: ModelicaStackPlan, *, boblib_root: str | Path | None = None
) -> ModelicaGenerationResult:
    """Write a planned Modelica stack into its BobLib package or into a copy of it.

    Parameters
    ----------
    plan : ModelicaStackPlan
        Plan from `plan_modelica_stack`.
    boblib_root : str | Path | None
        BobLib package directory that receives the files. ``None`` writes into
        ``plan.boblib_root``. Another directory, such as a staged copy of BobLib
        for an FMU export, gets every file at the same path relative to the
        package root, and ``plan.boblib_root`` stays unchanged.

    Returns
    -------
    ModelicaGenerationResult
        ``plan.result``. Its paths name ``plan.boblib_root``, not ``boblib_root``.
    """
    if plan.initialization_error:
        raise ValueError(plan.initialization_error)
    planned = [path for path, _ in plan.contents] + [path for path, _ in plan.result.package_orders]
    _require_inside_boblib_root(plan.boblib_root, planned)
    target = plan.boblib_root if boblib_root is None else Path(boblib_root)
    if not (target / "package.mo").is_file():
        raise BobLibRootError(
            f"{target} has no package.mo, so it is not a BobLib package. No Modelica files were written."
        )
    source = plan.boblib_root.resolve()

    def relocated(path: Path) -> Path:
        return target / path.resolve().relative_to(source)

    _require_inside_boblib_root(target, [relocated(path) for path in planned])
    for path, text in plan.contents:
        _write_text(relocated(path), text)
    for path, entry in plan.result.package_orders:
        _ensure_package_order_entry(relocated(path), entry)
    return plan.result


@dataclass(frozen=True)
class StagedBobLib:
    result: ModelicaGenerationResult
    package: Path
    changed: bool


def stage_modelica_stack(
    vehicle_path: str | Path, stage_dir: str | Path, *, root: str | Path | None = None, settle: bool = False
) -> StagedBobLib:
    """Copy BobLib to ``stage_dir`` and write a vehicle's Modelica stack into the copy.

    This is how a vehicle from outside the checkout reaches a Modelica build: the
    BobLib submodule stays exactly as pinned, and ``BOBSIM_BOBLIB`` points the
    build scripts at the copy instead.

    Parameters
    ----------
    vehicle_path : str | Path
        Vehicle YAML. ``paths.boblib`` must still name the pinned package, as
        for `plan_modelica_stack`.
    stage_dir : str | Path
        Directory that becomes the staged ``BobLib`` package. It must not be
        inside the pinned package.
    root : str | Path | None
        BobSim checkout that relative paths in the vehicle resolve against.
    settle : bool
        Start from the uncalibrated suspension in this copy only.

    Returns
    -------
    StagedBobLib
        The generation result, the staged package path, and whether any staged
        file changed. Unchanged files keep their timestamps, so ``make`` only
        rebuilds an executable whose inputs really changed.
    """
    plan = _plan_modelica_stack(vehicle_path, root=root, settle=settle)
    if plan.initialization_error:
        raise ValueError(plan.initialization_error)
    stage = Path(stage_dir).resolve()
    source = plan.boblib_root.resolve()
    if stage == source or stage.is_relative_to(source) or source.is_relative_to(stage):
        raise BobLibRootError(
            f"Refusing to stage BobLib at {stage}. It overlaps the pinned package {source}. "
            "No Modelica files were written."
        )
    _check_stage_destination(Path(stage_dir), stage)
    stage.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=stage.parent, prefix=f".{stage.name}-") as scratch_root:
        scratch = Path(scratch_root) / "BobLib"
        shutil.copytree(source, scratch, ignore=shutil.ignore_patterns(".git"))
        result = write_modelica_plan(plan, boblib_root=scratch)
        # Keep the ownership marker outside the Modelica package so its
        # source fingerprint stays identical to an in-place generation.
        marker = stage.with_name(stage.name + ".bobsim-stage")
        if not marker.exists():
            marker.write_text("BobSim stage 1\n", encoding="ascii")
        changed = _sync_tree(scratch, stage)
    return StagedBobLib(result=result, package=stage, changed=changed)


def _check_stage_destination(requested: Path, stage: Path) -> None:
    """Only mirror files into a new folder or an existing BobSim stage."""
    marker = stage.with_name(stage.name + ".bobsim-stage")
    stamp = stage.with_name(stage.name + ".stamp")
    message = f"Choose a new, empty directory for --stage. Refusing to replace files at {stage}."
    if requested.is_symlink() or marker.is_symlink() or stamp.is_symlink():
        raise BobLibRootError(message)
    if stage.exists() and not stage.is_dir():
        raise BobLibRootError(message)
    owned = marker.is_file() and marker.read_bytes() == b"BobSim stage 1\n"
    if marker.exists() and not owned:
        raise BobLibRootError(message)
    if stage.is_dir() and any(p.is_symlink() for p in stage.rglob("*")):
        raise BobLibRootError(message)
    if owned or (not stamp.exists() and (not stage.exists() or not any(stage.iterdir()))):
        return
    # Older CLI stages have a vehicle stamp and a matching generated template.
    entry = stage / "Experiments/Standards/VehicleSim.mo"
    if stamp.is_file() and entry.is_file():
        name = stamp.read_bytes().strip()
        if name and b"extends BobSimTemplates.VehicleSim_" + name + b"(" in entry.read_bytes():
            return
    raise BobLibRootError(message)


def _sync_tree(source: Path, target: Path) -> bool:
    """Make ``target`` hold exactly the files of ``source``, rewriting only what differs."""
    target.mkdir(parents=True, exist_ok=True)
    wanted = {path.relative_to(source) for path in source.rglob("*") if path.is_file()}
    changed = False
    for relative in sorted(wanted):
        data = (source / relative).read_bytes()
        destination = target / relative
        if destination.is_file() and destination.read_bytes() == data:
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        changed = True
    for path in sorted(target.rglob("*"), reverse=True):
        relative = path.relative_to(target)
        if path.is_file() or path.is_symlink():
            if relative not in wanted:
                path.unlink()
                changed = True
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    return changed


def plan_modelica_stack(vehicle_path: str | Path, *, root: str | Path | None = None) -> ModelicaStackPlan:
    return _plan_modelica_stack(vehicle_path, root=root, settle=False)


def _plan_modelica_stack(vehicle_path: str | Path, *, root: str | Path | None, settle: bool) -> ModelicaStackPlan:
    repo_root = Path(root).resolve() if root is not None else Path(vehicle_path).resolve().parent
    source_path = Path(vehicle_path)
    if not source_path.is_absolute():
        source_path = repo_root / source_path
    source_path = source_path.resolve()
    data = load_yaml(source_path)
    if settle:
        if data.get("modelica_initialization", "preserve") not in {"preserve", "legacy"}:
            raise ValueError("modelica_initialization must be 'preserve' or 'legacy'")
        data = {**data, "modelica_initialization": "legacy"}

    vehicle = _mapping(data.get("vehicle"), "vehicle")
    vehicle_name = _modelica_identifier(str(vehicle.get("name") or source_path.stem))
    record_name = f"{vehicle_name}Record"
    vehicle_template_name = f"VehicleSim_{vehicle_name}"
    four_post_template_name = f"FourPostSim_{vehicle_name}"

    architecture = _mapping(data.get("architecture"), "architecture")
    front_arch = _architecture(str(architecture.get("front", "direct")), "architecture.front")
    rear_arch = _architecture(str(architecture.get("rear", "direct")), "architecture.rear")
    front_brake_bias = _front_brake_bias(data)
    boblib_root = _boblib_root(data, repo_root)
    _require_boblib_package_root(boblib_root, repo_root)
    tire_root = _tire_root(data, repo_root)

    template_dir = boblib_root / TEMPLATE_PACKAGE_DIR
    template_package = f"BobLib.Experiments.Standards.{TEMPLATE_PACKAGE}"
    record_path = boblib_root / "Records/VehicleDefn" / f"{record_name}.mo"
    vehicle_template_path = template_dir / f"{vehicle_template_name}.mo"
    four_post_template_path = template_dir / f"{four_post_template_name}.mo"
    template_package_path = template_dir / "package.mo"
    vehicle_entry_path = boblib_root / "Experiments/Standards/VehicleSim.mo"
    four_post_entry_path = boblib_root / "Experiments/Standards/FourPostSim.mo"

    record_order = boblib_root / "Records/VehicleDefn/package.order"
    template_order = template_dir / "package.order"
    standards_order = boblib_root / "Experiments/Standards/package.order"

    files = (
        GeneratedModelicaFile(
            kind="vehicle_record",
            path=record_path,
            class_name=record_name,
            package="BobLib.Records.VehicleDefn",
        ),
        GeneratedModelicaFile(
            kind="vehicle_template",
            path=vehicle_template_path,
            class_name=vehicle_template_name,
            package=template_package,
        ),
        GeneratedModelicaFile(
            kind="four_post_template",
            path=four_post_template_path,
            class_name=four_post_template_name,
            package=template_package,
        ),
        GeneratedModelicaFile(
            kind="vehicle_entrypoint",
            path=vehicle_entry_path,
            class_name="VehicleSim",
            package="BobLib.Experiments.Standards",
        ),
        GeneratedModelicaFile(
            kind="four_post_entrypoint",
            path=four_post_entry_path,
            class_name="FourPostSim",
            package="BobLib.Experiments.Standards",
        ),
    )
    result = ModelicaGenerationResult(
        vehicle_name=vehicle_name,
        record_name=record_name,
        vehicle_template_name=vehicle_template_name,
        four_post_template_name=four_post_template_name,
        files=files,
        package_orders=(
            (record_order, record_name),
            (template_order, vehicle_template_name),
            (template_order, four_post_template_name),
            (standards_order, TEMPLATE_PACKAGE),
        ),
    )
    driveline = _driveline_mapping(data)
    record_text = _vehicle_record_text(data, tire_root, vehicle_name, record_name, front_arch, rear_arch, driveline)
    initialization_error = None
    try:
        initialization = _preserved_initialization(record_path, record_text, vehicle_entry_path, record_name, data)
    except ValueError as exc:
        initialization = None
        initialization_error = str(exc)
    contents = (
        (record_path, record_text),
        (template_package_path, _template_package_text()),
        (
            vehicle_template_path,
            _vehicle_template_text(
                vehicle_template_name, record_name, front_arch, rear_arch, front_brake_bias,
                driveline.differential_architecture, gear_schedule(data),
            ),
        ),
        (
            four_post_template_path,
            _four_post_template_text(four_post_template_name, record_name, front_arch, rear_arch),
        ),
        (vehicle_entry_path, _vehicle_entry_text(vehicle_template_name, initialization)),
        (four_post_entry_path, _four_post_entry_text(four_post_template_name)),
    )
    return ModelicaStackPlan(
        result=result,
        contents=contents,
        boblib_root=boblib_root,
        initialization_error=initialization_error,
        front_brake_bias=front_brake_bias,
        unbound=driveline.unbound,
    )



def _record_parameters(text: str) -> dict[str, str]:
    """Extract parameter statements, including tables with embedded semicolons."""
    result = {}
    for match in re.finditer(r"\bparameter\s+[\w.]+\s+(\w+)\s*", text):
        depth = 0
        for end in range(match.end(), len(text)):
            char = text[end]
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
            elif char == ";" and depth == 0:
                result[match[1]] = text[match.start():end + 1]
                break
    return result


def _canonical_parameter(text: str) -> str:
    # The pinned record uses numeric products for rim dimensions; the generator
    # emits their evaluated values. No Modelica expressions are executed here.
    number = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    product = rf"(?<![\w.])({number})\s*\*\s*({number})(?![\w.])"
    while re.search(product, text):
        text = re.sub(product, lambda m: format(float(m[1]) * float(m[2]), ".12g"), text)
    text = re.sub(rf"(?<![\w.]){number}(?![\w.])", lambda m: format(float(m[0]), ".12g"), text)
    # Descriptions do not change the physics.
    text = re.sub(r'"(?:[^"\\]|\\.)*"\s*;\s*$', ";", text)
    return re.sub(r"\s+", "", text)


def _entry_record_name(entry: str) -> str | None:
    """Name the vehicle record that an existing VehicleSim entry point simulates."""
    template = re.search(rf"\bextends\s+{TEMPLATE_PACKAGE}\.VehicleSim_(\w+)", entry)
    if template:
        return f"{template[1]}Record"
    redeclared = re.search(r"\bredeclare\s+record\s+VehicleRecord\s*=\s*BobLib\.Records\.VehicleDefn\.(\w+)", entry)
    if redeclared:
        return redeclared[1]
    if re.search(r"\bextends\s+(?:BobLib\.Experiments\.Standards\.)?BaseClasses\.PartialVehicleSim\b", entry):
        return BOBLIB_DEFAULT_VEHICLE_RECORD
    return None


def _preserved_initialization(
    record_path: Path, generated: str, entry_path: Path, record_name: str, data: Mapping[str, Any]
) -> str | None:
    """Retain the active VehicleSim pose only when it was solved for this exact physical record.

    BobLib keeps the pose in VehicleSim.pInitialization, beside the record it was
    solved for. Never transplant a solved pose onto a changed car. An explicit
    legacy mode permits the BobLib settling initialization for a new study instead.
    """
    mode = data.get("modelica_initialization", "preserve")
    if mode not in {"preserve", "legacy"}:
        raise ValueError("modelica_initialization must be 'preserve' or 'legacy'")
    if mode == "legacy" or not entry_path.is_file():
        return None
    entry = entry_path.read_text(encoding="utf-8")
    initialization = _record_parameters(entry).get("pInitialization")
    if initialization is None:
        return None
    if gear_schedule(data):
        raise ValueError("The stored QSS pose uses the fixed transmission. "
                         "Set modelica_initialization: legacy for scheduled gearing.")
    solved_for = _entry_record_name(entry)
    if solved_for != record_name or not record_path.is_file():
        raise ValueError(
            f"The active VehicleSim uses a calibrated QSS pose solved for {solved_for or 'an unknown record'}, "
            f"not {record_name}. Recalibrate this vehicle or explicitly set "
            "modelica_initialization: legacy before replacing it. No Modelica files were written."
        )
    existing = _record_parameters(record_path.read_text(encoding="utf-8"))
    expected = _record_parameters(generated)
    def calibrated_parameter(key: str, value: str) -> str:
        # Runtime damper curves do not change a steady pose: shaft velocity is zero.
        # Keep comparing every other axle parameter, including springs and geometry.
        if key == "chassis":
            value = re.sub(r"\bdamperTable\s*=\s*\[[^\]]+\]", "damperTable = []", value)
        return _canonical_parameter(value)

    if {key: calibrated_parameter(key, value) for key, value in existing.items()} != {
        key: calibrated_parameter(key, value) for key, value in expected.items()
    }:
        raise ValueError(
            "This vehicle differs from the record with a solved QSS initialization. "
            "Recalibrate the BobLib record for this setup, or explicitly set "
            "modelica_initialization: legacy to use the uncalibrated settling start. "
            "No Modelica files were written."
        )
    return "  " + initialization

def modelica_generation_payload(result: ModelicaGenerationResult, repo_root: str | Path) -> dict[str, Any]:
    root = Path(repo_root).resolve()
    return {
        "vehicle_name": result.vehicle_name,
        "record": {
            "name": result.record_name,
            "path": _display_path(result.files[0].path, root),
        },
        "vehicle_template": result.vehicle_template_name,
        "four_post_template": result.four_post_template_name,
        "files": [
            {
                "kind": item.kind,
                "name": item.class_name,
                "package": item.package,
                "path": _display_path(item.path, root),
            }
            for item in result.files
        ],
        "package_orders": list(dict.fromkeys(_display_path(path, root) for path, _ in result.package_orders)),
    }


def modelica_stack_status_payload(vehicle_path: str | Path, repo_root: str | Path) -> dict[str, Any]:
    root = Path(repo_root).resolve()
    plan = plan_modelica_stack(vehicle_path, root=root)
    expected_contents = dict(plan.contents)
    files = [_file_status_payload(item, expected_contents.get(item.path), root) for item in plan.result.files]
    package_orders = tuple(
        _package_order_status_payload(path, entry, root) for path, entry in plan.result.package_orders
    )
    files_current = all(item["current"] for item in files)
    orders_current = all(item["contains_entry"] for item in package_orders)
    written = files_current and orders_current and not plan.initialization_error
    any_written = any(item["exists"] for item in files)
    state = "written" if written else "stale" if any_written else "missing"
    latest_modified = max((float(item["modified"] or 0.0) for item in files), default=0.0)
    return {
        "initialization_error": plan.initialization_error,
        "state": state,
        "written_to_boblib": written,
        "vehicle_name": plan.result.vehicle_name,
        "record": plan.result.record_name,
        "vehicle_template": plan.result.vehicle_template_name,
        "four_post_template": plan.result.four_post_template_name,
        "latest_modified": latest_modified or None,
        "signatures": _modelica_stack_signatures(plan),
        "front_brake_bias": {
            "value": plan.front_brake_bias,
            "source": "boblib_default" if plan.front_brake_bias is None else "brake.front_bias",
            "note": FRONT_BRAKE_BIAS_UNSET_NOTE if plan.front_brake_bias is None else None,
        },
        "brake_placement": {
            "front": FRONT_BRAKE_PLACEMENT,
            "rear": REAR_BRAKE_PLACEMENT,
            "source": "boblib_default",
            "note": BRAKE_PLACEMENT_NOTE,
        },
        "unbound_inputs": [{"path": item.path, "reason": item.reason} for item in plan.unbound],
        "warnings": [item["warning"] for item in files if item["warning"]],
        "files": files,
        "package_orders": list(package_orders),
    }


def _modelica_stack_signatures(plan: ModelicaStackPlan) -> dict[str, dict[str, Any]]:
    contents_by_path = dict(plan.contents)
    signatures: dict[str, dict[str, Any]] = {}
    for target, kinds in TARGET_SIGNATURE_KINDS.items():
        digest = hashlib.sha256()
        digest.update(b"bobsim-modelica-stack-signature-v1\n")
        digest.update(f"target:{target}\n".encode("utf-8"))
        included: list[dict[str, str]] = []
        for item in plan.result.files:
            if item.kind not in kinds:
                continue
            text = contents_by_path.get(item.path, "")
            rel_path = item.path.as_posix()
            digest.update(f"kind:{item.kind}\n".encode("utf-8"))
            digest.update(f"package:{item.package}\n".encode("utf-8"))
            digest.update(f"class:{item.class_name}\n".encode("utf-8"))
            digest.update(f"path:{rel_path}\n".encode("utf-8"))
            digest.update(text.encode("utf-8"))
            digest.update(b"\n")
            included.append(
                {
                    "kind": item.kind,
                    "name": item.class_name,
                    "package": item.package,
                }
            )
        signatures[target] = {
            "generated": digest.hexdigest(),
            "kinds": list(kinds),
            "files": included,
        }
    return signatures


def _file_status_payload(item: GeneratedModelicaFile, expected: str | None, repo_root: Path) -> dict[str, Any]:
    exists = item.path.is_file()
    current = False
    modified: float | None = None
    size: int | None = None
    warning: str | None = None
    if exists:
        stat = item.path.stat()
        modified = stat.st_mtime
        size = stat.st_size
        actual = item.path.read_text(encoding="utf-8", errors="replace")
        current = expected is None or actual == expected
        if not current and expected is not None and item.kind == "vehicle_record":
            # These values are fallbacks for standalone BobLib. Standard studies
            # resolve the active damper settings into a runtime file instead.
            def without_dampers(source: str) -> str:
                source = re.sub(r"damperTable\s*=\s*\[[^\]]+\]", "damperTable = []", source)
                return re.sub(r"^\s*// (front|rear) damper:.*\n", "", source, flags=re.MULTILINE)

            current = without_dampers(actual) == without_dampers(expected)
            table_pattern = r"\bdamperTable\s*=\s*\[[^\]]+\]"
            actual_tables = [_canonical_parameter(table) for table in re.findall(table_pattern, actual)]
            expected_tables = [_canonical_parameter(table) for table in re.findall(table_pattern, expected)]
            if current and actual_tables != expected_tables:
                warning = (
                    "Embedded damper tables differ from the saved vehicle settings. "
                    "BobSim VehicleSim studies load the saved curves at startup; "
                    "runs without runtime tables still use the older embedded curves."
                )
    return {
        "kind": item.kind,
        "name": item.class_name,
        "package": item.package,
        "path": _display_path(item.path, repo_root),
        "exists": exists,
        "current": current,
        "warning": warning,
        "modified": modified,
        "size": size,
    }


def _package_order_status_payload(path: Path, entry: str, repo_root: Path) -> dict[str, Any]:
    exists = path.is_file()
    lines = path.read_text(encoding="utf-8").splitlines() if exists else []
    return {
        "path": _display_path(path, repo_root),
        "entry": entry,
        "exists": exists,
        "contains_entry": entry in lines,
    }


def _vehicle_record_text(
    data: Mapping[str, Any],
    tire_root: Path,
    vehicle_name: str,
    record_name: str,
    front_arch: ArchitectureSpec,
    rear_arch: ArchitectureSpec,
    driveline: DrivelineMapping,
) -> str:
    axles = []
    for side_name, arch in (("front", front_arch), ("rear", rear_arch)):
        side = _mapping(data.get(side_name), side_name)
        assignments = _axle_record_assignments(data, tire_root, side_name, side, arch)
        axles.append((f"{side_name}Axle", ModelicaCall("", assignments)))
    sections: list[str] = [
        "within BobLib.Records.VehicleDefn;",
        "",
        f"record {record_name}",
        "",
        "  import BobLib.Records.VehicleRecord.Aero;",
        "  import BobLib.Records.VehicleRecord.Controllers;",
        "  import BobLib.Records.VehicleRecord.Drivelines;",
        "  import BobLib.Records.VehicleRecord.ElectricDrives;",
        "  import BobLib.Records.VehicleRecord.EnergyStorage;",
        "  import BobLib.Records.VehicleRecord.PowerElectronics;",
        "",
        "  record ChassisRecord = BobLib.Records.VehicleRecord.Chassis.ChassisRecord(",
        f"    redeclare record FrontAxleRecord = {front_arch.record_type},",
        f"    redeclare record RearAxleRecord = {rear_arch.record_type});",
        "",
        _format_parameter(
            "ChassisRecord",
            "chassis",
            (*axles, ("frame", ModelicaCall("", _frame_assignments(data)))),
            "Sprung frame, front axle and rear axle calibration",
        ),
        "",
    ]
    for side_name in ("front", "rear"):
        shock = data[side_name]["actuation"]["shock"]
        if "damper" in shock:
            curve = resolve_damper_curve(shock)
            sections.append(f"  // {side_name} damper: " + json.dumps(curve.provenance, sort_keys=True))
    sections.extend(_powertrain_sections(data, driveline))
    sections.append(_aero_section(data))
    sections.extend(
        (
            "",
            "  annotation(",
            '    Documentation(info = "<html>',
            "<p>",
            f"Record <code>{record_name}</code> is generated from <code>vehicle.yml</code> "
            f"for <code>{vehicle_name}</code>.",
            "</p>",
            "<p>",
            "It binds axle geometry, wheel and tire records, mass properties, aero maps, "
            "and BobLib powertrain subsystem records.",
            "</p>",
            '</html>"));',
            f"end {record_name};",
            "",
        )
    )
    return "\n".join(sections)


def _axle_record_assignments(
    vehicle_data: Mapping[str, Any],
    tire_root: Path,
    side_name: str,
    side: Mapping[str, Any],
    arch: ArchitectureSpec,
) -> tuple[tuple[str, Any], ...]:
    tire_path = tire_root / f"{tire_template_name(vehicle_data, side)}.tir"
    if not tire_path.is_file():
        raise FileNotFoundError(f"Missing tire template for {side_name}: {tire_path}")
    tire_values = parse_tir(tire_path)
    aero = _mapping(vehicle_data.get("aero"), "aero")
    ride_height_key = "front_left_ride_height_ref_m" if side_name == "front" else "rear_left_ride_height_ref_m"
    assignments: list[tuple[str, Any]] = [
        ("rideHeightReference", _required_vector(aero, ride_height_key, "aero")),
        ("actuation", ModelicaCall("", _axle_assignments(side_name, side, arch))),
    ]
    if arch.has_stabar:
        assignments.append(("stabilizer", ModelicaCall("", _stabar_assignments(side_name, side))))
    wheel = (
        ("geometry", ModelicaCall("", _wheel_assignments(side_name, side))),
        ("rotation", ModelicaCall("", _tire_y_assignments(side_name, side))),
        ("vertical", ModelicaCall("", _tire_z_assignments(side_name, side))),
    )
    radius = f"chassis.{side_name}Axle.tire.wheel.geometry.R0"
    assignments.extend(
        (
            (
                "tire",
                ModelicaCall(
                    "",
                    (
                        ("wheel", ModelicaCall("", wheel)),
                        ("force", ModelicaCall("", _tire_model_assignments(tire_values, radius, tire_path))),
                    ),
                ),
            ),
            ("steering", ModelicaCall("", _rack_assignments(side_name, side))),
            ("geometry", ModelicaCall("", _wishbone_assignments(side_name, side))),
            ("masses", ModelicaCall("", _axle_mass_assignments(side_name, side))),
        )
    )
    return tuple(assignments)


def _axle_assignments(side_name: str, side: Mapping[str, Any], arch: ArchitectureSpec) -> tuple[tuple[str, Any], ...]:
    actuation_path = f"{side_name}.actuation"
    shock_path = f"{actuation_path}.shock"
    bellcrank_path = f"{actuation_path}.bellcrank"
    pickups_path = f"{bellcrank_path}.pickups_m"
    actuation = _mapping(side.get("actuation"), actuation_path)
    shock = _mapping(actuation.get("shock"), shock_path)
    assignments: list[tuple[str, Any]] = []
    if arch.has_bellcrank:
        bellcrank = _mapping(actuation.get("bellcrank"), bellcrank_path)
        pickups = _mapping(bellcrank.get("pickups_m"), pickups_path)
        pickup_order = _pickup_order(
            pickups,
            _required_vector(bellcrank, "pivot_m", bellcrank_path),
            _required_vector(bellcrank, "axis", bellcrank_path),
            pickups_path,
        )
        assignments.extend(
            (
                ("bellcrankPivot", _required_vector(bellcrank, "pivot_m", bellcrank_path)),
                ("bellcrankPivotAxis", _required_vector(bellcrank, "axis", bellcrank_path)),
                ("bellcrankRodPickup", _required_vector(pickups, "rod", pickups_path)),
                ("bellcrankShockPickup", _required_vector(pickups, "shock", pickups_path)),
            )
        )
        if arch.has_stabar:
            assignments.append(
                ("bellcrankStabarPickup", _required_vector(pickups, "stabar", pickups_path))
            )
        assignments.extend((("rodPickup", pickup_order["rod"]), ("shockPickup", pickup_order["shock"])))
        if arch.has_stabar:
            assignments.append(("stabarPickup", pickup_order["stabar"]))
    spring_path = f"{shock_path}.spring_table"
    spring_table = _required_table(_mapping(shock.get("spring_table"), spring_path), "table", spring_path)
    damper_table = resolve_damper_curve(shock).table
    assignments.extend(
        (
            ("rodToLower", str(actuation.get("rod_to", "lower")).lower() == "lower"),
            ("rodMount", _required_vector(actuation, "rod_mount_m", actuation_path)),
            ("shockMount", _required_vector(shock, "mount_m", shock_path)),
            ("springTable", SemicolonMatrix(spring_table)),
            ("springFreeLength", _required_number(shock, "free_length_m", shock_path)),
            ("damperTable", SemicolonMatrix(damper_table)),
        )
    )
    return tuple(assignments)


def _stabar_assignments(side_name: str, side: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    actuation_path = f"{side_name}.actuation"
    stabar_path = f"{actuation_path}.stabar"
    stabar = _mapping(_mapping(side.get("actuation"), actuation_path).get("stabar"), stabar_path)
    return (
        ("leftArmEnd", _required_vector(stabar, "arm_end_m", f"{side_name}.actuation.stabar")),
        ("leftBarEnd", _required_vector(stabar, "bar_end_m", f"{side_name}.actuation.stabar")),
        ("barRate", _required_number(stabar, "rate_n_m_per_rad", f"{side_name}.actuation.stabar")),
    )


def _wheel_assignments(side_name: str, side: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    wheel = _mapping(side.get("wheel"), f"{side_name}.wheel")
    radius = _required_number(wheel, "radius_m", f"{side_name}.wheel")
    rim_radius = radius * _number(wheel.get("rim_radius_ratio", 0.625), f"{side_name}.wheel.rim_radius_ratio")
    rim_width = rim_radius * _number(wheel.get("rim_width_ratio", 1.4), f"{side_name}.wheel.rim_width_ratio")
    return (
        ("R0", radius),
        ("rimR0", rim_radius),
        ("rimWidth", rim_width),
        ("staticAlpha", _number(wheel.get("toe_deg", 0), f"{side_name}.wheel.toe_deg")),
        ("staticGamma", _number(wheel.get("camber_deg", 0), f"{side_name}.wheel.camber_deg")),
    )


def _rack_assignments(side_name: str, side: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    steering = _mapping(side.get("steering"), f"{side_name}.steering")
    return (
        ("leftPickup", _required_vector(steering, "rack_pickup_m", f"{side_name}.steering")),
        ("cFactor", _required_number(steering, "rack_travel_per_rev_m", f"{side_name}.steering")),
    )


def _wishbone_assignments(side_name: str, side: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    suspension = _mapping(side.get("suspension"), f"{side_name}.suspension")
    return (
        ("upperFore_i", _required_vector(suspension, "upper_fore_i_m", f"{side_name}.suspension")),
        ("upperAft_i", _required_vector(suspension, "upper_aft_i_m", f"{side_name}.suspension")),
        ("lowerFore_i", _required_vector(suspension, "lower_fore_i_m", f"{side_name}.suspension")),
        ("lowerAft_i", _required_vector(suspension, "lower_aft_i_m", f"{side_name}.suspension")),
        ("upper_o", _required_vector(suspension, "upper_o_m", f"{side_name}.suspension")),
        ("lower_o", _required_vector(suspension, "lower_o_m", f"{side_name}.suspension")),
        ("tie_o", _required_vector(suspension, "tie_o_m", f"{side_name}.suspension")),
        ("wheelCenter", _required_vector(suspension, "wheel_center_m", f"{side_name}.suspension")),
    )


def _axle_mass_assignments(side_name: str, side: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    masses = _mapping(side.get("masses"), f"{side_name}.masses")
    return (
        ("unsprungMass", _mass_record(masses, "unsprung", f"{side_name}.masses")),
        ("ucaMass", _mass_record(masses, "upper_control_arm", f"{side_name}.masses")),
        ("lcaMass", _mass_record(masses, "lower_control_arm", f"{side_name}.masses")),
        ("tieMass", _mass_record(masses, "tie_rod", f"{side_name}.masses")),
    )


def _tire_y_assignments(side_name: str, side: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    tire = _mapping(side.get("tire"), f"{side_name}.tire")
    return (("wheelJ", _required_number(tire, "wheel_inertia_kg_m2", f"{side_name}.tire")),)


def _tire_z_assignments(side_name: str, side: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    tire = _mapping(side.get("tire"), f"{side_name}.tire")
    return (
        ("wheelC", _required_number(tire, "vertical_stiffness_n_per_m", f"{side_name}.tire")),
        ("wheelD", _required_number(tire, "vertical_damping_n_s_per_m", f"{side_name}.tire")),
    )


def _tire_model_assignments(
    tire_values: Mapping[str, float | str],
    wheel_radius_expression: str,
    tire_path: Path,
) -> tuple[tuple[str, Any], ...]:
    assignments: list[tuple[str, Any]] = []
    for name, keys in TIRE_RECORDS:
        values: list[tuple[str, Any]] = []
        for key in keys:
            if key == "UNLOADED_RADIUS":
                values.append((key, ModelicaExpression(wheel_radius_expression)))
            else:
                tir_key = TIR_KEY_ALIASES.get(key, key)
                values.append((key, _tir_number(tire_values, tir_key, tire_path, key)))
        assignments.append((name, ModelicaCall("", tuple(values))))
    return tuple(assignments)


def _powertrain_sections(data: Mapping[str, Any], driveline: DrivelineMapping) -> list[str]:
    powertrain = data.get("powertrain")
    powertrain = powertrain if isinstance(powertrain, Mapping) else {}
    sections: list[str] = []
    motor_curve(powertrain.get("pMotor", {}))
    for key, record_type, name, description in POWERTRAIN_RECORDS:
        values = powertrain.get(key, {})
        assignments = [(str(field), value) for field, value in values.items()] if isinstance(values, Mapping) else []
        if name == "controller":
            if any(field == "finalDriveRatio" for field, _ in assignments):
                raise ValueError(
                    "powertrain.pVCU.finalDriveRatio cannot be set. BobLib derives controller.finalDriveRatio "
                    f"from {CONTROLLER_FINAL_DRIVE_RATIO}. Set powertrain.pDriveline.finalDriveRatio instead."
                )
            assignments.insert(0, ("finalDriveRatio", ModelicaExpression(CONTROLLER_FINAL_DRIVE_RATIO)))
        sections.extend((_format_parameter(record_type, name, assignments, description), ""))
    sections.extend(
        (
            _format_parameter(
                "BobLib.Records.VehicleRecord.Transmissions.FixedRatioRecord",
                "transmission",
                driveline.transmission,
                "Transmission ratio and efficiency calibration",
            ),
            "",
            _format_parameter(
                "BobLib.Records.VehicleRecord.Brakes.BrakeRecord",
                "brakes",
                tuple((field, ModelicaExpression(link)) for field, link in BRAKE_RECORD_LINKS),
                "Friction brake torque and actuation calibration",
            ),
            "",
            _format_parameter(
                "Drivelines.RearFinalDriveDifferentialRecord",
                "driveline",
                driveline.driveline,
                "Differential and halfshaft calibration",
            ),
            "",
        )
    )
    return sections


@dataclass(frozen=True)
class DrivelineMapping:
    transmission: tuple[tuple[str, Any], ...]
    driveline: tuple[tuple[str, Any], ...]
    differential_architecture: str | None
    unbound: tuple[UnboundInput, ...]


def _driveline_mapping(data: Mapping[str, Any]) -> DrivelineMapping:
    """Map the old flat pDriveline fields onto the BobLib transmission and driveline records."""
    powertrain = data.get("powertrain")
    raw = powertrain.get("pDriveline", {}) if isinstance(powertrain, Mapping) else {}
    values = _mapping(raw or {}, "powertrain.pDriveline")
    unknown = sorted(str(key) for key in values if key not in DRIVELINE_FIELD_MAP and key not in DRIVELINE_UNBOUND)
    if unknown:
        raise ValueError(
            f"powertrain.pDriveline has fields with no BobLib mapping: {', '.join(unknown)}. "
            "Remove them or add a mapping. No Modelica files were written."
        )
    bound: dict[str, Any] = {}
    unbound: list[UnboundInput] = []
    for key, value in values.items():
        if key in DRIVELINE_UNBOUND:
            unbound.append(UnboundInput(f"powertrain.pDriveline.{key}", DRIVELINE_UNBOUND[key]))
            continue
        target = DRIVELINE_FIELD_MAP[key]
        if target in bound and _number(bound[target], target) != _number(value, f"powertrain.pDriveline.{key}"):
            raise ValueError(
                f"powertrain.pDriveline sets different left and right values for {target}. BobLib uses one "
                "record for both halfshafts. Use a custom driveline for independent calibration. "
                "No Modelica files were written."
            )
        bound[target] = value

    architecture = None
    if "differentialArchitecture" in bound:
        lsd = bound.pop("differentialArchitecture")
        if not isinstance(lsd, bool):
            raise TypeError("Expected powertrain.pDriveline.diff_use_lsd to be true or false")
        architecture = "ClutchLSD" if lsd else "Open"

    transmission: tuple[tuple[str, Any], ...] = ()
    if "transmission.gearRatio" in bound:
        transmission = (("gearRatio", bound.pop("transmission.gearRatio")),)
    nested: dict[str, list[tuple[str, Any]]] = {"differential": [], "halfshaft": []}
    driveline: list[tuple[str, Any]] = []
    for target, value in bound.items():
        parts = target.split(".")[1:]
        if len(parts) == 1:
            driveline.append((parts[0], value))
        else:
            nested[parts[0]].append((parts[1], value))
    driveline.extend((name, ModelicaCall("", tuple(items))) for name, items in nested.items() if items)
    return DrivelineMapping(transmission, tuple(driveline), architecture, tuple(unbound))


def _frame_assignments(data: Mapping[str, Any]) -> tuple[tuple[str, Any], ...]:
    sprung = _mapping(data.get("sprung_mass"), "sprung_mass")
    driver = _mapping(data.get("driver_mass"), "driver_mass")
    body = _mapping(data.get("body"), "body")
    return (
        ("baseMass", ModelicaCall("", _mass_record_assignments(sprung, "sprung_mass"))),
        ("driverMass", ModelicaCall("", _mass_record_assignments(driver, "driver_mass"))),
        ("torsionalStiffness", _required_number(body, "torsional_stiff_n_m_per_rad", "body")),
    )


def _aero_section(data: Mapping[str, Any]) -> str:
    aero = _mapping(data.get("aero"), "aero")
    assignments = (
        ("referenceSpeed", _required_number(aero, "reference_speed_m_per_s", "aero")),
        ("aeroRef", _required_vector(aero, "aero_ref_m", "aero")),
        ("frontRideHeightGrid", _required_vector(aero, "front_ride_height_grid_m", "aero")),
        ("rearRideHeightGrid", _required_vector(aero, "rear_ride_height_grid_m", "aero")),
        ("dragTable", _required_table(aero, "drag_table_n", "aero")),
        ("downforceTable", _required_table(aero, "downforce_table_n", "aero")),
        ("mxTable", _required_table(aero, "mx_table_nm", "aero")),
        ("myTable", _required_table(aero, "my_table_nm", "aero")),
        ("mzTable", _required_table(aero, "mz_table_nm", "aero")),
    )
    return _format_parameter(
        "Aero.CFDAeroMapRecord",
        "aero",
        assignments,
        "Aerodynamic force and moment maps and their load reference point",
    )


def _front_brake_bias(data: Mapping[str, Any]) -> float | None:
    brake = data.get("brake")
    raw = None if brake is None else _mapping(brake, "brake").get("front_bias")
    if raw is None:
        return None
    value = _number(raw, "brake.front_bias")
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"brake.front_bias must be between 0 and 1. The vehicle file has {raw!r}.")
    return value


def _mass_record(parent: Mapping[str, Any], key: str, path: str) -> ModelicaCall:
    mass = _mapping(parent.get(key), f"{path}.{key}")
    return ModelicaCall("", _mass_record_assignments(mass, f"{path}.{key}"))


def _mass_record_assignments(mass: Mapping[str, Any], path: str) -> tuple[tuple[str, Any], ...]:
    return (
        ("m", _required_number(mass, "mass_kg", path)),
        ("rCM", _required_vector(mass, "cg_m", path)),
        ("inertia", _required_table(mass, "inertia_kg_m2", path)),
    )


def _template_package_text() -> str:
    return "\n".join(
        (
            "within BobLib.Experiments.Standards;",
            "",
            f'package {TEMPLATE_PACKAGE} "VehicleSim and FourPostSim templates that BobSim generates from vehicle.yml"',
            "",
            "  extends Modelica.Icons.Package;",
            "",
            f"end {TEMPLATE_PACKAGE};",
            "",
        )
    )


def _vehicle_template_text(
    template_name: str,
    record_name: str,
    front_arch: ArchitectureSpec,
    rear_arch: ArchitectureSpec,
    front_brake_bias: float | None,
    differential_architecture: str | None,
    schedule: Mapping[str, Any] | None = None,
) -> str:
    record = f"BobLib.Records.VehicleDefn.{record_name}"
    chassis_assignments: tuple[tuple[str, Any], ...] = (
        ("redeclare record ChassisRecord", ModelicaExpression(f"{record}.ChassisRecord")),
        ("redeclare model FrAxleModel", ModelicaExpression(front_arch.model)),
        ("redeclare model RrAxleModel", ModelicaExpression(rear_arch.model)),
        ("headless", ModelicaExpression("headless")),
        ("initialLongitudinalVelocity", ModelicaExpression("initialVel")),
        ("pChassis", ModelicaExpression("pVehicle.chassis")),
    )
    extends_assignments: list[tuple[str, Any]] = [
        ("redeclare record VehicleRecord", ModelicaExpression(record)),
        ("redeclare BobLib.Chassis.DoubleWishbone chassis", ModelicaCall("", chassis_assignments)),
        ("frontBrakePlacement", ModelicaExpression(f"{BRAKE_PLACEMENT}.{FRONT_BRAKE_PLACEMENT}")),
        ("rearBrakePlacement", ModelicaExpression(f"{BRAKE_PLACEMENT}.{REAR_BRAKE_PLACEMENT}")),
    ]
    if schedule:
        extends_assignments.extend((
            ("redeclare BobLib.Transmissions.SpeedScheduledTransmission transmission", ModelicaCall("", (
                ("pTransmission", ModelicaExpression("pVehicle.transmission")),
                ("axleReduction", ModelicaExpression("pVehicle.driveline.inputRatio")),
                ("pSchedule", ModelicaCall("", tuple(schedule.items()))),
            ))),
            ("vcu", ModelicaCall("", (
                ("activeDriveRatio", ModelicaExpression("transmission.appliedRatio*pVehicle.driveline.inputRatio")),
            ))),
        ))
    if differential_architecture is not None:
        extends_assignments.append(
            ("differentialArchitecture", ModelicaExpression(f"{DIFFERENTIAL_ARCHITECTURE}.{differential_architecture}"))
        )
    if front_brake_bias is not None:
        # Bound here, not in the record, so a bias change leaves the FourPostSim build current.
        extends_assignments.append(
            ("pVehicle", ModelicaCall("", (("brakes", ModelicaCall("", (("frontBrakeBias", front_brake_bias),))),)))
        )
    extends_call = ModelicaCall(
        "BobLib.Experiments.Standards.BaseClasses.PartialVehicleSim", tuple(extends_assignments)
    )
    lines = [
        f"within BobLib.Experiments.Standards.{TEMPLATE_PACKAGE};",
        "",
        f"model {template_name}",
        "",
        _extends_line(extends_call),
        f"end {template_name};",
        "",
    ]
    return "\n".join(lines)


def _four_post_template_text(
    template_name: str,
    record_name: str,
    front_arch: ArchitectureSpec,
    rear_arch: ArchitectureSpec,
) -> str:
    assignments: list[tuple[str, Any]] = [
        ("redeclare record VehicleRecord", ModelicaExpression(f"BobLib.Records.VehicleDefn.{record_name}")),
        ("redeclare model FrAxleModel", ModelicaExpression(front_arch.model)),
        ("redeclare model RrAxleModel", ModelicaExpression(rear_arch.model)),
    ]
    # The rig bars are the top-level p{Fr,Rr}Stabar records. The vehicle record's bar rates do not reach them.
    for axle, instance, rig_bar, arch in (
        ("frontAxle", "frAxleDW", "pFrStabar", front_arch),
        ("rearAxle", "rrAxleDW", "pRrStabar", rear_arch),
    ):
        if arch.has_stabar:
            stabilizer = ModelicaCall("", (("stabilizer", ModelicaExpression(rig_bar)),))
            assignments.extend(
                (
                    (instance, ModelicaCall("", (("pAxle", stabilizer),))),
                    (rig_bar, _stabar_passthrough_call(f"pVehicle.chassis.{axle}.stabilizer", bar_rate="0")),
                )
            )
    extends_call = ModelicaCall(
        "BobLib.Experiments.Standards.BaseClasses.PartialDoubleWishboneFourPost", tuple(assignments)
    )
    lines = [
        f"within BobLib.Experiments.Standards.{TEMPLATE_PACKAGE};",
        "",
        f"model {template_name}",
        "",
        _extends_line(extends_call),
        "  annotation(",
        '    Documentation(info = "<html>',
        "<p>",
        f"Generated four-post template <code>{template_name}</code> binds the selected vehicle record "
        "and axle architecture.",
        "</p>",
        '</html>"));',
        f"end {template_name};",
        "",
    ]
    return "\n".join(lines)


def _vehicle_entry_text(vehicle_template_name: str, initialization: str | None = None) -> str:
    chassis = [
        "useRuntimeDamperTable = useRuntimeDamperTables",
        "runtimeDamperTableFile = damperTableFile",
        "useCornerDamperTables = useCornerDamperTables",
    ]
    if initialization:
        chassis.extend([
            "chassisReferencePosition = pInitialization.chassisReferencePosition",
            "chassisReferenceAngles = pInitialization.chassisReferenceAngles",
            "fixInitialSuspensionAngles = true",
            "initialFrontLeftLowerArmAngle = pInitialization.frontLeftLowerArmAngle",
            "initialFrontRightLowerArmAngle = pInitialization.frontRightLowerArmAngle",
            "initialRearLeftLowerArmAngle = pInitialization.rearLeftLowerArmAngle",
            "initialRearRightLowerArmAngle = pInitialization.rearRightLowerArmAngle",
        ])
    modifier = "(chassis(\n      " + ",\n      ".join(chassis) + "))"
    pose = f"{initialization}\n\n" if initialization else ""
    check = (
        "initial equation\n"
        "  assert(abs(initialVel - pInitialization.referenceVelocity) < 1e-6,\n"
        '    "VehicleSim QSS initialization was solved at a different initial velocity",\n'
        "    AssertionLevel.warning);\n"
        if initialization else ""
    )
    return "\n".join(
        (
            "within BobLib.Experiments.Standards;",
            "",
            "model VehicleSim",
            "",
            "  \"VehicleInterfaces-aligned BobLib vehicle simulation entrypoint\"",
            '  parameter Boolean useRuntimeDamperTables = false "Load front/rear curves at startup"'
            ' annotation(Evaluate = false, choices(checkBox = true));',
            '  parameter String damperTableFile = "damper_tables.txt" "Named force-velocity table file"'
            ' annotation(Evaluate = false);',
            '  parameter Boolean useCornerDamperTables = false "Load independent corner curves at startup"'
            ' annotation(Evaluate = false, choices(checkBox = true));',
            f"  extends {TEMPLATE_PACKAGE}.{vehicle_template_name}{modifier};",
            "  extends BobLib.Icons.SimulationIcon;",
            "",
            pose + check,
            "  annotation(",
            "    experiment(StartTime = 0.0, StopTime = 10, Tolerance = 1e-06, Interval = 0.002),",
            f'    __OpenModelica_commandLineOptions = "{VEHICLE_OMC_OPTIONS}",',
            "    __OpenModelica_simulationFlags(",
            '      jacobian = "internalNumerical",',
            '      lv = "LOG_STDOUT,LOG_ASSERT,LOG_STATS",',
            '      noEquidistantTimeGrid = "()",',
            '      noEventEmit = "()",',
            '      s = "dassl",',
            f'      variableFilter = "{VEHICLE_VARIABLE_FILTER}"),',
            "    Documentation(info = \"<html><p>Generated standard vehicle simulation entry point.</p></html>\"));",
            "end VehicleSim;",
            "",
        )
    )


def _four_post_entry_text(four_post_template_name: str) -> str:
    return "\n".join(
        (
            "within BobLib.Experiments.Standards;",
            "",
            "model FourPostSim",
            "",
            f"  extends {TEMPLATE_PACKAGE}.{four_post_template_name};",
            "  extends BobLib.Icons.SimulationIcon;",
            "",
            "  annotation(",
            "    experiment(StartTime = 0, StopTime = 118, Tolerance = 1e-06, Interval = 1),",
            f'    __OpenModelica_commandLineOptions = "{FOUR_POST_OMC_OPTIONS}",',
            "    __OpenModelica_simulationFlags(",
            '      jacobian = "internalNumerical",',
            '      nls = "kinsol",',
            '      lv = "LOG_STDOUT,LOG_ASSERT,LOG_STATS",',
            '      s = "dassl",',
            '      variableFilter = ".*"),',
            "    Documentation(info = \"<html><p>Generated standard four-post simulation entry point.</p></html>\"));",
            "end FourPostSim;",
            "",
        )
    )


def _stabar_passthrough_call(source: str, *, bar_rate: str) -> ModelicaCall:
    return ModelicaCall(
        "",
        (
            ("leftArmEnd", ModelicaExpression(f"{source}.leftArmEnd")),
            ("leftBarEnd", ModelicaExpression(f"{source}.leftBarEnd")),
            ("barRate", ModelicaExpression(bar_rate)),
        ),
    )


def _extends_line(call: ModelicaCall) -> str:
    text = _format_call(call, indent=2)
    lines = text.splitlines()
    lines[0] = f"  extends {lines[0]}"
    lines[-1] = f"{lines[-1]};"
    return "\n".join(lines)


def _format_parameter(
    type_name: str, name: str, assignments: Iterable[tuple[str, Any]], description: str | None = None
) -> str:
    text = _format_call(ModelicaCall(f"parameter {type_name} {name}", tuple(assignments)), indent=2)
    lines = text.splitlines()
    lines[0] = f"  {lines[0]}"
    lines[-1] = f'{lines[-1]} "{description}";' if description else f"{lines[-1]};"
    return "\n".join(lines)


def _format_call(call: ModelicaCall, indent: int) -> str:
    assignments = tuple(call.assignments)
    if not assignments:
        return f"{call.type_name}()" if call.type_name else "()"
    lines = [f"{call.type_name}(" if call.type_name else "("]
    for index, (name, value) in enumerate(assignments):
        suffix = "," if index < len(assignments) - 1 else ""
        # +4 matches the checked-in BobLib records, so regeneration gives no whitespace diff.
        lines.extend(_format_assignment(name, value, indent + 4, suffix))
    lines.append(f"{' ' * indent})")
    return "\n".join(lines)


def _format_assignment(name: str, value: Any, indent: int, suffix: str) -> list[str]:
    if isinstance(value, ModelicaCall) and not value.type_name:
        call = _format_call(ModelicaCall(name, value.assignments), indent)
        lines = call.splitlines()
        lines[0] = f"{' ' * indent}{lines[0]}"
        lines[-1] = f"{lines[-1]}{suffix}"
        return lines
    formatted = _format_mo(value, indent + 2)
    lines = formatted.splitlines() or [""]
    lines[0] = f"{' ' * indent}{name} = {lines[0]}"
    lines[-1] = f"{lines[-1]}{suffix}"
    return lines


def _format_mo(value: Any, indent: int = 0) -> str:
    if isinstance(value, ModelicaExpression):
        return value.text
    if isinstance(value, ModelicaCall):
        return _format_call(value, indent)
    if isinstance(value, SemicolonMatrix):
        return _semicolon_matrix(value.rows)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _format_number(value)
    if isinstance(value, str):
        return f'"{value.replace(chr(34), chr(92) + chr(34))}"'
    if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray | str):
        return _format_sequence(value)
    if value is None:
        raise TypeError("Cannot format None as Modelica")
    return _format_number(_number(value, "Modelica value"))


def _format_sequence(values: Sequence[Any]) -> str:
    return "{" + ", ".join(_format_mo(item) for item in values) + "}"


def _semicolon_matrix(rows: Sequence[Sequence[Any]]) -> str:
    return "[" + "; ".join(", ".join(_format_mo(item) for item in row) for row in rows) + "]"


def _format_number(value: float) -> str:
    if not isinstance(value, float):
        value = float(value)
    if value.is_integer():
        return str(int(value))
    return f"{value:.15g}"


def _pickup_order(
    pickups: Mapping[str, Any], pivot: Sequence[float], axis: Sequence[float], path: str
) -> dict[str, int]:
    """Number the bellcrank pickups the way BobLib defines them.

    BobLib's own annotation is the spec: "1 is the most counter-clockwise pickup
    about the left bellcrank (generally with the lowest Z coordinate)". So the
    index is a property of where the points sit on the rocker, not of the order
    somebody happened to list them in.

    Deriving it from `bellcrank.order` was wrong: that list reads
    ['rod', 'shock', 'stabar'] on both axles of the baseline, while the true
    ordering is stabar/rod/shock at the front and rod/shock/stabar at the rear.
    One list cannot encode two different arrangements, so it never could have
    been right for both.

    Counter-clockwise is cyclic, so the lowest-Z pickup anchors index 1 - which
    is what the parenthetical in the annotation is telling us.
    """
    for item in ("rod", "shock"):
        if item not in pickups:
            raise KeyError(f"Missing {item!r} in {path}")

    normal = np.asarray(axis, dtype=float)
    length = float(np.linalg.norm(normal))
    if length == 0.0:
        raise ValueError(f"{path}: bellcrank axis has zero length")
    normal /= length

    # Any non-parallel reference works. The angles are only compared with each other.
    reference = np.array([0.0, 0.0, 1.0])
    if abs(float(np.dot(reference, normal))) > 0.9:
        reference = np.array([1.0, 0.0, 0.0])
    e1 = reference - float(np.dot(reference, normal)) * normal
    e1 /= float(np.linalg.norm(e1))
    e2 = np.cross(normal, e1)

    angles: dict[str, float] = {}
    for name, point in pickups.items():
        offset = np.asarray(point, dtype=float) - np.asarray(pivot, dtype=float)
        offset = offset - float(np.dot(offset, normal)) * normal
        angles[name] = math.atan2(float(np.dot(offset, e2)), float(np.dot(offset, e1)))

    anchor = min(pickups, key=lambda name: float(pickups[name][2]))
    sweep = {name: (angles[name] - angles[anchor]) % (2.0 * math.pi) for name in angles}
    ordered = sorted(sweep, key=lambda name: sweep[name])
    return {name: index + 1 for index, name in enumerate(ordered)}


def _mapping(value: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"Expected {path} to be a mapping")
    return value


def _architecture(value: str, path: str) -> ArchitectureSpec:
    try:
        return ARCHITECTURES[value]
    except KeyError as exc:
        choices = ", ".join(sorted(ARCHITECTURES))
        raise ValueError(f"Unknown {path} value {value!r}. Expected one of: {choices}") from exc


def _required_number(mapping: Mapping[str, Any], key: str, path: str) -> float:
    if key not in mapping:
        raise KeyError(f"Missing required key {path}.{key}")
    return _number(mapping[key], f"{path}.{key}")


def _number(value: Any, path: str) -> float:
    if isinstance(value, bool):
        raise TypeError(f"Expected numeric value at {path}")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"Expected numeric value at {path}") from exc


def _required_vector(mapping: Mapping[str, Any], key: str, path: str) -> tuple[float, ...]:
    if key not in mapping:
        raise KeyError(f"Missing required key {path}.{key}")
    value = mapping[key]
    if not isinstance(value, Sequence) or isinstance(value, str):
        raise TypeError(f"Expected {path}.{key} to be a vector")
    return tuple(_number(item, f"{path}.{key}") for item in value)


def _required_table(mapping: Mapping[str, Any], key: str, path: str) -> tuple[tuple[float, ...], ...]:
    if key not in mapping:
        raise KeyError(f"Missing required key {path}.{key}")
    value = mapping[key]
    if not isinstance(value, Sequence) or isinstance(value, str):
        raise TypeError(f"Expected {path}.{key} to be a table")
    rows: list[tuple[float, ...]] = []
    for row_index, row in enumerate(value):
        if not isinstance(row, Sequence) or isinstance(row, str):
            raise TypeError(f"Expected {path}.{key}[{row_index}] to be a row")
        rows.append(tuple(_number(item, f"{path}.{key}[{row_index}]") for item in row))
    return tuple(rows)


def _tir_number(values: Mapping[str, float | str], tir_key: str, tire_path: Path, record_key: str) -> float:
    if tir_key not in values:
        raise KeyError(f"Missing {tir_key} for {record_key} in {tire_path}")
    return _number(values[tir_key], f"{tire_path}:{tir_key}")


def _boblib_root(data: Mapping[str, Any], repo_root: Path) -> Path:
    paths = data.get("paths", {})
    raw_path = paths.get("boblib", BUILD_BOBLIB_DIR) if isinstance(paths, Mapping) else BUILD_BOBLIB_DIR
    return _resolve_path(repo_root, str(raw_path))


def _tire_root(data: Mapping[str, Any], repo_root: Path) -> Path:
    paths = data.get("paths", {})
    default = "bobsim/vehicle/tires"
    raw_path = paths.get("tire_templates", default) if isinstance(paths, Mapping) else default
    return _resolve_path(repo_root, str(raw_path))


def _resolve_path(repo_root: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else (repo_root / path).resolve()


def _require_boblib_package_root(boblib_root: Path, repo_root: Path) -> None:
    build_root = (repo_root / BUILD_BOBLIB_DIR).resolve()
    package_mo = build_root / "package.mo"
    if boblib_root.resolve() != build_root:
        problem = f"It resolves to {boblib_root.resolve()}."
    elif not package_mo.is_file():
        problem = f"{package_mo} does not exist. Initialize the BobLib submodule."
    else:
        return
    raise BobLibRootError(
        f"paths.boblib does not name the BobLib package that the Modelica builds load ({build_root}). "
        f"{problem} Relative paths resolve against {repo_root}. "
        f"Set paths.boblib to {BUILD_BOBLIB_DIR}, or remove the key to use that default. "
        "No Modelica files were written."
    )


def _require_inside_boblib_root(boblib_root: Path, paths: Iterable[Path]) -> None:
    root = boblib_root.resolve()
    for path in paths:
        if not path.resolve().is_relative_to(root):
            raise BobLibRootError(
                f"Refusing to write {path}. It resolves to {path.resolve()}, "
                f"outside the BobLib package root {root}. No Modelica files were written."
            )


def _modelica_identifier(raw_name: str) -> str:
    name = re.sub(r"\W+", "_", raw_name.strip())
    name = re.sub(r"_+", "_", name).strip("_")
    if not name:
        name = "GeneratedVehicle"
    if not re.match(r"[A-Za-z_]", name):
        name = f"Generated_{name}"
    return name


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _ensure_package_order_entry(path: Path, entry: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    if entry not in existing:
        existing.append(entry)
        path.write_text("\n".join(existing) + "\n", encoding="utf-8")


def _display_path(path: Path, repo_root: Path) -> str:
    """Repo-relative path for API payloads and the browser UI.

    Always forward-slashed: these strings are compared against and served as
    repo-relative keys, so they must not vary with the host OS separator.
    """
    try:
        return path.resolve().relative_to(repo_root).as_posix()
    except ValueError:
        return str(path)


# ---------------------------------------------------------------------------
# CLI
#
# The Modelica entry points read checked-in records that can differ from
# vehicle.yml. Check by default and require an explicit write to replace them.
# ---------------------------------------------------------------------------


def _cli_status_lines(status: Mapping[str, Any]) -> list[str]:
    brake = status["front_brake_bias"]
    brake_line = brake["note"] or f"frontBrakeBias = {brake['value']} from brake.front_bias"
    lines = [
        f"vehicle:  {status['vehicle_name']}",
        f"state:    {status['state']}",
        f"brake:    {brake_line}",
        f"brakes:   {status['brake_placement']['note']}",
    ]
    lines.extend(f"unbound:  {item['path']}. {item['reason']}" for item in status["unbound_inputs"])
    lines.extend(f"warning:  {warning}" for warning in status.get("warnings", []))
    lines.append("")
    for item in status["files"]:
        if not item["exists"]:
            mark = "missing"
        elif item["current"]:
            mark = "current"
        else:
            mark = "stale"
        lines.append(f"  {mark:<8} {item['path']}")
    if status.get("initialization_error"):
        lines.append(f"  initialization blocked: {status['initialization_error']}")
    for order in status["package_orders"]:
        mark = "current" if order["contains_entry"] else "missing"
        lines.append(f"  {mark:<8} {order['path']} <- {order['entry']}")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m bobsim.build.modelica_generator",
        description="Check or regenerate the BobLib Modelica records generated from a vehicle YAML.",
    )
    parser.add_argument("vehicle", nargs="?", default="vehicle.yml", help="Vehicle YAML (default: vehicle.yml)")
    parser.add_argument("--root", default=".", help="Repository root (default: the current directory)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--write",
        action="store_true",
        help="Regenerate the records instead of only reporting what is stale.",
    )
    mode.add_argument(
        "--stage",
        metavar="DIR",
        help=(
            "Use an empty directory or a previous BobSim stage. Restaging replaces its contents. "
            "DIR.stamp changes only when a staged file does."
        ),
    )
    parser.add_argument("--settle", action="store_true",
                        help="Use an uncalibrated settling start in a staged copy only.")
    args = parser.parse_args(argv)
    if args.settle and not args.stage:
        parser.error("--settle requires --stage DIR to protect the calibrated package")

    root = Path(args.root).resolve()
    if args.stage:
        try:
            staged = stage_modelica_stack(args.vehicle, args.stage, root=root, settle=args.settle)
        except ValueError as exc:  # BobLibRootError, or a blocked initialization.
            print(f"error: {exc}", file=sys.stderr)
            return 2
        stamp = staged.package.with_name(f"{staged.package.name}.stamp")
        if staged.changed or not stamp.is_file():
            stamp.write_text(f"{staged.result.vehicle_name}\n", encoding="utf-8")
        state = "updated" if staged.changed else "unchanged"
        if args.settle:
            print("Settling start selected. Allow the suspension to settle before applying the maneuver.")
        print(f"Staged BobLib for {staged.result.vehicle_name} at {staged.package} ({state}).")
        return 0
    try:
        status = modelica_stack_status_payload(args.vehicle, root)
    except BobLibRootError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not args.write:
        print("\n".join(_cli_status_lines(status)))
        if status["state"] == "written":
            return 0
        if not status.get("initialization_error"):
            print(f"\nRecords are {status['state']}. Rerun with --write to regenerate them.")
            return 1
    if status.get("initialization_error"):
        if args.write:
            print(status["initialization_error"], file=sys.stderr)
        print("To use a settling start in a separate copy, rerun with --stage Build/Settling/BobLib --settle.",
              file=sys.stderr)
        return 2 if args.write else 1

    result = generate_modelica_stack(args.vehicle, root=root)
    after = modelica_stack_status_payload(args.vehicle, root)
    print("\n".join(_cli_status_lines(after)))
    print(f"\nWrote {len(result.files)} generated files for {result.vehicle_name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
