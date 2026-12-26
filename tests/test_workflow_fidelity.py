from pathlib import Path

import pytest
import yaml

from app.server import data_services
from app.server.registry import build_workflows


def test_model_selection_is_captured_before_config_changes(tmp_path: Path, monkeypatch) -> None:
    workflow = next(item for item in build_workflows() if item.id == "ggv")
    path = tmp_path / str(workflow.config)
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump({"generation": {"model_dof": 6}}))
    monkeypatch.setattr(data_services, "ROOT", tmp_path)
    monkeypatch.setattr(data_services, "WORKFLOWS", (workflow,))
    captured = data_services.capture_workflow_inputs(workflow.id)
    path.write_text(yaml.safe_dump({"generation": {"model_dof": 14}}))
    assert captured["model"]["fidelity"] == "6 DOF QSS"
    assert data_services.workflow_model(workflow, root=tmp_path)["fidelity"] == "14 DOF QSS"
    assert captured["model"]["engine"] == "DynPy"
    assert captured["model"]["runtime"] == "Python"


def test_mbd_workflows_identify_compiled_runtime(tmp_path: Path) -> None:
    workflow = next(item for item in build_workflows() if item.id == "four-post")
    model = data_services.workflow_model(workflow, root=tmp_path)
    assert model["engine"] == "BobLib"
    assert model["fidelity"] == "MBD"
    assert model["runtime"] == "OpenModelica compiled executable"
    assert model["model_dofs"] == []


@pytest.mark.parametrize("kind", ["ggv", "ymd"])
def test_stale_active_file_cannot_relabel_a_compiled_run(tmp_path, monkeypatch, kind):
    workflow = next(item for item in build_workflows() if item.id == kind)
    monkeypatch.setattr(data_services, "ROOT", tmp_path)
    monkeypatch.setattr(data_services, "WORKFLOWS", (workflow,))
    seed = tmp_path / workflow.config
    seed.parent.mkdir(parents=True)
    seed.write_text("engine: BobLib.LiteDirect\n")
    stale = data_services.config_io.active_config_path(seed, root=tmp_path)
    stale.parent.mkdir(parents=True)
    stale.write_text("generation: {model_dof: 6}\n")
    captured = data_services.capture_workflow_inputs(kind)
    assert captured["model"]["engine"] == workflow.engine == "BobLib.LiteDirect"
    assert stale.read_text() == "generation: {model_dof: 6}\n"


@pytest.mark.parametrize("kind", ["ggv", "ymd", "lap-qss"])
def test_current_editors_reject_retired_settings_before_writing(tmp_path, monkeypatch, kind):
    spec = data_services.BASE_CONFIG_SPECS[kind]
    path = tmp_path / "study.yml"
    source = (Path(__file__).parents[1] / spec.path).read_text()
    path.write_text(source)
    monkeypatch.setattr(data_services, "_config_file_path", lambda _: path)
    data_services._validate_study_config(kind, yaml.safe_load(source))
    with pytest.raises(ValueError, match="Archived DynPy"):
        data_services.save_raw_config(kind, "generation: {model_dof: 6}\n")
    with pytest.raises(ValueError, match="Archived DynPy"):
        data_services._patched_data(spec, {"model_dof": 6}, {})
    assert path.read_text() == source


def test_loading_a_saved_legacy_source_preserves_both_files(tmp_path, monkeypatch):
    monkeypatch.setattr(data_services, "WORKFLOWS", build_workflows())
    monkeypatch.setattr(data_services, "ROOT", tmp_path)
    spec = data_services.BASE_CONFIG_SPECS["ggv"]
    target = tmp_path / spec.path
    target.parent.mkdir(parents=True)
    original = (Path(__file__).parents[1] / spec.path).read_text()
    target.write_text(original)
    source = data_services._saved_sim_config_dir("ggv") / "old.yml"
    source.write_text("generation: {model_dof: 6}\n")
    with pytest.raises(ValueError, match="Archived DynPy"):
        data_services.load_sim_config_source("saved:ggv:old")
    assert target.read_text() == original
    assert source.read_text() == "generation: {model_dof: 6}\n"


def test_maneuver_editor_rejects_retired_roadwheel_settings():
    with pytest.raises(ValueError, match="handwheel"):
        data_services._validate_study_config("mbd-maneuver", {"model_dof": 6})


@pytest.mark.parametrize(("kind", "keys"), [
    ("ggv", {"speeds_mps", "directions"}),
    ("ymd", {"speeds_mps"}),
])
def test_editable_fields_match_the_compiled_study_grid(kind, keys):
    spec = data_services.BASE_CONFIG_SPECS[kind]
    seed = yaml.safe_load((Path(__file__).parents[1] / spec.path).read_text())
    expected = {("generation", key) for key in keys}
    assert {field.path for field in spec.fields} == expected
    assert {tuple(field["path"]) for field in data_services._config_fields(spec, seed)} == expected
    assert data_services._config_fields(spec, {"generation": {"model_dof": 14}}) == []


@pytest.mark.parametrize("generation", [None, [], 6])
def test_malformed_grid_cannot_overwrite_a_current_source(tmp_path, monkeypatch, generation):
    path = tmp_path / "ggv.yml"
    original = (Path(__file__).parents[1] / data_services.BASE_CONFIG_SPECS["ggv"].path).read_text()
    path.write_text(original)
    monkeypatch.setattr(data_services, "_config_file_path", lambda _: path)
    with pytest.raises(ValueError, match="mappings"):
        data_services.save_raw_config("ggv", yaml.safe_dump({"engine": "BobLib.LiteDirect", "generation": generation}))
    assert path.read_text() == original
