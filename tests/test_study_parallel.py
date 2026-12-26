"""Resource admission, independent study cases, and cancellation ownership."""
import copy
import threading

import pytest

from app.server import native_preparation, studies, study_workers
from app.server.jobs import JobStore
from bobsim.studies import compute_budget


@pytest.mark.parametrize('process_count', [None, 6])
def test_cpu_budget_honors_available_python_api(monkeypatch, tmp_path, process_count):
    monkeypatch.setattr(compute_budget.os, 'cpu_count', lambda: 16)
    monkeypatch.setattr(compute_budget.os, 'sched_getaffinity', lambda _: set(range(8)), raising=False)
    monkeypatch.setattr(compute_budget, 'Path', lambda _: tmp_path / 'cpu.max')
    if process_count is None:
        monkeypatch.delattr(compute_budget.os, 'process_cpu_count', raising=False)
    else:
        monkeypatch.setattr(compute_budget.os, 'process_cpu_count', lambda: process_count, raising=False)
    assert compute_budget.available_cpus() == (process_count or 8)
    (tmp_path / 'cpu.max').write_text('300000 100000')
    assert compute_budget.available_cpus() == 3


def test_budget_reserves_memory_and_caps_nested_pools(monkeypatch):
    monkeypatch.setattr(compute_budget, 'available_cpus', lambda: 16)
    monkeypatch.setattr(compute_budget, 'available_memory', lambda: 5 * compute_budget.GIB)
    monkeypatch.setenv('BOBSIM_MAX_WORKERS', '8')
    assert compute_budget.worker_budget(100)['workers'] == 2
    monkeypatch.setenv('BOBSIM_MAX_WORKERS', '1')
    assert compute_budget.worker_budget(100)['workers'] == 1
    monkeypatch.setattr(compute_budget, 'available_memory', lambda: None)
    assert compute_budget.worker_budget(100)['workers'] == 1


def test_cancel_stops_every_worker_and_a_late_registration(monkeypatch):
    jobs = JobStore(1000)
    job = jobs.create('study', 'study', [])
    stopped = []
    monkeypatch.setattr(jobs, '_stop_process', stopped.append)
    jobs.set_process(job['id'], 'one', slot='one')
    jobs.set_process(job['id'], 'two', slot='two')
    jobs.set_process(job['id'], None, slot='one')
    jobs.cancel(job['id'])
    jobs.set_process(job['id'], 'late', slot='three')
    assert stopped == ['two', 'late']


def test_scheduler_overlaps_cases_and_waits_before_shared_work(tmp_path, monkeypatch):
    jobs = JobStore(1000)
    job = jobs.create('study', 'study', [])
    monkeypatch.setattr(studies.actions, 'JOBS', jobs)
    monkeypatch.setattr(studies, '_write', lambda *args: None)
    monkeypatch.setattr(studies, '_path', lambda _: tmp_path / 'study.json')
    plan = {'workers': 2, 'cpu_threads': 8, 'available_memory_bytes': 12 * compute_budget.GIB,
            'reserved_memory_bytes': 2 * compute_budget.GIB, 'memory_per_worker_bytes': compute_budget.GIB}
    monkeypatch.setattr(studies, 'worker_budget', lambda _: plan)
    monkeypatch.setattr(studies, '_prepare_binary', lambda *args: None)
    monkeypatch.setattr(native_preparation, 'missing', lambda *args: [])
    barrier = threading.Barrier(2)
    finished = []
    def execute(vehicle, analysis, job_id, label):
        barrier.wait(timeout=3)  # Fails if execution is serialized.
        finished.append(label)
        if label == 'bad':
            raise RuntimeError('solver evidence')
        return {'id': label}
    monkeypatch.setattr(study_workers, 'execute', execute)
    def serial(*args):
        assert len(finished) == 2
        return {'id': 'dependent'}
    monkeypatch.setattr(studies, '_serial_case', serial)
    batch = {'vehicles': [{'id': 'v', 'vehicle': {}}],
             'analyses': [{'id': 'a', 'workflow_id': 'four-post'}, {'id': 'b', 'workflow_id': 'lap-qss'}],
             'cases': [{'vehicle_id': 'v', 'analysis_id': a, 'label': label, 'status': 'queued'}
                       for a, label in [('a', 'good'), ('a', 'bad'), ('b', 'dependent')]]}
    studies._run_cases({'id': 'study'}, batch, job['id'])
    assert [c['status'] for c in batch['cases']] == ['succeeded', 'failed', 'succeeded']
    assert 'solver evidence' in batch['cases'][1]['error']
    assert all(c['duration_s'] >= 0 for c in batch['cases'])


def test_scheduler_publishes_completed_cases_before_another_binary_build(tmp_path, monkeypatch):
    jobs = JobStore(1000)
    job = jobs.create('study', 'study', [])
    monkeypatch.setattr(studies.actions, 'JOBS', jobs)
    monkeypatch.setattr(studies, '_write', lambda *args: None)
    monkeypatch.setattr(studies, '_path', lambda _: tmp_path / 'study.json')
    plan = {'workers': 2, 'cpu_threads': 8, 'available_memory_bytes': 12 * compute_budget.GIB,
            'reserved_memory_bytes': 2 * compute_budget.GIB, 'memory_per_worker_bytes': compute_budget.GIB}
    monkeypatch.setattr(studies, 'worker_budget', lambda _: plan)
    batch = {'vehicles': [{'id': 'v', 'vehicle': {}}],
             'analyses': [{'id': 'a', 'workflow_id': 'four-post'},
                          {'id': 'b', 'workflow_id': 'mbd-maneuver'}],
             'cases': [{'vehicle_id': 'v', 'analysis_id': a, 'label': a, 'status': 'queued'}
                       for a in ('a', 'b')]}
    monkeypatch.setattr(native_preparation, 'missing',
                        lambda vehicle, action: ['maneuver'] if action == 'run-mbd-maneuver' else [])
    def prepare(vehicle, workflow, job_id):
        if workflow == 'mbd-maneuver':
            assert batch['cases'][0]['status'] == 'succeeded'
    monkeypatch.setattr(studies, '_prepare_binary', prepare)
    monkeypatch.setattr(study_workers, 'execute', lambda *args: {'id': args[-1]})
    studies._run_cases({'id': 'study'}, batch, job['id'])
    assert [case['status'] for case in batch['cases']] == ['succeeded', 'succeeded']


def test_cancellation_does_not_dispatch_queued_cases(tmp_path, monkeypatch):
    jobs = JobStore(1000)
    job = jobs.create('study', 'study', [])
    jobs.cancel(job['id'])
    monkeypatch.setattr(studies.actions, 'JOBS', jobs)
    monkeypatch.setattr(studies, '_write', lambda *args: None)
    monkeypatch.setattr(studies, '_path', lambda _: tmp_path / 'study.json')
    monkeypatch.setattr(study_workers, 'execute', lambda *args: pytest.fail('Cancelled case dispatched'))
    batch = {'cases': [{'status': 'queued'}]}
    studies._run_cases({'id': 'study'}, batch, job['id'])
    assert batch['cases'][0]['status'] == 'cancelled'


def test_neutral_axles_do_not_share_mutable_calibration(tmp_path, monkeypatch):
    from bobsim.interfaces.native import balance as native_balance
    vehicle = {'front': {'actuation': {'shock': {'free_length_m': .2}}},
               'rear': {'actuation': {'shock': {'free_length_m': .3}}}}
    original = copy.deepcopy(vehicle)
    monkeypatch.setattr(native_balance, 'worker_budget', lambda *args, **kwargs: {'workers': 2})
    monkeypatch.setattr(native_balance, '_sprung_corner_loads', lambda _: {'front': (1, 1), 'rear': (1, 1)})
    monkeypatch.setattr(native_balance.native_artifacts, 'architecture', lambda _: {})
    monkeypatch.setattr(native_balance.native_artifacts, 'artifact_dir', lambda *args: tmp_path)
    barrier = threading.Barrier(2)
    observed = []
    def solve(targets, length, evaluate):
        # Inspect the closure's independent vehicle without invoking native binaries.
        current = evaluate.__closure__[evaluate.__code__.co_freevars.index('local_vehicle')].cell_contents
        current['sentinel'] = length
        barrier.wait(timeout=3)
        assert current['sentinel'] == length
        observed.append(current)
        return length, {'residuals_n': [0, 0]}, []
    monkeypatch.setattr(native_balance, 'solve', solve)
    effective, _ = native_balance.calibrate(vehicle, tmp_path)
    assert vehicle == original == effective
    assert observed[0] is not observed[1]


def test_worker_archive_ids_cannot_collide(tmp_path, monkeypatch):
    from app.server import data_services as data
    monkeypatch.setattr(data, 'ROOT', tmp_path)
    paths = []
    for name in ('a' * 32, 'b' * 32):
        monkeypatch.setenv('BOBSIM_RUN_ROOT', str(tmp_path / name))
        paths.append(data._unique_result_dir('identical-label').name)
    assert paths[0] != paths[1]


def test_worker_snapshots_external_tires_and_confines_outputs(tmp_path, monkeypatch):
    import json
    from app.server import runtime, native_preparation
    external = tmp_path / 'tires'
    external.mkdir()
    (external / 'tire.tir').write_text('FZ0 = 1000')
    root = tmp_path / 'workspace'
    root.mkdir()
    monkeypatch.setattr(study_workers.data, 'ROOT', root)
    monkeypatch.setattr(runtime, 'APP_SEED_RUNTIME_PATHS', ())
    monkeypatch.setattr(native_preparation, 'required_kinds', lambda _: ())
    monkeypatch.setattr(study_workers.native_artifacts, 'architecture', lambda _: {})
    vehicle = {'paths': {'tire_templates': external.as_posix()}, 'brake': {'front_bias': .4}}
    original = copy.deepcopy(vehicle)
    analysis = {'workflow_id': 'four-post', 'config_text': 'report:\n  output_path: results/report.pdf\n'}
    first = study_workers.stage(vehicle, analysis)
    vehicle['brake']['front_bias'] = .6
    second = study_workers.stage(vehicle, analysis)
    assert first != second
    assert (first / 'bobsim/vehicle/tires/tire.tir').read_text() == 'FZ0 = 1000'
    request = json.loads((first / 'request.json').read_text())
    assert request['vehicle']['brake']['front_bias'] == .4
    assert json.loads((second / 'request.json').read_text())['vehicle']['brake']['front_bias'] == .6
    assert vehicle['paths'] == original['paths']
    assert not (root / 'vehicle.yml').exists()
    with pytest.raises(ValueError, match='outputs must stay inside'):
        study_workers.stage(vehicle, {**analysis, 'config_text': 'report:\n  output_path: ../../shared.pdf\n'})


@pytest.mark.parametrize('cpus, workers', [(2, 2), (4, 3), (8, 6), (16, 8)])
def test_cpu_reserve_scales_down_on_small_hosts(monkeypatch, cpus, workers):
    monkeypatch.setattr(compute_budget, 'available_cpus', lambda: cpus)
    monkeypatch.setattr(compute_budget, 'available_memory', lambda: 64 * compute_budget.GIB)
    monkeypatch.delenv('BOBSIM_RESERVED_CPUS', raising=False)
    monkeypatch.setenv('BOBSIM_MAX_WORKERS', '8')
    assert compute_budget.worker_budget(100)['workers'] == workers


def test_cpu_reserve_override(monkeypatch):
    monkeypatch.setattr(compute_budget, 'available_cpus', lambda: 4)
    monkeypatch.setattr(compute_budget, 'available_memory', lambda: 64 * compute_budget.GIB)
    monkeypatch.setenv('BOBSIM_MAX_WORKERS', '8')
    monkeypatch.setenv('BOBSIM_RESERVED_CPUS', '0')
    assert compute_budget.worker_budget(100)['workers'] == 4
    monkeypatch.setenv('BOBSIM_RESERVED_CPUS', '10')
    assert compute_budget.worker_budget(100)['workers'] == 1
