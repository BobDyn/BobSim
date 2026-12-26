"""Numerical-comparison gates must precede representation speed claims."""
from pathlib import Path

import numpy as np
import pytest

from bobsim.analyses.benchmarks.representation_report import compare


def trajectory(path: Path, times, values, names=('accY', 'velX')):
    np.savez(path, time=times, values=values, names=names)
    return path


def test_agreement_checks_all_samples_including_initial_state(tmp_path):
    reference = trajectory(tmp_path / 'reference.npz', [0, .5, 1], [[0, 15], [1, 15], [0, 15]])
    changed = trajectory(tmp_path / 'changed.npz', [0, .5, 1], [[.02, 15], [1, 15], [0, 15]])
    result = compare(reference, changed, duration=1, interval=.5)
    assert not result['passed']
    assert result['signals']['accY']['max_abs'] == pytest.approx(.02)
    assert result['signals']['velX']['passed']


@pytest.mark.parametrize('times, values', [
    ([0, .5], [[0, 15], [1, 15]]),
    ([0, 1], [[0, 15], [np.nan, 15]]),
    ([0, .75, .5, 1], [[0, 15]] * 4),
    ([.1, 1], [[0, 15]] * 2),
])
def test_incomplete_or_invalid_trajectory_is_not_extrapolated(tmp_path, times, values):
    reference = trajectory(tmp_path / 'reference.npz', [0, 1], [[0, 15], [0, 15]])
    actual = trajectory(tmp_path / 'actual.npz', times, values)
    assert not compare(reference, actual, duration=1, interval=.5)['passed']


def test_duplicate_time_uses_post_event_value_and_compares_matching_signals(tmp_path):
    reference = trajectory(tmp_path / 'reference.npz', [0, .5, 1], [[0, 15], [1, 15], [0, 15]])
    actual = trajectory(tmp_path / 'actual.npz', [0, .5, .5, 1], [[0, 15], [0, 15], [1, 15], [0, 15]])
    assert compare(reference, actual, duration=1, interval=.5)['passed']
    trajectory(actual, [0, 1], [[0, 15], [0, 15]], names=('velX', 'accY'))
    assert not compare(reference, actual, duration=1, interval=.5)['passed']


def test_reference_self_agreement_does_not_validate_a_failed_cross_runtime_comparison(tmp_path, monkeypatch):
    import json
    from bobsim.analyses.benchmarks import representation_report as reporting

    records = []
    for kind, acceleration in [('native_cvode', 0.), ('fmu_cs', .5)]:
        directory = tmp_path / kind
        directory.mkdir()
        trajectory(directory / 'trajectory.npz', [0, 1], [[0, 15], [acceleration, 15]])
        records.append(dict(task=dict(kind=kind, case='coast', duration=1., interval=.5),
                            measurement=dict(status='passed', process_seconds=1.), directory=str(directory)))
    (tmp_path / 'measurements.json').write_text(json.dumps(records))
    monkeypatch.setattr(reporting, 'phase_tables', lambda records: [])
    result = reporting.report(tmp_path)
    native = next(row for row in result['summary'] if row['kind'] == 'native_cvode')
    assert native['numerical_agreement']
    assert not native['cross_runtime_agreement']
    assert result['cross_runtime_agreement'] == {'coast': False}
    assert '| Pass |' not in (tmp_path / 'report.md').read_text()


def test_native_stats_keep_nested_nonlinear_cost_separate():
    from bobsim.analyses.benchmarks.representation_runtime import native_statistics
    result = native_statistics('''LOG_STATS | info | 2.0s [100.0%] total
| | 1.5s [75.0%] simulation
| | 0 state events
| | 100 steps taken
| | Non-linear system 123 of size 37 solver statistics:
| | number of calls : 50
| | time of jacobian evaluations : 1.2
| | total time : 1.4
LOG_SUCCESS | info | The simulation finished successfully.
''')
    assert result['timings'] == {'total': 2., 'simulation': 1.5}
    assert result['counters']['state events'] == [0]
    assert result['nonlinear_systems'][0]['metrics']['time of jacobian evaluations'] == 1.2


def test_stats_ignore_unlabelled_timers_and_unused_solver_nan():
    from bobsim.analyses.benchmarks.representation_runtime import native_statistics
    result = native_statistics('''| | 1258 calls of functionODE
| | 1.25s [ 74.5%]
| | events
| | Non-linear system 1 of size 1 solver statistics:
| | average time per call : -nan
| | total time : 0
''')
    assert result['timings'] == {}
    assert result['nonlinear_systems'][0]['metrics'] == {'total time': 0.}


def test_resume_preserves_completed_work_and_does_not_repeat_failures(tmp_path, monkeypatch):
    import hashlib
    import json
    from bobsim.analyses.benchmarks import representations as bench, representation_report

    output = tmp_path / 'build'
    output.mkdir()
    directory = output / 'profile'
    directory.mkdir()
    source = {'source': 'locked'}
    runtime = Path(bench.__file__).with_name('representation_runtime.py')
    tasks = [dict(case='steer', kind='native_dassl', timeout=90, repeat=i) for i in range(2)]
    bench.write_json(output / 'identity.json', source)
    bench.write_json(directory / 'protocol.json', dict(sources=source, tasks=tasks,
                     benchmark_sha256={runtime.name: hashlib.sha256(runtime.read_bytes()).hexdigest()}))
    original = dict(task=tasks[0], measurement=dict(status='failed', reason='timeout'))
    bench.write_json(directory / 'measurements.json', [original])
    monkeypatch.setattr(bench, 'verify_artifacts', lambda *a: {})
    monkeypatch.setattr(representation_report, 'report', lambda *a: {})
    def unexpected(*args, **kwargs):
        pytest.fail('A known failure was repeated')
    monkeypatch.setattr(bench.subprocess, 'run', unexpected)
    bench.execute_profile(output, directory)
    records = json.loads((directory / 'measurements.json').read_text())
    assert records[0] == original
    assert records[1]['measurement']['status'] == 'skipped'


@pytest.mark.parametrize('kind, solver', [('native_dassl', 'dassl'), ('native_cvode', 'cvode')])
def test_native_timeout_preserves_partial_solver_diagnostics(tmp_path, monkeypatch, kind, solver):
    import subprocess
    from bobsim.analyses.benchmarks import representation_runtime as runtime

    executable = tmp_path / 'model'
    (tmp_path / 'model_init.xml').write_text('<Model><DefaultExperiment/></Model>')
    (tmp_path / 'model_info.json').write_text('{}')
    output = tmp_path / 'run'
    output.mkdir()
    def timeout(command, **kwargs):
        assert '-s=' + solver in command
        raise subprocess.TimeoutExpired(command, .1, output=b'last solver iteration\n', stderr=b'failed correction\n')
    monkeypatch.setattr(runtime.subprocess, 'run', timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        runtime.native_run({'native': {'path': str(executable)}}, kind,
                           dict(duration=2., interval=.002, tolerance=1e-6, inputs=[0., 0., 0.], timeout=.1), output)
    assert (output / 'runtime.log').read_text() == 'last solver iteration\nfailed correction\n'


def test_native_success_banner_cannot_hide_cvode_failure(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from bobsim.analyses.benchmarks import representation_runtime as runtime

    (tmp_path / 'model_init.xml').write_text('<Model><DefaultExperiment/></Model>')
    (tmp_path / 'model_info.json').write_text('{}')
    output = tmp_path / 'run'
    output.mkdir()
    log = ('LOG_ASSERT | debug | ##CVODE## Desired step to small!\n'
           'LOG_SUCCESS | info | The simulation finished successfully.\n')
    monkeypatch.setattr(runtime.subprocess, 'run', lambda *a, **kw:
                        SimpleNamespace(returncode=0, stdout=log, stderr=''))
    with pytest.raises(RuntimeError, match='Native execution failed'):
        runtime.native_run({'native': {'path': str(tmp_path / 'model')}}, 'native_cvode',
                           dict(duration=2., interval=.002, tolerance=1e-7,
                                inputs=[0., 0., 0.], timeout=30), output)
    assert (output / 'runtime.log').read_text() == log
