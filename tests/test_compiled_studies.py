"""Trusted builds, job submission and publication rules for the study window."""

import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from app.server import compiled_studies as studies


@pytest.fixture
def export(tmp_path, monkeypatch):
    monkeypatch.setattr(studies.sys, "platform", "linux")
    parent = tmp_path / "driver"
    parent.mkdir()
    archive = parent / "LiteDirect.fmu"
    archive.write_bytes(b"compiler output")
    monkeypatch.setenv("BOBSIM_LITE_BUILDS", str(parent))
    monkeypatch.setenv("BOBSIM_LITE_RESULTS", str(tmp_path / "published"))
    from bobsim.analyses.envelope import catalog
    monkeypatch.setattr(catalog, "check_export", lambda folder: folder / archive.name)
    return archive


def test_job_uses_host_selected_calibration_and_track(export, monkeypatch):
    catalog = studies.catalog()
    key = catalog["vehicles"][0]["id"]
    track = catalog["tracks"][0]
    request = dict(vehicle=key, study="lap", speeds=[10, 15], width=1.42, track=track)
    spec = studies.command(request)
    assert spec.id == "lite-lap"
    assert "--wide-front-fit" not in spec.argv
    assert "--wide-front-fit" in studies.command(dict(request, front_fit="wide")).argv
    assert str(export) in spec.argv
    assert spec.env["BOBSIM_LITE_SHA256"] == key
    assert spec.argv[spec.argv.index("--directions") + 1] == "8"
    assert spec.argv[spec.argv.index("--validation") + 1] == "auto"
    assert spec.argv[spec.argv.index("--track") + 1] == str(studies.tracks()[track])
    monkeypatch.setattr(studies.actions, "action_available", lambda action: True)
    monkeypatch.setattr(studies.actions, "_launch_job", lambda actions, *args: actions[0])
    assert studies.start(request) == spec
    export.write_bytes(b"rebuilt")
    with pytest.raises(ValueError, match="changed"):
        studies.command(request)


@pytest.mark.parametrize("change", [
    dict(vehicle="/any.fmu"), dict(study="unsupported"), dict(validation="off"), dict(speeds=["--out"]),
    dict(speeds=[15, 15]), dict(speeds=[True]), dict(speeds=[float("nan")]), dict(speeds=[1] * 33),
    dict(front_fit="unsafe"), dict(study="ymd", front_fit="wide"),
    dict(method="unknown"), dict(directions=7), dict(study="lap", width=1.42, track="../file"),
    dict(method="fixed_ay", ay_max=14.4, ay_points=20),
])
def test_browser_cannot_select_files_or_skip_validation(export, change):
    request = dict(vehicle=studies.cache.digest(export), study="ggv", speeds=[10, 15])
    with pytest.raises(ValueError):
        studies.command(request | change)


def test_table_only_serves_published_unchanged_runs(export):
    folder = studies.directory() / ("ggv-" + "a" * 32)
    folder.mkdir(parents=True)
    table = folder / "ggv.csv"
    table.write_text("speed_mps\n15\n")
    summary = dict(study="ggv", model="BobLib.LiteDirect", archive_sha256=studies.cache.digest(export),
                   validation="paired", csv_sha256=studies.cache.digest(table), speeds_mps=[15], wall_s=1.)
    report = folder / "summary.json"
    report.write_text(json.dumps(dict(summary, parity=dict(passed=False))))
    assert not studies.catalog()["runs"]
    with pytest.raises(ValueError):
        studies.result(folder.name)
    report.write_text(json.dumps(dict(summary, parity=dict(passed=True))))
    assert studies.catalog()["runs"][0]["id"] == folder.name
    assert studies.result(folder.name) == table
    for name in ("../" + folder.name, ".pending-" + folder.name, "ggv-../file"):
        with pytest.raises(ValueError):
            studies.result(name)
    table.write_text("modified")
    with pytest.raises(ValueError, match="changed"):
        studies.result(folder.name)
    table.unlink()
    table.symlink_to(export)
    with pytest.raises(ValueError):
        studies.result(folder.name)


def test_compiled_app_and_studies_import_without_legacy_engines():
    subprocess.run([sys.executable, "-c", """
import sys
sys.modules["engines.dynpy"] = None
sys.modules["engines.kinpy"] = None
import app.server.app
import app.server.compiled_studies
import app.server.python_simulations
import bobsim.interfaces.equations.__main__
import bobsim.analyses.envelope.vehicle_yaml
import bobsim.optimization.envelope._pipeline.sensitivity
import app.desktop.bundle_smoke
import bobsim.visualization.archived_response
from pathlib import Path
from bobsim.analyses.four_post.shark_overlay_report import kinematic_payload
try:
    kinematic_payload(Path("vehicle.yml"), "hardpoints")
except ValueError:
    pass
else:
    raise AssertionError("An independent suspension solver was selected")
from bobsim.analyses.ggv import ggv_generation
from bobsim.analyses.ymd import ymd_generation
assert not hasattr(ggv_generation, 'generate_ggv')
assert not hasattr(ymd_generation, 'generate_ymd')
"""], cwd=Path(__file__).resolve().parents[1], check=True)


def test_standard_targets_use_selected_export():
    if sys.platform != "linux":
        pytest.skip("Linux compiled studies")
    result = subprocess.run(
        ["make", "-n", "RUN=", "envelope-all", "lap-eval-qss", "FMU=MyCar.fmu", "NATIVE_WIDTH=1.42"],
        text=True, capture_output=True, check=True, cwd=Path(__file__).resolve().parents[1],
    )
    for kind in ("ggv", "ymd", "lap"):
        assert f'bobsim.interfaces.equations {kind} "MyCar.fmu"' in result.stdout
    assert result.stdout.count("--ay-max") == 1
    assert "--directions 8" in result.stdout and "--width 1.42" in result.stdout
    assert "lap_time_eval_sim" not in result.stdout


def test_standard_targets_prefer_installed_setup(tmp_path):
    if sys.platform != "linux":
        pytest.skip("Linux compiled studies")
    base = tmp_path / "driving"
    base.mkdir()
    (base / "LiteDirect.fmu").touch()
    direct = tmp_path / "driving.native/direct"
    direct.mkdir(parents=True)
    (direct / "system.json").touch()

    def dry_run(*args):
        return subprocess.run(
            ["make", "-n", "RUN=", f"LITE_BASE={base}", *args], text=True, capture_output=True,
            check=True, cwd=Path(__file__).resolve().parents[1],
        ).stdout

    studies = dry_run("envelope-all", "lap-eval-qss", "NATIVE_WIDTH=1.42")
    assert studies.count("app.server.lite_setup") == 3
    assert "--speeds 5 6 10 13 14 15 30 35 --workers" in studies
    for kind in ("ggv", "ymd", "lap"):
        assert f"--study {kind}" in studies
    for goal in (("FMU=", "envelope-ggv"), ("lap-eval-qss", "LAP_DOF=6"), ("reduced-eval",)):
        with pytest.raises(subprocess.CalledProcessError):
            dry_run(*goal)
    assert "app.server.lite_setup" not in dry_run("native-ggv")
    assert "driver.compiled" in dry_run("lap-eval-transient")
    assert "--study lap" in dry_run("lap-eval")
    assert "driver.compiled" in dry_run("lap-eval", "LAP_SCENARIO=transient")
    both = dry_run("lap-eval", "LAP_SCENARIO=both")
    assert "--study lap" in both and "driver.compiled" in both
    assert "app.server.lite_setup" in dry_run("lap-eval-qss", f"LITE_BASE={tmp_path}/missing")


@pytest.mark.parametrize("path,pattern", [
    ("Makefile", r"LITE_LAP_SPEEDS := ([\d ]+)"),
    ("bobsim/analyses/ggv/ggv_config.yml", r"speeds_mps: \[([\d, ]+)\]"),
    ("app/desktop/example.py", r'"--speeds", ([\d", ]+), "--directions"'),
    ("app/ui/static/compiled_studies.js", r"value\('study'\) === 'lap' \? '([\d ]+)'"),
])
def test_every_default_lap_uses_the_same_speed_grid(path, pattern):
    """The lap needs a grid speed below its slowest corner, so one stale copy breaks that entry point."""
    from bobsim.analyses.envelope.compiled_case import SPEEDS

    text = (Path(__file__).resolve().parents[1] / path).read_text()
    assert [int(v) for v in re.findall(r"\d+", re.search(pattern, text).group(1))] == SPEEDS


def test_driver_selection_and_repeat_evidence(export, monkeypatch):
    from bobsim.analyses.driver import compiled

    monkeypatch.setattr(compiled, "resources", lambda year: (export, export) if year == "2019" else (
        pytest.fail("Unexpected course")))
    key = studies.cache.digest(export)
    request = dict(study="driver", year="2019", vehicle=key)
    spec = studies.command(request)
    assert spec.id == "lite-driver" and str(export) in spec.argv
    assert spec.argv[spec.argv.index("--sha256") + 1] == key
    with pytest.raises(ValueError):
        studies.command(dict(request, speeds=[15]))
    with pytest.raises(ValueError):
        studies.command(dict(request, track="/untrusted"))
    folder = studies.directory() / ("driver-" + "b" * 32)
    (folder / "stint").mkdir(parents=True)
    csv = folder / "driver.csv"
    csv.write_text("time_s,distance_m\n0,0\n")
    path = folder / "stint/timing.json"
    info = dict(clean=True, repeat_verified=True, fmu_sha256=key,
                telemetry_sha256=studies.cache.digest(csv), lap_s=110.)
    path.write_text(json.dumps(info))
    report = dict(study="driver", validation="repeat", archive_sha256=key, model="BobLib.LiteDirect",
                  csv_sha256=studies.cache.digest(csv), lap_time_s=110., timing_sha256=studies.cache.digest(path))
    (folder / "summary.json").write_text(json.dumps(report))
    assert studies.result(folder.name) == csv
    for change in (dict(clean=False), dict(repeat_verified=False), dict(fmu_sha256="wrong"), dict(lap_s=109.)):
        path.write_text(json.dumps(dict(info, **change)))
        (folder / "summary.json").write_text(json.dumps(dict(report, timing_sha256=studies.cache.digest(path))))
        with pytest.raises(ValueError):
            studies.result(folder.name)


def test_new_graph_requires_one_build_for_every_vehicle(export, monkeypatch):
    import yaml
    from bobsim.analyses.envelope import compiled_case

    def plan(base, vehicle):
        assert base == export.parent
        if not vehicle["supported"]:
            raise ValueError("Unavailable architecture")

    monkeypatch.setattr(studies.lite_setup, "plan", plan)
    vehicle = {"supported": True}
    item = dict(workflow_id="ggv", config_text="original")
    compiled_case.select(item, [vehicle, {"supported": False}])
    assert item == dict(workflow_id="ggv", config_text="original")
    compiled_case.select(item, [vehicle, vehicle])
    assert item["model"]["engine"] == compiled_case.ENGINE
    config = yaml.safe_load(item["config_text"])
    assert config["base"] == studies.cache.digest(export)
    settings = compiled_case.settings("ggv", config)
    assert settings.directions == 8 and settings.speeds == compiled_case.SPEEDS
    assert settings.validation == "auto" and not settings.allow_inner
    item = dict(workflow_id="ymd")
    compiled_case.select(item, [vehicle])
    ymd = compiled_case.settings("ymd", yaml.safe_load(item["config_text"]))
    assert ymd.speeds == [15]


@pytest.mark.parametrize("change", [
    {"speeds_mps": []}, {"speeds_mps": [True]}, {"speeds_mps": [15, 15.000001]},
    {"speeds_mps": [float("nan")]}, {"speeds_mps": [0]}, {"directions": 6},
    {"directions": True}, {"directions": 364}, {"model_dof": 3}, {"allow_inner": True},
])
def test_compiled_graph_rejects_ambiguous_or_unqualified_settings(change):
    from bobsim.analyses.envelope import compiled_case

    generation = dict(speeds_mps=[15], directions=8)
    generation.update(change)
    with pytest.raises(ValueError):
        compiled_case.settings("ggv", dict(engine=compiled_case.ENGINE, generation=generation))


def test_graph_refuses_a_changed_calibration_or_missing_proof(tmp_path, monkeypatch):
    from bobsim.analyses.envelope import compiled_case
    from bobsim.interfaces.equations import lite, qualification
    from bobsim.interfaces.equations import __main__ as runner

    vehicle = tmp_path / "vehicle.yml"
    vehicle.write_text("example")
    config = dict(engine=compiled_case.ENGINE, generation=dict(speeds_mps=[15], directions=8))
    archive = tmp_path / "LiteDirect.fmu"
    archive.write_bytes(b"compiled")
    monkeypatch.setattr(compiled_case, "_plan", lambda *args: (tmp_path, {}))
    monkeypatch.setattr(studies.lite_setup, "cached_export", lambda *args: archive)
    monkeypatch.setattr(compiled_case.compiled_studies, "directory", lambda: tmp_path)
    monkeypatch.setattr(lite, "prepare", lambda *args: ("solver", "reference"))
    monkeypatch.setattr(runner, "study_identity", lambda args, package, *rest: dict(solver=package))
    monkeypatch.setattr(qualification, "find", lambda *args: None)
    run_id = "ggv-" + "a" * 32
    folder = tmp_path / run_id
    folder.mkdir()
    csv = folder / "ggv.csv"
    csv.write_text("verified")
    digest = studies.cache.digest(csv)
    report = dict(study="ggv", validation="paired", parity=dict(passed=True), model=compiled_case.ENGINE,
                  csv_sha256=digest, archive_sha256=studies.cache.digest(archive), directions=8,
                  speeds_mps=[15], fingerprint=studies.cache.key(dict(solver="solver")))
    (folder / "summary.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="qualification changed"):
        compiled_case.verify(config, vehicle, run_id, digest)
    monkeypatch.setattr(qualification, "find", lambda *args: {"run": run_id})
    compiled_case.verify(config, vehicle, run_id, digest)
    archive.write_bytes(b"updated")
    with pytest.raises(ValueError, match="calibration"):
        compiled_case.verify(config, vehicle, run_id, digest)


def test_empty_catalog_prepares_the_current_vehicle_without_legacy_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(studies.sys, "platform", "linux")
    monkeypatch.delenv("BOBSIM_LITE_BUILDS", raising=False)
    monkeypatch.setattr(studies, "sources", lambda: {})
    monkeypatch.setattr(studies, "directory", lambda: tmp_path / "studies")
    monkeypatch.setattr(studies, "base_directory", lambda: tmp_path / "driving")
    monkeypatch.setattr(studies.lite_setup, "inputs", lambda vehicle: {"pVehicle.test": 42})
    option = studies.catalog()["vehicles"][0]
    assert option["pending"] and option["base"] == "auto"
    request = dict(study="ymd", vehicle=option["id"], base="auto", speeds=[15], validation="auto")
    action = studies.command(request)
    assert "app.server.lite_setup" in action.argv and str(tmp_path / "driving") in action.argv
    monkeypatch.setattr(studies.lite_setup, "inputs", lambda vehicle: {"pVehicle.test": 43})
    with pytest.raises(ValueError, match="changed"):
        studies.command(request)


@pytest.mark.parametrize("config", [
    "engine: DynPy\nmodel_dof: 14",
    "model_dof: 6",
    "engine: BobLib.LiteDirect\nevent: {drive_power_limit_w: 75000}",
])
def test_linked_map_keeps_incompatible_lap_settings_intact(config):
    from app.server.data_services import _inherit_ggv_fidelity

    lap = dict(id="lap", workflow_id="lap-qss", ggv_source_id="map", config_text=config)
    source = dict(id="map", workflow_id="ggv", config_text="engine: BobLib.LiteDirect")
    _inherit_ggv_fidelity([lap, source])
    assert lap["config_text"] == config
    assert "model" not in lap


@pytest.mark.parametrize(("kind", "samples"), [
    ("ggv", "speed_mps,ay_mps2,ax_accel_mps2,ax_brake_mps2\n15,0,10,-20\n"),
    ("ymd", "speed,beta_deg,steering_deg,ay,yaw_moment_Nm,residual_max\n15,0,0,0,0,0\n"),
])
def test_compiled_report_names_formulation_and_speed(tmp_path, monkeypatch, kind, samples):
    """Keep the internal archive identifier out of the user-facing PDF title."""
    from matplotlib.backends.backend_pdf import PdfPages
    from bobsim.analyses.envelope import compiled_case

    source = tmp_path / "samples.csv"
    source.write_text(samples)
    titles = []
    save_page = PdfPages.savefig

    def inspect_page(pdf, figure):
        titles.append(figure.axes[0].get_title(loc="left").split())
        save_page(pdf, figure)

    monkeypatch.setattr(PdfPages, "savefig", inspect_page)
    compiled_case._report(kind, source, tmp_path, {"validation": "paired"})
    assert titles == [["BobLib", "Lite", "/", kind.upper(), "/", "15", "m/s"]]
    assert (tmp_path / f"{kind}_report.pdf").read_bytes().startswith(b"%PDF")
