"""Durable study metrics preserve conditions, source meaning and unavailable data."""
import json

from bobsim.studies import study_metrics
from bobsim.reporting.metrics import Metrics, SCHEMA
from bobsim.reporting.metric_extractors import recorded_metrics, ggv_metrics, native_ymd_metrics


def test_record_identity_conditions_and_strict_json():
    first = Metrics('transient')
    for speed, value in [(10, float('nan')), (20, 1.2)]:
        first.add('rise_time_s', value, conditions={'speed_mps': speed}, scope='velocity')
    document = first.finish()
    assert document['records'][0]['value'] is None
    assert document['records'][0]['availability'] == 'unavailable'
    assert document['records'][1]['validation'] == 'unassessed'
    assert document['records'][0]['id'] != document['records'][1]['id']
    other = Metrics('transient')
    other.add('rise_time_s', 3, conditions={'speed_mps': 20}, scope='velocity')
    assert other.finish()['records'][0]['id'] == document['records'][1]['id']
    assert document['records'][0]['frame'] == 'unrecorded'
    assert json.loads(json.dumps(document, allow_nan=False)) == document
    value = Metrics('four-post').add('static_balance_pass', 'False')
    assert value['value'] is False


def test_summary_velocity_frequency_scopes_do_not_collide():
    rows = [dict(group=g, metric='gain', value=v, units='rad/rad', description=g)
            for g, v in [('step', 2), ('frequency', 3)]]
    report = dict(result=dict(summary=dict(gain=999), velocity_summaries=[
        dict(velocity_mps=10, gain=4), dict(velocity_mps=20, gain=5)], series=dict(
        freq={'10': [1, 2]}, ay_gain={'10': [2, None]}, yaw_phase={'10': [-20, -40]})))
    metrics = Metrics('transient')
    recorded_metrics(metrics, [('metrics.csv', rows)], [], [('report-data.json', report)])
    records = metrics.finish()['records']
    assert [r['value'] for r in records if r['scope'] == 'summary'] == [2, 3]
    velocity = [r for r in records if r['scope'] == 'velocity']
    assert [r['conditions']['speed_mps'] for r in velocity] == [10, 20]
    assert all(r['description'] == '' for r in velocity)  # Ambiguous group definition is not borrowed.
    frequency = [r for r in records if r['scope'] == 'frequency']
    assert len(frequency) == 4
    assert frequency[1]['conditions'] == dict(speed_mps=10, frequency_hz=2)
    assert frequency[1]['value'] is None
    assert len({r['id'] for r in records}) == len(records)


def test_sampled_ggv_limits_exclude_rejected_and_do_not_imply_straight_line():
    rows = [dict(speed_mps='10', ay_mps2=str(x), ax_accel_mps2=str(a), ax_brake_mps2='-5',
                 accel_feasible=str(ok), brake_feasible='1') for x, a, ok in [(-2, 3, 1), (0, 999, 0), (2, 2, 1)]]
    result = Metrics('ggv')
    ggv_metrics(result, rows, 'raw.csv')
    records = {r['name']: r for r in result.finish()['records']}
    assert records['sampled_ax_accel_mps2']['value'] == 3
    assert records['sampled_accel_extremum_ay_mps2']['value'] == -2
    assert records['accel_rejected_count']['value'] == 1
    assert all(r['conditions'] == {'speed_mps': 10} for r in records.values())
    assert 'straight' not in records['sampled_ax_accel_mps2']['description']


def test_native_rejections_remain_diagnostic_and_do_not_affect_extrema():
    run = dict(speeds=[10], cells={
        '10/0/0': dict(speed=10, beta_deg=0, steering_deg=0, ay=-2, yaw_moment_Nm=-3, accepted=True),
        '10/0/5': dict(speed=10, beta_deg=0, steering_deg=5, ay=999, yaw_moment_Nm=999,
                       accepted=False, error='Contact lost')})
    result = Metrics('ymd')
    native_ymd_metrics(result, run)
    rows = result.finish()['records']
    assert next(r for r in rows if r['name'] == 'sampled_lateral_acceleration_max')['value'] == -2
    assert next(r for r in rows if r['name'] == 'unresolved_count')['value'] == 115
    rejected = [r for r in rows if r['name'] == 'ay' and r['validation'] == 'rejected'][0]
    assert rejected['value'] == 999 and rejected['reason'] == 'Contact lost'
    assert rejected['terminology']['alignment'] == 'reference_only'


def test_saved_artifact_is_authoritative_and_legacy_reads_do_not_write(tmp_path):
    path = tmp_path / 'metrics.csv'
    path.write_text('metric,value,units,description\nscore,2,1,Score definition\n')
    run = dict(workflow={'id': 'test'}, files=[dict(label='Metrics', kind='csv', path=path.name)])
    before = path.read_bytes()
    result = study_metrics.collect(run, lambda s: tmp_path / s)
    assert result['schema'] == SCHEMA
    assert result['records'][0]['value'] == 2
    assert path.read_bytes() == before and len(list(tmp_path.iterdir())) == 1
    saved = tmp_path / 'study-metrics.json'
    saved.write_text(json.dumps(result))
    run['files'].append(dict(label=study_metrics.LABEL, kind='json', path=saved.name))
    path.write_text('metric,value\nscore,999\n')
    assert study_metrics.collect(run, lambda s: tmp_path / s) == result


def test_catalog_preserves_native_units_and_records_front_left_reference():
    result = Metrics('four-post')
    row = result.add('camber_gain_heave_rad_per_m', 2)
    assert row['units'] == 'rad/m'
    assert row['reference_point'] == 'front-left wheel'
    assert row['value'] == 2
    row = result.add('avg_equilibrium_lltd_front_pct', 51)
    assert row['terminology']['section'] == '11.1.3'
    assert row['terminology']['alignment'] == 'reference_only'
    assert row['unit_source'] == 'metric catalog'


def test_native_completion_saves_recovered_coordinates(tmp_path, monkeypatch):
    import hashlib
    from types import SimpleNamespace
    from app.server import operating_points as op
    monkeypatch.setattr(op, 'root', lambda: tmp_path / 'runs')
    monkeypatch.setattr(op, '_LIVE', {})
    monkeypatch.setattr(op, '_POOL', SimpleNamespace(submit=lambda work: work()))
    package = tmp_path / 'package'
    (package / '_build').mkdir(parents=True)
    (package / 'system.json').write_text('{}')
    (package / '_build/System.mo').write_text('fixture')
    source_id = 'a' * 32
    source = dict(id=source_id, label='Fixture', package=package.as_posix(), export={}, capture={},
                  wrapper_sha256=hashlib.sha256(b'fixture').hexdigest())
    op._write(op.root() / 'sources' / (source_id + '.json'), source)

    def generate(source, directory, speeds, workers, cancel, update):
        update(10, dict(beta_deg=0, steering_deg=0, accepted=True, event='point', residual_max=1e-8))
        (directory / 'v10').mkdir()
        (directory / 'v10/report.json').write_text(json.dumps(dict(cases=[
            dict(beta_deg=0, steering_deg=0, accepted=True, ay=1.5, yaw_moment_Nm=12)])))
        return [dict(speed=10, status='finished')]

    monkeypatch.setattr(op, 'generate', generate)
    identity = op.start(source_id, [10])['id']
    document = json.loads((op._path(identity) / 'study-metrics.json').read_text())
    point = next(r for r in document['records'] if r['name'] == 'ay')
    assert point['value'] == 1.5
    assert point['validation'] == 'source_acceptance'
    assert json.loads((op._path(identity) / 'run.json').read_text())['cells']['10/0/0']['ay'] == 1.5
    results = json.loads((op._path(identity) / 'study-results.json').read_text())
    assert results['schema'] == 'bobsim.study-results.v1'
    assert results['views'][0]['source']['page'] == 'ymd_v10'


def test_j670_reference_retains_the_actual_transient_timing_recipe():
    metrics = Metrics('transient')
    row = metrics.add('ay_rise_time_s', .2)
    assert row['terminology']['standard'] == 'SAE J670 JAN2008'
    assert row['calculation']['input_threshold_fraction'] == .5
    assert row['calculation']['response_threshold_fraction'] == .9
    assert row['calculation']['initial_state_assumption'] == 'zero'
    assert row['calculation']['final_window_samples'] == 20
    assert row['validation'] == 'unassessed'
