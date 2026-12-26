"""Resolve native workflow prerequisites for individual runs and study cases."""
from __future__ import annotations

import json

from app.server.contracts import ActionSpec
from bobsim.build import native_artifacts

RESPONSE_ACTIONS = frozenset({"run-ramp-steer", "run-steady-state", "run-transient",
                              "run-mbd-step-steer", "run-mbd-maneuver"})


def required_kinds(action_id: str) -> tuple[str, ...]:
    """Return the binaries used by execution and neutral-load calibration."""
    if action_id == "run-four-post":
        return ("knc-front", "knc-rear", "knc-rear-traction")
    if action_id in RESPONSE_ACTIONS:
        return ("knc-front", "knc-rear", "maneuver")
    return ()


def missing(vehicle: dict, action_id: str) -> list[dict]:
    """Find missing, stale, or damaged bundles for the selected workflow."""
    kinds = required_kinds(action_id)
    if not kinds:
        return []
    return [item for item in native_artifacts.status(vehicle)["artifacts"]
            if item["kind"] in kinds and not item["ready"]]


def unavailable_reason(vehicle: dict, action_id: str, compiler_available: bool) -> str:
    """Allow automatic preparation when a local compiler is available."""
    pending = missing(vehicle, action_id)
    if pending:
        if compiler_available:
            return ""
        names = ", ".join(item["label"] for item in pending)
        return f"This configuration needs {names}. Configure OpenModelica to build them automatically."
    if action_id in RESPONSE_ACTIONS:
        from bobsim.analyses.maneuver.native import unavailable_reason as response_reason
        return response_reason(vehicle)
    return ""


def prepare(vehicle: dict, action_id: str, job_id: str) -> None:
    """Build prerequisites within the caller's reserved, cancellable job.

    Parameters
    ----------
    vehicle : dict
        Vehicle snapshot selected for this run.
    action_id : str
        Simulation action whose prerequisites should be resolved.
    job_id : str
        Existing job owning the execution workspace.
    """
    from app.server import actions

    pending = missing(vehicle, action_id)
    if not pending:
        return
    selection = native_artifacts.architecture(vehicle)
    for artifact in pending:
        if (actions.JOBS.get(job_id) or {}).get("cancel_requested"):
            raise InterruptedError("Cancelled during binary preparation")
        action = ActionSpec(
            id="native-build-" + artifact["kind"], label="Build " + artifact["label"],
            argv=(actions.PYTHON, "-m", "bobsim.build.native_artifacts", "--selection",
                  json.dumps(selection), "--kind", artifact["kind"]),
            requires_external_toolchain=True,
        )
        if not actions.action_available(action):
            raise RuntimeError(actions.unavailable_action_reason(action))
        actions.JOBS.append_log(job_id, f"Preparing {artifact['label']} for this configuration…\n")
        code = actions._run_subprocess_action(action, job_id)
        if (actions.JOBS.get(job_id) or {}).get("cancel_requested"):
            raise InterruptedError("Cancelled during binary preparation")
        if code:
            raise RuntimeError(f"{action.label} failed. See the run log.")
    if missing(vehicle, action_id):
        raise RuntimeError("Native binaries are still unavailable after preparation. See the run log.")
