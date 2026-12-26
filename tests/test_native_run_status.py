"""Native run archives distinguish completion, numerical failure and interruption."""
import json
import subprocess
import threading

import pytest

from bobsim.analyses.response.mbd._modelica_runner import ModelicaRunner


def runner(tmp_path):
    (tmp_path / "Native").touch()
    (tmp_path / "Native_init.xml").write_text('<fmiModelDescription><ModelVariables/></fmiModelDescription>')
    return ModelicaRunner(tmp_path, "Native", {"solver": "ida", "case_timeout_s": 1})


def manifest(tmp_path):
    return json.loads(next(tmp_path.glob("results/*/manifest.json")).read_text())


def test_timeout_records_terminal_status_and_partial_log(tmp_path, monkeypatch):
    def execute(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 1, output=b"IDA partial diagnostics\n")
    monkeypatch.setattr(subprocess, "run", execute)
    with pytest.raises(TimeoutError):
        runner(tmp_path).run_case(["accY"], "raw", {})
    record = manifest(tmp_path)
    assert record["schema_version"] == 1
    assert record["status"] == "failed"
    assert record["failure"]["code"] == "timeout"
    assert record["wall_seconds"] >= 0
    assert record["ended_at"] >= record["started_at"]
    assert "-s=ida" in record["command"]
    assert record["runtime"]["requested_options"]["s"] == "ida"
    assert "IDA partial diagnostics" in next(tmp_path.glob("results/*/run.log")).read_text()


def test_initialization_failure_is_not_left_running(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: subprocess.CompletedProcess(
        command, 1, stdout="LOG_ASSERT | info | simulation terminated by an assertion at initialization\n"))
    with pytest.raises(RuntimeError):
        runner(tmp_path).run_case(["accY"], "raw", {})
    record = manifest(tmp_path)
    assert record["status"] == "failed"
    assert record["failure"]["phase"] == "initialization"


def test_cancelled_before_launch_has_terminal_archive(tmp_path):
    instance = runner(tmp_path)
    instance.cancel_event = threading.Event()
    instance.cancel_event.set()
    with pytest.raises(InterruptedError):
        instance.run_case(["accY"], "raw", {})
    assert manifest(tmp_path)["status"] == "cancelled"


def test_success_preserves_command_and_elapsed_time(tmp_path, monkeypatch):
    def execute(command, **kwargs):
        from pathlib import Path
        result = Path(next(arg[3:] for arg in command if arg.startswith("-r=")))
        result.write_text("time,accY\n0,0\n0.1,1\n")
        return subprocess.CompletedProcess(command, 0, stdout="The simulation finished successfully.\n")
    monkeypatch.setattr(subprocess, "run", execute)
    result = runner(tmp_path).run_case(["accY"], "raw", {})
    record = manifest(tmp_path)
    assert record["status"] == "succeeded"
    assert record["schema_version"] == 1
    assert record["wall_seconds"] >= 0
    assert "-s=ida" in record["command"]
    assert "failure" not in record
    assert result["accY"][-1] == 1


def test_recovered_initialization_message_does_not_change_integration_failure():
    failure = ModelicaRunner._failure_details(
        RuntimeError("Simulation solver failed"), "IDACalcIC first attempt failed\nIntegrator failed")
    assert failure["phase"] == "integration"


@pytest.mark.parametrize("message, rejected", [
    ("LOG_SOLVER | info | Desired step to small try next one", False),
    ("LOG_ASSERT | debug | ##CVODE## Desired step to small!", True),
    ("LOG_ASSERT | debug | Desired step to small!", True),
])
def test_small_step_retry_is_distinct_from_assertion(tmp_path, message, rejected):
    log = tmp_path / "run.log"
    log.write_text(message + "\nLOG_SUCCESS | info | The simulation finished successfully.\n")
    instance = runner(tmp_path)
    if rejected:
        with pytest.raises(RuntimeError, match="solver failed"):
            instance._raise_if_solver_failed(log, message)
    else:
        instance._raise_if_solver_failed(log, message)


def test_runtime_identity_tracks_library_changes_without_recording_secrets(tmp_path):
    from bobsim.analyses.response.mbd._modelica_runner import _runtime_identity
    executable = tmp_path / "Native"
    library = tmp_path / "correction.so"
    executable.write_bytes(b"executable")
    library.write_bytes(b"before")
    env = {"LD_PRELOAD": library.as_posix(), "OPENBLAS_NUM_THREADS": "1", "SECRET_TOKEN": "private"}
    before = _runtime_identity(executable, env)
    library.write_bytes(b"after!")
    after = _runtime_identity(executable, env)
    assert before["file_sha256"][library.as_posix()] != after["file_sha256"][library.as_posix()]
    assert before["file_sha256"][executable.as_posix()] == after["file_sha256"][executable.as_posix()]
    assert "SECRET_TOKEN" not in after["environment"]
    assert after["environment"]["LD_PRELOAD"] == library.as_posix()


def test_runtime_options_preserve_explicit_policy_and_do_not_invent_defaults():
    from bobsim.analyses.response.mbd._modelica_runner import _requested_runtime_options
    options = _requested_runtime_options([
        "Native", "-s=ida", "-jacobian=coloredNumerical", "-tolerance=1e-7",
        "-tolerance=1e-8", "-nls", "mixed", "-noSuppressAlg", "-overrideFile=/tmp/inputs.txt",
    ])
    assert options == {"s": "ida", "jacobian": "coloredNumerical",
                       "tolerance": "1e-8", "nls": "mixed", "noSuppressAlg": True}
