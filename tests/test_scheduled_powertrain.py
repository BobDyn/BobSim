from pathlib import Path
import math

import pytest
import yaml

from bobsim.build.modelica_generator import plan_modelica_stack
from bobsim.interfaces.native.calibration import vehicle_overrides
from bobsim.vehicle.powertrain import gear_schedule, motor_curve
from bobsim.vehicle.vehicle_io import load_yaml
from bobsim.analyses.ggv.ggv_generation import powertrain_force_limit
from bobsim.analyses.envelope.vehicle_yaml import project_vehicle_yaml


@pytest.fixture
def vehicle():
    data = load_yaml(Path(__file__).resolve().parents[1] / "vehicle.yml")
    data["powertrain"]["pTransmission"] = dict(gearRatios=[2, 1], upshiftSpeeds=[12], downshiftSpeeds=[10])
    data["powertrain"]["pMotor"].update(useTorqueTable=True, torqueTable=[[0, 120], [3000, 100], [6000, 5]])
    return data


def test_schedule_reaches_the_vehicle_and_vcu(vehicle, tmp_path):
    vehicle["modelica_initialization"] = "legacy"
    target = tmp_path / "scheduled.yml"
    target.write_text(yaml.safe_dump(vehicle))
    plan = plan_modelica_stack(target, root=Path(__file__).resolve().parents[1])
    assert not plan.initialization_error
    text = "\n".join(body for _, body in plan.contents)
    assert "redeclare BobLib.Transmissions.SpeedScheduledTransmission transmission" in text
    assert "activeDriveRatio = transmission.appliedRatio*pVehicle.driveline.inputRatio" in text
    assert "gearRatios = {2, 1}" in text
    assert "torqueTable = {{0, 120}, {3000, 100}, {6000, 5}}" in text
    assert "nGears = 2" in text
    with pytest.raises(ValueError, match="fixed transmission"):
        vehicle_overrides(vehicle, {"identity": {"kind": "maneuver"}}, tmp_path)


def test_peak_force_selects_a_valid_gear_before_power_limit(vehicle):
    ggv = project_vehicle_yaml(vehicle).ggv
    ratio = vehicle["powertrain"]["pDriveline"]["finalDriveRatio"]
    radius = vehicle["rear"]["wheel"]["radius_m"]
    speed = 3000 * math.pi / 30 * radius / ratio
    assert powertrain_force_limit(ggv, 0) == pytest.approx(120 * ratio * 2 / radius)
    assert powertrain_force_limit(ggv, speed / 2) == pytest.approx(100 * ratio * 2 / radius)
    assert powertrain_force_limit(ggv, speed) == pytest.approx(100 * ratio / radius)
    assert powertrain_force_limit(ggv, speed * 2.1) == pytest.approx(5 * ratio / radius)
    assert powertrain_force_limit(ggv, speed * 2.2) == 0
    vehicle["powertrain"]["pMotor"]["P_mech_peak"] = 1000
    limited = project_vehicle_yaml(vehicle).ggv
    assert powertrain_force_limit(limited, speed) == pytest.approx(1000 / speed)


@pytest.mark.parametrize("bad", [
    {"gearRatios": [1, 2]}, {"gearRatios": [1]}, {"upshiftSpeeds": [10]},
    {"shiftTime": 0}, {"nGears": 3}, {"initialGear": 0}, {"downshiftSpeeds": [math.nan]},
    {"gearRatios": [3, 2, 1]}, {"gearRatios": [2, 0]}, {"wheelRadius": 1.0},
])
def test_invalid_shift_calibration(vehicle, bad):
    vehicle["powertrain"]["pTransmission"].update(bad)
    with pytest.raises(ValueError):
        gear_schedule(vehicle)


@pytest.mark.parametrize("bad", [[], [[0, 1]], [[0, 1], [0, 2]], [[0, 1], [10, -1]], [[0, 1], [1, math.inf]]])
def test_invalid_motor_curve(bad):
    with pytest.raises(ValueError):
        motor_curve(dict(useTorqueTable=True, torqueTable=bad))


def test_fixed_reduction_can_use_a_curve_without_a_schedule(vehicle):
    del vehicle["powertrain"]["pTransmission"]
    ggv = project_vehicle_yaml(vehicle).ggv
    assert powertrain_force_limit(ggv, 0) == pytest.approx(
        120 * vehicle["powertrain"]["pDriveline"]["finalDriveRatio"] / vehicle["rear"]["wheel"]["radius_m"])
    vehicle["powertrain"]["pMotor"]["useTorqueTable"] = False
    assert project_vehicle_yaml(vehicle).ggv.drive_envelope is None


def test_documented_six_speed_example(vehicle, tmp_path):
    """The documented total reductions reach both GGV and the scheduled transmission."""
    root = Path(__file__).resolve().parents[1]
    section = (root / "bobsim/vehicle/README.md").read_text().split("## Motor curves and scheduled gearing")[1]
    example = yaml.safe_load(section.split("```yaml")[1].split("```")[0])
    for key, fields in example.items():
        vehicle["powertrain"].setdefault(key, {}).update(fields)
    vehicle["modelica_initialization"] = "legacy"
    target = tmp_path / "six_speed.yml"
    target.write_text(yaml.safe_dump(vehicle))
    plan = plan_modelica_stack(target, root=root)
    assert not plan.initialization_error
    assert any("nGears = 6" in body for _, body in plan.contents)
    ratios = project_vehicle_yaml(vehicle).ggv.drive_envelope.ratios
    assert ratios == pytest.approx([19.25, 14, 11.67, 10.11, 9.13, 8.46], abs=0.0001)
    schedule = gear_schedule(vehicle)
    for speed, ratio in zip(schedule["upshiftSpeeds"], ratios[:-1], strict=True):
        rpm = speed * ratio * 30 / (math.pi * schedule["wheelRadius"])
        assert rpm < vehicle["powertrain"]["pMotor"]["rpm_max_peak"]
