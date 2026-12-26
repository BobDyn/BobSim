"""Coverage of the active vehicle to LiteDirect calibration boundary."""

from collections import defaultdict
import json
from pathlib import Path
import sys

import pytest

from app.server import compiled_studies
from bobsim.analyses.envelope import lite_setup


def test_table_recipe_keeps_cells_outside_edited_submatrix():
    root = "pVehicle.aero.myTable"
    defaults = {f"{root}[{i},{j}]": 10 * i + j for i in range(1, 3) for j in range(1, 4)}
    defaults.update({"pVehicle.axle.point[1]": 2, "pVehicle.axle.point[2]": 4})
    changes = {root + "[2,1]": 41., "pVehicle.axle.point[2]": 7., "pVehicle.motor.limit": 99.}
    recipe = lite_setup.nested(changes, defaults)
    assert recipe == {"pVehicle": {"aero": {"myTable": [[11, 12, 13], [41, 22, 23]]},
                                    "axle": {"point": [2, 7]}, "motor": {"limit": 99}}}
    with pytest.raises(ValueError, match="Incomplete"):
        lite_setup.nested({"pVehicle.axle.point[2]": 7.}, {"pVehicle.axle.point[2]": 4.})


def test_fixed_geometry_requires_matching_defaults():
    fields = {"mount": True, "rate": 32., "points": 7, "gain": 2.}
    parameters = {"rate": 30., "gain": 2.}
    fixed = {"mount": "true", "points": "7"}
    assert lite_setup.compare(fields, parameters, fixed) == ({"rate": 32.}, ["mount", "points"])
    for delta in (dict(mount=False), dict(points=8), dict(unknown=1.), dict(gain=float("inf"))):
        with pytest.raises(ValueError):
            lite_setup.compare(fields | delta, parameters, fixed)


def test_unsupported_architecture_stops_before_reading_the_archive(monkeypatch):
    monkeypatch.setattr(lite_setup, "architecture", lambda v: dict(lite_setup.SUPPORTED, differential="Open"))
    with pytest.raises(ValueError, match="architecture"):
        lite_setup.plan(Path("unused"), {})


@pytest.mark.parametrize("folders", [["Tests"], ["Tools/lite"], ["Tests", "Tools/lite"]])
def test_packager_follows_the_pinned_boblib_layout(tmp_path, monkeypatch, folders):
    monkeypatch.setattr(lite_setup, "repo_root", lambda: tmp_path)
    (tmp_path / "bobsim/analyses/envelope").mkdir(parents=True)
    (tmp_path / "bobsim/analyses/envelope/lite_setup.py").write_text("")
    for folder in folders:
        source = tmp_path / "external/BobLib" / folder / "build_lite_direct_fmu.py"
        source.parent.mkdir(parents=True)
        source.write_text(f"raise RuntimeError('packager from {folder}')\n")
    # The cache key follows the same file that the build imports.
    report = dict(base_sha256="base", fields_sha256="fields")
    before = lite_setup.setup_id(report)
    source.write_text(source.read_text() + "# edited\n")
    assert lite_setup.setup_id(report) != before

    base = tmp_path / "driving"
    base.mkdir()
    (base / "build.json").write_text(json.dumps(dict(model_sha256="same")))
    same = defaultdict(lambda: "same")
    monkeypatch.setattr(lite_setup, "plan", lambda *_: ({}, report, dict(source_sha256=same, packaged_sha256=same)))
    monkeypatch.setattr(lite_setup.cache, "digest", lambda _: "same")
    monkeypatch.setattr(sys, "path", sys.path[:])
    monkeypatch.delitem(sys.modules, "build_lite_direct_fmu", raising=False)
    with pytest.raises(RuntimeError, match=f"packager from {folders[-1]}"):
        lite_setup.build(base, {}, tmp_path / "output")


def test_missing_packager_names_the_submodule(tmp_path, monkeypatch):
    monkeypatch.setattr(lite_setup, "repo_root", lambda: tmp_path)
    with pytest.raises(ValueError, match="make init"):
        lite_setup.packager()


def test_graphical_setup_job_refuses_changes_since_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(compiled_studies.sys, "platform", "linux")
    base = tmp_path / "driver"
    (tmp_path / "driver.native/direct").mkdir(parents=True)
    (tmp_path / "driver.native/direct/system.json").write_text("{}")
    source = "a" * 64
    monkeypatch.setattr(compiled_studies, "sources", lambda: {source: base / "LiteDirect.fmu"})
    monkeypatch.setenv("BOBSIM_LITE_RESULTS", str(tmp_path))
    report = dict(base_sha256=source, fields_sha256="original", changed=["bias"], editable=2, fixed=["mount"])
    monkeypatch.setattr(lite_setup, "plan", lambda *args: ({}, report, {}))
    setup, archive = compiled_studies.catalog()["vehicles"]
    assert setup["base"] == archive["id"]
    body = dict(vehicle=setup["id"], base=source, speeds=[15], study="ymd", validation="qualified")
    job = compiled_studies.command(body)
    assert job.argv[2] == "app.server.lite_setup"
    assert job.argv[job.argv.index("--match") + 1] == lite_setup.setup_id(report)
    report["fields_sha256"] = "edited"
    with pytest.raises(ValueError, match="changed"):
        compiled_studies.command(body)


def test_variant_selection_is_bound_to_saved_inputs(tmp_path, monkeypatch):
    from app.server import studies

    monkeypatch.setattr(compiled_studies.sys, "platform", "linux")
    monkeypatch.setenv("BOBSIM_LITE_RESULTS", str(tmp_path))
    monkeypatch.setattr(studies, "root", lambda: tmp_path)
    base = tmp_path / "base"
    (tmp_path / "base.native/direct").mkdir(parents=True)
    (tmp_path / "base.native/direct/system.json").write_text("{}")
    key = "c" * 64
    monkeypatch.setattr(compiled_studies, "sources", lambda: {key: base / "LiteDirect.fmu"})
    original = compiled_studies.repo_root() / "vehicle.yml"
    before = original.read_bytes()
    sid, vid = "1" * 32, "2" * 32
    saved = tmp_path / f"{sid}.json"

    def publish(bias):
        variant = dict(id=vid, name="Braking", vehicle={"bias": bias})
        saved.write_text(json.dumps(dict(vehicles=[variant])))

    def plan(base, vehicle):
        return {}, dict(base_sha256=key, fields_sha256=str(vehicle.get("bias")),
                        changed=["bias"], editable=1, fixed=[]), {}

    monkeypatch.setattr(lite_setup, "plan", plan)
    publish(0.55)
    variant, setup, named = compiled_studies.catalog(sid, vid)["vehicles"]
    assert variant["name"].startswith("Study · Braking")
    assert variant["id"] != setup["id"] and named["id"] == key
    payload = dict(vehicle=variant["id"], base=key, study_id=sid, variant_id=vid, speeds=[15], study="ggv")
    command = compiled_studies.command(payload)
    start = command.argv.index("--study-vehicle")
    assert command.argv[start + 1:start + 3] == (sid, vid)
    assert "--vehicle" not in command.argv
    publish(0.6)
    with pytest.raises(ValueError, match="changed"):
        compiled_studies.command(payload)
    with pytest.raises(ValueError, match="Invalid Study"):
        compiled_studies.command(dict(payload, study_id="../private"))
    assert original.read_bytes() == before
