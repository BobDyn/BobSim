"""Wheel-bearing setup routes physical rates to distinct compliant artifacts."""
import copy
from pathlib import Path

import pytest
import yaml

from app.server import data_services
from bobsim.interfaces.native import calibration as native_calibration
from bobsim.build import native_artifacts as native


def vehicle():
    data = yaml.safe_load((Path(__file__).parents[1] / 'vehicle.yml').read_text())
    return data_services._vehicle_with_architecture_defaults(data)


def test_defaults_preserve_rigid_architecture_and_distinguish_compliant_axles():
    data = vehicle()
    baseline = native.architecture(data)
    assert not data['front']['wheel_compliance']['enabled']
    data['front']['wheel_compliance']['enabled'] = True
    selected = native.architecture(data)
    assert selected['front_wheel_compliance'] is True
    assert native.canonical_request(selected, 'knc-front') != native.canonical_request(baseline, 'knc-front')
    assert native.canonical_request(selected, 'knc-rear') == native.canonical_request(baseline, 'knc-rear')
    assert 'useWheelCompliance=true' in native.wrapper(selected, 'knc-front')[1]
    assert 'useWheelCompliance=true' in native.wrapper(selected, 'maneuver')[1]
    previous = copy.deepcopy(selected)
    data['front']['wheel_compliance']['translation_tables']['x'][-1][1] *= 2
    assert native.architecture(data) == previous


class Parameters(dict):
    def __contains__(self, name):
        return True


@pytest.mark.parametrize('bad', [0, -1, float('nan'), True, None])
def test_bearing_rates_must_be_positive_physical_numbers(monkeypatch, bad):
    data = vehicle()
    data['front']['wheel_compliance']['enabled'] = True
    data['front']['wheel_compliance']['rotation_tables']['z'][-1][1] = bad
    manifest = {'identity': {'kind': 'knc-front'}, 'parameters': Parameters(), 'structural': {}, 'derived': {}}
    monkeypatch.setattr(native_calibration, 'validate_overrides', lambda *args: None)
    with pytest.raises(ValueError, match='bearing curve'):
        native_calibration.vehicle_overrides(data, manifest, Path(__file__).parents[1])


def test_bearing_calibration_uses_si_axes_and_rejects_rigid_binary(monkeypatch):
    data = vehicle()
    data['front']['wheel_compliance']['enabled'] = True
    data['front']['wheel_compliance']['translation_tables'] = {axis: [[-.001, -k*.001], [0, 0], [.001, k*.001]]
                                                          for axis, k in zip('xyz', [1e6, 2e6, 3e6])}
    manifest = {'identity': {'kind': 'knc-front'}, 'parameters': Parameters(), 'structural': {}, 'derived': {}}
    monkeypatch.setattr(native_calibration, 'validate_overrides', lambda *args: None)
    values = native_calibration.vehicle_overrides(data, manifest, Path(__file__).parents[1])
    prefix = 'pVehicle.chassis.frontAxle.tire.wheel.compliance.'
    assert [values[prefix + f'translationStiffness[{i}]'] for i in (1, 2, 3)] == [1e6, 2e6, 3e6]
    assert [values[prefix + f'rotationStiffness[{i}]'] for i in (1, 2, 3)] == [1e5] * 3
    manifest['parameters'] = {key: {} for key in values if '.compliance.' not in key}
    with pytest.raises(ValueError, match='cannot be applied'):
        native_calibration.vehicle_overrides(data, manifest, Path(__file__).parents[1])


def test_linear_migration_preserves_each_axis_and_stores_only_tables():
    from bobsim.vehicle.bearing_curves import normalize
    value = {'enabled': True, 'translation_stiffness': {'x': 12345., 'y': 67890., 'z': 24680.}}
    normalize(value)
    assert 'translation_stiffness' not in value
    assert value['translation_tables']['x'] == [[-.001, -12.345], [0, 0], [.001, 12.345]]
    previous = copy.deepcopy(value)
    normalize(value)
    assert value == previous


@pytest.mark.parametrize('table', [[], [[0, 0]], [[0, 0], [0, 1]], [[0, 0], [1, -1]],
                                  [[-1, -1], [1, 1]], [[0, 0], [1, float('inf')]],
                                  [[0, 0], [True, 1]], [[0, 0]] * 65])
def test_invalid_bearing_curves_are_rejected(table):
    from bobsim.vehicle.bearing_curves import validate_table
    with pytest.raises(ValueError):
        validate_table(table)


def test_maneuver_bearing_tables_do_not_skip_mass_and_powertrain_setters(monkeypatch):
    from bobsim.vehicle.bearing_curves import center_stiffness
    data = vehicle()
    data['front']['wheel_compliance']['enabled'] = True
    rows = [[-.001, -200], [0, 0], [.001, 100], [.002, 2000]]
    data['front']['wheel_compliance']['translation_tables']['x'] = rows
    manifest = {'identity': {'kind': 'maneuver'}, 'parameters': Parameters(), 'structural': {}, 'derived': {}}
    monkeypatch.setattr(native_calibration, 'validate_overrides', lambda *args: None)
    values = native_calibration.vehicle_overrides(data, manifest, Path(__file__).parents[1])
    prefix = 'pVehicle.chassis.frontAxle.tire.wheel.compliance.'
    assert values[prefix + 'translationXPoints'] == 4
    assert values[prefix + 'translationXTable[4,2]'] == 2000
    assert values[prefix + 'translationXTable[64,2]'] == 0
    assert center_stiffness(rows) == 150000
    assert 'pVehicle.chassis.frontAxle.masses.unsprungMass.m' in values
    assert 'pVehicle.driveline.halfshaft.inertia' in values
