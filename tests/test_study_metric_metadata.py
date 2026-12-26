"""Archive metrics retain definitions, textual statuses and distinct test groups."""
from app.server import studies
from bobsim.studies.study_metrics import definition


def test_source_units_override_identifier_and_unknown_compounds_are_not_guessed():
    assert definition('length_m', '3', {'units': 'mm'})['units'] == 'mm'
    assert definition('roll_gradient_rad_per_mps2', '1')['units'] == 'rad/(m/s²)'
    assert definition('unknown_widgets_per_s', '1')['units'] == ''
    assert definition('static_balance_pass', 'False')['value'] == 'False'


def test_comparison_preserves_groups_metadata_and_text(tmp_path, monkeypatch):
    metrics = tmp_path / 'metrics.csv'
    metrics.write_text('group,metric,value,units,description\n'
                       'step,ay_gain_dc,4,m/s^2/rad,Step gain\n'
                       'frequency,ay_gain_dc,5,m/s^2/rad,Low frequency gain\n'
                       'validation,status,Rejected,,Contact loss\n')
    run = dict(files=[dict(kind='csv', label='Metrics', path='metrics.csv')])
    batch = dict(id='batch', vehicles=[], cases=[dict(vehicle_id='base', analysis_id='response', result=run)])
    monkeypatch.setattr(studies.data, 'ROOT', tmp_path)
    monkeypatch.setattr(studies, '_read', lambda _: dict(batches=[batch]))
    row = studies.comparison('study', 'batch')['cases'][0]
    assert row['metrics']['step:ay_gain_dc'] == 4
    assert row['metrics']['frequency:ay_gain_dc'] == 5
    assert row['metric_details']['step:ay_gain_dc']['description'] == 'Step gain'
    assert row['metric_details']['frequency:ay_gain_dc']['units'] == 'm/s^2/rad'
    assert row['metric_details']['status']['value'] == 'Rejected'
    assert row['metrics']['status'] is None


def test_saved_summary_scalars_are_available_without_metrics_csv(tmp_path, monkeypatch):
    import json
    path = tmp_path / 'summary.json'
    path.write_text(json.dumps(dict(optimized_qss_lap_time_s=54.2, qss_converged=True,
                                    nested={'signals': [1, 2]})))
    run = dict(files=[dict(kind='json', label='Summary', path='summary.json')])
    batch = dict(id='batch', vehicles=[], cases=[dict(vehicle_id='base', analysis_id='lap', result=run)])
    monkeypatch.setattr(studies.data, 'ROOT', tmp_path)
    monkeypatch.setattr(studies, '_read', lambda _: dict(batches=[batch]))
    row = studies.comparison('study', 'batch')['cases'][0]
    assert row['metrics']['optimized_qss_lap_time_s'] == 54.2
    assert row['metric_details']['optimized_qss_lap_time_s']['units'] == 's'
    assert row['metric_details']['qss_converged']['value'] is True
    assert 'nested' not in row['metrics']
