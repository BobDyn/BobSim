from pathlib import Path
import sys

import pytest

from bobsim.studies import config_io
from bobsim.vehicle import vehicle_io


@pytest.mark.parametrize("system", ["Darwin", "Windows", "Linux"])
def test_frozen_root_uses_platform_data_directory(monkeypatch, tmp_path, system):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(vehicle_io.platform, "system", lambda: system)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for name in ("BOBSIM_HOME", "BOBDYN_HOME", "LOCALAPPDATA", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    base = {
        "Darwin": "Library/Application Support",
        "Windows": "AppData/Local",
        "Linux": ".local/share",
    }[system]
    assert vehicle_io.repo_root() == tmp_path / base / "BobDyn/BobSim"


@pytest.mark.parametrize("variable", ["BOBSIM_HOME", "BOBDYN_HOME"])
@pytest.mark.parametrize("relative", [False, True])
def test_frozen_editor_and_workflows_share_runtime(monkeypatch, tmp_path, variable, relative):
    from app.server import runtime

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delenv("BOBSIM_HOME", raising=False)
    monkeypatch.setenv(variable, "runtime" if relative else str(tmp_path / "runtime"))
    if variable == "BOBDYN_HOME":
        monkeypatch.setenv("BOBSIM_HOME", "")
    monkeypatch.setattr(runtime, "_seed_runtime_root", lambda root: root.mkdir())
    monkeypatch.chdir(tmp_path)
    root = runtime._prepare_runtime_root()
    assert root == vehicle_io.repo_root() == Path.cwd()
    assert vehicle_io.vehicle_yaml_path() == root / "vehicle.yml"
    assert vehicle_io.tire_templates_root({}) == root / "bobsim/vehicle/tires"
    assert config_io.resolve("study.yml") == root / "study.yml"
    active = config_io.active_config_path("study.yml")
    active.parent.mkdir(parents=True)
    active.write_text("edited: true\n")
    assert config_io.resolve("study.yml") == active


def test_source_root_ignores_desktop_override(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.setenv("BOBSIM_HOME", str(tmp_path))
    assert vehicle_io.repo_root() == Path(vehicle_io.__file__).resolve().parents[2]


def test_frozen_response_reads_edited_inputs_and_writes_runtime_results(monkeypatch, tmp_path):
    from app.server import python_simulations

    source = vehicle_io.repo_root()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("BOBSIM_HOME", str(tmp_path / "runtime"))
    monkeypatch.setenv("BOBDYN_HOME", str(tmp_path / "legacy"))
    # A different cwd catches accidental dependence on the launch directory.
    monkeypatch.chdir(tmp_path)
    root = vehicle_io.repo_root()
    active = config_io.active_config_path("lap_time_eval_config.yml")
    active.parent.mkdir(parents=True)
    data = vehicle_io.load_yaml(source / "bobsim/analyses/lap/lap_time_eval_config.yml")
    data["qss"]["max_speed_mps"] = 17
    active.write_text(vehicle_io.dump_vehicle(data))
    (root / "vehicle.yml").write_text("vehicle: {name: Edited}\n")

    def simulate(path, scenario):
        assert path == active and scenario == "qss"
        assert vehicle_io.load_yaml(path)["qss"]["max_speed_mps"] == 17
        return dict(model_dof=None, qss_converged=True)

    def report(workflow, output, config, summary, *, vehicle_name):
        assert vehicle_name == "Edited"
        assert output == root / "bobsim/analyses/lap/results"
        output.mkdir(parents=True)
        (output / "qss_report.pdf").write_bytes(b"report fixture")

    monkeypatch.setattr(python_simulations, "run_lap_time_evaluation", simulate)
    monkeypatch.setattr(python_simulations, "build_lap_report", report)
    python_simulations.run("lap-qss")
    assert (root / "bobsim/analyses/lap/results/qss_report.pdf").is_file()
    assert not (tmp_path / "legacy").exists()


def test_frozen_workflow_defaults_stay_in_runtime(tmp_path):
    import os
    import subprocess

    for name in ("ggv", "ymd"):
        relative = Path(f"bobsim/analyses/{name}/{name}_config.yml")
        target = tmp_path / relative
        target.parent.mkdir(parents=True)
        target.write_bytes((vehicle_io.repo_root() / relative).read_bytes())

    checks = {
        "bobsim.analyses.ggv.ggv_generation": ["DEFAULT_GGV_CONFIG", "BUILD_DIR"],
        "bobsim.analyses.ymd.ymd_generation": ["DEFAULT_YMD_CONFIG", "BUILD_DIR"],
        "bobsim.analyses.envelope.vehicle_review.vehicle_review_sim": ["DEFAULT_CONFIG_PATH", "DEFAULT_RESULTS_DIR"],
        "bobsim.analyses.lap.lap_time_eval_sim": ["DEFAULT_CONFIG"],
        "bobsim.optimization.envelope._pipeline.sensitivity": ["ENVELOPE_CONFIG", "BUILD_DIR", "RESULTS_DIR"],
        "bobsim.optimization.response.solve_setup": ["CONFIG"],
        "bobsim.optimization.response.trade_study": ["DEFAULT_STUDY"],
        "bobsim.optimization.response.pipeline.compiler": ["STANDARD_DIR", "REPO_ROOT"],
        "bobsim.visualization.demo": ["OUT_DIR"],
    }
    script = f"""
import importlib
from pathlib import Path
import sys
sys.frozen = True
root = Path({str(tmp_path)!r})
for name, attributes in {checks!r}.items():
    module = importlib.import_module(name)
    for attribute in attributes:
        path = getattr(module, attribute)
        assert path.is_relative_to(root), (name, attribute, path)
"""
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True,
        cwd=vehicle_io.repo_root(), env={**os.environ, "BOBSIM_HOME": str(tmp_path)},
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_frozen_worker_stays_in_staged_case(monkeypatch, tmp_path):
    from app.server import app

    case = tmp_path / "case"
    case.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", ["BobSim", "--run-module", "app.server.study_workers"])
    monkeypatch.setenv("BOBSIM_HOME", str(tmp_path / "shared"))
    monkeypatch.setenv("BOBSIM_RUN_ROOT", str(case))
    monkeypatch.setattr(app, "_seed_runtime_root", lambda root: pytest.fail("unexpected reseed"))
    assert app._prepare_runtime_root() == Path.cwd() == vehicle_io.repo_root() == case
    assert not (tmp_path / "shared").exists()
