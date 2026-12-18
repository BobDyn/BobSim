"""Replay coordinates must not expand the automatic analysis appendix."""
from common.reporting.report_engine import _raw_time_series_frame


def test_appendix_uses_declared_analysis_signals_without_changing_source(tmp_path):
    csv = tmp_path / 'signals.csv'
    content = 'time,roll,accY,chassis.frame.r_0[1]\n0,0,0,1\n1,.1,2,15\n'
    csv.write_text(content)
    frame, axis, signals = _raw_time_series_frame(csv, 2500, signals=['roll', 'accY'])
    assert axis == 'time'
    assert signals == ['roll', 'accY']
    assert list(frame['accY']) == [0, 2]
    assert csv.read_text() == content
    _, _, legacy_signals = _raw_time_series_frame(csv, 2500)
    assert 'chassis.frame.r_0[1]' in legacy_signals
