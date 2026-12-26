"""Configuration changes resolve prerequisites before simulation dispatch."""
import copy
import json

import pytest

from app.server import actions, native_preparation as preparation
from app.server.jobs import JobStore


@pytest.fixture
def runtime(monkeypatch):
    jobs = JobStore(10000)
    job = jobs.create('run-four-post', 'Four Post', [])
    monkeypatch.setattr(actions, 'JOBS', jobs)
    monkeypatch.setattr(actions, 'action_available', lambda action: True)
    return jobs, job['id']


def test_setup_reuses_binaries_and_architecture_switch_prepares_matching_selection(monkeypatch, runtime):
    _, job_id = runtime
    vehicle = {'architecture': {'front': 'direct', 'rear': 'bellcrank'}, 'mass': 300}
    ready = set()
    built = []

    def status(vehicle):
        key = vehicle['architecture']['front']
        return {'artifacts': [{'kind': kind, 'label': kind, 'ready': (key, kind) in ready}
                              for kind in ('knc-front', 'knc-rear', 'knc-rear-traction', 'maneuver')]}

    def build(action, identity):
        assert identity == job_id
        selection = json.loads(action.argv[action.argv.index('--selection') + 1])
        kind = action.argv[-1]
        ready.add((selection['front'], kind))
        built.append((selection, kind))
        return 0

    monkeypatch.setattr(preparation.native_artifacts, 'status', status)
    monkeypatch.setattr(actions, '_run_subprocess_action', build)
    original = copy.deepcopy(vehicle)
    preparation.prepare(vehicle, 'run-four-post', job_id)
    assert len(built) == 3
    assert all(kind != 'maneuver' for _, kind in built)
    assert vehicle == original
    vehicle['mass'] = 400
    preparation.prepare(vehicle, 'run-four-post', job_id)
    assert len(built) == 3
    vehicle['architecture']['front'] = 'bellcrank'
    preparation.prepare(vehicle, 'run-four-post', job_id)
    assert len(built) == 6
    assert built[-1][0]['front'] == 'bellcrank'


def pending(monkeypatch):
    monkeypatch.setattr(preparation, 'missing', lambda *args:
                        [{'kind': 'maneuver', 'label': 'Maneuver'}])


def test_missing_binary_requires_compiler_but_cached_execution_does_not(monkeypatch):
    pending(monkeypatch)
    assert preparation.unavailable_reason({}, 'run-ramp-steer', True) == ''
    assert 'OpenModelica' in preparation.unavailable_reason({}, 'run-ramp-steer', False)
    monkeypatch.setattr(preparation, 'missing', lambda *args: [])
    from bobsim.analyses.maneuver import native as native_response
    monkeypatch.setattr(native_response, 'unavailable_reason', lambda vehicle: '')
    assert preparation.unavailable_reason({}, 'run-ramp-steer', False) == ''


@pytest.mark.parametrize('mode', ['failed', 'cancelled', 'incomplete'])
def test_preparation_never_continues_after_failure_cancellation_or_incomplete_build(monkeypatch, runtime, mode):
    jobs, job_id = runtime
    pending(monkeypatch)
    vehicle = {'architecture': {'front': 'direct', 'rear': 'direct'}}

    def build(*args):
        if mode == 'cancelled':
            jobs.update(job_id, cancel_requested=True)
        return 1 if mode == 'failed' else 0

    monkeypatch.setattr(actions, '_run_subprocess_action', build)
    with pytest.raises(InterruptedError if mode == 'cancelled' else RuntimeError):
        preparation.prepare(vehicle, 'run-ramp-steer', job_id)


def test_individual_run_prepares_selected_vehicle_before_execution(monkeypatch, tmp_path, runtime):
    _, job_id = runtime
    (tmp_path / 'vehicle.yml').write_text('mass: 321\n')
    monkeypatch.setattr(actions, 'ROOT', tmp_path)
    monkeypatch.setattr(actions, 'MODELICA_RUN_TARGETS_BY_ACTION', {})
    observed = []
    monkeypatch.setattr(preparation, 'prepare', lambda vehicle, action, job:
                        observed.append(('prepare', vehicle['mass'], action, job)))
    monkeypatch.setattr(actions, '_run_subprocess_action', lambda *args: observed.append(('run',)) or 0)
    from app.server.contracts import ActionSpec
    assert actions._run_action_process(ActionSpec('run-ramp-steer', 'Ramp', ('python',)), job_id) == 0
    assert observed == [('prepare', 321, 'run-ramp-steer', job_id), ('run',)]


def test_invalid_raw_vehicle_shape_is_rejected_before_writing(monkeypatch, tmp_path):
    from app.server import data_services
    path = tmp_path / 'vehicle.yml'
    path.write_text('mass: 300\n')
    monkeypatch.setattr(data_services, '_config_spec', lambda _: None)
    monkeypatch.setattr(data_services, '_config_file_path', lambda _: path)
    with pytest.raises(ValueError, match='mapping'):
        data_services.save_raw_config('vehicle', '- 1\n- 2\n')
    assert path.read_text() == 'mass: 300\n'


def test_response_requires_calibration_rigs_even_when_maneuver_is_cached(monkeypatch):
    monkeypatch.setattr(preparation.native_artifacts, 'status', lambda vehicle: {'artifacts': [
        {'kind': 'maneuver', 'label': 'Maneuvers', 'ready': True},
        {'kind': 'knc-front', 'label': 'Front KnC', 'ready': False},
        {'kind': 'knc-rear', 'label': 'Rear KnC', 'ready': True},
        {'kind': 'knc-rear-traction', 'label': 'Rear traction', 'ready': False},
    ]})
    assert [item['kind'] for item in preparation.missing({}, 'run-ramp-steer')] == ['knc-front']
    assert 'Front KnC' in preparation.unavailable_reason({}, 'run-ramp-steer', False)
