"""Exercise the driver export boundary without a Modelica compiler."""

import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import pytest

from bobsim.build import lite_build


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


@pytest.mark.skipif(lite_build.sys.platform != "linux", reason="Linux translation lock")
def test_managed_build_reuse_repair_and_failure_recovery(tmp_path, monkeypatch):
    from bobsim.build import dae_artifacts

    base = tmp_path / "vehicle"
    calls = []
    source = ["v1"]
    monkeypatch.setattr(lite_build, "_source_id", lambda: source[0])
    monkeypatch.setattr(dae_artifacts, "toolchain", lambda: {"version": "1"})
    monkeypatch.setattr(lite_build, "command", lambda stage, *args, **kwargs: [stage])
    monkeypatch.setattr(lite_build, "check_export", lambda path: path / "LiteDirect.fmu")

    def runtime(path):
        return {"bridge": path.with_name(path.name + ".native").joinpath("bridge").read_text()}

    def translate(command, **kwargs):
        calls.append(source[0])
        assert kwargs["env"]["BOBSIM_VEHICLE"] == ""
        stage = command[0]
        stage.mkdir()
        (stage / "LiteDirect.fmu").write_text(source[0])
        if source[0] == "failing":
            raise RuntimeError("Translation failed")
        native = stage.with_name(stage.name + ".native")
        native.mkdir()
        (native / "bridge").write_text(source[0])

    monkeypatch.setattr(lite_build, "_runtime_files", runtime)
    monkeypatch.setattr(lite_build.subprocess, "run", translate)
    archive = lite_build.ensure_base(base)
    assert archive.read_text() == "v1"
    assert lite_build.ensure_base(base) == archive and calls == ["v1"]
    (tmp_path / "vehicle.native/bridge").write_text("modified")
    assert not lite_build.current(base)
    lite_build.ensure_base(base)
    assert calls == ["v1", "v1"]
    archive.write_text("modified")
    assert not lite_build.current(base)
    assert lite_build.ensure_base(base).read_text() == "v1"
    source[0] = "failing"
    with pytest.raises(RuntimeError, match="Translation failed"):
        lite_build.ensure_base(base)
    assert archive.read_text() == "v1" and runtime(base)["bridge"] == "v1"
    source[0] = "v2"
    assert lite_build.ensure_base(base).read_text() == "v2"
    assert lite_build.current(base)
    assert not lite_build.current(base, low_speed=False)


def test_foreign_export_is_never_replaced(tmp_path, monkeypatch):
    base = tmp_path / "customer-build"
    base.mkdir()
    archive = base / "LiteDirect.fmu"
    archive.write_bytes(b"user data")
    monkeypatch.setattr(lite_build, "command", lambda *a, **k: pytest.fail("unexpected translation"))
    with pytest.raises((ValueError, FileNotFoundError)):
        lite_build.ensure_base(base)
    assert archive.read_bytes() == b"user data"


def test_frozen_module_flags_and_solver_paths(monkeypatch, tmp_path):
    import sys
    from app.server import app
    from app.desktop import desktop

    monkeypatch.setattr(sys, "argv", ["BobSim", "--run-module", "app.server.lite_setup", "--base", "vehicle"])
    assert app.parse_args().module_args == ["--base", "vehicle"]
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    with pytest.raises(SystemExit, match="Unknown compiled"):
        desktop._run_worker(tmp_path / "elsewhere" / "ray_retry.py")


def test_frozen_yaw_worker_finds_the_packaged_models_adapter(monkeypatch, tmp_path):
    """The model imports native.dae_system, which is one folder above the worker."""
    import sys
    from app.desktop import desktop

    native = tmp_path / "external/BobLib/Tools/native"
    native.mkdir(parents=True)
    (native / "dae_system.py").write_text("NAME = 'adapter'\n")
    worker = native / "native_ymd.py"
    worker.write_text("import pathlib, sys\nfrom native.dae_system import NAME\n"
                      "pathlib.Path(sys.argv[1]).write_text(NAME)\n")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", ["BobSim", str(worker), str(tmp_path / "out")])
    for name in ("native", "native.dae_system"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    desktop._run_worker(worker)
    assert (tmp_path / "out").read_text() == "adapter"
