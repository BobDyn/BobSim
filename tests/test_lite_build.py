"""Exercise the driver export boundary without a Modelica compiler."""

import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import pytest

from common import lite_build


def test_recipe_and_study_yaml_are_distinct(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOBSIM_VEHICLE", raising=False)
    recipe = tmp_path / "record.json"
    recipe.write_text('{"pVehicle": {}}')
    cmd = lite_build.command(tmp_path / "out", recipe, True)
    assert "--direct-fmu" in cmd and "--low-speed-relaxation" in cmd
    assert cmd[-2:] == ["--config", str(recipe)]
    monkeypatch.setenv("BOBSIM_VEHICLE", "other.yml")
    with pytest.raises(ValueError, match="BOBSIM_VEHICLE"):
        lite_build.command(tmp_path, None, False)


@pytest.mark.parametrize("missing", ["", "handwheelTorque", "brakePedalCommand"])
def test_archive_contract(tmp_path: Path, missing: str) -> None:
    root = ET.Element("fmiModelDescription", fmiVersion="2.0", guid="x", modelName="BobLib.LiteDirect")
    ET.SubElement(root, "CoSimulation", modelIdentifier="LiteDirect", canInterpolateInputs="true")
    fields = ET.SubElement(root, "ModelVariables")
    for role, names in (("input", lite_build.INPUTS), ("output", lite_build.OUTPUTS)):
        for name in names - {missing}:
            ET.SubElement(ET.SubElement(fields, "ScalarVariable", name=name, causality=role), "Real")
    fmu = tmp_path / "LiteDirect.fmu"
    with ZipFile(fmu, "w") as package:
        package.writestr("modelDescription.xml", ET.tostring(root))
        package.writestr("binaries/linux64/LiteDirect.so", b"fixture")
    report = {"guid": "x", "archive_sha256": hashlib.sha256(fmu.read_bytes()).hexdigest(), "schema_issues": []}
    (tmp_path / "build.json").write_text(json.dumps(report))
    if missing:
        with pytest.raises(ValueError, match=missing):
            lite_build.check_export(tmp_path)
    else:
        assert lite_build.check_export(tmp_path) == fmu
        fmu.write_bytes(b"changed")
        with pytest.raises(ValueError, match="Archive differs"):
            lite_build.check_export(tmp_path)
