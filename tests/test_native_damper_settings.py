"""Native calibration uses the same force curve and row count as the record."""
from pathlib import Path

import pytest
import yaml

from simulations.response.native import calibration as native_calibration
from common.damper_curves import resolve_damper_curve


@pytest.mark.parametrize("inline", [False, True])
def test_native_damper_rows_match_record(monkeypatch, inline):
    root = Path(__file__).resolve().parents[1]
    vehicle = yaml.safe_load((root / "vehicle.yml").read_text())
    shock = vehicle["front"]["actuation"]["shock"]
    if inline:
        shock.pop("damper")
        shock["damper_table"] = {"table": [[-1, -500], [0, 0], [1, 300]]}
    expected = resolve_damper_curve(shock).table

    class Parameters(dict):
        def __contains__(self, key):
            return True

    manifest = {"identity": {"kind": "knc-front"}, "parameters": Parameters()}
    monkeypatch.setattr(native_calibration, "validate_overrides", lambda *_: None)
    actual = native_calibration.vehicle_overrides(vehicle, manifest, root)
    prefix = "pVehicle.chassis.frontAxle.actuation.damper"
    assert actual[prefix + "Points"] == len(expected)
    for row, (velocity, force) in enumerate(expected, start=1):
        assert actual[f"{prefix}Table[{row},1]"] == velocity
        assert actual[f"{prefix}Table[{row},2]"] == force
