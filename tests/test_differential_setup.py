"""Differential selection retains tuning and supplies only active MBD calibration."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
import yaml

from bobsim.vehicle import differentials
from app.server import data_services
from app.server.registry import VEHICLE_FIELDS
from bobsim.build.modelica_generator import DRIVELINE_UNBOUND
from bobsim.interfaces.native import calibration as native_calibration


def vehicle(kind, **setup):
    return {"architecture": {"differential": kind},
            "powertrain": {"pDriveline": setup}}


def test_retired_driveline_fields_stay_out_of_new_vehicles_and_the_editor():
    data = data_services._vehicle_with_powertrain_defaults({})
    fields = data["powertrain"]["pDriveline"]
    assert DRIVELINE_UNBOUND.keys().isdisjoint(fields)
    assert DRIVELINE_UNBOUND.keys().isdisjoint(field.path[-1] for field in VEHICLE_FIELDS)

    fields.update(dict.fromkeys(DRIVELINE_UNBOUND, 1))
    visible = data_services._vehicle_config_fields(data)
    assert DRIVELINE_UNBOUND.keys().isdisjoint(field["path"][-1] for field in visible)


@pytest.mark.parametrize("kind", differentials.FIELDS)
def test_active_parameters_match_architecture(kind):
    data = vehicle(kind, **differentials.DEFAULTS)
    members = differentials.calibration(data)
    assert set(members) == {differentials.MEMBERS[key] for key in differentials.FIELDS[kind]}
    fields = data_services._vehicle_config_fields(data)
    visible = {field["path"][-1] for field in fields if field["path"][:2] == ["powertrain", "pDriveline"]}
    assert visible == set(differentials.FIELDS[kind])


def test_switching_preserves_independent_tuning_and_legacy_selection():
    data = vehicle("ClutchLSD", diff_T_preload=27, diff_driveTorqueBiasRatio=4, diff_kineticFrictionRatio=0.85)
    data_services._vehicle_with_powertrain_defaults(data)
    saved = deepcopy(data["powertrain"])
    assert differentials.calibration(data)["preloadTorque"] == 27
    data["architecture"]["differential"] = "TorqueBiasing"
    assert differentials.calibration(data)["driveTorqueBiasRatio"] == 4
    assert differentials.calibration(data)["coastTorqueBiasRatio"] == 1
    data["architecture"]["differential"] = "ClutchLSD"
    assert differentials.calibration(data)["slidingFrictionRatio"] == 0.85
    assert data["powertrain"] == saved
    assert differentials.selected_type({"powertrain": {"pDriveline": {"diff_use_lsd": False}}}) == "Open"


@pytest.mark.parametrize("kind,key,value", [
    ("TorqueBiasing", "diff_driveTorqueBiasRatio", 0.9),
    ("TorqueBiasing", "diff_coastTorqueBiasRatio", float("nan")),
    ("ClutchLSD", "diff_T_preload", -1),
    ("ClutchLSD", "diff_lockFractionAccel", 1.1),
    ("ClutchLSD", "diff_kineticFrictionRatio", 0),
    ("ClutchLSD", "diff_driveSideTorqueSign", True),
])
def test_invalid_active_calibration_rejected(kind, key, value):
    with pytest.raises(ValueError):
        differentials.calibration(vehicle(kind, **{key: value}))


@pytest.mark.parametrize("kind", differentials.FIELDS)
def test_native_runner_requests_selected_calibration(kind, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    data = yaml.safe_load((root / "vehicle.yml").read_text())
    data_services._vehicle_with_powertrain_defaults(data)
    data_services._vehicle_with_architecture_defaults(data)
    data["architecture"]["differential"] = kind
    data["powertrain"]["pDriveline"]["diff_driveTorqueBiasRatio"] = 4.5

    class Parameters(dict):
        def __contains__(self, key):
            return True

    monkeypatch.setattr(native_calibration, "validate_overrides", lambda manifest, overrides: overrides)
    result = native_calibration.vehicle_overrides(data, {
        "identity": {"kind": "maneuver"}, "parameters": Parameters()}, root)
    prefix = "pVehicle.driveline.differential."
    actual = {key.removeprefix(prefix): value for key, value in result.items() if key.startswith(prefix)}
    assert actual == differentials.calibration(data)
    assert json.loads(json.dumps(data))["architecture"]["differential"] == kind
