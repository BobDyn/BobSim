"""Exercise real subprocess cleanup on maneuver failure and timeout."""
import os
import sys
import threading
import time

import pytest

from bobsim.analyses.response.mbd import _modelica_runner as module


def supervisor(tmp_path, event):
    """Create a supervisor without requiring a compiled Modelica fixture."""
    runner = object.__new__(module.ModelicaRunner)
    runner.build_dir = tmp_path
    runner.cancel_event = event
    return runner


def test_timeout_reaps_native_child(tmp_path):
    runner = supervisor(tmp_path, threading.Event())
    command = [sys.executable, '-c',
               "import os,time; print(os.getpid(),flush=True); time.sleep(30)"]
    log = tmp_path / 'run.log'
    with pytest.raises(TimeoutError, match='wall-clock timeout'):
        runner._run_subprocess_cancellable(command, log, os.environ.copy(), .3)
    pid = int(log.read_text().splitlines()[0])
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_parallel_failure_cancels_running_sibling(tmp_path, monkeypatch):
    started = threading.Event()

    def worker(build_dir, exec_name, simulation, signals, mode, case, cleanup, stream_logs, plan, event):
        if case['_fail']:
            assert started.wait(3)
            return {'_status': 'failed', '_error': 'linkage failed', '_case_label': 'bad'}
        runner = supervisor(tmp_path, event)
        started.set()
        try:
            runner._run_subprocess_cancellable(
                [sys.executable, '-c', 'import time; time.sleep(30)'],
                tmp_path / 'sibling.log', os.environ.copy(), 60)
        except InterruptedError:
            return {'_status': 'failed', '_case_label': 'cancelled'}
        pytest.fail('Sibling solver was not cancelled')

    monkeypatch.setattr(module, '_run_case_worker', worker)
    runner = supervisor(tmp_path, threading.Event())
    runner.exec_name, runner.simulation = 'unused', {}
    runner._init_variables_cache = {}
    start = time.monotonic()
    with pytest.raises(RuntimeError, match='linkage failed'):
        runner.run_cases_parallel([], 'raw', [{'_fail': False}, {'_fail': True}],
                                  max_workers=2, fail_fast=True)
    assert time.monotonic() - start < 5
