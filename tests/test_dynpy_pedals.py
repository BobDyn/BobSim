"""The pedal boundary of the reduced models follows BobLib's VCU law."""

from dataclasses import replace
import math
from types import SimpleNamespace

import numpy as np
import pytest

from engines.dynpy import ModelInputs, PedalInputs, PedalMap, Vehicle
from engines.dynpy.parameters import DEFAULT_BRAKE_TORQUE_LIMIT_NM, project_powertrain_limits
from common.powertrain import DriveEnvelope
from common.vehicle_io import load_yaml, vehicle_yaml_path


@pytest.fixture(scope="module")
def vehicle():
    return Vehicle.from_yaml()


def synthetic_map(**changes):
    base = dict(
        full_scale_drive_torque_nm=800.0,
        brake_torque_limit_nm=1500.0,
        drive_distribution_front=0.0,
        brake_distribution_front=0.7,
        wheel_radius_m=(0.2, 0.2, 0.25, 0.25),
        peak_drive_force_n=3000.0,
        peak_drive_power_w=60000.0,
        maximum_drive_speed_mps=40.0,
    )
    return PedalMap(**{**base, **changes})


def test_full_scale_follows_the_vcu_torque_limit_and_gearing(vehicle):
    data = load_yaml(vehicle_yaml_path())
    radius = data["rear"]["wheel"]["radius_m"]
    ratio = data["powertrain"]["pDriveline"]["finalDriveRatio"]
    tau_max = data["powertrain"]["pVCU"]["tau_max"]
    pedal_map = vehicle.pedal_map
    assert pedal_map.full_scale_drive_torque_nm == pytest.approx(tau_max * ratio)
    assert vehicle.parameters.pedal_drive_force_n == pytest.approx(tau_max * ratio / radius)
    assert pedal_map.brake_torque_limit_nm == DEFAULT_BRAKE_TORQUE_LIMIT_NM == 1500.0


def test_brake_torque_limit_reads_the_vcu_record_field():
    data = load_yaml(vehicle_yaml_path())
    data["powertrain"]["pVCU"]["mechanicalBrakeTorqueLimit"] = 900
    assert project_powertrain_limits(data, driven_wheel_radius_m=0.2).brake_torque_limit_nm == 900
    for bad in (0, -1, math.inf):
        data["powertrain"]["pVCU"]["mechanicalBrakeTorqueLimit"] = bad
        with pytest.raises(ValueError, match="mechanicalBrakeTorqueLimit"):
            project_powertrain_limits(data, driven_wheel_radius_m=0.2)


def test_accelerator_scales_the_driven_axle_and_brake_follows_the_bias():
    pedal_map = synthetic_map()
    np.testing.assert_allclose(pedal_map.wheel_torques_nm(0.5, 0.0, 10.0), (0, 0, 200, 200))
    np.testing.assert_allclose(pedal_map.wheel_torques_nm(0.0, 0.4, 10.0), (-210, -210, -90, -90))
    # Both pedals superpose, as the VCU sends drive and brake torque on separate paths.
    np.testing.assert_allclose(pedal_map.wheel_torques_nm(0.5, 0.4, 10.0), (-210, -210, 110, 110))
    np.testing.assert_allclose(
        synthetic_map(drive_distribution_front=1.0).wheel_torques_nm(0.5, 0.0, 10.0), (200, 200, 0, 0)
    )


def test_pedals_are_clipped_and_must_be_finite():
    pedal_map = synthetic_map()
    assert pedal_map.wheel_torques_nm(-0.3, -2.0, 5.0) == (0.0, 0.0, 0.0, 0.0)
    assert pedal_map.wheel_torques_nm(0.0, 7.0, 5.0) == pedal_map.wheel_torques_nm(0.0, 1.0, 5.0)
    for bad in (math.nan, math.inf):
        with pytest.raises(ValueError, match="accelerator_pedal"):
            pedal_map.wheel_torques_nm(bad, 0.0, 5.0)
        with pytest.raises(ValueError, match="brake_pedal"):
            pedal_map.wheel_torques_nm(0.0, bad, 5.0)


def test_full_pedal_saturates_at_the_force_power_speed_and_gear_limits():
    pedal_map = synthetic_map()
    # 3000 N at a 0.25 m driven radius is below the 800 N m full scale.
    assert sum(pedal_map.wheel_torques_nm(1.0, 0.0, 10.0)) == pytest.approx(3000 * 0.25)
    assert sum(pedal_map.wheel_torques_nm(1.0, 0.0, 30.0)) == pytest.approx(60000 / 30 * 0.25)
    assert sum(pedal_map.wheel_torques_nm(1.0, 0.0, 40.0)) == pytest.approx(60000 / 40 * 0.25)
    assert sum(pedal_map.wheel_torques_nm(1.0, 0.0, 40.1)) == 0.0
    # Below 1 m/s the power limit uses 1 m/s, so launch torque stays finite.
    assert pedal_map.drive_force_limit_n(0.0) == 3000.0
    geared = synthetic_map(drive_envelope=SimpleNamespace(
        force=lambda speed: 1000.0, ratio=lambda speed: 4.0, ratios=(4.0, 2.0)))
    assert sum(geared.wheel_torques_nm(1.0, 0.0, 10.0)) == pytest.approx(250.0)
    # The limits saturate the demand. They do not rescale a part pedal.
    assert sum(pedal_map.wheel_torques_nm(0.25, 0.0, 30.0)) == pytest.approx(200.0)


@pytest.mark.parametrize("force", (-6000.0, -1200.0, 0.0, 700.0, 2500.0))
def test_force_request_round_trips_through_the_pedals(force):
    pedal_map = synthetic_map()
    accelerator, brake = pedal_map.pedals_for_force(force, 5.0)
    assert min(accelerator, brake) == 0.0
    torques = np.asarray(pedal_map.wheel_torques_nm(accelerator, brake, 5.0))
    assert np.sum(torques / pedal_map.wheel_radius_m) == pytest.approx(force)


def test_requests_past_the_pedal_range_report_a_pedal_above_one():
    pedal_map = synthetic_map()
    assert pedal_map.pedals_for_force(4000.0, 5.0)[0] > 1.0
    assert pedal_map.pedals_for_force(-10000.0, 5.0)[1] > 1.0
    assert pedal_map.pedals_for_wheel_torques((0, 0, 500, 500), 5.0)[0] == pytest.approx(1.25)
    assert pedal_map.pedals_for_wheel_torques((-900, -900, -100, -100), 5.0) == (0.0, pytest.approx(2000 / 1500))
    with pytest.raises(ValueError, match="finite"):
        pedal_map.pedals_for_force(math.nan, 5.0)
    with pytest.raises(ValueError, match="finite"):
        pedal_map.pedals_for_wheel_torques((math.nan, 0, 0, 0), 5.0)


def test_a_vehicle_without_pedal_calibration_is_rejected(vehicle):
    with pytest.raises(ValueError, match="pVCU.tau_max"):
        PedalMap.from_parameters(replace(vehicle.parameters, pedal_drive_force_n=math.inf))
    with pytest.raises(ValueError, match="brake torque limit"):
        PedalMap.from_parameters(replace(vehicle.parameters, brake_torque_limit_nm=0.0))


def test_trim_pedals_reproduce_the_trim_torques(vehicle):
    trim = vehicle.steady_state(6, speed_mps=15.0, yaw_rate_radps=0.3)
    assert trim.success
    accelerator, brake = vehicle.pedal_map.pedals_for_wheel_torques(trim.inputs.wheel_torques_nm, 15.0)
    assert 0.0 < accelerator < 1.0 and brake == 0.0
    inputs = vehicle.pedal_map.model_inputs(
        PedalInputs(steering_rad=trim.inputs.steering_rad, accelerator_pedal=accelerator,
                    rack_displacement_m=trim.inputs.rack_displacement_m),
        15.0,
    )
    np.testing.assert_allclose(inputs.wheel_torques_nm, trim.inputs.wheel_torques_nm, rtol=1e-12, atol=1e-12)
    assert inputs.rack_displacement_m == trim.inputs.rack_displacement_m


@pytest.mark.parametrize("dof", (3, 14))
def test_pedal_driven_transient_matches_the_same_wheel_torques(vehicle, dof):
    trim = vehicle.steady_state(dof, speed_mps=12.0)
    assert trim.success
    pedal_map = vehicle.pedal_map
    time = np.linspace(0.0, 0.3, 7)

    def pedals(time_s, _state):
        return PedalInputs(accelerator_pedal=0.3, brake_pedal=0.2 if time_s > 0.15 else 0.0,
                           road_heights_m=(0.001,) * 4)

    def torques(time_s, state):
        speed = float(np.hypot(state[dof], state[dof + 1]))
        return pedal_map.model_inputs(pedals(time_s, state), speed)

    by_pedal = vehicle.simulate(dof, initial_state=trim.state, controls=pedals, time_s=time, method="Radau")
    by_torque = vehicle.simulate(dof, initial_state=trim.state, controls=torques, time_s=time, method="Radau")
    assert by_pedal.success
    np.testing.assert_array_equal(by_pedal.state, by_torque.state)
    np.testing.assert_array_equal(by_pedal.signals["acceleratorPedalCommand"], 0.3)
    np.testing.assert_array_equal(by_pedal.signals["brakePedalCommand"], np.where(time > 0.15, 0.2, 0.0))
    assert "acceleratorPedalCommand" not in by_torque.signals
    # The brake pedal slows the car against the same accelerator.
    coast = vehicle.simulate(dof, initial_state=trim.state, controls=PedalInputs(accelerator_pedal=0.3),
                             time_s=time, method="Radau")
    assert by_pedal.signals["velX"][-1] < coast.signals["velX"][-1]
    assert "brakePedalCommand" in coast.signals


def test_wheel_torque_inputs_still_drive_the_plant(vehicle):
    state = vehicle.initial_state(3, 10.0)
    result = vehicle.simulate(3, initial_state=state, controls=ModelInputs(), time_s=[0.0, 0.01])
    assert result.success and "brakePedalCommand" not in result.signals


def test_part_pedal_scales_with_the_active_gear_after_an_upshift():
    # First gear passes the 4000 rpm cutoff at 30 m/s, so second gear is active.
    envelope = DriveEnvelope((), (4.0, 2.0), 0.25, 100.0, 4000.0)
    pedal_map = synthetic_map(
        full_scale_drive_torque_nm=100.0 * 4.0, wheel_radius_m=(0.25,) * 4,
        peak_drive_force_n=100.0 * 4.0 / 0.25, peak_drive_power_w=math.inf,
        maximum_drive_speed_mps=math.inf, drive_envelope=envelope,
    )
    assert envelope.ratio(10.0) == 4.0 and envelope.ratio(30.0) == 2.0
    assert sum(pedal_map.wheel_torques_nm(0.25, 0.0, 10.0)) == pytest.approx(0.25 * 100 * 4)
    assert sum(pedal_map.wheel_torques_nm(0.25, 0.0, 30.0)) == pytest.approx(0.25 * 100 * 2)
    assert sum(pedal_map.wheel_torques_nm(1.0, 0.0, 30.0)) == pytest.approx(100 * 2)
    # The inverse uses the same gear, so a force request round trips in second gear.
    accelerator, brake = pedal_map.pedals_for_force(120.0, 30.0)
    assert (accelerator, brake) == (pytest.approx(120 * 0.25 / 200), 0.0)
    assert sum(pedal_map.wheel_torques_nm(accelerator, brake, 30.0)) / 0.25 == pytest.approx(120.0)
    assert pedal_map.pedals_for_wheel_torques((0, 0, 25, 25), 30.0)[0] == pytest.approx(0.25)
    assert pedal_map.pedals_for_wheel_torques((0, 0, 25, 25), 10.0)[0] == pytest.approx(0.125)
