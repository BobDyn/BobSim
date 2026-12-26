"""Native calibration uses the same force curve and row count as the record."""
from pathlib import Path

import pytest
import yaml

from bobsim.interfaces.native import calibration as native_calibration
from bobsim.vehicle.damper_curves import resolve_damper_curve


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


def test_report_uses_the_verified_native_damper_rows():
    from bobsim.analyses.response.mbd._modelica_runner import _native_damper_curves
    from bobsim.analyses.response.mbd.modelica_overrides import OverridePlan

    prefix = "pVehicle.chassis.frontAxle.actuation.damper"
    compiled = {prefix + "Points": "2", prefix + "Table[1,1]": "-1",
                prefix + "Table[1,2]": "-500", prefix + "Table[2,1]": "1",
                prefix + "Table[3,1]": "0", prefix + "Table[3,2]": "0"}
    actual = _native_damper_curves(OverridePlan(
        already_compiled=compiled, written={prefix + "Table[2,2]": "300"}))
    assert actual["front"]["table"] == [[-1, -500], [1, 300]]
    assert "rear" not in actual
    assert _native_damper_curves(OverridePlan(already_compiled=compiled)) is None
    compiled[prefix + "Table[2,2]"] = "300"
    assert _native_damper_curves(OverridePlan(already_compiled=compiled)) == actual
    assert _native_damper_curves(OverridePlan(
        already_compiled=compiled, written={"useRuntimeDamperTables": "true"})) is None
