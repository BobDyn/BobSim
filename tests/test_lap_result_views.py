"""Saved lap views preserve distance, gaps, units and acceleration-frame differences."""
import json

from app.server import report_editor
from bobsim.reporting.interactive import plot_data
from bobsim.reporting.lap_results import lap


def test_speed_profiles_keep_wraps_and_gaps_without_resampling():
    tables = {'QSS lap': [dict(station_m=x, speed_mps=v) for x, v in
                          [(0, 10), (10, None), (20, 12)]],
              'Transient lap': [dict(station_m=x, speed_mps=v) for x, v in [(0, 9), (20, 11), (0, 10)]]}
    pages, result = lap(tables)
    traces = plot_data(pages['lap_speed'], result)['panels'][0]['traces']
    assert [t['x'] for t in traces] == [[0.], [20.], [0., 20.], [0.]]
    assert [t['y'] for t in traces] == [[10.], [12.], [9., 11.], [10.]]


def test_acceleration_frames_remain_distinct_and_path_axes_have_equal_scale():
    tables = {label: [dict(station_m=0., x_m=2., y_m=3., ax_mps2=4., ay_mps2=5.)]
              for label in ('QSS lap', 'Transient lap')}
    pages, result = lap(tables)
    assert 'path axes' in pages['qss_ax_mps2']['y']['label']
    assert 'body axes' in pages['transient_ax_mps2']['y']['label']
    assert pages['qss_ax_mps2']['overlay'] == pages['transient_ax_mps2']['overlay'] == []
    assert plot_data(pages['recorded_path'], result)['panels'][0]['aspect'] == 'equal'


def test_legacy_lap_archive_gets_common_views_without_file_mutation(tmp_path):
    from types import SimpleNamespace
    path = tmp_path / 'qss.csv'
    path.write_text('station_m,speed_mps,ax_mps2,ay_mps2\n0,10,1,2\n10,12,2,3\n')
    run = dict(workflow={'id': 'lap-qss'}, files=[dict(label='QSS lap', kind='csv', path=path.name)])
    ds = SimpleNamespace(ROOT=tmp_path, _safe_repo_path=lambda name: tmp_path / name)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    config, result, notices = report_editor._inputs(ds, run, None)
    assert 'lap_speed' in config['plots']
    assert plot_data(config['plots']['lap_speed'], result)['panels'][0]['traces'][0]['y'] == [10, 12]
    assert 'no frame conversion' in notices[0]
    json.dumps(config, allow_nan=False)
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
