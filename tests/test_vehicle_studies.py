"""Study snapshots, sweep semantics, and recovery of shared runner inputs."""
import copy
from pathlib import Path

import pytest
import yaml

from app.server import studies
from app.server.jobs import JobStore


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv('BOBSIM_MAX_WORKERS', '1')
    from app.server import app
    app._sync_data_services_runtime()
    monkeypatch.setattr(studies.data, 'ROOT', tmp_path)
    monkeypatch.setattr(studies.actions, 'JOBS', JobStore(100000))
    vehicle = yaml.safe_load((Path(__file__).parents[1] / 'vehicle.yml').read_text())
    (tmp_path / 'vehicle.yml').write_text(yaml.safe_dump(vehicle))
    return tmp_path


def create():
    return studies.request({'action': 'create', 'name': 'Spring study'})


def test_case_failure_keeps_solver_diagnostics(runtime, monkeypatch):
    study = create()
    vehicle = study['vehicles'][0]['vehicle']
    analysis = {'workflow_id': 'four-post', 'config_text': '{}'}
    job = studies.actions.JOBS.create('probe', 'probe', [])
    monkeypatch.setattr(studies, '_config_path', lambda analysis: runtime / 'config.yml')
    monkeypatch.setattr(studies.actions, 'ACTION_SPECS', {'run-four-post': None})
    monkeypatch.setattr(studies, '_prepare_binary', lambda *args: None)
    monkeypatch.setattr(studies.data, 'capture_workflow_inputs', lambda *args: {})

    def fail(action, identity):
        studies.actions.JOBS.append_log(identity, 'Solving non-linear system 17660 failed at time=2.969.\n')
        return 1

    monkeypatch.setattr(studies.actions, '_run_action_process', fail)
    with pytest.raises(RuntimeError, match='17660 failed at time=2.969'):
        studies._execute_case(vehicle, analysis, job['id'], 'probe')


def test_duplicate_edit_promote_are_independent_snapshots(runtime):
    original = (runtime / 'vehicle.yml').read_bytes()
    study = create()
    study = studies.request({'action': 'duplicate', 'id': study['id'], 'vehicle_id': study['vehicles'][0]['id']})
    variant = study['vehicles'][1]
    path = ['brake', 'front_bias']
    study = studies.request({'action': 'edit', 'id': study['id'], 'vehicle_id': variant['id'],
                             'name': 'Alternate bias', 'changes': [{'path': path, 'value': .5}]})
    assert studies._read(study['id'])['vehicles'][0]['vehicle']['brake']['front_bias'] != .5
    assert study['vehicles'][1]['vehicle']['brake']['front_bias'] == .5
    assert study['vehicles'][1]['baseline']['brake']['front_bias'] != .5
    studies.request({'action': 'promote', 'id': study['id'], 'vehicle_id': variant['id']})
    assert (runtime / 'app/user_data/config/vehicles/alternate-bias.yml').is_file()
    with pytest.raises(ValueError, match='already'):
        studies.request({'action': 'promote', 'id': study['id'], 'vehicle_id': variant['id']})
    assert (runtime / 'vehicle.yml').read_bytes() == original


@pytest.mark.parametrize('mode,count', [('one-at-a-time', 5), ('combinations', 6)])
def test_sweep_modes_preview_and_generated_configs(runtime, mode, count):
    study = create()
    payload = {'id': study['id'], 'vehicle_id': study['vehicles'][0]['id'], 'mode': mode,
               'dimensions': [{'path': ['brake', 'front_bias'], 'values': [.4, .6]},
                              {'path': ['front', 'wheel', 'camber_deg'], 'start': -3, 'end': -1, 'count': 3}]}
    before = studies._path(study['id']).read_bytes()
    preview = studies.request({'action': 'preview', **payload})
    assert preview['generated'] == count
    assert studies._path(study['id']).read_bytes() == before
    generated = studies.request({'action': 'generate', **payload})
    assert len(generated['vehicles']) == count + 1
    assert studies._read(study['id'])['vehicles'][-1]['vehicle']['front']['wheel']['camber_deg'] == -1


def test_paired_rejects_mismatches_and_explosion(runtime):
    study = create()
    payload = {'vehicle_id': study['vehicles'][0]['id'], 'mode': 'paired', 'dimensions': [
        {'path': ['brake', 'front_bias'], 'values': [.4, .6]},
        {'path': ['front', 'wheel', 'camber_deg'], 'values': [-1, -2]}]}
    result = studies.sweep_preview(study, payload)
    assert len(result) == 2
    assert result[1]['changes'][1]['value'] == -2
    payload['dimensions'][1]['values'].append(-3)
    with pytest.raises(ValueError, match='equal'):
        studies.sweep_preview(study, payload)
    payload['mode'] = 'combinations'
    payload['dimensions'][0]['values'] = list(range(100))
    with pytest.raises(ValueError, match='Limit'):
        studies.sweep_preview(study, payload)


def test_invalid_values_and_paths_fail_before_mutation(runtime):
    study = create()
    vehicle = study['vehicles'][0]['vehicle']
    for path, value in [(['brake', 'front_bias'], float('nan')), (['brake', 'front_bias'], True),
                        (['unknown'], 4), (['paths', 'boblib'], '/tmp/elsewhere')]:
        with pytest.raises(ValueError):
            studies._edit(vehicle, [{'path': path, 'value': value}])
    field = next(f for f in studies.fields(vehicle) if f['path'] == ['front', 'suspension', 'upper_fore_i_m', 2])
    assert field['numeric'] and field['unit'] == 'm'
    edited = studies._edit(vehicle, [{'path': field['path'], 'value': .3}])
    assert edited['front']['suspension']['upper_fore_i_m'][2] == .3


def test_batch_restores_inputs_and_retains_failed_cases(runtime, monkeypatch):
    monkeypatch.setenv('BOBSIM_MAX_WORKERS', '1')
    study = create()
    study['analyses'] = [{'id': 'analysis', 'workflow_id': 'four-post', 'name': 'Rig', 'config_text': 'x: 1'}]
    study['vehicles'].append(copy.deepcopy(study['vehicles'][0]))
    study['vehicles'][1]['id'] = 'variant'
    config_path = runtime / 'config.yml'
    config_path.write_text('# original\nx: 2\n')
    before = (runtime / 'vehicle.yml').read_bytes()
    job = studies.actions.JOBS.create('study', 'test', [])
    batch = {'id': 'batch', 'vehicles': copy.deepcopy(study['vehicles']), 'analyses': study['analyses'],
             'cases': [{'vehicle_id': v['id'], 'analysis_id': 'analysis', 'label': v['name'], 'status': 'queued'}
                       for v in study['vehicles']]}
    study['batches'] = [batch]
    monkeypatch.setattr(studies, '_config_path', lambda _: config_path)
    calls = []

    def execute(vehicle, analysis, job_id, label):
        calls.append(label)
        (runtime / 'vehicle.yml').write_text('temporary: true')
        config_path.write_text('x: 99')
        if len(calls) == 1:
            raise ValueError('Bad case')
        return {'id': 'saved-result'}

    monkeypatch.setattr(studies, '_execute_case', execute)
    studies.execution.reserve()
    studies._run(study, batch, job['id'])
    assert not studies.execution.LOCK.locked()
    assert (runtime / 'vehicle.yml').read_bytes() == before
    assert config_path.read_text() == '# original\nx: 2\n'
    assert [c['status'] for c in batch['cases']] == ['failed', 'succeeded']
    assert studies.actions.JOBS.get(job['id'])['status'] == 'failed'
    study['vehicles'][0]['vehicle']['brake']['front_bias'] = .123
    assert batch['vehicles'][0]['vehicle']['brake']['front_bias'] != .123


def test_cancel_does_not_start_remaining_cases(runtime, monkeypatch):
    study = create()
    job = studies.actions.JOBS.create('study', 'test', [])
    studies.actions.JOBS.cancel(job['id'])
    batch = {'vehicles': study['vehicles'], 'analyses': [], 'cases': [{'status': 'queued'}]}
    study['batches'] = [batch]
    monkeypatch.setattr(studies, '_execute_case', lambda *args: pytest.fail('Cancelled case ran'))
    studies.execution.reserve()
    studies._run(study, batch, job['id'])
    assert batch['status'] == 'cancelled'
    assert batch['cases'][0]['status'] == 'cancelled'
    assert not studies.execution.LOCK.locked()


def test_crash_recovery_restores_exact_bytes_and_removes_new_files(runtime):
    original = (runtime / 'vehicle.yml').read_bytes()
    new = runtime / 'new.yml'
    studies._backup([runtime / 'vehicle.yml', new])
    (runtime / 'vehicle.yml').write_text('interrupted')
    new.write_text('new')
    studies.recover_once()
    assert (runtime / 'vehicle.yml').read_bytes() == original
    assert not new.exists()
    assert not (studies.root() / 'input-journal.json').exists()


def test_metrics_overlay_and_pdf_use_archived_results(runtime):
    study = create()
    directory = runtime / 'app/user_data/results/saved/case'
    directory.mkdir(parents=True)
    metrics = directory / 'metrics.csv'
    metrics.write_text('metric,value\nroll_gain,1.2\n')
    signals = directory / 'signals.csv'
    signals.write_text('time,roll\n0,0\n1,1\n2,0\n')
    study['batches'] = [{'id': 'batch', 'created_at': 100, 'cases': [{
        'vehicle_id': 'vehicle', 'analysis_id': 'analysis', 'label': 'Baseline', 'status': 'succeeded',
        'result': {'files': [{'label': 'Metrics', 'kind': 'csv', 'path': metrics.relative_to(runtime).as_posix()},
                             {'label': 'Signals', 'kind': 'csv', 'path': signals.relative_to(runtime).as_posix()}]}}]}]
    studies._write(studies._path(study['id']), study)
    comparison = studies.comparison(study['id'], 'batch')
    assert comparison['cases'][0]['metrics']['roll_gain'] == 1.2
    payload = {'id': study['id'], 'batch': 'batch', 'analysis_id': 'analysis', 'source': 'Signals',
               'vehicles': ['vehicle'], 'x_axis': 'time', 'signal': 'roll'}
    traces = studies.series(payload)
    assert traces['traces'][0]['y'] == [0, 1, 0]
    pdf = runtime / studies.export_pdf(payload)['path']
    assert pdf.read_bytes().startswith(b'%PDF')
    with pytest.raises(ValueError, match='between'):
        studies.series({**payload, 'vehicles': []})


def test_batch_dispatch_archives_each_case_and_restores_workspace(runtime, monkeypatch):
    """Exercise the real subprocess/archive boundary with a deterministic probe."""
    import sys
    import time
    from app.server import app
    from app.server.contracts import ActionSpec
    from bobsim.visualization import saved_modelica
    monkeypatch.setattr(saved_modelica, 'capture_saved', lambda *args, **kwargs: [])

    repo = Path(__file__).parents[1]
    (runtime / 'bobsim/vehicle').mkdir(parents=True)
    (runtime / 'bobsim/vehicle/tires').symlink_to(repo / 'bobsim/vehicle/tires', target_is_directory=True)
    workflow = studies.data._workflow_by_id('four-post')
    seed = runtime / workflow.config
    seed.parent.mkdir(parents=True)
    seed.write_bytes((repo / workflow.config).read_bytes())
    study = create()
    first = study['vehicles'][0]
    first['vehicle']['brake']['front_bias'] = .4
    second = copy.deepcopy(first)
    second['id'] = 'second'
    second['name'] = 'Second'
    second['vehicle']['brake']['front_bias'] = .6
    study['vehicles'].append(second)
    study['analyses'] = [{'id': 'analysis', 'name': 'Probe', 'workflow_id': 'four-post',
                          'config_text': seed.read_text()}]
    # Store the full definition, not the browser projection.
    studies._write(studies._path(study['id']), study)
    original = (runtime / 'vehicle.yml').read_bytes()
    output = next(o for o in workflow.outputs if o.label == 'Metrics').path
    command = (
        "from pathlib import Path; import yaml; "
        "v=yaml.safe_load(Path('vehicle.yml').read_text()); "
        f"p=Path({output!r}); p.parent.mkdir(parents=True,exist_ok=True); "
        "p.write_text('metric,value\\nfront_bias,'+str(v['brake']['front_bias'])+'\\n')"
    )
    monkeypatch.setattr(studies.actions, 'ROOT', runtime)
    monkeypatch.setattr(studies.actions, 'ACTION_SPECS', {
        'run-four-post': ActionSpec('run-four-post', 'Input probe', (sys.executable, '-c', command))})
    monkeypatch.setattr(studies.actions, '_run_action_process', studies.actions._run_subprocess_action)
    monkeypatch.setattr(studies, '_prepare_binary', lambda *args: None)
    # The test needs the unwrapped subprocess action, not the facade's ROOT sync.
    monkeypatch.setattr(studies.actions, '_run_action_process', app._DEFAULT_RUN_SUBPROCESS_ACTION)
    job = studies.start(study['id'])
    deadline = time.monotonic() + 15
    while studies.execution.LOCK.locked() and time.monotonic() < deadline:
        time.sleep(.02)
    assert not studies.execution.LOCK.locked()
    finished = studies.actions.JOBS.get(job['id'])
    assert finished['status'] == 'succeeded', finished['log']
    assert (runtime / 'vehicle.yml').read_bytes() == original
    saved = studies._read(study['id'])
    rows = studies.comparison(study['id'], saved['batches'][0]['id'])['cases']
    assert [row['metrics']['front_bias'] for row in rows] == [.4, .6]
    for case in saved['batches'][0]['cases']:
        result = case['result']
        assert (runtime / result['vehicle_snapshot']).exists()
        assert (runtime / result['config_snapshot']).exists()


def test_single_simulation_has_independent_editable_setup(runtime):
    repo = Path(__file__).parents[1]
    workflow = studies.data._workflow_by_id('four-post')
    seed = runtime / workflow.config
    seed.parent.mkdir(parents=True)
    seed.write_bytes((repo / workflow.config).read_bytes())
    study = create()
    study = studies.request({'action': 'add-analysis', 'id': study['id'], 'workflow_id': 'four-post'})
    analysis = study['analyses'][0]
    active = studies._config_path(analysis)
    original = active.read_bytes()
    detail = studies.simulation(study['id'], analysis['id'])
    field = next(f for f in detail['fields'] if f['path'] == ['procedure', 'heaveMagnitude'])
    studies.request({'action': 'edit-analysis', 'id': study['id'], 'analysis_id': analysis['id'],
                     'name': 'Single simulation', 'values': {field['key']: .02}})
    updated = studies.simulation(study['id'], analysis['id'])
    assert updated['name'] == 'Single simulation'
    assert yaml.safe_load(updated['config_text'])['procedure']['heaveMagnitude'] == .02
    assert active.read_bytes() == original
    with pytest.raises(ValueError, match='finite'):
        studies.request({'action': 'edit-analysis', 'id': study['id'], 'analysis_id': analysis['id'],
                         'values': {field['key']: float('nan')}})


def test_targets_follow_all_vehicles_but_explicit_sets_remain_fixed(runtime):
    study = create()
    first = study['vehicles'][0]['id']
    study['analyses'] = [{'id': 'all'}, {'id': 'selected', 'vehicle_ids': [first]}]
    studies._write(studies._path(study['id']), study)
    study = studies.request({'action': 'duplicate', 'id': study['id'], 'vehicle_id': first})
    assert study['run_count'] == 3
    assert [(v['id'], a['id']) for v, a in studies.planned_cases(study)].count((first, 'selected')) == 1
    study = studies.request({'action': 'remove-vehicle', 'id': study['id'], 'vehicle_id': first})
    assert study['run_count'] == 1
    assert study['analyses'][1]['vehicle_ids'] == []  # Never silently retarget to all.
    with pytest.raises(ValueError, match='at least one'):
        studies._targets(study, [])
    with pytest.raises(ValueError, match='no longer exists'):
        studies._targets(study, ['missing'])


def test_structured_setup_is_independent_and_rejects_invalid_matrices(runtime, monkeypatch):
    study = create()
    variant = study['vehicles'][0]
    original = (runtime / 'vehicle.yml').read_bytes()
    # Template lookups use the real repository only; preserve isolation of active files.
    monkeypatch.setattr(studies.data, '_vehicle_with_architecture_defaults', lambda value, **kw: value)
    matrix = next(f for f in variant['setup_fields'] if f.get('array_shape') == [3, 3] and not f['disabled'])
    values = copy.deepcopy(matrix['value'])
    values[0][0] = float(values[0][0]) + .01
    values = [[float(v) for v in row] for row in values]
    updated = studies.request({'action': 'edit-setup', 'id': study['id'], 'vehicle_id': variant['id'],
                               'values': {matrix['key']: values}})
    assert next(f for f in updated['vehicles'][0]['setup_fields'] if f['key'] == matrix['key'])['value'] == values
    assert (runtime / 'vehicle.yml').read_bytes() == original
    before = studies._path(study['id']).read_bytes()
    values[0][0] = float('nan')
    with pytest.raises(ValueError, match='finite'):
        studies.request({'action': 'edit-setup', 'id': study['id'], 'vehicle_id': variant['id'],
                         'values': {matrix['key']: values}})
    assert studies._path(study['id']).read_bytes() == before


def test_selected_case_execution_snapshots_only_requested_pairs(runtime, monkeypatch):
    study = create()
    first = study['vehicles'][0]['id']
    study = studies.request({'action': 'duplicate', 'id': study['id'], 'vehicle_id': first})
    study = studies._read(study['id'])
    study['analyses'] = [{'id': 'rig', 'name': 'Rig', 'workflow_id': 'four-post', 'config_text': '{}'}]
    studies._write(studies._path(study['id']), study)
    class NoThread:
        def __init__(self, **kwargs):
            pass
        def start(self):
            pass
    monkeypatch.setattr(studies.threading, 'Thread', NoThread)
    studies.start(study['id'], [{'vehicle_id': first, 'analysis_id': 'rig'}])
    studies.execution.LOCK.release()
    batch = studies._read(study['id'])['batches'][0]
    assert len(batch['cases']) == 1
    assert batch['cases'][0]['vehicle_id'] == first
    studies.request({'action': 'edit', 'id': study['id'], 'vehicle_id': first,
                     'changes': [{'path': ['brake', 'front_bias'], 'value': .123}]})
    assert studies._read(study['id'])['batches'][0]['vehicles'][0]['vehicle']['brake']['front_bias'] != .123
    with pytest.raises(ValueError, match='no longer'):
        studies.start(study['id'], [{'vehicle_id': 'gone', 'analysis_id': 'rig'}])
    assert not studies.execution.LOCK.locked()


@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_report_comparison_reuses_layout_units_groups_and_archived_edits(runtime, monkeypatch, theme):
    import json
    from app.server import study_reports
    study = create()
    page = {'title': 'Response', 'layout': 'dual', 'subplots': [
        {'title': title, 'x': {'key': 'time', 'label': 'Time (ms)', 'scale': 1000},
         'y': {'key': 'roll', 'label': 'Roll (deg)', 'scale': 2}} for title in ['Front', 'Rear']]}
    cases = []
    for i in range(2):
        directory = runtime / f'result{i}'
        directory.mkdir()
        bundle = directory / 'report-data.json'
        bundle.write_text(json.dumps({'config': {'plots': {'response': page}}, 'result': {
            'series': {'time': {'15': [0, 1]}, 'roll': {'15': [i, i+1]}}}}))
        cases.append({'vehicle_id': f'v{i}', 'analysis_id': 'rig', 'label': f'Vehicle {i}', 'status': 'succeeded',
                      'result': {'id': f'result{i}', 'workspace_result_path': directory.relative_to(runtime).as_posix(),
                                 'files': [{'kind': 'json', 'label': 'Report Data',
                                            'path': bundle.relative_to(runtime).as_posix()}]}})
    batch = {'id': 'batch', 'vehicles': [{'id': c['vehicle_id'], 'name': c['label']} for c in cases], 'cases': cases}
    study['batches'] = [batch]
    studies._write(studies._path(study['id']), study)
    payload = {'id': study['id'], 'batch': 'batch', 'analysis_id': 'rig', 'vehicles': ['v0', 'v1']}
    loaded = study_reports.report(payload)
    assert loaded['pages'][0]['layout'] == 'dual'
    plot, result, warnings = study_reports.comparison_page(batch, cases, 'response')
    assert not warnings
    assert len(plot['subplots']) == 2
    from bobsim.plotting.plot_types.signal_plot import SignalPlot
    traces = SignalPlot().get_xy(result, plot['subplots'][0])
    assert len(traces) == 2
    assert list(traces[0]['x']) == [0, 1000]  # Scaling applied exactly once.
    assert list(traces[1]['y']) == [2, 4]
    assert traces[1]['label'] == 'Vehicle 1 · V=15 m/s'
    assert traces[0]['color'] != traces[1]['color']
    from matplotlib.figure import Figure
    backgrounds = []
    savefig = Figure.savefig
    def record_background(figure, *args, **kwargs):
        backgrounds.append(figure.get_facecolor())
        return savefig(figure, *args, **kwargs)
    monkeypatch.setattr(Figure, 'savefig', record_background)
    image = study_reports.report({**payload, 'action': 'preview', 'page': 'response', 'theme': theme})
    assert image['image'].startswith('data:image/png;base64,')
    expected = (19/255, 23/255, 32/255, 1) if theme == 'dark' else (1, 1, 1, 1)
    assert backgrounds[-1] == pytest.approx(expected)
    pdf = study_reports.report({**payload, 'action': 'export', 'theme': theme})
    assert (runtime / pdf['path']).read_bytes().startswith(b'%PDF')
    assert backgrounds[-1] == (1, 1, 1, 1)
    # An edited individual report becomes the common layout without changing stored data.
    page['title'] = 'Edited response'
    (runtime / 'result0/report-layout.json').write_text(json.dumps({'plots': {'response': page}}))
    assert study_reports.report(payload)['pages'][0]['title'] == 'Edited response'
    single, _, _ = study_reports.comparison_page(batch, cases[1:], 'response')
    assert single['subplots'][0]['color'] == plot['subplots'][0]['overlay'][0]['color']


def test_sweep_tree_parentage_and_parent_removal(runtime):
    study = create()
    baseline = study['vehicles'][0]['id']
    study = studies.request({'action': 'generate', 'id': study['id'], 'vehicle_id': baseline,
                             'mode': 'one-at-a-time',
                             'dimensions': [{'path': ['brake', 'front_bias'], 'values': [.4, .6]}]})
    child = study['vehicles'][1]['id']
    assert all(v['parent_id'] == baseline for v in study['vehicles'][1:])
    study = studies.request({'action': 'duplicate', 'id': study['id'], 'vehicle_id': child})
    grandchild = study['vehicles'][-1]['id']
    assert study['vehicles'][-1]['parent_id'] == child
    study = studies.request({'action': 'remove-vehicle', 'id': study['id'], 'vehicle_id': child})
    assert next(v for v in study['vehicles'] if v['id'] == grandchild)['parent_id'] == baseline
    stored = studies._read(study['id'])
    assert next(v for v in stored['vehicles'] if v['id'] == grandchild)['parent_id'] == baseline


def test_legacy_sweep_tree_infers_parent_without_mutating_document(runtime):
    study = create()
    source = studies._read(study['id'])['vehicles'][0]
    source.pop('parent_id')
    child = copy.deepcopy(source)
    child['id'] = 'legacy-child'
    child['vehicle']['brake']['front_bias'] = .4
    document = {'id': study['id'], 'vehicles': [source, child], 'analyses': [], 'batches': []}
    assert studies._view(document)['vehicles'][1]['parent_id'] == source['id']
    assert 'parent_id' not in child


def test_study_vehicle_never_overwrites_active_setup(runtime):
    import json
    study = create()
    parent = study['vehicles'][0]['id']
    study = studies.request({'action': 'duplicate', 'id': study['id'], 'vehicle_id': parent})
    child = study['vehicles'][-1]['id']
    studies.request({'action': 'edit', 'id': study['id'], 'vehicle_id': child,
                     'changes': [{'path': ['brake', 'front_bias'], 'value': .42}]})
    active = (runtime / 'vehicle.yml').read_bytes()
    payload = studies.request({'action': 'load-setup', 'id': study['id'], 'vehicle_id': child})
    assert payload['data']['brake']['front_bias'] == .42
    assert payload['vehicle_workspace']['key'] == studies.data._vehicle_workspace_key_from_data(payload['data'])
    assert (runtime / 'vehicle.yml').read_bytes() == active
    saved = studies.request({'action': 'save-loaded-setup', 'id': study['id'], 'vehicle_id': child,
                             'values': {json.dumps(['brake', 'front_bias']): .55}})
    document = studies._read(study['id'])
    assert (runtime / 'vehicle.yml').read_bytes() == active
    assert saved['data']['brake']['front_bias'] == .55
    assert document['vehicles'][-1]['vehicle']['brake']['front_bias'] == .55
    assert document['vehicles'][0]['vehicle']['brake']['front_bias'] != .55
    assert document['vehicles'][-1]['parent_id'] == parent


def test_shared_simulation_library_edits_study_without_copying_to_vehicle_library(runtime):
    study = create()
    seed = Path('bobsim/analyses/four_post/four_post_eval_config.yml')
    (runtime / seed).parent.mkdir(parents=True, exist_ok=True)
    (runtime / seed).write_text((Path(__file__).parents[1] / seed).read_text())
    payload = {'study_id': study['id'], 'workflow_id': 'four-post'}
    created = studies.data.simulation_workspace('create', payload)['simulation']
    loaded = studies.data.simulation_workspace('load', {'study_id': study['id'], 'id': created['id']})
    assert loaded['config']['id'] == 'four-post'
    studies.data.simulation_workspace('rename', {'study_id': study['id'], 'id': created['id'], 'name': 'Study rig'})
    studies.data.simulation_workspace('save', {'study_id': study['id'], 'id': created['id']})
    document = studies._read(study['id'])
    assert document['analyses'][0]['name'] == 'Study rig'
    assert len(studies.planned_cases(document)) == 1
    assert not studies.data.simulation_workspace()['simulations']
    studies.data.simulation_workspace('delete', {'study_id': study['id'], 'id': created['id']})
    assert not studies._read(study['id'])['analyses']


def test_legacy_sweep_keeps_parent_after_source_setup_changes(runtime):
    study = create()
    source = studies._read(study['id'])['vehicles'][0]
    source.pop('parent_id')
    child = copy.deepcopy(source)
    child.update(id='child', name=source['name'] + ' · brake.front_bias=0.4')
    child['vehicle']['brake']['front_bias'] = .4
    source['vehicle']['brake']['front_bias'] = .6
    document = {'id': study['id'], 'vehicles': [source, child], 'analyses': [], 'batches': []}
    assert studies._view(document)['vehicles'][1]['parent_id'] == source['id']


def lap_graph():
    return [
        {'id': 'lap', 'name': 'Lap', 'workflow_id': 'lap-qss', 'config_text': '{}',
         'ggv_source_id': 'ggv', 'racing_line_source_id': 'line'},
        {'id': 'ggv', 'name': 'GGV', 'workflow_id': 'ggv', 'config_text': '{}', 'parent_analysis_id': 'lap'},
        {'id': 'line', 'name': 'Line', 'workflow_id': 'racing-line', 'config_text': '{}', 'parent_analysis_id': 'lap'},
    ]


def test_lap_dependencies_created_or_reuse_dedicated_inputs(runtime):
    from app.server.study_dependencies import ensure_inputs
    repo = Path(__file__).parents[1]
    for kind in ('ggv', 'racing-line'):
        path = runtime / studies.data._sim_config_spec(kind).path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((repo / path.relative_to(runtime)).read_bytes())
    lap = lap_graph()[0]
    lap.pop('ggv_source_id')
    lap.pop('racing_line_source_id')
    items = [lap]
    ensure_inputs(items, lap)
    assert len(items) == 3
    assert all(a['parent_analysis_id'] == 'lap' for a in items[1:])
    ensure_inputs(items, lap)
    assert len(items) == 3
    dedicated = copy.deepcopy(items[1:])
    for a in dedicated:
        a.pop('parent_analysis_id')
    second = {'id': 'lap2', 'workflow_id': 'lap-qss'}
    ensure_inputs(dedicated, second)
    assert len(dedicated) == 2
    assert second['ggv_source_id'] == lap['ggv_source_id']
    assert second['racing_line_source_id'] == lap['racing_line_source_id']


def test_lap_plan_orders_deduplicates_and_validates_targets():
    from app.server.study_dependencies import ordered_cases
    study = {'vehicles': [{'id': 'a', 'name': 'A'}, {'id': 'b', 'name': 'B'}], 'analyses': lap_graph()}
    study['analyses'].append({**study['analyses'][0], 'id': 'lap2'})
    pairs = [(v['id'], a['id']) for v, a in ordered_cases(study, strict=True)]
    assert pairs == [('a', 'ggv'), ('a', 'line'), ('a', 'lap'), ('b', 'ggv'), ('b', 'line'),
                     ('b', 'lap'), ('a', 'lap2'), ('b', 'lap2')]
    assert [a['id'] for _, a in ordered_cases(study, {('b', 'lap2')}, strict=True)] == ['ggv', 'line', 'lap2']
    study['analyses'][1]['vehicle_ids'] = ['a']
    with pytest.raises(ValueError, match='must include B'):
        ordered_cases(study, strict=True)
    study['analyses'].pop(1)
    with pytest.raises(ValueError, match='connect a GGV'):
        ordered_cases(study, strict=True)


@pytest.mark.parametrize('fail_first', [False, True])
def test_lap_batch_binds_only_same_vehicle_results_and_blocks_failed_inputs(runtime, monkeypatch, fail_first):
    from app.server.study_dependencies import ordered_cases
    study = create()
    second = copy.deepcopy(study['vehicles'][0])
    second.update(id='second', name='Second')
    second['vehicle']['brake']['front_bias'] = .123
    study['vehicles'].append(second)
    study['analyses'] = lap_graph()
    batch = {'id': 'batch', 'vehicles': copy.deepcopy(study['vehicles']), 'analyses': copy.deepcopy(study['analyses']),
             'cases': [{'vehicle_id': v['id'], 'analysis_id': a['id'], 'label': v['name'], 'status': 'queued'}
                       for v, a in ordered_cases(study, strict=True)]}
    study['batches'] = [batch]
    original = (runtime / 'vehicle.yml').read_bytes()
    config = runtime / 'config.yml'
    config.write_text('original')
    monkeypatch.setattr(studies, '_config_path', lambda _: config)
    bound = []

    def bind(analysis, analyses, key, *, runs):
        bias = yaml.safe_load((runtime / 'vehicle.yml').read_text())['brake']['front_bias']
        assert {r['bias'] for r in runs} == {bias}
        assert {r['simulation']['id'] for r in runs} == {'ggv', 'line'}
        bound.append(bias)
        return 'bound: true'

    def execute(vehicle, analysis, job, label):
        bias = vehicle['brake']['front_bias']
        if fail_first and bias != .123 and analysis['id'] == 'ggv':
            raise ValueError('Source failed')
        if analysis['id'] == 'lap':
            assert yaml.safe_load(analysis['config_text'])['bound']
        return {'id': label + analysis['id'], 'bias': bias, 'simulation': {'id': analysis['id']}}

    monkeypatch.setattr(studies.data, 'linked_lap_config', bind)
    monkeypatch.setattr(studies, '_execute_case', execute)
    job = studies.actions.JOBS.create('study', 'test', [])
    studies.execution.reserve()
    studies._run(study, batch, job['id'])
    assert len(bound) == (1 if fail_first else 2)
    assert batch['cases'][-1]['status'] == 'succeeded'
    assert batch['cases'][2]['status'] == ('failed' if fail_first else 'succeeded')
    assert batch['analyses'][0]['config_text'] == '{}'
    assert (runtime / 'vehicle.yml').read_bytes() == original
    assert config.read_text() == 'original'
    assert not studies.execution.LOCK.locked()


def test_shared_setup_creates_lap_inputs_and_can_rewire_to_dedicated_source(runtime):
    repo = Path(__file__).parents[1]
    for kind in ('lap-qss', 'ggv', 'racing-line'):
        path = runtime / studies.data._sim_config_spec(kind).path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((repo / path.relative_to(runtime)).read_bytes())
    study = create()
    scope = {'study_id': study['id']}
    workspace = studies.data._simulation_workspace('create', {**scope, 'workflow_id': 'lap-qss'})
    lap = workspace['simulation']
    inputs = [entry for entry in workspace['simulations'] if entry['id'] != lap['id']]
    assert {entry['workflow_id'] for entry in inputs} == {'ggv', 'racing-line'}
    assert all(entry['parent_analysis_id'] == lap['id'] for entry in inputs)
    view = studies._view(studies._read(study['id']))
    assert view['run_count'] == 3
    assert not view['run_plan']['error']
    assert [case['analysis_id'] for case in view['run_plan']['cases']] == [
        lap['ggv_source_id'], lap['racing_line_source_id'], lap['id']]
    invalid = studies._read(study['id'])
    next(a for a in invalid['analyses'] if a['id'] == lap['id'])['ggv_source_id'] = 'missing'
    rejected = studies._view(invalid)['run_plan']
    assert not rejected['cases'] and 'connect a GGV' in rejected['error']
    dedicated = studies.data._simulation_workspace('create', {**scope, 'workflow_id': 'ggv'})['simulation']
    workspace = studies.data._simulation_workspace('set-ggv', {**scope, 'id': lap['id'], 'source_id': dedicated['id']})
    assert workspace['simulation']['ggv_source_id'] == dedicated['id']
    old = next(entry for entry in workspace['simulations'] if entry['id'] == lap['ggv_source_id'])
    assert 'parent_analysis_id' not in old
    loaded = studies.data._simulation_workspace('load', {**scope, 'id': lap['id']})
    assert loaded['config']


def test_lap_batch_archive_binding_integration(runtime, monkeypatch):
    """Exercise real input capture, archives and link checks with probe outputs."""
    import json
    from app.server import app
    monkeypatch.setattr(studies.actions, "ACTION_SPECS", app.ACTION_SPECS)
    from app.server.study_dependencies import ordered_cases
    from bobsim.analyses.racing_line.racing_line_sim import line_signature
    repo = Path(__file__).parents[1]
    (runtime / 'bobsim/vehicle').mkdir(parents=True)
    (runtime / 'bobsim/vehicle/tires').symlink_to(repo / 'bobsim/vehicle/tires', target_is_directory=True)
    study = create()
    study['analyses'] = lap_graph()
    for a in study['analyses']:
        spec = studies.data._sim_config_spec(a['workflow_id'])
        seed = runtime / spec.path
        seed.parent.mkdir(parents=True, exist_ok=True)
        seed.write_bytes((repo / spec.path).read_bytes())
        a['config_text'] = seed.read_text()
    line = yaml.safe_load(study['analyses'][2]['config_text'])
    track = runtime / line['track']['boundary_csv']
    track.parent.mkdir(parents=True, exist_ok=True)
    track.write_bytes((repo / line['track']['boundary_csv']).read_bytes())
    studies.data._inherit_ggv_fidelity(study['analyses'])
    batch = {'id': 'batch', 'vehicles': study['vehicles'], 'analyses': study['analyses'],
             'cases': [{'vehicle_id': v['id'], 'analysis_id': a['id'], 'label': a['name'], 'status': 'queued'}
                       for v, a in ordered_cases(study, strict=True)]}
    study['batches'] = [batch]
    actions = []

    def probe(action, job_id):
        kind = action.id.removeprefix('run-')
        actions.append(kind)
        workflow = studies.data._workflow_by_id(kind)
        config = yaml.safe_load(studies._config_path({'workflow_id': kind}).read_text())
        if kind == 'ggv':
            import hashlib
            label, content = 'Raw CSV', 'speed_mps,ay_mps2,ax_accel_mps2,ax_brake_mps2\n5,0,10,-10\n'
            proof = runtime / next(o.path for o in workflow.outputs if o.label == 'Qualification')
            proof.parent.mkdir(parents=True, exist_ok=True)
            proof.write_text(json.dumps(dict(id='ggv-probe', csv_sha256=hashlib.sha256(content.encode()).hexdigest())))
            monkeypatch.setattr(studies.data.compiled_case, 'verify', lambda *args: None)
        elif kind == 'racing-line':
            label, content = 'Racing line', json.dumps({'signature': line_signature(config, runtime)})
        else:
            assert config['qss']['generate_if_missing'] is False
            assert config['qss']['linked_ggv']['run_id'] == batch['cases'][0]['result']['id']
            assert config['linked_racing_line']['run_id'] == batch['cases'][1]['result']['id']
            assert (runtime / config['qss']['ggv_csv']).is_file()
            label, content = 'Summary', '{}'
        output = runtime / next(o.path for o in workflow.outputs if o.label == label)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content)
        return 0

    monkeypatch.setattr(studies.actions, '_run_action_process', probe)
    job = studies.actions.JOBS.create('study', 'test', [])
    studies.execution.reserve()
    studies._run(study, batch, job['id'])
    assert batch['status'] == 'succeeded', studies.actions.JOBS.get(job['id'])['log']
    assert actions == ['ggv', 'racing-line', 'lap-qss']


def test_native_analysis_settings_and_runs_are_study_scoped(runtime, monkeypatch):
    from app.server import operating_points as op
    monkeypatch.setattr(op, 'root', lambda: runtime / 'operating-points')
    run_id = 'a' * 32
    op._write(op._path(run_id) / 'run.json', dict(id=run_id, source_id='source',
        label='Compiled calibration', status='complete', cells={}, speeds=[15], workers=2))
    monkeypatch.setattr(op, 'catalog', lambda: dict(sources=[dict(id='source')]))
    first, second = create(), create()
    settings = dict(action='operating-settings', id=first['id'], source_id='source', speeds=[10, 20], workers=2)
    studies.request(settings)
    for _ in range(2):
        studies.request(dict(action='attach-operating-run', id=first['id'], run_id=run_id))
    saved = studies.request(dict(id=first['id']))['operating_points']
    assert saved == dict(source_id='source', speeds=[10, 20], workers=2, run_ids=[run_id], enabled=True)
    assert 'operating_points' not in studies.request(dict(id=second['id']))
    with pytest.raises(ValueError, match='Speeds'):
        studies.request(dict(settings, speeds=[float('nan')]))
    assert studies.request(dict(id=first['id']))['operating_points'] == saved
    with pytest.raises(ValueError, match='registered'):
        studies.request(dict(settings, source_id='missing'))


def test_sweep_preview_respects_explicit_targets_and_retains_design(runtime):
    study = create()
    base = study['vehicles'][0]['id']
    stored = studies._read(study['id'])
    stored['analyses'] = [
        {'id': 'all', 'name': 'All setups', 'workflow_id': 'four-post'},
        {'id': 'selected', 'name': 'Baseline only', 'workflow_id': 'four-post', 'vehicle_ids': [base]}]
    studies._write(studies._path(stored['id']), stored)
    payload = {'id': study['id'], 'vehicle_id': base, 'mode': 'one-at-a-time',
               'dimensions': [{'path': ['brake', 'front_bias'], 'values': [.4, .6]}]}
    preview = studies.request({'action': 'preview', **payload})
    assert preview['total_runs'] == 4
    assert preview['additional_runs'] == 2
    assert preview['excluded_analyses'] == ['Baseline only']
    studies.request({'action': 'generate', **payload})
    variants = studies._read(study['id'])['vehicles'][1:]
    assert variants[0]['sweep']['source_id'] == base
    assert variants[0]['sweep'] == variants[1]['sweep']
    assert variants[0]['sweep']['dimensions'] == payload['dimensions']


def test_report_reference_and_diagnostics_are_independent_of_execution_status(runtime, monkeypatch):
    from app.server import study_reports

    study = create()
    cases = [{"vehicle_id": f"v{i}", "analysis_id": "rig", "label": f"Vehicle {i}",
              "status": "succeeded", "result": {"id": f"r{i}"}} for i in range(2)]
    study["batches"] = [{"id": "batch", "cases": cases}]
    studies._write(studies._path(study["id"]), study)

    def archived_inputs(case):
        config = {"plots": {"plot": {"title": case["label"]}},
                  "validation": {"residual_tolerance": 1e-6},
                  "report": {"notes": ["Archived method note"]}}
        summary = {"accepted_points": 3, "rejected_points": 2} if case["vehicle_id"] == "v1" else {}
        return config, {"summary": summary}, []

    monkeypatch.setattr(study_reports, "_inputs", archived_inputs)
    payload = {"id": study["id"], "batch": "batch", "analysis_id": "rig",
               "vehicles": ["v0", "v1"], "reference": "v1"}
    result = study_reports.report(payload)
    assert result["reference"] == "Vehicle 1"
    assert result["pages"][0]["title"] == "Vehicle 1"
    assert dict(result["diagnostics"][0]["metrics"]) == {"accepted_points": 3, "rejected_points": 2}
    assert result["diagnostics"][1]["metrics"] == []  # Success does not imply recorded acceptance.
    assert result["diagnostics"][1]["criteria"] == {"residual_tolerance": 1e-6}
    assert result["diagnostics"][0]["notes"] == ["Archived method note"]
    with pytest.raises(ValueError, match="reference vehicle must be included"):
        study_reports.report({**payload, "vehicles": ["v0"]})


def test_study_report_notices_preserve_scope_without_repetition():
    from app.server.study_reports import _group_notices

    assert _group_notices([("A", "Shared assumption"), ("B", "Shared assumption"),
                           ("A", "Missing signal")], ["A", "B"]) == [
        "All selected vehicles: Shared assumption", "A: Missing signal"]


def test_bulk_vehicle_removal_reparents_survivors_and_preserves_results(runtime):
    study = create()
    base = study['vehicles'][0]['id']
    study = studies.request({'action': 'duplicate', 'id': study['id'], 'vehicle_id': base})
    child = study['vehicles'][-1]['id']
    study = studies.request({'action': 'duplicate', 'id': study['id'], 'vehicle_id': child})
    grandchild = study['vehicles'][-1]['id']
    study = studies.request({'action': 'duplicate', 'id': study['id'], 'vehicle_id': grandchild})
    survivor = study['vehicles'][-1]['id']
    stored = studies._read(study['id'])
    stored['analyses'] = [{'id': 'all'}, {'id': 'explicit', 'vehicle_ids': [child, grandchild]}]
    stored['batches'] = [{'id': 'old', 'status': 'succeeded', 'vehicles': copy.deepcopy(stored['vehicles']),
                          'cases': [{'vehicle_id': child, 'status': 'succeeded'}]}]
    archive = copy.deepcopy(stored['batches'])
    studies._write(studies._path(study['id']), stored)
    result = studies.request({'action': 'remove-vehicles', 'id': study['id'],
                              'vehicle_ids': [grandchild, child, child]})
    assert [v['id'] for v in result['vehicles']] == [base, survivor]
    assert result['vehicles'][-1]['parent_id'] == base
    assert result['analyses'][1]['vehicle_ids'] == []
    assert result['run_count'] == 2
    assert studies._read(study['id'])['batches'] == archive


def test_remove_sweep_targets_exact_generation_and_keeps_source(runtime):
    study = create()
    base = study['vehicles'][0]['id']
    payload = {'action': 'generate', 'id': study['id'], 'vehicle_id': base,
               'dimensions': [{'path': ['brake', 'front_bias'], 'values': [.4, .6]}]}
    study = studies.request(payload)
    first_sweep = study['vehicles'][-1]['sweep']['id']
    study = studies.request(payload)
    other_ids = [v['id'] for v in study['vehicles'][-2:]]
    result = studies.request({'action': 'remove-sweep', 'id': study['id'], 'sweep_id': first_sweep})
    assert [v['id'] for v in result['vehicles']] == [base, *other_ids]
    before = studies._path(study['id']).read_bytes()
    for selection in [[], ['missing'], 'not-a-list', [None]]:
        with pytest.raises(ValueError):
            studies.request({'action': 'remove-vehicles', 'id': study['id'], 'vehicle_ids': selection})
        assert studies._path(study['id']).read_bytes() == before
    with pytest.raises(ValueError):
        studies.request({'action': 'remove-sweep', 'id': study['id'], 'sweep_id': first_sweep})
    assert studies._path(study['id']).read_bytes() == before


def test_remove_all_vehicles_and_running_guard(runtime):
    study = create()
    base = study['vehicles'][0]['id']
    study['batches'] = [{'id': 'active', 'status': 'running', 'cases': []}]
    studies._write(studies._path(study['id']), study)
    with pytest.raises(ValueError, match='while study cases are running'):
        studies.request({'action': 'remove-vehicle', 'id': study['id'], 'vehicle_id': base})
    assert studies._read(study['id'])['vehicles'][0]['id'] == base
    study['batches'][0]['status'] = 'cancelled'
    studies._write(studies._path(study['id']), study)
    result = studies.request({'action': 'remove-vehicles', 'id': study['id'], 'vehicle_ids': [base]})
    assert result['vehicles'] == []
    assert result['run_count'] == 0


def test_compiled_selection_only_considers_assigned_vehicles(runtime, monkeypatch):
    from app.server import compiled_studies

    repo = Path(__file__).parents[1]
    for kind in ("ggv", "ymd", "lap-qss", "racing-line"):
        path = runtime / studies.data._sim_config_spec(kind).path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((repo / path.relative_to(runtime)).read_bytes())
    study = create()
    first = study["vehicles"][0]["id"]
    study = studies.request(dict(action="duplicate", id=study["id"], vehicle_id=first))
    study = studies._read(study["id"])
    study["vehicles"][1]["vehicle"]["unsupported"] = True
    studies._write(studies._path(study["id"]), study)

    def plan(base, vehicle):
        if vehicle.get("unsupported"):
            raise ValueError("Unsupported vehicle")

    monkeypatch.setattr(compiled_studies, "sources", lambda: {"base": runtime / "LiteDirect.fmu"})
    monkeypatch.setattr(compiled_studies.lite_setup, "plan", plan)
    monkeypatch.setattr(compiled_studies.sys, "platform", "linux")
    for kind in ("ymd", "lap-qss"):
        study = studies.request(dict(action="add-analysis", id=study["id"], workflow_id=kind, vehicle_ids=[first]))
    configs = {a["workflow_id"]: yaml.safe_load(a["config_text"]) for a in study["analyses"]}
    for name in ("ggv", "ymd", "lap-qss"):
        assert configs[name]["engine"] == "BobLib.LiteDirect"
    assert configs["racing-line"]["gate_sampling"] == "track_rows"
    assert {v["id"] for v, a in studies.planned_cases(study)} == {first}


@pytest.mark.parametrize("failure", [False, True])
def test_study_publishes_batch_before_terminal_job_status(runtime, monkeypatch, failure):
    study = create()
    job = studies.actions.JOBS.create("study", "test", [])
    batch = {"vehicles": study["vehicles"], "analyses": [], "cases": []}
    study["batches"] = [batch]
    observed = []
    original = studies._write

    def publish(path, document):
        if document is study and "duration_s" in batch:
            observed.append(studies.actions.JOBS.get(job["id"])["status"])
            if failure:
                raise OSError("Could not write study")
        original(path, document)

    monkeypatch.setattr(studies, "_write", publish)
    studies.execution.reserve()
    studies._run(study, batch, job["id"])
    assert observed == ["running"]
    assert not studies.execution.LOCK.locked()
    assert studies.actions.JOBS.get(job["id"])["status"] == ("failed" if failure else "succeeded")
    if not failure:
        assert studies._read(study["id"])["batches"][-1]["duration_s"] >= 0


def test_incompatible_compiled_cases_block_launch_before_any_job(runtime, monkeypatch):
    from bobsim.analyses.envelope import lite_setup

    study = create()
    vehicle = study["vehicles"][0]
    config = yaml.safe_dump({"engine": "BobLib.LiteDirect", "base": "auto"})
    analysis = dict(id="map", name="Map", workflow_id="ggv", config_text=config)
    study = studies._read(study["id"])
    study["analyses"] = [analysis]
    studies._write(studies._path(study["id"]), study)

    def invalid(*_):
        raise ValueError("Incompatible suspension")

    monkeypatch.setattr(lite_setup, "inputs", invalid)
    issues = studies._case_issues([(vehicle, analysis)])
    assert "Incompatible suspension" in issues["map"]
    with pytest.raises(ValueError, match="Incompatible suspension"):
        studies.start(study["id"])
    assert not studies._read(study["id"])["batches"]
