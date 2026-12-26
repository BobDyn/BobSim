from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from bobsim.studies import config_io
from app.server import app, actions
from app.server.jobs import JobStore


@pytest.fixture
def archive_workspace(tmp_path: Path, monkeypatch):
    (tmp_path / 'vehicle.yml').write_text('vehicle:\n  name: Original\n')
    (tmp_path / 'sim.yml').write_text('simulation:\n  stop_time: 1\n')
    (tmp_path / 'report.csv').write_text('metric,value\nscore,1\n')
    active = config_io.active_config_path('sim.yml', root=tmp_path)
    active.parent.mkdir(parents=True)
    active.write_text('simulation:\n  stop_time: 99\n')
    workflow = app.WorkflowSpec('study', 'standard', 'Study', 'sim.yml', (),
                                (app.OutputSpec('Report', 'report.csv', 'csv'),))
    monkeypatch.setattr(app, 'ROOT', tmp_path)
    monkeypatch.setattr(app, 'WORKFLOWS', (workflow,))
    monkeypatch.setattr(app, 'BASE_CONFIG_SPECS', {
        'study': app.ConfigSpec('study', 'standard', 'Study', 'sim.yml',
                                workflow_id='study', relocatable=True),
    })
    monkeypatch.delenv(config_io.SEED_ONLY_ENV, raising=False)
    return tmp_path, active


def test_manual_archive_snapshots_active_config(archive_workspace):
    root, active = archive_workspace
    saved = app.save_active_results('study')['saved']
    assert (root / saved['config_snapshot']).read_text() == active.read_text()
    assert saved['config_source'] == active.relative_to(root).as_posix()
    assert saved['input_capture_phase'] == 'archive'


def test_completed_job_uses_start_snapshot_even_after_input_edits(archive_workspace):
    root, active = archive_workspace
    snapshot = app.capture_workflow_inputs('study')
    active.write_text('simulation:\n  stop_time: 7\n')
    (root / 'vehicle.yml').write_text('vehicle:\n  name: Changed\n')
    saved = app.save_active_results('study', input_snapshot=snapshot)['saved']
    assert yaml.safe_load((root / saved['config_snapshot']).read_text())['simulation']['stop_time'] == 99
    assert yaml.safe_load((root / saved['vehicle_snapshot']).read_text())['vehicle']['name'] == 'Original'
    assert saved['vehicle_name'] == 'Original'
    assert saved['input_capture_phase'] == 'job_start'


def test_job_captures_inputs_before_first_action(archive_workspace, monkeypatch):
    root, active = archive_workspace
    store = JobStore(10000)
    monkeypatch.setattr(app, 'JOBS', store)
    seen = []

    def run(*_):
        active.write_text('simulation:\n  stop_time: 7\n')
        return 0

    def save(*args, **kwargs):
        seen.append(kwargs['input_snapshot'])
        return {'saved': {'label': 'Review'}}

    monkeypatch.setattr(actions, '_run_action_process', run)
    monkeypatch.setattr(app, 'save_active_results', save)
    job = store.create('a', 'A', [])
    app.run_actions_job((app.ActionSpec('a', 'A', ()),), job['id'], 'study')
    assert store.get(job['id'])['status'] == 'succeeded'
    assert yaml.safe_load(seen[0]['config_text'])['simulation']['stop_time'] == 99


def test_seed_only_mode_is_respected_by_archive(archive_workspace, monkeypatch):
    root, _ = archive_workspace
    monkeypatch.setenv(config_io.SEED_ONLY_ENV, '1')
    saved = app.save_active_results('study')['saved']
    assert yaml.safe_load((root / saved['config_snapshot']).read_text())['simulation']['stop_time'] == 1


def test_named_simulations_keep_independent_configs_and_vehicle_ownership(archive_workspace):
    root, active = archive_workspace
    first = app.simulation_workspace('create', {'workflow_id': 'study', 'name': 'Slow'})['simulation']
    active.write_text('simulation:\n  stop_time: 12\n')
    second = app.simulation_workspace('create', {'workflow_id': 'study', 'name': 'Fast'})['simulation']
    assert first['id'] != second['id']
    app.simulation_workspace('load', {'id': first['id']})
    assert yaml.safe_load(active.read_text())['simulation']['stop_time'] == 99
    app.simulation_workspace('load', {'id': second['id']})
    assert yaml.safe_load(active.read_text())['simulation']['stop_time'] == 12
    active.write_text('simulation:\n  stop_time: 14\n')
    app.simulation_workspace('save', {'id': second['id'], 'name': 'Fast updated'})
    app.simulation_workspace('load', {'id': first['id']})
    app.simulation_workspace('load', {'id': second['id']})
    assert yaml.safe_load(active.read_text())['simulation']['stop_time'] == 14
    (root / 'vehicle.yml').write_text('vehicle:\n  name: Other\n')
    assert app.simulation_workspace()['simulations'] == []
    with pytest.raises(ValueError, match='not found'):
        app.simulation_workspace('load', {'id': first['id']})
    with pytest.raises(ValueError, match='active vehicle changed'):
        app.simulation_workspace('create', {'workflow_id': 'study', 'vehicle_key': 'original'})


def test_rename_keeps_saved_simulation_config(archive_workspace):
    _, active = archive_workspace
    simulation = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    original = active.read_text()
    active.write_text('simulation:\n  stop_time: 12\n')
    renamed = app.simulation_workspace('rename', {'id': simulation['id'], 'name': ' Renamed '})
    assert renamed['simulation']['name'] == 'Renamed'
    assert 'stop_time: 12' in active.read_text()
    app.simulation_workspace('load', {'id': simulation['id']})
    assert active.read_text() == original
    with pytest.raises(ValueError, match='not found'):
        app.simulation_workspace('rename', {'id': 'missing', 'name': 'Other'})


def test_named_simulation_run_metadata_survives_edits_and_removal(archive_workspace):
    root, _ = archive_workspace
    simulation = app.simulation_workspace('create', {'workflow_id': 'study', 'name': 'Initial'})['simulation']
    snapshot = app.capture_workflow_inputs('study')
    snapshot['simulation'] = simulation
    saved = app.save_active_results('study', input_snapshot=snapshot)['saved']
    app.simulation_workspace('save', {'id': simulation['id'], 'name': 'Renamed'})
    app.simulation_workspace('delete', {'id': simulation['id']})
    assert app.simulation_workspace()['simulations'] == []
    assert saved['simulation']['name'] == 'Initial'
    assert (root / saved['config_snapshot']).is_file()
    assert app.saved_results_payload()['results'][0]['simulation']['id'] == simulation['id']


def test_start_named_simulation_loads_its_config_under_job_lock(archive_workspace, monkeypatch):
    from app.server import execution

    _, active = archive_workspace
    simulation = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    active.write_text('simulation:\n  stop_time: 2\n')
    store = JobStore(10000)
    monkeypatch.setattr(app, 'JOBS', store)
    seen = []

    def run(_actions, job_id, workflow_id):
        assert execution.LOCK.locked()
        seen.append((store.get(job_id)['simulation'], active.read_text()))

    class InlineThread:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(actions, 'run_actions_job', run)
    monkeypatch.setattr(actions.threading, 'Thread', InlineThread)
    app.start_workflow('study', simulation_id=simulation['id'], vehicle_key='original')
    assert seen[0][0]['id'] == simulation['id']
    assert yaml.safe_load(seen[0][1])['simulation']['stop_time'] == 99
    assert not execution.LOCK.locked()
    with pytest.raises(ValueError, match='active vehicle changed'):
        app.start_workflow('study', simulation_id=simulation['id'], vehicle_key='different')
    assert not execution.LOCK.locked()


@pytest.mark.parametrize("kind", ["report", "signals"])
def test_visualizations_belong_to_the_parent_simulation_and_keep_the_run(archive_workspace, kind):
    root, _ = archive_workspace
    parent = app.simulation_workspace("create", {"workflow_id": "study"})["simulation"]
    other = app.simulation_workspace("create", {"workflow_id": "study"})["simulation"]
    snapshot = app.capture_workflow_inputs("study")
    snapshot["simulation"] = parent
    saved = app.save_active_results("study", input_snapshot=snapshot)["saved"]
    with pytest.raises(ValueError, match="saved run from this simulation"):
        app.simulation_workspace("add-visualization", {"id": other["id"], "run_id": saved["id"], "kind": kind})
    child = app.simulation_workspace("add-visualization", {
        "id": parent["id"], "run_id": saved["id"], "name": "Response plots", "kind": kind,
    })["visualization"]
    loaded = app.simulation_workspace("load", {"id": parent["id"]})["simulation"]
    assert loaded["visualizations"] == [child]
    app.simulation_workspace("delete-visualization", {"id": parent["id"], "child_id": child["id"]})
    assert app.simulation_workspace()["simulations"][0]["visualizations"] == []
    assert (root / saved["config_snapshot"]).is_file()
    assert app.saved_results_payload()["results"][0]["id"] == saved["id"]


def test_replay_visualization_requires_an_existing_capture(archive_workspace, monkeypatch):
    from app.server import visual

    parent = app.simulation_workspace("create", {"workflow_id": "study"})["simulation"]
    with pytest.raises(ValueError, match="available captured scene"):
        app.simulation_workspace("add-visualization", {
            "id": parent["id"], "kind": "replay", "source_id": "missing",
        })
    monkeypatch.setattr(visual, "available_runs", lambda root: [{"id": "captured-rig"}])
    with pytest.raises(ValueError, match="available captured scene"):
        app.simulation_workspace("add-visualization", {
            "id": parent["id"], "kind": "replay", "source_id": "captured-rig",
        })
    monkeypatch.setattr(visual, "available_runs", lambda root: [{
        "id": "captured-rig", "simulation_id": parent["id"], "vehicle_key": "original",
    }])
    child = app.simulation_workspace("add-visualization", {
        "id": parent["id"], "kind": "replay", "source_id": "captured-rig", "name": "Rig replay",
    })["visualization"]
    assert child["kind"] == "replay"
    assert child["run_id"] == "captured-rig"
    assert app.simulation_workspace("load", {"id": parent["id"]})["simulation"]["visualizations"] == [child]


def test_saved_replay_cannot_be_attached_to_a_different_simulation(archive_workspace, monkeypatch):
    from app.server import visual

    parent = app.simulation_workspace("create", {"workflow_id": "study"})["simulation"]
    monkeypatch.setattr(visual, "available_runs", lambda root: [{
        "id": "saved-other", "simulation_id": "other", "vehicle_key": "original",
    }])
    with pytest.raises(ValueError, match="available captured scene"):
        app.simulation_workspace("add-visualization", {
            "id": parent["id"], "kind": "replay", "source_id": "saved-other",
        })


@pytest.mark.parametrize("kind", ["report", "signals", "replay"])
def test_analysis_views_follow_latest_results_without_a_source(archive_workspace, monkeypatch, kind):
    from app.server import visual

    parent = app.simulation_workspace("create", {"workflow_id": "study"})["simulation"]
    captures = []
    monkeypatch.setattr(visual, "available_runs", lambda root: captures)
    child = app.simulation_workspace("add-visualization", {"id": parent["id"], "kind": kind})["visualization"]
    assert child["run_id"] is None
    snapshot = app.capture_workflow_inputs("study")
    snapshot["simulation"] = parent
    first = app.save_active_results("study", input_snapshot=snapshot)["saved"]
    captures.append({"id": "saved-" + first["id"], "simulation_id": parent["id"], "vehicle_key": "original"})
    loaded = app.simulation_workspace()["simulations"][0]["visualizations"][0]
    assert loaded["run_id"] == ("saved-" if kind == "replay" else "") + first["id"]
    second = app.save_active_results("study", input_snapshot=snapshot)["saved"]
    if kind == "replay":
        # A new report without replay data must not silently show the old animation.
        assert app.simulation_workspace()["simulations"][0]["visualizations"][0]["run_id"] is None
    captures.insert(0, {"id": "saved-" + second["id"], "simulation_id": parent["id"], "vehicle_key": "original"})
    loaded = app.simulation_workspace()["simulations"][0]["visualizations"][0]
    assert loaded["id"] == child["id"]
    assert loaded["run_id"] == ("saved-" if kind == "replay" else "") + second["id"]


@pytest.fixture
def linked_ggv_workspace(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.server import data_services
    from bobsim.vehicle import powertrain
    import hashlib
    import json

    monkeypatch.setattr(app, 'ROOT', tmp_path)
    monkeypatch.setattr(data_services.compiled_case, 'signature', lambda *_: 'current-inputs')
    monkeypatch.setattr(data_services.compiled_case, 'verify', lambda *_: None)
    monkeypatch.setattr(data_services, '_simulation_line_input', lambda *args: {
        'status': 'Ready', 'path': 'line.json', 'sha256': 'line-hash',
        'source_id': 'line', 'run_id': 'line-run', 'track': {},
    })
    monkeypatch.setattr(powertrain, 'project_powertrain_limits',
                        lambda *args, **kwargs: SimpleNamespace(peak_power_w=80000.))
    (tmp_path / 'vehicle.yml').write_text('vehicle: {name: Linked}\nrear: {wheel: {radius_m: 0.2}}\n')
    ggv_path = 'bobsim/analyses/ggv/ggv_config.yml'
    (tmp_path / ggv_path).parent.mkdir(parents=True)
    (tmp_path / ggv_path).write_text(yaml.safe_dump({
        'vehicle_template': '../../../vehicle.yml', 'engine': 'BobLib.LiteDirect', 'base': 'auto',
        'generation': {'speeds_mps': [5, 10], 'directions': 8}}))
    (tmp_path / 'lap.yml').write_text(yaml.safe_dump({
        'engine': 'BobLib.LiteDirect', 'track': {}, 'qss': {'ggv_csv': 'local.csv', 'generate_if_missing': True}}))
    (tmp_path / 'envelope.csv').write_text('speed_mps,ay_mps2,ax_accel_mps2,ax_brake_mps2\n5,0,10,-10\n')
    (tmp_path / 'proof.json').write_text(json.dumps({
        'id': 'ggv-example', 'csv_sha256': hashlib.sha256((tmp_path / 'envelope.csv').read_bytes()).hexdigest()}))
    workflows = (
        app.WorkflowSpec('ggv', 'envelope', 'GGV', ggv_path, (),
                         (app.OutputSpec('Raw CSV', 'envelope.csv', 'csv'),
                          app.OutputSpec('Qualification', 'proof.json', 'json')), engine='BobLib.LiteDirect'),
        app.WorkflowSpec('lap-qss', 'lap', 'Lap', 'lap.yml', (), engine='BobLib.LiteDirect'),
    )
    monkeypatch.setattr(app, 'WORKFLOWS', workflows)
    monkeypatch.setattr(app, 'BASE_CONFIG_SPECS', {
        w.id: app.ConfigSpec(w.id, w.group, w.label, w.config, workflow_id=w.id) for w in workflows
    })
    source = app.simulation_workspace('create', {'workflow_id': 'ggv'})['simulation']
    lap = app.simulation_workspace('create', {'workflow_id': 'lap-qss'})['simulation']
    app.simulation_workspace('set-ggv', {'id': lap['id'], 'source_id': source['id']})

    def archive():
        inputs = app.capture_workflow_inputs('ggv')
        inputs['simulation'] = source
        return app.save_active_results('ggv', input_snapshot=inputs)['saved']

    return tmp_path, source, lap, archive


def test_linked_ggv_requires_a_saved_compatible_result(linked_ggv_workspace):
    root, source, lap, archive = linked_ggv_workspace
    with pytest.raises(ValueError, match='Run the connected'):
        app.simulation_workspace('prepare-run', {'id': lap['id']})
    saved = archive()
    assert saved['ggv_signature'] == 'current-inputs'
    app.simulation_workspace('prepare-run', {'id': lap['id']})
    config = yaml.safe_load((root / 'lap.yml').read_text())
    assert config['qss']['linked_ggv']['run_id'] == saved['id']
    assert config['qss']['generate_if_missing'] is False
    assert config['qss']['ggv_csv'] != 'local.csv'
    app.simulation_workspace('save', {'id': lap['id']})
    app.simulation_workspace('load', {'id': lap['id']})
    config = yaml.safe_load((root / 'lap.yml').read_text())
    assert config['qss'] == {'ggv_csv': 'local.csv', 'generate_if_missing': True}
    newer = archive()
    app.simulation_workspace('prepare-run', {'id': lap['id']})
    assert yaml.safe_load((root / 'lap.yml').read_text())['qss']['linked_ggv']['run_id'] == newer['id']
    app.simulation_workspace('delete', {'id': source['id']})
    with pytest.raises(ValueError, match='deleted'):
        app.simulation_workspace('prepare-run', {'id': lap['id']})
    app.simulation_workspace('set-ggv', {'id': lap['id'], 'source_id': None})
    with pytest.raises(ValueError, match='Connect a GGV'):
        app.simulation_workspace('prepare-run', {'id': lap['id']})


@pytest.mark.parametrize('change,message', [
    ('settings', 'settings changed'), ('physics', 'current vehicle'),
])
def test_linked_ggv_rejects_stale_or_incompatible_inputs(linked_ggv_workspace, monkeypatch, change, message):
    from app.server import data_services
    root, source, lap, archive = linked_ggv_workspace
    archive()
    if change == 'physics':
        monkeypatch.setattr(data_services.compiled_case, 'signature', lambda *_: 'changed-tire')
    else:
        owner = source if change == 'settings' else lap
        app.simulation_workspace('load', {'id': owner['id']})
        path = root / ('bobsim/analyses/ggv/ggv_config.yml' if change == 'settings' else 'lap.yml')
        data = yaml.safe_load(path.read_text())
        if change == 'settings':
            data['generation']['directions'] = 16
        else:
            data['event'] = {'drive_power_limit_w': 32000}
        path.write_text(yaml.safe_dump(data))
        app.simulation_workspace('save', {'id': owner['id']})
    with pytest.raises(ValueError, match=message):
        app.simulation_workspace('prepare-run', {'id': lap['id']})


def test_ggv_connection_rejects_non_ggv_source(linked_ggv_workspace):
    _, _, lap, _ = linked_ggv_workspace
    with pytest.raises(ValueError, match='Choose a GGV'):
        app.simulation_workspace('set-ggv', {'id': lap['id'], 'source_id': lap['id']})


def test_linked_lap_inherits_source_fidelity(linked_ggv_workspace):
    root, source, lap, archive = linked_ggv_workspace
    app.simulation_workspace('load', {'id': source['id']})
    source_path = root / 'bobsim/analyses/ggv/ggv_config.yml'
    config = yaml.safe_load(source_path.read_text())
    config['generation']['directions'] = 12
    source_path.write_text(yaml.safe_dump(config))
    app.simulation_workspace('save', {'id': source['id']})
    loaded = app.simulation_workspace('load', {'id': lap['id']})
    assert loaded['simulation']['model']['engine'] == 'BobLib.LiteDirect'
    assert 'model_dof' not in yaml.safe_load((root / 'lap.yml').read_text())
    archive()
    app.simulation_workspace('prepare-run', {'id': lap['id']})
    prepared = yaml.safe_load((root / 'lap.yml').read_text())
    assert prepared['qss']['linked_ggv']['compiled']['config']['generation']['directions'] == 12
    assert prepared['event']['drive_power_limit_w'] is None
    app.simulation_workspace('set-ggv', {'id': lap['id'], 'source_id': None})
    app.simulation_workspace('load', {'id': lap['id']})
    assert 'model_dof' not in yaml.safe_load((root / 'lap.yml').read_text())


def test_baseline_is_pinned_and_compares_archived_inputs(archive_workspace):
    root, active = archive_workspace
    analysis = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']

    def archive():
        snapshot = app.capture_workflow_inputs('study')
        snapshot['simulation'] = analysis
        return app.save_active_results('study', input_snapshot=snapshot)['saved']

    baseline = archive()
    original = (root / baseline['config_snapshot']).read_bytes()
    app.simulation_workspace('set-baseline', {'id': analysis['id'], 'run_id': baseline['id']})
    active.write_text('simulation:\n  stop_time: 7\nmodel_dof: 14\n')
    current = archive()
    active.write_text('simulation:\n  stop_time: 1000\n')
    result = app.simulation_workspace('comparison', {'id': analysis['id']})['comparison']
    assert result['available']
    assert result['baseline']['id'] == baseline['id']
    assert result['current']['id'] == current['id']
    assert {'path': 'config.simulation.stop_time', 'before': 99, 'after': 7} in result['changes']
    assert (root / baseline['config_snapshot']).read_bytes() == original
    newer = archive()
    assert app.simulation_workspace('comparison', {'id': analysis['id']})['comparison']['current']['id'] == newer['id']
    assert app.simulation_workspace()['simulations'][0]['baseline_run_id'] == baseline['id']
    app.simulation_workspace('set-baseline', {'id': analysis['id'], 'run_id': None})
    assert not app.simulation_workspace('comparison', {'id': analysis['id']})['comparison']['available']


def test_duplicate_keeps_independent_configuration_and_views(archive_workspace):
    _, active = archive_workspace
    original = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    view = app.simulation_workspace('add-visualization', {'id': original['id'], 'kind': 'signals'})['visualization']
    settings = {'x_axis': 'time', 'signals': ['speed'], 'color_signal': '', 'source_label': 'Report',
                'compare_baseline': True}
    app.simulation_workspace('update-visualization', {
        'id': original['id'], 'child_id': view['id'], 'settings': settings})
    snapshot = app.capture_workflow_inputs('study')
    snapshot['simulation'] = original
    baseline = app.save_active_results('study', input_snapshot=snapshot)['saved']
    duplicate = app.simulation_workspace('duplicate', {'id': original['id'], 'name': 'Variant'})['simulation']
    assert duplicate['id'] != original['id']
    assert duplicate['baseline_run_id'] == baseline['id']
    assert duplicate['visualizations'][0]['id'] != view['id']
    assert duplicate['visualizations'][0]['settings'] == settings
    assert duplicate['visualizations'][0]['run_id'] is None
    active.write_text('simulation:\n  stop_time: 3\n')
    app.simulation_workspace('save', {'id': duplicate['id']})
    app.simulation_workspace('load', {'id': original['id']})
    assert yaml.safe_load(active.read_text())['simulation']['stop_time'] == 99
    with pytest.raises(ValueError, match='from this simulation'):
        app.simulation_workspace('update-visualization', {
            'id': duplicate['id'], 'child_id': view['id'], 'settings': {}})


@pytest.mark.parametrize('settings', [{'signals': 'speed'}, {'x_axis': 3}, {'other': 'x'}, {'compare_baseline': 'yes'}])
def test_plot_settings_reject_invalid_payload(archive_workspace, settings):
    analysis = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    view = app.simulation_workspace('add-visualization', {'id': analysis['id'], 'kind': 'signals'})['visualization']
    with pytest.raises(ValueError, match='Invalid plot settings'):
        app.simulation_workspace('update-visualization', {
            'id': analysis['id'], 'child_id': view['id'], 'settings': settings})


def test_baseline_and_current_run_validate_vehicle_and_analysis(archive_workspace):
    root, _ = archive_workspace
    original = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    snapshot = app.capture_workflow_inputs('study')
    snapshot['simulation'] = original
    saved = app.save_active_results('study', input_snapshot=snapshot)['saved']
    other = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    app.simulation_workspace('set-baseline', {'id': other['id'], 'run_id': saved['id']})
    with pytest.raises(ValueError, match='from this simulation'):
        app.simulation_workspace('comparison', {'id': other['id'], 'run_id': saved['id']})
    (root / 'vehicle.yml').write_text('vehicle:\n  name: Other\n')
    foreign = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    with pytest.raises(ValueError, match='same analysis type'):
        app.simulation_workspace('set-baseline', {'id': foreign['id'], 'run_id': saved['id']})


def test_baseline_rejects_different_workflow_and_missing_snapshot(archive_workspace):
    import json

    root, _ = archive_workspace
    analysis = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    snapshot = app.capture_workflow_inputs('study')
    snapshot['simulation'] = analysis
    saved = app.save_active_results('study', input_snapshot=snapshot)['saved']
    manifest = root / saved['workspace_result_path'] / 'manifest.json'
    original = manifest.read_text()
    data = json.loads(original)
    data['workflow']['id'] = 'other'
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='same analysis type'):
        app.simulation_workspace('set-baseline', {'id': analysis['id'], 'run_id': saved['id']})
    manifest.write_text(original)
    app.simulation_workspace('set-baseline', {'id': analysis['id'], 'run_id': saved['id']})
    (root / saved['config_snapshot']).unlink()
    comparison = app.simulation_workspace('comparison', {'id': analysis['id']})['comparison']
    assert not comparison['available']
    assert 'unavailable' in comparison['message']


def test_plot_setting_updates_do_not_overwrite_another_view(archive_workspace, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    import time

    analysis = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    views = [app.simulation_workspace('add-visualization', {'id': analysis['id'], 'kind': 'signals'})['visualization']
             for _ in range(2)]
    original_read = Path.read_text

    def slow_metadata_read(path, *args, **kwargs):
        text = original_read(path, *args, **kwargs)
        if path.name == 'simulations.json':
            time.sleep(.03)
        return text

    monkeypatch.setattr(Path, 'read_text', slow_metadata_read)
    start = threading.Barrier(2)

    def update(index):
        start.wait(timeout=2)
        app.simulation_workspace('update-visualization', {'id': analysis['id'], 'child_id': views[index]['id'],
                                                         'settings': {'signals': [f'signal_{index}']}})

    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(update, range(2)))
    saved = app.simulation_workspace()['simulations'][0]['visualizations']
    assert [view['settings']['signals'] for view in saved] == [['signal_0'], ['signal_1']]


@pytest.mark.parametrize('text', ['', 'incomplete', '[1, 2]'])
def test_comparison_rejects_incomplete_archived_inputs(archive_workspace, text):
    root, _ = archive_workspace
    analysis = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    snapshot = app.capture_workflow_inputs('study')
    snapshot['simulation'] = analysis
    saved = app.save_active_results('study', input_snapshot=snapshot)['saved']
    app.simulation_workspace('set-baseline', {'id': analysis['id'], 'run_id': saved['id']})
    (root / saved['config_snapshot']).write_text(text)
    comparison = app.simulation_workspace('comparison', {'id': analysis['id']})['comparison']
    assert not comparison['available']
    assert comparison['changes'] == []
    assert 'unavailable' in comparison['message']


def test_analysis_groups_are_explicit_unique_and_vehicle_owned(archive_workspace):
    root, _ = archive_workspace
    assert app.simulation_workspace()['analysis_groups'] == []
    for group in ('transient', 'kinematic', 'transient'):
        result = app.simulation_workspace('add-analysis', {'group': group})
    assert result['analysis_groups'] == ['kinematic', 'transient']
    assert result['simulations'] == []
    assert app.simulation_workspace()['analysis_groups'] == ['kinematic', 'transient']
    with pytest.raises(ValueError, match='Choose Kinematics'):
        app.simulation_workspace('add-analysis', {'group': 'unknown'})
    with pytest.raises(ValueError, match='active vehicle changed'):
        app.simulation_workspace('add-analysis', {'group': 'steady-state', 'vehicle_key': 'other'})
    result = app.simulation_workspace('remove-analysis', {'group': 'kinematic'})
    assert result['analysis_groups'] == ['transient']
    (root / 'vehicle.yml').write_text('vehicle:\n  name: Other\n')
    assert app.simulation_workspace()['analysis_groups'] == []


def test_existing_simulations_infer_groups_and_empty_group_survives_delete(archive_workspace):
    import json

    root, _ = archive_workspace
    analysis = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    groups_path = root / 'app/user_data/workspaces/vehicles/original/analysis_groups.json'
    assert json.loads(groups_path.read_text()) == ['transient']
    groups_path.unlink()
    assert app.simulation_workspace()['analysis_groups'] == ['transient']
    with pytest.raises(ValueError, match='Remove the simulations'):
        app.simulation_workspace('remove-analysis', {'group': 'transient'})
    app.simulation_workspace('delete', {'id': analysis['id']})
    assert app.simulation_workspace()['analysis_groups'] == ['transient']
    app.simulation_workspace('remove-analysis', {'group': 'transient'})
    assert app.simulation_workspace()['analysis_groups'] == []


@pytest.mark.parametrize('workflow,group', [('four-post', 'kinematic'), ('ggv', 'steady-state'),
                                           ('lap-qss', 'lap'), ('lap-transient', 'lap'),
                                           ('reduced-ramp-steer', 'transient')])
def test_existing_analysis_group_mapping(archive_workspace, workflow, group):
    import json

    from app.server import data_services

    root, _ = archive_workspace
    app.simulation_workspace()
    workspace = data_services._vehicle_workspace_dir('original')
    (workspace / 'simulations.json').write_text(json.dumps([
        {'id': 'legacy', 'workflow_id': workflow, 'name': 'Legacy', 'config_text': '{}'}]))
    result = app.simulation_workspace()
    assert result['analysis_groups'] == [group]
    assert result['simulations'][0]['id'] == 'legacy'


def test_signal_explorer_names_and_single_animation(archive_workspace):
    parent = app.simulation_workspace('create', {'workflow_id': 'study'})['simulation']
    views = [app.simulation_workspace('add-visualization', {
        'id': parent['id'], 'kind': 'signals',
    })['visualization'] for _ in range(3)]
    assert [view['name'] for view in views] == [f'Signal Explorer {n}' for n in range(1, 4)]
    renamed = app.simulation_workspace('rename-visualization', {
        'id': parent['id'], 'child_id': views[0]['id'], 'name': ' Tire loads ',
    })['visualization']
    assert renamed == {**views[0], 'name': 'Tire loads'}
    app.simulation_workspace('delete-visualization', {'id': parent['id'], 'child_id': views[1]['id']})
    next_view = app.simulation_workspace('add-visualization', {'id': parent['id'], 'kind': 'signals'})['visualization']
    assert next_view['name'] == 'Signal Explorer 4'
    animation = app.simulation_workspace('add-visualization', {'id': parent['id'], 'kind': 'replay'})['visualization']
    assert animation['name'] == 'Animation'
    with pytest.raises(ValueError, match='already has an animation'):
        app.simulation_workspace('add-visualization', {'id': parent['id'], 'kind': 'replay'})
    with pytest.raises(ValueError, match='signal explorer'):
        app.simulation_workspace('rename-visualization', {
            'id': parent['id'], 'child_id': animation['id'], 'name': 'Other',
        })
    app.simulation_workspace('delete-visualization', {'id': parent['id'], 'child_id': animation['id']})
    replacement = app.simulation_workspace('add-visualization', {'id': parent['id'], 'kind': 'replay'})['visualization']
    assert replacement['id'] != animation['id']


def test_existing_result_view_names(archive_workspace):
    import json

    from app.server import data_services

    app.simulation_workspace()
    workspace = data_services._vehicle_workspace_dir('original')
    (workspace / 'simulations.json').write_text(json.dumps([{
        'id': 'existing', 'name': 'Existing', 'workflow_id': 'study', 'visualizations': [
            {'id': 'a', 'kind': 'replay', 'name': 'Visualization', 'run_id': None},
            {'id': 'b', 'kind': 'signals', 'name': 'Visualization', 'run_id': None},
            {'id': 'c', 'kind': 'signals', 'name': 'Visualization', 'run_id': None},
            {'id': 'd', 'kind': 'signals', 'name': 'Tire loads', 'run_id': None},
        ],
    }]))
    views = app.simulation_workspace('list')['simulations'][0]['visualizations']
    assert [view['name'] for view in views] == ['Animation', 'Signal Explorer 1', 'Signal Explorer 2', 'Tire loads']


def test_archive_retains_job_start_tires_after_library_changes(archive_workspace):
    from bobsim.visualization.from_results import axle_friction
    from bobsim.vehicle.vehicle_io import load_yaml, vehicle_yaml_path, tire_templates_root, tire_template_name

    root, _ = archive_workspace
    vehicle = load_yaml(vehicle_yaml_path())
    tires = root / 'bobsim/vehicle/tires'
    tires.mkdir(parents=True)
    for axle in ('front', 'rear'):
        name = tire_template_name(vehicle, vehicle[axle])
        (tires / f'{name}.tir').write_bytes((tire_templates_root(vehicle) / f'{name}.tir').read_bytes())
    (root / 'vehicle.yml').write_text(yaml.safe_dump(vehicle))
    snapshot = app.capture_workflow_inputs('study')
    for tire in tires.glob('*.tir'):
        tire.write_text('LMUY = 0.01\n')
    saved = app.save_active_results('study', input_snapshot=snapshot)['saved']
    archived = root / saved['vehicle_snapshot']
    friction = axle_friction(archived, tire_snapshot_dir=archived.parent / 'tires')
    assert friction['front']['LMUY'] != .01
    assert (archived.parent / 'tires/front.tir').read_text() == snapshot['tire_texts']['front']


def test_maneuver_is_modelica_only_without_reinterpreting_saved_angles(archive_workspace, monkeypatch):
    import json

    root, active = archive_workspace
    settings = {'model_dof': 6, 'maneuver': 'sine', 'frequency_hz': .75, 'amplitude_deg': 4.}
    active.write_text(yaml.safe_dump(settings))
    workflows = tuple(app.WorkflowSpec(name, 'response', 'Maneuver', 'sim.yml', (), (),
        engine='BobLib' if name == 'mbd-maneuver' else 'DynPy', fidelity='Transient')
        for name in ('maneuver', 'mbd-maneuver'))
    monkeypatch.setattr(app, 'WORKFLOWS', workflows)
    monkeypatch.setattr(app, 'BASE_CONFIG_SPECS', {w.id: app.ConfigSpec(w.id, 'response', 'Maneuver',
        'sim.yml', workflow_id=w.id, relocatable=True) for w in workflows})
    with pytest.raises(ValueError, match='Modelica'):
        app.simulation_workspace('create', {'workflow_id': 'maneuver'})
    simulation = app.simulation_workspace('create', {'workflow_id': 'mbd-maneuver'})['simulation']
    for model in ('14', '3'):
        with pytest.raises(ValueError, match='Modelica'):
            app.simulation_workspace('set-maneuver-model', {'id': simulation['id'], 'model': model})
    app.simulation_workspace('set-maneuver-model', {'id': simulation['id'], 'model': 'mbd'})
    loaded = app.simulation_workspace('load', {'id': simulation['id']})
    assert loaded['simulation']['workflow_id'] == 'mbd-maneuver'
    assert yaml.safe_load(active.read_text()) == settings

    # Existing saved reduced results stay readable, but cannot silently acquire
    # Modelica's handwheel-angle interpretation or start a reduced response run.
    from app.server import data_services
    path = data_services._vehicle_workspace_dir('original') / 'simulations.json'
    items = json.loads(path.read_text())
    items.append({**items[0], 'id': 'legacy', 'workflow_id': 'maneuver'})
    path.write_text(json.dumps(items))
    assert app.simulation_workspace('load', {'id': 'legacy'})['simulation']['workflow_id'] == 'maneuver'
    with pytest.raises(ValueError, match='Modelica'):
        app.simulation_workspace('prepare-run', {'id': 'legacy'})
    with pytest.raises(ValueError, match='Modelica'):
        app.simulation_workspace('set-maneuver-model', {'id': 'legacy', 'model': 'mbd'})


def test_linked_lap_power_belongs_to_archived_ggv(linked_ggv_workspace):
    root, _, lap, archive = linked_ggv_workspace
    saved = archive()
    assert saved['ggv_parameters'] == {'model_dof': None, 'power_limit_w': 80000., 'engine': 'BobLib.LiteDirect'}
    app.simulation_workspace('load', {'id': lap['id']})
    config = yaml.safe_load((root / 'lap.yml').read_text())
    config['event'] = {'drive_power_limit_w': 32000.}
    (root / 'lap.yml').write_text(yaml.safe_dump(config))
    app.simulation_workspace('save', {'id': lap['id']})
    with pytest.raises(ValueError, match='vehicle power limits'):
        app.simulation_workspace('prepare-run', {'id': lap['id']})
    assert yaml.safe_load((root / 'lap.yml').read_text())['event']['drive_power_limit_w'] == 32000.
    config['event']['drive_power_limit_w'] = None
    (root / 'lap.yml').write_text(yaml.safe_dump(config))
    app.simulation_workspace('save', {'id': lap['id']})
    app.simulation_workspace('prepare-run', {'id': lap['id']})
    prepared = yaml.safe_load((root / 'lap.yml').read_text())
    assert prepared['event']['drive_power_limit_w'] is None
    assert prepared['qss']['linked_ggv']['power_limit_w'] == 80000.


def test_qss_setup_has_no_independent_vehicle_or_envelope_settings():
    from app.server.registry import BASE_CONFIG_SPECS

    assert BASE_CONFIG_SPECS['lap-qss'].fields == ()
    assert 'lap-transient' not in BASE_CONFIG_SPECS
    assert all('model_dof' not in field.path for spec in BASE_CONFIG_SPECS.values() for field in spec.fields)


@pytest.mark.parametrize('parameters,status', [
    (None, 'Stale'), ({'model_dof': 3, 'power_limit_w': 80000.}, 'Incompatible'),
])
def test_linked_ggv_requires_recorded_parameters(linked_ggv_workspace, monkeypatch, parameters, status):
    from app.server import data_services

    _, source, lap, archive = linked_ggv_workspace
    saved = archive()
    saved['ggv_parameters'] = parameters
    monkeypatch.setattr(data_services, 'saved_results_payload', lambda _: {'results': [saved]})
    workspace = app.simulation_workspace('list')
    dependency = next(item['ggv_input'] for item in workspace['simulations'] if item['id'] == lap['id'])
    assert dependency['status'] == status


def test_workspace_order_moves_only_siblings_and_preserves_configs(archive_workspace):
    import json
    from app.server import data_services
    root, active = archive_workspace
    created = [app.simulation_workspace("create", {"workflow_id": "study", "name": name})["simulation"]
               for name in ("A", "B", "C")]
    key = data_services._active_vehicle_workspace_key()
    path = data_services._vehicle_workspace_dir(key) / "simulations.json"
    items = json.loads(path.read_text())
    other = {"id": "envelope", "workflow_id": "ggv", "name": "GGV", "config_text": "unrelated"}
    items.insert(1, other)
    path.write_text(json.dumps(items))
    before = {item["id"]: item for item in items}
    a, b, c = [item["id"] for item in created]
    app.simulation_workspace("move", {"id": c, "direction": "up"})
    assert [s["id"] for s in app.simulation_workspace()["simulations"]] == [a, "envelope", c, b]
    app.simulation_workspace("move", {"id": b, "target_id": a, "position": "before"})
    assert [s["id"] for s in app.simulation_workspace()["simulations"]] == [b, "envelope", a, c]
    app.simulation_workspace("move", {"id": b, "direction": "up"})
    app.simulation_workspace("move", {"id": b, "target_id": c, "position": "after"})
    assert [s["id"] for s in app.simulation_workspace()["simulations"]] == [a, "envelope", c, b]
    assert {item["id"]: item for item in json.loads(path.read_text())} == before
    saved = path.read_text()
    for payload in ({"id": a, "target_id": "envelope", "position": "before"},
                    {"id": a, "direction": "sideways"}, {"id": "missing", "direction": "up"},
                    {"id": a, "scope": "invalid", "direction": "up"},
                    {"id": a, "vehicle_key": "other", "direction": "up"}):
        with pytest.raises(ValueError):
            app.simulation_workspace("move", payload)
        assert path.read_text() == saved
    assert active.read_text() == "simulation:\n  stop_time: 99\n"
    (root / "vehicle.yml").write_text("vehicle:\n  name: Another\n")
    assert app.simulation_workspace()["simulations"] == []


def test_workspace_analysis_group_order_is_persistent(archive_workspace):
    original = app.simulation_workspace()["group_order"]
    app.simulation_workspace("move", {"scope": "group", "id": "lap",
                                     "target_id": "kinematic", "position": "before"})
    assert app.simulation_workspace()["group_order"] == ["lap", *original[:-1]]
    app.simulation_workspace("move", {"scope": "group", "id": "lap", "direction": "down"})
    assert app.simulation_workspace()["group_order"] == ["kinematic", "lap", *original[1:-1]]
    app.simulation_workspace("create", {"workflow_id": "study"})
    assert app.simulation_workspace()["group_order"] == ["kinematic", "lap", *original[1:-1]]
    with pytest.raises(ValueError):
        app.simulation_workspace("move", {"scope": "group", "id": "missing", "direction": "up"})


def test_native_capture_never_replaces_a_newer_runs_animation(archive_workspace, monkeypatch):
    from app.server import visual

    parent = app.simulation_workspace("create", {"workflow_id": "study"})["simulation"]
    captures = []
    monkeypatch.setattr(visual, "available_runs", lambda root: captures)
    app.simulation_workspace("add-visualization", {"id": parent["id"], "kind": "replay"})
    snapshot = app.capture_workflow_inputs("study")
    snapshot["simulation"] = parent
    first = app.save_active_results("study", input_snapshot=snapshot)["saved"]
    captures.append({"id": "native-scene", "result_id": first["id"],
                     "simulation_id": parent["id"], "vehicle_key": "original"})
    assert app.simulation_workspace()["simulations"][0]["visualizations"][0]["run_id"] == "native-scene"
    app.save_active_results("study", input_snapshot=snapshot)
    assert app.simulation_workspace()["simulations"][0]["visualizations"][0]["run_id"] is None


@pytest.mark.parametrize("engine,kind", [("BobLib", "replay"), ("DynPy", "signals"), ("Track", "signals")])
def test_output_defaults_follow_backend(archive_workspace, monkeypatch, engine, kind):
    from dataclasses import replace
    monkeypatch.setattr(app, "WORKFLOWS", (replace(app.WORKFLOWS[0], engine=engine),))
    parent = app.simulation_workspace("create", {"workflow_id": "study"})["simulation"]
    assert parent["visualizations"][0]["kind"] == kind
    assert parent["supports_animation"] == (engine == "BobLib")
    if engine != "BobLib":
        with pytest.raises(ValueError, match="only for Modelica"):
            app.simulation_workspace("add-visualization", {"id": parent["id"], "kind": "replay"})
    child = parent["visualizations"][0]
    app.simulation_workspace("delete-visualization", {"id": parent["id"], "child_id": child["id"]})
    assert app.simulation_workspace()["simulations"][0]["visualizations"] == []


def test_python_output_migration_replaces_replay_and_keeps_custom_explorer(archive_workspace):
    import json
    from app.server import data_services
    parent = app.simulation_workspace("create", {"workflow_id": "study"})["simulation"]
    path = data_services._vehicle_workspace_dir(data_services._active_vehicle_workspace_key()) / "simulations.json"
    entries = json.loads(path.read_text())
    entries[0].update(model={"engine": "DynPy"}, visualizations=[
        {"id": "old", "kind": "replay", "name": "Animation"},
        {"id": "custom", "kind": "signals", "name": "Custom", "run_id": None}])
    path.write_text(json.dumps(entries))
    result = app.simulation_workspace()["simulations"][0]
    assert result["id"] == parent["id"]
    assert [view["id"] for view in result["visualizations"]] == ["custom"]
    assert json.loads(path.read_text())[0]["output_defaults_initialized"]


@pytest.mark.parametrize("error_type", [ValueError, TypeError])
def test_modelica_archive_automatically_captures_and_preserves_failed_visualization(
        archive_workspace, monkeypatch, error_type):
    from dataclasses import replace
    from bobsim.visualization import saved_modelica
    monkeypatch.setattr(app, "WORKFLOWS", (replace(app.WORKFLOWS[0], engine="BobLib"),))
    seen = []
    def capture(directory, *, root):
        seen.append((directory, root))
        raise error_type("Missing geometry in the saved run")
    monkeypatch.setattr(saved_modelica, "capture_saved", capture)
    saved = app.save_active_results("study")["saved"]
    assert seen[0][1] == archive_workspace[0]
    assert seen[0][0].name == saved["id"]
    assert saved["animation"] == {"status": "failed", "error": "Missing geometry in the saved run"}
    assert (archive_workspace[0] / saved["vehicle_snapshot"]).is_file()


def test_explicit_batch_results_never_fall_back_to_workspace(linked_ggv_workspace):
    import json
    from app.server import data_services as data
    _, _, lap, archive = linked_ggv_workspace
    saved = archive()
    items = json.loads((data._vehicle_workspace_dir() / 'simulations.json').read_text())
    item = next(entry for entry in items if entry['id'] == lap['id'])
    assert data._simulation_ggv_input(item, items, '', runs=[])['status'] == 'Unavailable'
    assert data._simulation_ggv_input(item, items, '', runs=[saved])['status'] == 'Ready'
    foreign = {**saved, 'simulation': {'id': 'another-source'}}
    assert data._simulation_ggv_input(item, items, '', runs=[foreign])['status'] == 'Unavailable'


def test_every_archive_includes_portable_metric_records(archive_workspace):
    import json
    root, _ = archive_workspace
    saved = app.save_active_results('study')['saved']
    artifact = next(f for f in saved['files'] if f['label'] == 'Study Metrics')
    content = json.loads((root / artifact['path']).read_text())
    assert content['schema'] == 'bobsim.study-metrics.v1'
    assert content['workflow'] == 'study'
    assert content['context']['analysis_settings']['simulation']['stop_time'] == 99
    assert {s['label'] for s in content['sources']} >= {'vehicle_snapshot', 'config_snapshot'}
    assert all(not s['file'].startswith('/') for s in content['sources'])
    result_artifact = next(f for f in saved['files'] if f['label'] == 'Study Results')
    results = json.loads((root / result_artifact['path']).read_text())
    assert results['schema'] == 'bobsim.study-results.v1'
    assert results['context'] == content['context']
    assert results['method']['correlation']['status'] == 'not_assessed'
