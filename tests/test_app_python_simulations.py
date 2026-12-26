from __future__ import annotations

import json
import re

import pytest
import yaml

from app.server import app, python_simulations
from bobsim.studies import config_io


COMPILED_WORKFLOWS = ("ggv", "ymd", "lap-qss")


def test_compiled_workflows_can_use_prepared_binaries(monkeypatch):
    monkeypatch.setattr(app, "external_toolchain_available", lambda: False)
    for name in COMPILED_WORKFLOWS:
        workflow = next(item for item in app.WORKFLOWS if item.id == name)
        payload = app.workflow_payload(workflow)
        assert payload["available"]
        assert not payload["requires_mbd"]
        assert payload["model"]["engine"] == "BobLib.LiteDirect"
        assert payload["model"]["model_dofs"] == []
    from app.server import native_preparation
    from bobsim.analyses.maneuver import native as native_response
    monkeypatch.setattr(native_preparation, "missing", lambda *_: [])
    monkeypatch.setattr(native_response, "unavailable_reason", lambda vehicle: "")
    assert app.workflow_available(next(w for w in app.WORKFLOWS if w.id == "transient"))


@pytest.mark.parametrize("workflow_id", ("reduced-step-steer", "reduced-ramp-steer", "lap-qss", "lap-transient"))
def test_model_label_and_archive_use_active_dof(tmp_path, monkeypatch, workflow_id):
    monkeypatch.setattr(app, "ROOT", tmp_path)
    workflow = next(item for item in app.WORKFLOWS if item.id == workflow_id)
    seed = tmp_path / workflow.config
    seed.parent.mkdir(parents=True)
    seed.write_text("model_dof: 3\n")
    active = config_io.active_config_path(seed, root=tmp_path)
    active.parent.mkdir(parents=True)
    active.write_text("model_dof: 14\n")
    payload = app.workflow_payload(workflow)
    assert payload["model"]["model_dofs"] == [14]
    snapshot = app.capture_workflow_inputs(workflow_id)
    assert snapshot["model"] == payload["model"]
    assert yaml.safe_load(snapshot["config_text"])["model_dof"] == 14
    assert seed.read_text() == "model_dof: 3\n"


def test_invalid_dof_is_rejected_without_changing_config(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "ROOT", tmp_path)
    seed = tmp_path / app.BASE_CONFIG_SPECS["reduced-step-steer"].path
    seed.parent.mkdir(parents=True)
    seed.write_text("model_dof: 6\n")
    with pytest.raises(ValueError, match="Model DOF"):
        app.patch_config("reduced-step-steer", {json.dumps(["model_dof"]): "7"})
    active = config_io.active_config_path(seed, root=tmp_path)
    assert yaml.safe_load(active.read_text())["model_dof"] == 6
    with pytest.raises(ValueError, match="Model DOF"):
        app.save_raw_config("reduced-step-steer", "model_dof: 6.5\n")
    assert yaml.safe_load(active.read_text())["model_dof"] == 6
    assert app.patch_config("reduced-step-steer", {json.dumps(["model_dof"]): "10"})["data"]["model_dof"] == 10


@pytest.mark.parametrize("workflow", ("lap-transient", "reduced-step-steer", "reduced-ramp-steer", "maneuver"))
def test_retired_simulations_preserve_archives_but_reject_execution(workflow):
    with pytest.raises(ValueError, match="Retired"):
        python_simulations.run(workflow)
    assert not app.workflow_available(next(item for item in app.WORKFLOWS if item.id == workflow))


@pytest.mark.parametrize("scenario", ("qss",))
def test_lap_dispatches_selected_scenario_and_rejects_incomplete_run(tmp_path, monkeypatch, scenario):
    monkeypatch.setattr(python_simulations, "repo_root", lambda: tmp_path)
    active = config_io.active_config_path("lap_time_eval_config.yml", root=tmp_path)
    active.parent.mkdir(parents=True)
    active.write_text("model_dof: 6\noutput:\n  directory: results\n")
    (tmp_path / "vehicle.yml").write_text("vehicle:\n  name: Fixture\n")
    reports = []
    monkeypatch.setattr(python_simulations, "build_lap_report", lambda *args, **kwargs: reports.append(args))
    seen = []

    def simulate(config, **kwargs):
        seen.append((config, kwargs))
        return {"model_dof": 6, "qss_converged": scenario == "transient", "transient_success": True,
                "transient_completed_lap": False}

    monkeypatch.setattr(python_simulations, "run_lap_time_evaluation", simulate)
    with pytest.raises(RuntimeError):
        python_simulations.run(f"lap-{scenario}")
    assert seen == [(active, {"scenario": scenario})]
    assert reports[0][0] == f"lap-{scenario}"
    assert reports[0][1] == tmp_path / "results"


def test_every_simulation_registers_a_pdf_report():
    for workflow in app.WORKFLOWS:
        if workflow.group in {"standard", "response", "envelope", "lap"}:
            assert any(output.kind == "pdf" for output in workflow.outputs), workflow.id


@pytest.mark.parametrize("scenario, pages", (("qss", 4), ("transient", 5)))
def test_lap_reports_include_reference_and_transient_pages(tmp_path, scenario, pages):
    import pandas as pd

    from bobsim.reporting.lap_report import build_lap_report

    pd.DataFrame({
        "station_m": [0, 10, 20], "x_m": [0, 10, 0], "y_m": [0, 5, 0],
        "speed_mps": [8, 9, 8], "ax_mps2": [0, 1, -1], "ay_mps2": [1, 2, 1],
        "curvature_per_m": [0.01, 0.02, 0.01],
    }).to_csv(tmp_path / "qss_lap.csv", index=False)
    pd.DataFrame({
        "time_s": [0, 1, 2], "speed_mps": [8, 8.5, 8], "steering_rad": [0, 0.02, 0.01],
        "lateral_error_m": [0, 0.1, 0.05], "yaw_rate_radps": [0, 0.1, 0.05],
    }).to_csv(tmp_path / "transient_lap.csv", index=False)
    summary = {
        "model_dof": 6, "qss_converged": True, "line_optimizer_converged": True,
        "line_mode": "minimum_curvature", "track_length_m": 20,
        "optimized_qss_lap_time_s": 2, "effective_drive_power_limit_w": 80000,
        "ggv_provenance": {"status": "verified"}, "transient_success": True,
        "transient_completed_lap": False, "transient_lap_time_s": 2.2,
        "transient_lap_delta_s": 0.2, "transient_max_abs_lateral_error_m": 0.1,
    }
    report = build_lap_report(
        f"lap-{scenario}", tmp_path, {"track": {"boundary_csv": "fixture.csv"}}, summary,
        vehicle_name="Report layout fixture",
    ).read_bytes()
    assert report.startswith(b"%PDF")
    assert len(re.findall(rb"/Type /Page\b", report)) == pages


def test_mbd_step_dispatch_uses_its_active_config(tmp_path, monkeypatch):
    from bobsim.analyses.maneuver import native as native_response

    monkeypatch.setattr(python_simulations, "repo_root", lambda: tmp_path)
    active = config_io.active_config_path("step_steer_config.yml", root=tmp_path)
    active.parent.mkdir(parents=True)
    active.write_text("test:\n  run_step: true\n  run_continuous_sine: false\n")
    seen = []
    monkeypatch.setattr(native_response, "run", lambda workflow, config_path: seen.append(config_path))
    python_simulations.run("mbd-step-steer")
    assert seen == [active]


def test_mbd_step_builds_only_step_cases(monkeypatch):
    from bobsim.analyses.response.mbd.transient.transient_eval_sim import ModelicaRunner, TransientEvalSim

    monkeypatch.setattr(ModelicaRunner, "from_config", lambda config: None)
    path = app.ROOT / app.BASE_CONFIG_SPECS["mbd-step-steer"].path
    config = yaml.safe_load(path.read_text())
    cases, metadata = TransientEvalSim(config).build_cases()
    assert cases
    assert len(cases) == len(config["test"]["testVel"])
    assert all(item["mode"] == "step" for item in metadata)
    assert all(case["useMode"] == 2 for case in cases)
    assert config["report"]["output_path"].endswith("/step_steer_report.pdf")
    assert "run-mbd-step-steer" not in app.MODELICA_RUN_TARGETS_BY_ACTION


def test_legacy_ramp_keeps_its_end_when_simulation_duration_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "ROOT", tmp_path)
    seed = tmp_path / app.BASE_CONFIG_SPECS["reduced-ramp-steer"].path
    seed.parent.mkdir(parents=True)
    seed.write_text("model_dof: 14\nstart_time_s: 1\nstop_time_s: 5\n")
    payload = app.config_payload("reduced-ramp-steer")
    assert payload["data"]["ramp_end_time_s"] == 5
    updated = app.patch_config("reduced-ramp-steer", {json.dumps(["stop_time_s"]): 20})
    assert updated["data"]["ramp_end_time_s"] == 5
    assert updated["data"]["stop_time_s"] == 20


@pytest.mark.parametrize('workflow_id', ('reduced-step-steer', 'reduced-ramp-steer'))
def test_app_kinematics_selection_is_automatic(tmp_path, monkeypatch, workflow_id):
    monkeypatch.setattr(app, 'ROOT', tmp_path)
    seed = tmp_path / app.BASE_CONFIG_SPECS[workflow_id].path
    seed.parent.mkdir(parents=True)
    seed.write_text('model_dof: 6\nstop_time_s: 1\nkinematics_mode: nonlinear\n')
    payload = app.config_payload(workflow_id)
    assert payload['data']['kinematics_mode'] == 'lookup'
    assert all(field['path'] != ['kinematics_mode'] for field in payload['fields'])


@pytest.mark.parametrize("workflow_id", ("maneuver", "reduced-step-steer", "reduced-ramp-steer"))
def test_app_response_rejects_reduced_models_even_with_modelica_available(monkeypatch, workflow_id):
    monkeypatch.setattr(app, "external_toolchain_available", lambda: True)
    workflow = next(item for item in app.WORKFLOWS if item.id == workflow_id)
    payload = app.workflow_payload(workflow)
    assert not payload["available"]
    assert "Modelica" in payload["unavailable_reason"]
    with pytest.raises(RuntimeError, match="Modelica"):
        app.start_workflow(workflow_id)
    with pytest.raises(RuntimeError, match="Modelica"):
        app.start_job(workflow.actions[-1])
