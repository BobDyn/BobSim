"""Envelope results use recorded samples for both Study plots and PDF exports."""
import copy
import json

import matplotlib.pyplot as plt
import pytest

from app.server import report_editor, studies, study_reports
from bobsim.plotting.plot_types.signal_plot import SignalPlot
from bobsim.reporting.envelope_results import ggv, ymd


def test_ggv_preserves_units_feasibility_gaps_and_isolated_points():
    rows = [dict(speed_mps=10., ay_mps2=float(i), ax_accel_mps2=float(i + 2),
                 ax_brake_mps2=-2., accel_feasible=int(i != 2)) for i in range(4)]
    rows[1]['ax_brake_mps2'] = float('nan')
    original = copy.deepcopy(rows)
    pages, result = ggv(rows)
    traces = SignalPlot().get_xy(result, pages['ggv_v10'])
    assert [list(t['x']) for t in traces] == [[0, 1], [3], [0], [2, 3]]
    assert list(traces[0]['y']) == [2, 3]  # SI values, no implicit g conversion.
    assert [t['label'] for t in traces] == ['10 m/s · Acceleration'] * 2 + ['10 m/s · Braking'] * 2
    assert all(t['marker'] == '.' for t in traces)  # Isolated accepted samples remain visible.
    assert pages['ggv_v10']['x']['label'] == 'Lateral acceleration (m/s²)'
    assert rows == original


def native_run():
    cells = {}
    for beta, steering in [(0, -10), (0, -5), (0, 5), (1, -10), (1, -5)]:
        cells[f'10/{beta}/{steering}'] = dict(accepted=True, speed=10., beta_deg=beta,
                                            steering_deg=steering, ay=steering + beta * .1,
                                            yaw_moment_Nm=steering * 100 + beta)
    cells['10/0/0'] = dict(accepted=False, ay=1000, yaw_moment_Nm=2000)
    return dict(id='native', label='Captured calibration', speeds=[10.], cells=cells, status='interrupted')


def test_ymd_report_connects_only_adjacent_accepted_grid_points():
    run = native_run()
    pages, result = ymd(run)
    traces = SignalPlot().get_xy(result, pages['ymd_v10'])
    solid = [t for t in traces if t['linestyle'] == '-']
    dashed = [t for t in traces if t['linestyle'] == '--']
    assert [list(t['x']) for t in solid] == [[-10, -5], [5], [-9.9, -4.9]]
    assert sorted(list(t['x']) for t in dashed) == [[-10, -9.9], [-5, -4.9], [5]]
    assert all(1000 not in t['x'] for t in traces)
    assert pages['ymd_v10']['y']['label'] == 'Yaw moment (N·m)'


@pytest.fixture
def archive(tmp_path, monkeypatch):
    monkeypatch.setattr(studies.data, 'ROOT', tmp_path)
    batch = dict(id='batch', vehicles=[], cases=[])
    for i, name in enumerate(['Baseline', 'Variant 1']):
        csv = tmp_path / f'{i}.csv'
        csv.write_text('speed_mps,ay_mps2,ax_accel_mps2,ax_brake_mps2,accel_feasible,brake_feasible\n'
                       f'10,-1,{i + 2},-4,1,1\n10,0,999,-3,0,1\n10,1,{i + 3},-4,1,1\n')
        result = dict(workflow={'id': 'ggv'}, files=[dict(label='Raw CSV', kind='csv', path=csv.name)])
        batch['vehicles'].append(dict(id=f'v{i}', name=name))
        batch['cases'].append(dict(vehicle_id=f'v{i}', label=name, analysis_id='ggv', result=result))
    study = dict(id='study', batches=[batch], operating_points={'run_ids': ['native']})
    monkeypatch.setattr(studies, '_read', lambda _: study)
    return tmp_path, study


def test_archived_ggv_supports_selection_comparison_preview_and_pdf(archive):
    root, study = archive
    body = dict(id='study', batch='batch', analysis_id='ggv', vehicles=['v1'], reference='v1')
    files_before = {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
    load = study_reports.report(body)
    assert [p['id'] for p in load['pages']] == ['ggv_envelope', 'ggv_v10', 'ggv_capability']
    assert load['pages'][0]['conditions'] == {}
    assert load['pages'][1]['conditions'] == {'speed_mps': 10.}
    assert load['pages'][0]['quantity']['definition']['kind'] == 'surface'
    batch, cases = study_reports._runs(body)
    page, result, _ = study_reports.comparison_page(batch, cases, 'ggv_v10')
    traces = SignalPlot().get_xy(result, page)
    assert all(t['label'].startswith('Variant 1') for t in traces)
    assert all(999 not in t['y'] for t in traces)
    assert list(traces[0]['y']) == [3]
    image = study_reports.report({**body, 'action': 'preview', 'page': 'ggv_v10', 'theme': 'dark'})
    assert image['image'].startswith('data:image/png;base64,')
    pdf = study_reports.report({**body, 'action': 'export'})
    assert (root / pdf['path']).read_bytes().startswith(b'%PDF')
    assert {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()} == files_before
    assert not plt.get_fignums()


def test_native_report_uses_same_actions_and_enforces_study_attachment(archive, monkeypatch):
    from app.server import operating_points
    root, study = archive
    run = native_run()
    monkeypatch.setattr(operating_points, 'status', lambda _: run)
    body = dict(id='study', batch='native', run_kind='native')
    load = study_reports.report(body)
    assert load['pages'][0]['id'] == 'ymd_v10'
    assert 'interrupted' in load['warnings'][0] and '5/117' in load['warnings'][0]
    image = study_reports.report({**body, 'action': 'preview', 'page': 'ymd_v10', 'theme': 'light'})
    assert image['image'].startswith('data:image/png;base64,')
    pdf = study_reports.report({**body, 'action': 'export'})
    assert (root / pdf['path']).read_bytes().startswith(b'%PDF')
    with pytest.raises(ValueError, match='available report'):
        study_reports.report({**body, 'action': 'preview', 'page': 'missing'})
    run['status'] = 'running'
    with pytest.raises(ValueError, match='finish'):
        study_reports.report({**body, 'action': 'export'})
    study['operating_points']['run_ids'] = []
    with pytest.raises(ValueError, match='not attached'):
        study_reports.report(body)
    assert not plt.get_fignums()


def test_ggv_all_missing_branch_still_exposes_available_braking(archive):
    root, study = archive
    (root / '0.csv').write_text('speed_mps,ay_mps2,ax_accel_mps2,ax_brake_mps2\n10,-1,,-4\n10,1,,-3\n')
    config, result, _ = report_editor._inputs(studies.data, study['batches'][0]['cases'][0]['result'], None)
    traces = SignalPlot().get_xy(result, config['plots']['ggv_v10'])
    assert len(traces) == 1
    assert list(traces[0]['y']) == [-4, -3]


def test_comparison_retains_variant_only_speeds_and_surface_slices(archive):
    root, _ = archive
    path = root / '1.csv'
    path.write_text(path.read_text().replace('10,', '20,'))
    body = dict(id='study', batch='batch', analysis_id='ggv', vehicles=['v0', 'v1'], reference='v0')
    load = study_reports.report(body)
    assert {'ggv_v10', 'ggv_v20'} <= {p['id'] for p in load['pages']}
    payload = study_reports.report({**body, 'action': 'data', 'page': 'ggv_envelope'})
    traces = payload['panels'][0]['traces']
    assert {(t['vehicle_label'], t['speed_mps']) for t in traces} == {('Baseline', 10), ('Variant 1', 20)}
    payload = study_reports.report({**body, 'action': 'data', 'page': 'ggv_v20'})
    assert all(t['vehicle_label'] == 'Variant 1' for t in payload['panels'][0]['traces'])
    assert any('Baseline' in w and 'not recorded' in w for w in payload['warnings'])


@pytest.mark.parametrize('mismatch', ['axes', 'conditions'])
def test_comparison_does_not_relabel_incompatible_vehicle_data(archive, monkeypatch, mismatch):
    original = study_reports._inputs

    def inputs(case):
        config, result, notes = original(case)
        config = copy.deepcopy(config)
        if case['vehicle_id'] == 'v1':
            page = config['plots']['ggv_v10']
            if mismatch == 'axes':
                page['y']['scale'] = .1
                page['y']['label'] = 'Different acceleration units'
            else:
                page['conditions']['speed_mps'] = 20
        return config, result, notes

    monkeypatch.setattr(study_reports, '_inputs', inputs)
    payload = study_reports.report(dict(id='study', batch='batch', analysis_id='ggv',
                                        vehicles=['v0', 'v1'], reference='v0', action='data', page='ggv_v10'))
    assert all(t['vehicle_label'] == 'Baseline' for t in payload['panels'][0]['traces'])
    assert any('Variant 1' in w and 'comparison omitted' in w for w in payload['warnings'])


def test_new_ggv_report_archives_shared_plot_inputs(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from bobsim.analyses.ggv import ggv_generation as generator
    for name in ('title', 'ggv_summary', 'ggv_envelope', 'ggv_capability', 'ggv_track'):
        monkeypatch.setattr(generator, '_add_' + name + '_page', lambda *args: None)
    envelope = SimpleNamespace(speed=10, ay=[-1, 0, 1], ax_accel=[2, float('nan'), 3], ax_brake=[-4, -5, -4])
    path = tmp_path / 'ggv.pdf'
    generator.build_ggv_report_pdf([envelope], summary={'speed_max_mps': 10}, capability_rows=[],
                                   track_rows=[], projection_summary={}, config={}, output_path=path)
    saved = json.loads(path.with_suffix('.report-data.json').read_text())
    traces = SignalPlot().get_xy(saved['result'], saved['config']['plots']['ggv_v10'])
    assert [list(t['x']) for t in traces] == [[-1], [1], [-1, 0, 1]]
    assert saved['result']['summary']['speed_max_mps'] == 10


def test_interactive_data_uses_recorded_speed_and_does_not_bridge_rejection(archive):
    root, study = archive
    body = dict(id='study', batch='batch', analysis_id='ggv', vehicles=['v0'], reference='v0', action='data')
    payload = study_reports.report({**body, 'page': 'ggv_envelope'})
    assert payload['spatial'] is True
    traces = payload['panels'][0]['traces']
    assert [t['x'] for t in traces] == [[-1], [1], [-1, 0, 1]]
    assert all(t['speed_mps'] == 10 for t in traces)
    assert all(999 not in t['y'] for t in traces)
    assert payload['panels'][0]['y_label'] == 'Longitudinal acceleration (m/s²)'
    capability = study_reports.report({**body, 'page': 'ggv_capability'})
    assert not capability['spatial']
    assert [t['y'] for t in capability['panels'][0]['traces']] == [[1.], [3.], [4.]]
    with pytest.raises(ValueError, match='available report'):
        study_reports.report({**body, 'page': 'missing'})
    with pytest.raises(ValueError, match='reference vehicle'):
        study_reports.report({**body, 'vehicles': ['v1'], 'page': 'ggv_envelope'})
    assert not plt.get_fignums()  # Browser data requests never invoke Matplotlib.


def test_interactive_fits_axes_and_scale_match_report_coordinates():
    from bobsim.reporting.interactive import plot_data
    page = dict(title='Response', x=dict(key='x', scale=2, label='Time (s)'),
                y=dict(key='y', scale=100, label='Response (%)'), fit=True, xlim=[0, 4],
                reference=dict(type='horizontal', y=50))
    payload = plot_data(page, dict(series={'x': [0, 1, 2], 'y': [1, 3, 5]}))
    panel = payload['panels'][0]
    raw, fit = panel['traces']
    assert raw['x'] == [0, 2, 4]
    assert raw['y'] == [100, 300, 500]
    assert fit['fit'] and fit['y'] == pytest.approx([100, 500])
    assert panel['xlim'] == [0, 4]
    assert panel['references'] == dict(type='horizontal', y=50)


def test_surface_topology_survives_processing_and_rejects_missing_samples(archive):
    from bobsim.reporting.interactive import plot_data
    rows = [dict(speed_mps=v, ay_mps2=x, ax_accel_mps2=1 - x*x,
                 ax_brake_mps2=x*x - 1, accel_feasible=1, brake_feasible=1)
            for v in (10, 20, 30) for x in (-1, 0, 1)]
    rows[4]['accel_feasible'] = 0
    pages, result = ggv(rows)
    traces = plot_data(pages['ggv_envelope'], result)['panels'][0]['traces']
    assert traces[0]['envelope'] == dict(branch='accel', slice=0, slices=3, samples=3, complete=True)
    middle = [t for t in traces if t['speed_mps'] == 20 and t['envelope']['branch'] == 'accel']
    assert len(middle) == 2
    assert all(not t['envelope']['complete'] for t in middle)
    root, _ = archive
    # Per-vehicle topology must come from its own data, not the reference case.
    (root / '1.csv').write_text(
        'speed_mps,ay_mps2,ax_accel_mps2,ax_brake_mps2,accel_feasible,brake_feasible\n'
        '10,-1,0,0,1,1\n10,0,2,-3,1,1\n10,1,0,0,1,1\n')
    data = study_reports.report(dict(id='study', batch='batch', analysis_id='ggv',
                                    vehicles=['v0', 'v1'], reference='v0', action='data', page='ggv_envelope'))
    traces = data['panels'][0]['traces']
    for trace in traces:
        if trace['envelope']['branch'] == 'accel':
            assert trace['envelope']['complete'] == (trace['vehicle_label'] == 'Variant 1')


def test_metric_action_is_independent_of_plot_rendering_and_checks_membership(archive, monkeypatch):
    from app.server import operating_points
    body = dict(id='study', batch='batch', analysis_id='ggv', vehicles=['v1'], action='metrics')
    monkeypatch.setattr(study_reports, '_inputs', lambda *_: pytest.fail('Metrics must not render/load plots'))
    response = study_reports.report(body)
    assert [c['vehicle_id'] for c in response['cases']] == ['v1']
    assert response['cases'][0]['metrics']['schema'] == 'bobsim.study-metrics.v1'
    with pytest.raises(ValueError, match='no saved results'):
        study_reports.report({**body, 'vehicles': ['unattached']})
    run = native_run()
    monkeypatch.setattr(operating_points, 'status', lambda _: run)
    monkeypatch.setattr(operating_points, '_path', lambda _: archive[0])
    response = study_reports.report(dict(id='study', batch='native', run_kind='native', action='metrics'))
    assert response['cases'][0]['metrics']['model']['engine'] == 'BobLib'
    with pytest.raises(ValueError, match='not attached'):
        study_reports.report(dict(id='study', batch='unattached', run_kind='native', action='metrics'))


def test_standard_results_use_selected_cases_without_loading_plots(archive, monkeypatch):
    from app.server import operating_points
    monkeypatch.setattr(study_reports, '_inputs', lambda *_: pytest.fail('Results must not load plots'))
    body = dict(id='study', batch='batch', analysis_id='ggv', vehicles=['v1'], action='results', scope='summary')
    response = study_reports.report(body)
    assert [c['vehicle_id'] for c in response['cases']] == ['v1']
    assert response['cases'][0]['results']['schema'] == 'bobsim.study-results.v1'
    assert response['cases'][0]['results']['views'][1]['conditions'] == {'speed_mps': 10.}
    with pytest.raises(ValueError, match='no saved results'):
        study_reports.report({**body, 'vehicles': ['unattached']})
    monkeypatch.setattr(operating_points, 'status', lambda _: native_run())
    monkeypatch.setattr(operating_points, '_path', lambda _: archive[0])
    native = dict(id='study', batch='native', run_kind='native', action='results', scope='summary')
    document = study_reports.report(native)['cases'][0]['results']
    assert document['method']['model']['engine'] == 'BobLib'
    assert document['context']['omitted_operating_point_records'] > 0
    assert all(r['scope'] != 'operating_point' for r in document['results'])
    with pytest.raises(ValueError, match='not attached'):
        study_reports.report({**native, 'batch': 'foreign'})
