"""Isolated native study cases with bounded subprocess concurrency."""
from __future__ import annotations

import json
import copy
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4

from app.server import actions, data_services as data
from bobsim.build import native_artifacts
from bobsim.vehicle.vehicle_io import dump_vehicle
from bobsim.vehicle.yaml_io import safe_load
import yaml

NATIVE_WORKFLOWS = frozenset({'four-post', 'ramp-steer', 'steady-state', 'transient',
                              'mbd-step-steer', 'mbd-maneuver'})


def _copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    else:
        shutil.copy2(source, destination)


def stage(vehicle: dict, analysis: dict) -> Path:
    """Copy mutable inputs and only the prepared native runtime files."""
    from app.server.runtime import APP_SEED_RUNTIME_PATHS
    from app.server.native_preparation import required_kinds

    work = data.ROOT / 'app/user_data/workspaces/study-runs' / uuid4().hex
    work.mkdir(parents=True)
    for name in (*APP_SEED_RUNTIME_PATHS, 'external/BobLib/boblib',
                 'app/user_data/config/app'):
        source = data.ROOT / name
        if source.exists():
            _copy(source, work / name)
    # The tire library can be user-selected; copy its current content as inputs.
    vehicle = copy.deepcopy(vehicle)
    tire_root = Path(vehicle.get('paths', {}).get('tire_templates') or 'bobsim/vehicle/tires')
    tire_source = (data.ROOT / tire_root).resolve()
    if tire_root.is_absolute() or '..' in tire_root.parts:
        tire_root = Path('bobsim/vehicle/tires')
        vehicle.setdefault('paths', {})['tire_templates'] = tire_root.as_posix()
    if tire_source.exists():
        _copy(tire_source, work / tire_root)
    analysis = copy.deepcopy(analysis)
    config = safe_load(analysis['config_text'])
    report = config.get('report', {})
    for key in ('output_path', 'metrics_csv_path'):
        if report.get(key):
            path = Path(report[key])
            if path.is_absolute() and path.is_relative_to(data.ROOT):
                path = path.relative_to(data.ROOT)
            if not (work / path).resolve().is_relative_to(work):
                raise ValueError('Parallel case outputs must stay inside their workspace')
            report[key] = path.as_posix()
    analysis['config_text'] = yaml.safe_dump(config, sort_keys=False)
    (work / 'vehicle.yml').write_text(dump_vehicle(vehicle), encoding='utf-8')
    selection = native_artifacts.architecture(vehicle)
    for kind in required_kinds('run-' + analysis['workflow_id']):
        source = native_artifacts.artifact_dir(selection, kind)
        manifest = native_artifacts.checked_manifest(source)
        destination = work / 'app/user_data/cache/native' / source.name
        destination.mkdir(parents=True, exist_ok=True)
        for name in ('manifest.json', *manifest['runtime_file_sha256']):
            target = destination / name
            if target.exists():
                continue
            # Runtimes are read-only inputs: runners copy them into their own temp dirs.
            try:
                os.link(source / name, target)
            except OSError:
                shutil.copy2(source / name, target)
    request = {'vehicle': vehicle, 'analysis': analysis}
    (work / 'request.json').write_text(json.dumps(request), encoding='utf-8')
    return work


def execute(vehicle: dict, analysis: dict, job_id: str, label: str) -> dict:
    """Run one private workspace and publish its completed archive to the library."""
    if (actions.JOBS.get(job_id) or {}).get('cancel_requested'):
        raise InterruptedError('Cancelled')
    work = stage(vehicle, analysis)
    if (actions.JOBS.get(job_id) or {}).get('cancel_requested'):
        raise InterruptedError('Cancelled')
    env = os.environ.copy()
    env.update(BOBSIM_RUN_ROOT=work.as_posix(), BOBSIM_MAX_WORKERS='1',
               OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1',
               PYTHONUNBUFFERED='1', PYTHONUTF8='1')
    package = Path(__file__).resolve().parents[2]
    env['PYTHONPATH'] = os.pathsep.join([package.as_posix(), env.get('PYTHONPATH', '')])
    module_arg = '--run-module' if getattr(sys, 'frozen', False) else '-m'
    command = [actions.PYTHON, module_arg, 'app.server.study_workers', (work / 'request.json').as_posix(), label]
    slot = work.name
    with subprocess.Popen(command, cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding='utf-8', errors='replace',
                          start_new_session=sys.platform != 'win32',
                          creationflags=actions._subprocess_creation_flags()) as process:
        actions.JOBS.set_process(job_id, process, slot=slot)
        try:
            assert process.stdout is not None
            for line in process.stdout:
                actions.JOBS.append_log(job_id, f'[{label}] {line}')
            code = process.wait()
        finally:
            actions.JOBS.set_process(job_id, None, slot=slot)
    if (actions.JOBS.get(job_id) or {}).get('cancel_requested'):
        raise InterruptedError('Cancelled')
    if code:
        error = work / 'failure.txt'
        raise RuntimeError(error.read_text() if error.exists() else f'Worker exited with code {code}: {work}')
    saved = json.loads((work / 'completed.json').read_text())
    # Archive paths are relative to each runtime root. Preserve them on publication.
    for relative in (str(data.SAVED_RESULTS_ROOT / saved['id']), saved['workspace_result_path']):
        destination = data.ROOT / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(work / relative, destination)  # UUID names; never merge unrelated runs.
    return data._result_manifest_payload(data.ROOT / saved['workspace_result_path'] / 'manifest.json')


def main() -> None:
    """Bootstrap only runner services in a private process, without starting the UI."""
    from app.server import registry, studies
    from app.server.jobs import JobStore
    from bobsim.vehicle.vehicle_io import repo_root
    import traceback

    work = repo_root()
    request = json.loads(Path(sys.argv[1]).read_text())
    data.ROOT = actions.ROOT = work
    data.WORKFLOWS = actions.WORKFLOWS = registry.build_workflows()
    actions.ACTION_SPECS = registry.build_action_specs(work, sys.executable,
        '--run-module' if getattr(sys, 'frozen', False) else '-m')
    actions.JOBS = JobStore(100000)
    actions._workflow_by_id = lambda _workflow_id: data._workflow_by_id(_workflow_id)
    # Prerequisites were verified/prepared by the owning batch before dispatch.
    # Run actions directly in this process group so Cancel kills the entire tree.
    def run_action(action, job_id):
        environment = os.environ.copy()
        environment.update(action.env)
        environment['BOBSIM_JOB_ID'] = job_id
        environment['BOBSIM_WORKFLOW_ID'] = request['analysis']['workflow_id']
        with subprocess.Popen(action.argv, cwd=work, env=environment, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace') as child:
            assert child.stdout is not None
            for line in child.stdout:
                actions.JOBS.append_log(job_id, line)
                print(line, end='', flush=True)
            return child.wait()
    actions._run_action_process = run_action
    studies._prepare_binary = lambda *args: None
    job = actions.JOBS.create('study-case', sys.argv[2], [])
    try:
        saved = studies._execute_case(request['vehicle'], request['analysis'], job['id'], sys.argv[2])
        (work / 'completed.json').write_text(json.dumps(saved))
    except Exception:
        (work / 'failure.txt').write_text(traceback.format_exc())
        raise


if __name__ == '__main__':
    main()
