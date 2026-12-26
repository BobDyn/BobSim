from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
import hashlib
import json
import os
import re
from pathlib import Path
import time
import threading
from typing import Any

import shutil
import subprocess
import sys
import uuid
import traceback

import numpy as np
import pandas as pd

from bobsim.vehicle.damper_curves import vehicle_damper_provenance, write_runtime_damper_file
from bobsim.vehicle.vehicle_io import load_yaml, output_path, vehicle_yaml_path

from bobsim.analyses.response.mbd.modelica_overrides import (
    MODELICA_OVERRIDE_ALIASES,
    InitVariable,
    OverrideError,
    OverridePlan,
    OverrideRejection,
    load_init_variables,
    plan_overrides,
    readback_overrides,
    with_readback_stream,
)

__all__ = [
    "MODELICA_OVERRIDE_ALIASES",
    "InitVariable",
    "ModelicaRunner",
    "OverrideError",
    "OverridePlan",
    "OverrideRejection",
    "load_init_variables",
    "plan_overrides",
]


@lru_cache(maxsize=64)
def _runtime_digest(path: str, signature: tuple[int, ...]) -> str:
    """Reuse runtime fingerprints only while the complete file stat signature matches."""
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _runtime_identity(executable: Path, env: dict[str, str]) -> dict[str, Any]:
    """Record numerical-library identity without copying unrelated environment secrets."""
    keys = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "LD_PRELOAD")
    files = [executable]
    search = [Path(p) for p in env.get("LD_LIBRARY_PATH", "").split(os.pathsep) if p]
    for name in ("libSimulationRuntimeC.so", "libOpenModelicaRuntimeC.so", "libomcgc.so"):
        found = next((root / name for root in search if (root / name).is_file()), None)
        if found is not None:
            files.append(found)
    # Loader search names remain in the environment record; fingerprint explicit
    # paths as well so a local runtime correction cannot masquerade as stock IDA.
    files.extend(Path(p) for p in re.split(r"[\s:]+", env.get("LD_PRELOAD", "")) if p and Path(p).is_file())
    digests = {}
    for path in files:
        path = path.resolve()
        stat = path.stat()
        signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        digests[path.as_posix()] = _runtime_digest(path.as_posix(), signature)
    return {"environment": {key: env[key] for key in keys if key in env}, "file_sha256": digests}


def _requested_runtime_options(command: list[str]) -> dict[str, Any]:
    """Record explicit numerical choices; absent options retain runtime defaults."""
    names = {"s", "nls", "ls", "idaLS", "jacobian", "tolerance", "startTime", "stopTime",
             "stepSize", "initialStepSize", "maxStepSize", "deltaXSolver", "noSuppressAlg",
             "idaMaxNonLinIters", "idaMaxConvFails", "idaMaxErrorTestFails",
             "noEquidistantTimeGrid", "noEventEmit"}
    switches = {"noSuppressAlg", "noEquidistantTimeGrid", "noEventEmit"}
    options: dict[str, Any] = {}
    for index, argument in enumerate(command[1:], start=1):
        if not argument.startswith("-"):
            continue
        name, separator, value = argument.removeprefix("-").partition("=")
        if name in names:
            if separator:
                options[name] = value
            elif name in switches:
                options[name] = True
            elif index + 1 < len(command):
                options[name] = command[index + 1]
    return options


def _modelica_exec_base_name(exec_name: str) -> str:
    return exec_name[:-4] if exec_name.lower().endswith(".exe") else exec_name


def _modelica_executable_candidates(build_dir: Path, exec_name: str) -> list[Path]:
    base_name = _modelica_exec_base_name(exec_name)
    names = [exec_name]
    if not exec_name.lower().endswith(".exe"):
        names.append(f"{exec_name}.exe")
    else:
        names.append(base_name)
    return [build_dir / name for name in dict.fromkeys(names)]


def _path_list_value(value: str) -> list[str]:
    return [part for part in value.split(os.pathsep) if part.strip()]


def _path_is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _strip_env_paths_under(value: str, root: Path) -> str:
    parts = [part for part in _path_list_value(value) if not _path_is_within(Path(part), root)]
    return os.pathsep.join(parts)


def _sanitize_frozen_external_env(env: dict[str, str]) -> None:
    if not getattr(sys, "frozen", False):
        return
    bundle_root_raw = str(getattr(sys, "_MEIPASS", "") or "").strip()
    bundle_root = Path(bundle_root_raw) if bundle_root_raw else None

    for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        original = env.get(f"{key}_ORIG")
        if original is not None:
            restored = _strip_env_paths_under(original, bundle_root) if bundle_root else original
            if restored:
                env[key] = restored
            else:
                env.pop(key, None)
            continue
        if bundle_root and env.get(key):
            cleaned = _strip_env_paths_under(env[key], bundle_root)
            if cleaned:
                env[key] = cleaned
            else:
                env.pop(key, None)

    if bundle_root and env.get("PATH"):
        cleaned_path = _strip_env_paths_under(env["PATH"], bundle_root)
        if cleaned_path:
            env["PATH"] = cleaned_path
        else:
            env.pop("PATH", None)


def _subprocess_creation_flags() -> int:
    if sys.platform != "win32":
        return 0
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _first_not_none(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value

    return None


def _json_ready(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _native_damper_curves(plan: OverridePlan) -> dict[str, Any] | None:
    """Recover active rows from this case, including values already in the binary."""
    values = {**plan.already_compiled, **plan.written}
    if values.get("useRuntimeDamperTables") == "true" or values.get("useCornerDamperTables") == "true":
        return None
    curves = {}
    for axle in ("front", "rear"):
        prefix = f"pVehicle.chassis.{axle}Axle.actuation.damper"
        count = int(values.get(prefix + "Points", "0"))
        if not 2 <= count <= 64:
            continue
        try:
            table = [[float(values[f"{prefix}Table[{row},{column}]"]) for column in (1, 2)]
                     for row in range(1, count + 1)]
        except KeyError:
            # A partial manual override cannot establish the rest of the curve.
            continue
        curves[axle] = {"source": "native calibration", "table": table}
    return curves or None


class ModelicaRunner:
    def __init__(self, build_dir, exec_name, simulation):
        # BOBSIM_OUT moves the default bobsim/analyses/mbd/BuildBobLib builds out of the checkout.
        self.build_dir = output_path(build_dir).resolve()
        self.exec_name = _modelica_exec_base_name(str(exec_name))
        self.simulation = simulation or {}
        self.cancel_event: threading.Event | None = None

        executable_candidates = _modelica_executable_candidates(self.build_dir, str(exec_name))
        self.init_xml = self.build_dir / f"{self.exec_name}_init.xml"

        exe_path = next((candidate for candidate in executable_candidates if candidate.exists()), None)
        if exe_path is None:
            expected = " or ".join(str(candidate) for candidate in executable_candidates)
            raise FileNotFoundError(f"Executable not found. Expected one of: {expected}")
        self.exe_path = exe_path

        if not self.init_xml.exists():
            raise self._missing_init_xml()
        self._init_variables_cache: dict[str, InitVariable] | None = None

    @classmethod
    def from_config(cls, config):
        sim_cfg = config.get("simulation", {})

        return cls(
            build_dir=sim_cfg.get("build_dir", "bobsim/analyses/mbd/BuildBobLib/VehicleSim"),
            exec_name=sim_cfg.get(
                "exec_name",
                "BobLib.Experiments.Standards.VehicleSim",
            ),
            simulation=sim_cfg,
        )

    def init_variables(self) -> dict[str, InitVariable]:
        if self._init_variables_cache is None:
            if not self.init_xml.exists():
                raise self._missing_init_xml()
            self._init_variables_cache = load_init_variables(self.init_xml)
        return self._init_variables_cache

    def _missing_init_xml(self) -> OverrideError:
        detail = f"No init XML at {self.init_xml}. Rebuild the model."
        return OverrideError([OverrideRejection("", "", "missing_init_xml", None, detail)])

    def _plan_case(self, case, init_variables) -> OverridePlan:
        """Validate the architecture calibration and maneuver through one override plan."""
        settings = getattr(self, "simulation", {})
        aliases = {**MODELICA_OVERRIDE_ALIASES, "frRampSteerDuration": "driver.stepDuration"}
        for key, target in aliases.items():
            if target.startswith("driver.") and target not in init_variables:
                legacy = "vcu." + ("frRampSteerDuration" if key == "frRampSteerDuration" else key)
                if legacy in init_variables:
                    aliases[key] = legacy
        aliases.update(settings.get("override_aliases", {}))
        values = {**settings.get("runtime_overrides", {}), **case}
        return plan_overrides(values, init_variables, aliases=aliases)

    def plan_cases(self, cases) -> list[OverridePlan]:
        """Plan every case, or raise one OverrideError that lists every rejection."""
        init_variables = self.init_variables()
        plans: list[OverridePlan] = []
        rejections: list[OverrideRejection] = []
        for index, case in enumerate(cases, start=1):
            try:
                if self._uses_runtime_damper_tables():
                    conflicts = [
                        OverrideRejection(
                            key, key, "conflicting_aliases", case[key],
                            "Automatic vehicle.yml damper tables own this parameter. Set "
                            "simulation.runtime_damper_tables=false to supply manual table overrides.",
                        )
                        for key in ("useRuntimeDamperTables", "useCornerDamperTables", "damperTableFile") if key in case
                    ]
                    if conflicts:
                        raise OverrideError(conflicts)
                plans.append(self._plan_case(case, init_variables))
            except OverrideError as exc:
                where = f"case {index} ({case.get('_case_label') or self._case_label(case)})"
                rejections.extend(
                    OverrideRejection(r.key, r.modelica_name, r.reason, r.requested, f"{where}: {r.detail}")
                    for r in exc.rejections
                )
        if rejections:
            raise OverrideError(rejections)
        return plans

    def run(self, signals, mode, cases, execution=None):
        if self._uses_runtime_damper_tables():
            data = self.simulation.get("_configured_damper_data") or load_yaml(vehicle_yaml_path())
            curves = vehicle_damper_provenance(data)
            if "frontLeft" in curves and "useCornerDamperTables" not in self.init_variables():
                raise RuntimeError("This executable predates corner damper tables. Rebuild VehicleSim.")
            self.simulation = {**self.simulation, "_runtime_damper_data": data}
        execution = dict(execution or {})
        from bobsim.studies.compute_budget import worker_budget
        budget = worker_budget(len(cases))["workers"]
        execution["max_workers"] = min(int(execution.get("max_workers") or budget), budget)

        cleanup = bool(execution.get("cleanup", False))
        stream_logs = bool(execution.get("stream_logs", False))
        fail_fast = bool(execution.get("fail_fast", False))

        if execution.get("parallel", True):
            return self.run_cases_parallel(
                signals=signals,
                mode=mode,
                cases=cases,
                max_workers=execution.get("max_workers"),
                cleanup=cleanup,
                stream_logs=stream_logs,
                fail_fast=fail_fast,
            )

        return self.run_cases(
            signals=signals,
            mode=mode,
            cases=cases,
            cleanup=cleanup,
            stream_logs=stream_logs,
            fail_fast=fail_fast,
        )

    def _uses_runtime_damper_tables(self) -> bool:
        default = self.exec_name in {
            "BobLib.Experiments.Standards.VehicleSim",
        }
        return bool(self.simulation.get("runtime_damper_tables", default))

    def run_cases(self, signals, mode, cases, cleanup=False, stream_logs=False, fail_fast=False):
        plans = self.plan_cases(cases)
        results = []
        n_total = len(cases)
        n_done = 0
        n_failed = 0

        for i, (case, plan) in enumerate(zip(cases, plans), start=1):
            label = self._case_label(case)

            print(f"[{i}/{n_total}] running {label}", flush=True)

            result = self._run_case_safe(
                signals=signals,
                mode=mode,
                case=case,
                cleanup=cleanup,
                stream_logs=stream_logs,
                plan=plan,
            )
            results.append(result)

            n_done += 1
            if result.get("_status") == "failed":
                n_failed += 1
                print(f"[{i}/{n_total}] failed {label}", flush=True)
                if fail_fast:
                    raise RuntimeError(
                        "Stopping after failed simulation case "
                        f"{label}: {result.get('_error', 'unknown error')}"
                    )
            else:
                print(f"[{i}/{n_total}] complete {label}", flush=True)

        print(
            f"Finished {n_done}/{n_total} cases"
            + (f" with {n_failed} failure(s)" if n_failed else ""),
            flush=True,
        )

        return results

    def run_cases_parallel(
        self,
        signals,
        mode,
        cases,
        max_workers=None,
        cleanup=False,
        stream_logs=False,
        fail_fast=False,
    ):
        plans = self.plan_cases(cases)
        n_total = len(cases)
        results = [None] * n_total

        print(
            f"Running {n_total} cases in parallel"
            + (f" with max_workers={max_workers}" if max_workers else ""),
            flush=True,
        )

        cancel_event = threading.Event()
        # The expensive work runs in independent native processes. Threads let
        # their supervisors share cancellation without orphaning solver children.
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {}

            n_workers = max_workers or "default"
            print(
                f"Queueing {n_total} cases; running up to {n_workers} at a time",
                flush=True,
            )

            for i, (case, plan) in enumerate(zip(cases, plans), start=1):
                label = self._case_label(case)

                print(f"[{i}/{n_total}] queued {label}", flush=True)

                future = pool.submit(
                    _run_case_worker,
                    str(self.build_dir),
                    self.exec_name,
                    self.simulation,
                    signals,
                    mode,
                    case,
                    cleanup,
                    stream_logs,
                    plan,
                    cancel_event,
                )

                futures[future] = i - 1

            n_done = 0
            n_failed = 0

            for future in as_completed(futures):
                idx = futures[future]
                try:
                    result = future.result()
                except OverrideError:
                    cancel_event.set()
                    pool.shutdown(wait=True, cancel_futures=True)
                    raise
                except Exception as exc:  # pragma: no cover - safety net
                    case = cases[idx]
                    label = self._case_label(case)
                    result = {
                        "_status": "failed",
                        "_case_label": label,
                        "_error": str(exc),
                        "_traceback": traceback.format_exc(),
                    }
                results[idx] = result

                n_done += 1
                label = result.get("_case_label", f"case {idx + 1}")

                if result.get("_status") == "failed":
                    n_failed += 1
                    print(f"[{n_done}/{n_total}] failed {label}", flush=True)
                    if fail_fast:
                        cancel_event.set()
                        for pending in futures:
                            pending.cancel()
                        raise RuntimeError(
                            "Stopping after failed simulation case "
                            f"{label}: {result.get('_error', 'unknown error')}"
                        )
                else:
                    print(f"[{n_done}/{n_total}] complete {label}", flush=True)

        print(
            f"Finished {n_done}/{n_total} cases"
            + (f" with {n_failed} failure(s)" if n_failed else ""),
            flush=True,
        )

        return results

    def run_case(self, signals, mode, case, cleanup=False, stream_logs=False, plan=None):
        if plan is None:
            (plan,) = self.plan_cases([case])
        run_id = str(uuid.uuid4())[:8]
        results_root = self._resolve_run_root()
        run_dir = results_root / f"run_{run_id}"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_file = run_dir / "manifest.json"
        started = time.monotonic()
        manifest = {
            "schema_version": 1,
            "run_id": run_id,
            "job_id": os.environ.get("BOBSIM_JOB_ID"),
            "workflow_id": os.environ.get("BOBSIM_WORKFLOW_ID"),
            "case_label": self._case_label(case),
            "status": "running",
            "started_at": time.time(),
            "build_dir": self.build_dir.as_posix(),
            "executable": self.exe_path.as_posix(),
            "run_dir": run_dir.as_posix(),
            "log_file": (run_dir / "run.log").as_posix(),
            "mode": mode,
            "signals": list(signals or []),
            "case": case,
        }
        self._write_run_manifest(manifest_file, manifest)
        try:
            result = self._execute_case(signals, mode, case, run_id, run_dir, stream_logs, plan)
        except Exception as exc:
            manifest = json.loads(manifest_file.read_text())
            log = run_dir / "run.log"
            manifest.update(
                status="cancelled" if isinstance(exc, InterruptedError) else "failed",
                ended_at=time.time(),
                wall_seconds=time.monotonic() - started,
                failure=self._failure_details(exc, log.read_text(errors="replace") if log.exists() else ""),
            )
            self._write_run_manifest(manifest_file, manifest)
            raise
        manifest = json.loads(manifest_file.read_text())
        manifest.update(status="succeeded", ended_at=time.time(), wall_seconds=time.monotonic() - started)
        self._write_run_manifest(manifest_file, manifest)
        if cleanup:
            shutil.rmtree(run_dir, ignore_errors=True)
        return result

    @staticmethod
    def _failure_details(error: Exception, log: str) -> dict[str, Any]:
        """Classify a terminal failure without treating recovered solver retries as failures."""
        if isinstance(error, InterruptedError):
            code, phase = "cancelled", "execution"
        elif isinstance(error, TimeoutError):
            code, phase = "timeout", "execution"
        elif "assertion at initialization" in log.lower():
            code, phase = "initialization_failed", "initialization"
        elif "integrator failed" in log.lower() or "solver failed" in str(error).lower():
            code, phase = "integration_failed", "integration"
        elif isinstance(error, (KeyError, ValueError, FileNotFoundError)):
            code, phase = "invalid_input_or_result", "validation"
        else:
            code, phase = "execution_failed", "execution"
        return {"code": code, "phase": phase, "exception": type(error).__name__, "message": str(error)}

    def _execute_case(self, signals, mode, case, run_id, run_dir, stream_logs, plan):
        case_label = self._case_label(case)

        override_file = run_dir / "overrides.txt"
        result_file = run_dir / f"{self.exec_name}_res.csv"
        log_file = run_dir / "run.log"
        manifest_file = run_dir / "manifest.json"

        overrides = dict(case)
        if self._uses_runtime_damper_tables():
            defaults = self.init_variables()
            if not {"useRuntimeDamperTables", "damperTableFile"} <= defaults.keys():
                raise RuntimeError(
                    "This executable predates runtime damper tables. Rebuild it once with the updated BobLib."
                )
            data = self.simulation.get("_runtime_damper_data") or load_yaml(vehicle_yaml_path())
            table_file = write_runtime_damper_file(data, run_dir)
            damper_provenance = vehicle_damper_provenance(data)
            if "frontLeft" in damper_provenance:
                if "useCornerDamperTables" not in defaults:
                    raise RuntimeError("This executable predates corner damper tables. Rebuild VehicleSim.")
                overrides["useCornerDamperTables"] = True
            overrides.update(useRuntimeDamperTables=True, damperTableFile=table_file.as_posix())
            plan = self._plan_case(overrides, self.init_variables())
        else:
            damper_provenance = _native_damper_curves(plan)
        if damper_provenance:
            (run_dir / "damper_curves.json").write_text(
                json.dumps(damper_provenance, indent=2) + "\n", encoding="utf-8"
            )
        override_sha256 = self._write_override_file(override_file, plan)
        cmd = self._build_command(
            override_file=override_file,
            result_file=result_file,
            case=case,
            signals=signals,
        )
        run_record = {
            "run_id": run_id,
            "job_id": os.environ.get("BOBSIM_JOB_ID"),
            "workflow_id": os.environ.get("BOBSIM_WORKFLOW_ID"),
            "case_label": case_label,
            "build_dir": str(self.build_dir),
            "executable": str(self.exe_path),
            "argv": cmd,
            "run_dir": str(run_dir),
            "override_file": str(override_file),
            "result_file": str(result_file),
            "log_file": str(log_file),
            "mode": mode,
            "signals": list(signals or []),
            "case": case,
            "damper_curves": damper_provenance,
        }
        self._write_run_manifest(
            manifest_file,
            {
                **run_record,
                "status": "running",
                "started_at": time.time(),
                "overrides": plan.manifest(override_sha256),
            },
        )
        self._remove_stale_profile_files()

        env = self._build_environment()
        manifest = json.loads(manifest_file.read_text())
        runtime = _runtime_identity(self.exe_path, env)
        runtime["requested_options"] = _requested_runtime_options(cmd)
        manifest.update(command=cmd, runtime=runtime)
        if mode == "steady":
            manifest["effective_parameters"] = {
                name: plan.written.get(name, var.start)
                for name, var in self.init_variables().items()
                if var.causality == "parameter" and (var.start is not None or name in plan.written)
            }
            manifest["input_sha256"] = {
                path.name: _runtime_digest(path.as_posix(), (path.stat().st_size, path.stat().st_mtime_ns))
                for path in (self.exe_path, self.init_xml, override_file)
            }
        self._write_run_manifest(manifest_file, manifest)
        timeout_s = self._timeout_seconds(case)

        if getattr(self, "cancel_event", None) is not None:
            returncode = self._run_subprocess_cancellable(cmd, log_file, env, timeout_s)
            stdout_tail = log_file.read_text(errors="replace")[-4000:]
            if stream_logs:
                for line in log_file.read_text(errors="replace").splitlines():
                    if self._should_print_solver_line(line):
                        print(line.rstrip(), flush=True)
        elif stream_logs:
            returncode = self._run_subprocess_streamed(
                cmd=cmd,
                log_file=log_file,
                env=env,
                timeout_s=timeout_s,
            )
            stdout_tail = log_file.read_text(errors="replace")[-4000:]
        else:
            try:
                completed = subprocess.run(
                    cmd,
                    cwd=self.build_dir,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=timeout_s,
                    creationflags=_subprocess_creation_flags(),
                )
            except subprocess.TimeoutExpired as exc:
                output = exc.stdout or ""
                if isinstance(output, bytes):
                    output = output.decode(errors="replace")
                timeout_note = (
                    f"\n\nSimulation exceeded wall-clock timeout "
                    f"of {timeout_s:.1f} s and was terminated.\n"
                )
                log_file.write_text(output + timeout_note)
                raise TimeoutError(
                    f"Simulation exceeded wall-clock timeout of {timeout_s:.1f} s. "
                    f"See log: {log_file}"
                ) from exc

            log_file.write_text(completed.stdout)
            returncode = completed.returncode
            stdout_tail = completed.stdout[-4000:]

        if returncode != 0:
            raise RuntimeError(
                f"Simulation failed. See log: {log_file}\n\n"
                f"{stdout_tail}"
            )

        readback, not_applied = readback_overrides(plan, log_file.read_text(errors="replace"))
        if not_applied:
            error = OverrideError(not_applied)
            self._write_run_manifest(
                manifest_file,
                {
                    **run_record,
                    "status": "failed",
                    "ended_at": time.time(),
                    "error": str(error),
                    "overrides": plan.manifest(override_sha256, readback, not_applied),
                },
            )
            raise error

        if not result_file.exists():
            raise FileNotFoundError(
                f"Simulation finished but result file was not found: {result_file}"
            )

        self._raise_if_solver_failed(log_file=log_file, stdout_tail=stdout_tail)

        data = pd.read_csv(result_file)

        extracted = self._extract_signals(
            data=data,
            signals=signals,
            mode=mode,
        )
        # With -noEventEmit, the final CSV row can precede terminate(). Keep
        # the runtime's actual termination event separately from sampled signals.
        termination = self._termination_details(log_file)
        extracted.update(termination)

        # Keep "_" metadata keys in the result. They do not go to the override file.
        for key, value in case.items():
            if key.startswith("_"):
                extracted[key] = value

        extracted["_case_label"] = self._case_label(case)
        extracted["_run_dir"] = str(run_dir)
        extracted["_result_file"] = str(result_file)
        extracted["_log_file"] = str(log_file)
        extracted["_damper_curves"] = damper_provenance
        extracted["_report_signals"] = list(signals or [])
        self._write_run_manifest(
            manifest_file,
            {
                **run_record,
                "status": "succeeded",
                "termination": termination,
                "measurement": extracted.get("_measurement"),
                "ended_at": time.time(),
                "overrides": plan.manifest(override_sha256, readback),
                "damper_curves": damper_provenance,
            },
        )

        return extracted

    def _write_run_manifest(self, path: Path, manifest: dict[str, Any]) -> None:
        if path.exists():
            manifest = {**json.loads(path.read_text()), **manifest}
        if self.simulation.get("neutral_setup"):
            manifest["neutral_setup"] = self.simulation["neutral_setup"]
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(_json_ready(manifest), indent=2), encoding="utf-8")
        temporary.replace(path)

    def _resolve_run_root(self) -> Path:
        results_root = self.build_dir / "results"
        if results_root.exists():
            if os.access(results_root, os.W_OK):
                return results_root
            return self.build_dir / "runs"
        return results_root

    def _run_subprocess_cancellable(self, cmd, log_file, env, timeout_s):
        """Reap a native solver promptly on batch failure or wall timeout."""
        assert self.cancel_event is not None
        if self.cancel_event.is_set():
            raise InterruptedError("Cancelled after another maneuver case failed")
        started = time.monotonic()
        with subprocess.Popen(cmd, cwd=self.build_dir, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True,
                              creationflags=_subprocess_creation_flags()) as process:
            while True:
                cancelled = self.cancel_event.is_set()
                expired = timeout_s is not None and time.monotonic() - started >= timeout_s
                if cancelled or expired:
                    process.kill()
                    output, _ = process.communicate()
                    reason = ("Cancelled after another maneuver case failed" if cancelled else
                              f"Simulation exceeded wall-clock timeout of {timeout_s:.1f} s")
                    Path(log_file).write_text((output or "") + "\n" + reason + "\n")
                    error = InterruptedError if cancelled else TimeoutError
                    raise error(f"{reason}. See log: {log_file}")
                try:
                    output, _ = process.communicate(timeout=0.2)
                    Path(log_file).write_text(output or "")
                    return process.returncode
                except subprocess.TimeoutExpired:
                    pass

    def _run_subprocess_streamed(self, cmd, log_file, env, timeout_s=None):
        if timeout_s is not None:
            with subprocess.Popen(
                cmd,
                cwd=self.build_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=_subprocess_creation_flags(),
            ) as process:
                try:
                    stdout, _ = process.communicate(timeout=timeout_s)
                except subprocess.TimeoutExpired as exc:
                    process.kill()
                    stdout, _ = process.communicate()
                    timeout_note = (
                        f"\n\nSimulation exceeded wall-clock timeout "
                        f"of {timeout_s:.1f} s and was terminated.\n"
                    )
                    Path(log_file).write_text((stdout or "") + timeout_note)
                    raise TimeoutError(
                        f"Simulation exceeded wall-clock timeout of {timeout_s:.1f} s. "
                        f"See log: {log_file}"
                    ) from exc

                Path(log_file).write_text(stdout or "")
                for line in (stdout or "").splitlines():
                    if self._should_print_solver_line(line):
                        print(line.rstrip(), flush=True)
                return process.returncode

        with subprocess.Popen(
            cmd,
            cwd=self.build_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            creationflags=_subprocess_creation_flags(),
        ) as process:
            with Path(log_file).open("w") as log:
                assert process.stdout is not None

                for line in process.stdout:
                    log.write(line)

                    if self._should_print_solver_line(line):
                        print(line.rstrip(), flush=True)

                return process.wait()

    def _timeout_seconds(self, case):
        timeout_s = _first_not_none(
            case.get("_timeout_s"),
            case.get("timeout_s"),
            self.simulation.get("case_timeout_s"),
            self.simulation.get("run_timeout_s"),
            self.simulation.get("wall_timeout_s"),
            self.simulation.get("timeout_s"),
        )
        if timeout_s is None:
            return None

        timeout_s = float(timeout_s)
        if timeout_s <= 0.0:
            return None

        return timeout_s

    def _should_print_solver_line(self, line):
        s = line.lower()

        return (
            "assert" in s
            or "error" in s
            or "warning" in s
            or "failed" in s
            or "time" in s
            or "log_stats" in s
            or "log_success" in s
            or "simulation" in s
        )

    def _raise_if_solver_failed(self, log_file, stdout_tail):
        log_path = Path(log_file)
        log_text = log_path.read_text(errors="replace") if log_path.exists() else ""
        text = log_text.lower()

        failure_markers = (
            "integrator failed",
            "can't continue",
            "error test failed repeatedly",
            "failed to solve linear system of equations",
            "residual norm is inf",
            "##cvode## desired step to small",
            "##cvode## -",
            "ddassl had repeated error test failures",
            "ddassl had repeated convergence test failures",
        )

        # IDA logs "Desired step to small try next one" during a recovered
        # retry. CVODE's similarly worded assertion is a real runtime failure.
        tiny_step_assertion = any(
            "desired step to small" in line and "log_assert" in line
            for line in text.splitlines()
        )
        if tiny_step_assertion or any(marker in text for marker in failure_markers):
            raise RuntimeError(
                f"Simulation solver failed. See log: {log_path}\n\n"
                f"{stdout_tail}"
            )

    @staticmethod
    def _termination_details(log_file: Path) -> dict[str, Any]:
        """Read the final explicit Modelica termination event.

        Parameters
        ----------
        log_file : Path
            Captured native runtime output.

        Returns
        -------
        dict
            Event time and message, or an empty mapping for an ordinary stop.
        """
        text = Path(log_file).read_text(errors="replace")
        events = re.findall(
            r"Simulation call terminate\(\) at time ([^\s]+)\s*\n"
            r"[^\n]*?Message\s*:\s*([^\n]*)", text,
        )
        if not events:
            return {}
        time_text, message = events[-1]
        event_time = float(time_text)
        if not np.isfinite(event_time):
            raise ValueError("Non-finite Modelica termination time.")
        return {"_termination_time": event_time, "_termination_message": message.strip()}

    def _extract_signals(self, data, signals, mode):
        out = {}

        if "time" in data.columns:
            time = np.asarray(data["time"].to_numpy(), dtype=float)
        else:
            time = np.arange(len(data), dtype=float)

        if not np.all(np.isfinite(time)):
            raise ValueError("Result CSV contains non-finite values in time.")

        if mode == "raw":
            out["time"] = time

            for signal in signals:
                if signal not in data.columns:
                    raise KeyError(f"Signal not found in result CSV: {signal}")

                values = np.asarray(data[signal].to_numpy(), dtype=float)
                if not np.all(np.isfinite(values)):
                    raise ValueError(
                        f"Result CSV contains non-finite values in signal: {signal}"
                    )

                out[signal] = values

            return out

        if mode == "steady":
            from bobsim.analyses.response.mbd.measurement import window_statistics

            if "time" not in data.columns:
                raise ValueError("A physical-time measurement requires a time column.")
            duration = float(self.simulation.get("measurement_window_s", 0.5))
            diagnostics = {}
            for signal in signals:
                stats = window_statistics(time, data[signal].to_numpy(), duration)
                diagnostics[signal] = stats
                # Discrete acceptance and termination signals retain their final state.
                out[signal] = (float(data[signal].iloc[-1]) if
                               signal.startswith("steadyState") or signal == "terminationStatus"
                               else stats["mean"])
            out["_measurement"] = {"duration_s": duration, "end_time": float(time[-1]),
                                   "signals": diagnostics}
            return out

        if mode == "last":
            for signal in signals:
                if signal not in data.columns:
                    raise KeyError(f"Signal not found in result CSV: {signal}")

                value = float(data[signal].iloc[-1])
                if not np.isfinite(value):
                    raise ValueError(
                        f"Result CSV contains non-finite final value in signal: {signal}"
                    )

                out[signal] = value

            return out

        raise ValueError(f"Unsupported extraction mode: {mode}")

    def _build_environment(self) -> dict[str, str]:
        env = os.environ.copy()
        _sanitize_frozen_external_env(env)
        self._ensure_runtime_compat_symlink()
        runtime_dirs = self._openmodelica_runtime_dirs()
        current_ld_library_path = env.get("LD_LIBRARY_PATH", "")
        ld_library_path_parts = [
            str(self.build_dir),
            *(str(path) for path in runtime_dirs),
        ]
        if current_ld_library_path:
            ld_library_path_parts.append(current_ld_library_path)
        env["LD_LIBRARY_PATH"] = ":".join(ld_library_path_parts)
        if sys.platform == "win32":
            current_path = env.get("PATH", "")
            path_parts = [str(self.build_dir), *(str(path) for path in runtime_dirs)]
            if current_path:
                path_parts.append(current_path)
            env["PATH"] = os.pathsep.join(path_parts)
        return env

    def _ensure_runtime_compat_symlink(self) -> None:
        compat_link = self.build_dir / "libomcgc.so.1"
        target = next(
            (
                runtime_dir / "libomcgc.so"
                for runtime_dir in self._openmodelica_runtime_dirs()
                if (runtime_dir / "libomcgc.so").exists()
            ),
            None,
        )

        if compat_link.exists() or target is None:
            return

        try:
            compat_link.symlink_to(target)
        except FileExistsError:
            pass

    def _openmodelica_runtime_dirs(self) -> list[Path]:
        candidates: list[Path] = [
            Path("/usr/lib/x86_64-linux-gnu/omc"),
            Path("/usr/lib/omc"),
        ]
        if sys.platform == "win32":
            roots = [
                Path(value)
                for value in (
                    os.environ.get("OPENMODELICAHOME"),
                    os.environ.get("OPENMODELICA_HOME"),
                    r"C:\Program Files\OpenModelica1.26.1-64bit",
                    r"C:\Program Files\OpenModelica1.25.5-64bit",
                    r"C:\Program Files\OpenModelica1.25.4-64bit",
                    r"C:\Program Files\OpenModelica1.25.0-64bit",
                )
                if value
            ]
            for root in roots:
                candidates.extend((root / "bin", root / "lib" / "omc", root / "lib"))

        return [path for path in dict.fromkeys(candidates) if path.exists()]

    def _remove_stale_profile_files(self) -> None:
        profile_prefix = f"{self.exec_name}_prof."
        for path in self.build_dir.glob(f"{profile_prefix}*"):
            try:
                path.unlink()
            except FileNotFoundError:
                continue

    def _run_case_safe(self, signals, mode, case, cleanup=False, stream_logs=False, plan=None):
        try:
            result = self.run_case(
                signals=signals,
                mode=mode,
                case=case,
                cleanup=cleanup,
                stream_logs=stream_logs,
                plan=plan,
            )
        except OverrideError:
            # A failed case is dropped from fits. An override that did not apply invalidates every case.
            raise
        except Exception as exc:
            label = self._case_label(case)
            return {
                "_status": "failed",
                "_case_label": label,
                "_error": str(exc),
                "_traceback": traceback.format_exc(),
            }

        result["_status"] = "ok"
        return result

    def _write_override_file(self, path, plan: OverridePlan) -> str:
        data = plan.file_text().encode("utf-8")
        Path(path).write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def _build_command(self, override_file, result_file, case=None, signals=None):
        case = case or {}

        # OM executables read *_init.xml from the working directory, so run from build_dir.
        cmd = [str(self.exe_path), f"-r={result_file}"]
        # OpenModelica rejects empty override files. An all-default case
        # legitimately has no overrides and should run directly from init.xml.
        override_path = Path(override_file)
        if not override_path.exists() or override_path.stat().st_size:
            cmd.append(f"-overrideFile={override_file}")

        start_time = _first_not_none(
            case.get("_startTime"),
            case.get("startTime"),
            self.simulation.get("start_time"),
        )

        stop_time = _first_not_none(
            case.get("_stopTime"),
            case.get("stopTime"),
            self.simulation.get("stop_time"),
        )

        if start_time is not None:
            cmd.append(f"-startTime={float(start_time)}")

        if stop_time is not None:
            cmd.append(f"-stopTime={float(stop_time)}")

        step_size = _first_not_none(
            case.get("_stepSize"),
            case.get("stepSize"),
            self.simulation.get("step_size"),
            self.simulation.get("stepSize"),
            self.simulation.get("initialStepSize"),
        )
        if step_size is not None:
            cmd.append(f"-stepSize={float(step_size)}")

        solver = self.simulation.get("solver")
        if solver:
            cmd.append(f"-s={solver}")

        tolerance = self.simulation.get("tolerance")
        if tolerance is not None:
            cmd.append(f"-tolerance={float(tolerance)}")

        extra_args = [str(arg) for arg in self.simulation.get("extra_args") or []]
        # A second -lv replaces the first, so merge it to keep the readback stream.
        log_levels = [self.simulation.get("log_level"), *(arg[4:] for arg in extra_args if arg.startswith("-lv="))]
        cmd.append(f"-lv={with_readback_stream(','.join(str(level) for level in log_levels if level))}")

        from bobsim.visualization.from_results import variable_filter as geometry_filter
        prefix = self.simulation.get("geometry_prefix", "chassis.detailedChassis.")
        # Unfiltered native output includes tens of thousands of protected
        # variables. Retain analysis, termination and replay signals by default;
        # an explicit filter (including ".*" for diagnostics) can add more.
        capture_filter = geometry_filter(extra=["terminationStatus", *(signals or [])], prefix=prefix)
        variable_filter = self.simulation.get("variable_filter")
        if variable_filter:
            capture_filter = str(variable_filter) + "|" + capture_filter
        cmd.append(f"-variableFilter={capture_filter}")
        # Geometry is captured alongside scalar outputs for automatic replay.
        if "-emit_protected" not in self.simulation.get("extra_args", []):
            cmd.append("-emit_protected")

        if self.simulation.get("no_grid", False):
            cmd.append("-noEquidistantTimeGrid")

        if self.simulation.get("no_event_emit", False):
            cmd.append("-noEventEmit")

        if self.simulation.get("no_equidistant_output_frequency", False):
            cmd.append("-noEquidistantOutputFrequency")

        cmd.extend(arg for arg in extra_args if not arg.startswith("-lv="))

        return cmd

    def _case_label(self, case):
        mode = case.get("_mode", case.get("mode", "case"))

        if any(key in case for key in ("testVel", "_testVel", "targetVel")) and any(
            key in case for key in ("testAy", "_testAy", "targetAy")
        ):
            vel = _first_not_none(case.get("testVel"), case.get("_testVel"), case.get("targetVel"))
            ay = _first_not_none(case.get("testAy"), case.get("_testAy"), case.get("targetAy"))

            if vel is not None and ay is not None:
                return (
                    f"{mode}, V={float(vel):.3g} m/s, "
                    f"Ay={float(ay):.3g} m/s^2"
                )

        if "testAy" in case:
            return f"{mode}, Ay={float(case['testAy']):.3g} m/s^2"

        if "_testAy" in case:
            return f"{mode}, Ay={float(case['_testAy']):.3g} m/s^2"

        if "targetAy" in case:
            return f"{mode}, Ay={float(case['targetAy']):.3g} m/s^2"

        if "testRad" in case:
            return f"{mode}, R={float(case['testRad']):.3g} m"

        if "_testRad" in case:
            return f"{mode}, R={float(case['_testRad']):.3g} m"

        freq = case.get("_steerFreq", case.get("steerFreq"))
        amp = case.get("_steerAmp", case.get("steerAmp"))

        if freq is not None and amp is not None:
            amp_deg = float(np.rad2deg(float(amp)))
            return f"{mode}, f={float(freq):.3g} Hz, amp={amp_deg:.3g} deg"

        step = case.get("_steerStep", case.get("steerStep"))

        if step is not None:
            step_deg = float(np.rad2deg(float(step)))
            return f"{mode}, step={step_deg:.3g} deg"

        return str(mode)


def _run_case_worker(
    build_dir,
    exec_name,
    simulation,
    signals,
    mode,
    case,
    cleanup,
    stream_logs,
    plan=None,
    cancel_event=None,
):
    runner = ModelicaRunner(
        build_dir=build_dir,
        exec_name=exec_name,
        simulation=simulation,
    )
    runner.cancel_event = cancel_event

    label = runner._case_label(case)
    print(f"started {label}", flush=True)

    return runner._run_case_safe(
        signals=signals,
        mode=mode,
        case=case,
        cleanup=cleanup,
        stream_logs=stream_logs,
        plan=plan,
    )
