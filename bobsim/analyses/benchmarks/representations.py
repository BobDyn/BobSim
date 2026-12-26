"""Build and profile equivalent BobLib plant representations, without app state.

The reference is the standalone VehicleFMI plant, not a study-specific driver or
an operating-point formulation. Generated artifacts and observations live outside
source control. Invoke with ``python -m bobsim.analyses.benchmarks.representations``.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import random
import resource
import subprocess
import sys
import time

from bobsim.build import native_artifacts as native

SELECTION = dict(front='stabar', rear='stabar', rotor_effects=True,
                 differential='ClutchLSD', front_brakes='Outboard', rear_brakes='Outboard')


def module(name: str, path: Path):
    """Load tooling from the pinned BobLib checkout, including local source edits."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f'Cannot load tooling: {path}')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def write_json(path: Path, value) -> None:
    """Write finite machine-readable benchmark evidence."""
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def build(output: Path) -> dict:
    """Create three exports of exactly the same wrapper, checking source identity."""
    output.mkdir(parents=True, exist_ok=True)
    exporter = native.exporter()
    name, source = exporter.vehicle_model(**SELECTION)
    identity = dict(source=exporter.source_fingerprint(native.BOBLIB),
                    wrapper_sha256=hashlib.sha256(source.encode()).hexdigest(),
                    selection=SELECTION, model=name,
                    compiler=subprocess.check_output(['omc', '--version'], text=True).strip(),
                    platform=platform.platform())
    lock = output / 'identity.json'
    if lock.exists() and json.loads(lock.read_text()) != identity:
        raise ValueError('Benchmark sources/toolchain changed; choose a new output directory')
    write_json(lock, identity)
    (output / 'Plant.mo').write_text(source)
    tools = native.BOBLIB / 'Tools'
    # The official native builder imports its sibling exporter by module name.
    sys.modules['export_fmu'] = exporter
    native_builder = module('benchmark_native_builder', tools / 'build_native.py')
    native_builder.FLAGS += ' --numProcs=2'
    dae_builder = module('benchmark_dae_builder', tools / 'export_dae_system.py')
    artifacts = {}
    for kind in ('native', 'fmu', 'dae'):
        before = time.perf_counter()
        marker = output / (kind + '-artifact.json')
        if marker.exists():
            artifacts[kind] = json.loads(marker.read_text())
            print(kind + ': existing benchmark build', flush=True)
            continue
        print(kind + ': building with at most two compiler jobs', flush=True)
        if kind == 'native':
            path = native_builder.build(output=output / 'native', **SELECTION)
        elif kind == 'fmu':
            path = exporter.build(output=output / 'fmu', jobs=2, **SELECTION)
        else:
            path = dae_builder.export_system(name, output / 'dae', source=source, jobs=2, lto=True)
            # Use the generated DAE executable for integration under OpenModelica
            # IDA. The Python residual interface alone is not an integrator.
            with (path / '_build/executable-build.log').open('w') as log:
                subprocess.run(['make', '-f', 'model.makefile', '-j2'], cwd=path / '_build',
                               stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)
        if exporter.source_fingerprint(native.BOBLIB) != identity['source']:
            raise RuntimeError('Sources changed during the benchmark build')
        artifacts[kind] = dict(path=path.as_posix(), preparation_seconds=time.perf_counter() - before)
        write_json(marker, artifacts[kind])
        print(kind + ': prepared in %.2fs' % artifacts[kind]['preparation_seconds'], flush=True)
    write_json(output / 'artifacts.json', artifacts)
    return artifacts


def verify_artifacts(output: Path) -> dict:
    """Reject stale sources, wrapper differences and damaged measured artifacts."""
    from bobsim.build.dae_artifacts import digest, toolchain

    identity = json.loads((output / 'identity.json').read_text())
    exporter = native.exporter()
    if exporter.source_fingerprint(native.BOBLIB) != identity['source']:
        raise ValueError('Source identity changed; build a new benchmark directory')
    if subprocess.check_output(['omc', '--version'], text=True).strip() != identity['compiler']:
        raise ValueError('Compiler changed; build a new benchmark directory')
    artifacts = json.loads((output / 'artifacts.json').read_text())
    measured_files = {}
    for kind, entry in artifacts.items():
        path = Path(entry['path'])
        if kind == 'dae':
            metadata = json.loads((path / 'system.json').read_text())
            for name, checksum in metadata['sha256'].items():
                if digest(path / '_build' / name) != checksum:
                    raise ValueError('DAE artifact checksum mismatch')
            wrapper = path / '_build/System.mo'
            files = [path / '_runtime.py', path / 'system.json', path / '_build/model',
                     *(path / '_build').glob('model_16dae*.c'), path / '_build/bridge.c',
                     path / '_build/bridge.so', path / '_build/model_init.xml']
        else:
            metadata = json.loads((path.parent / 'manifest.json').read_text())
            if metadata['source'] != identity['source']:
                raise ValueError('Artifact source identity mismatch')
            hashes = metadata['runtime_file_sha256'] if kind == 'native' else {path.name: metadata['sha256']}
            for name, checksum in hashes.items():
                if digest(path.parent / name) != checksum:
                    raise ValueError('Artifact checksum mismatch: ' + name)
            wrapper = path.parent / (identity['model'] + '.mo')
            files = [path.parent / name for name in hashes]
        if digest(wrapper) != identity['wrapper_sha256']:
            raise ValueError('Representation wrapper mismatch')
        measured_files[kind] = {p.relative_to(output).as_posix(): digest(p) for p in files}
    locked = dict(toolchain=toolchain(), files=measured_files)
    lock = output / 'measured-artifacts.json'
    if lock.exists() and json.loads(lock.read_text()) != locked:
        raise ValueError('Measured artifact bytes or runtime ABI changed')
    if not lock.exists():
        write_json(lock, locked)
    return artifacts


def worker(output: Path, request: Path) -> None:
    """Execute one worker; process isolation is required by the DAE runtime."""
    task = json.loads(request.read_text())
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if 'cpu' in task:
        os.sched_setaffinity(0, {task['cpu']})
    from . import representation_runtime as runtime
    directory = request.parent
    # Parent verifies hashes outside timing; workers load the locked path map.
    artifacts = json.loads((output / 'artifacts.json').read_text())
    started = time.perf_counter()
    try:
        kind = task['kind']
        if kind == 'dae_equations':
            result = runtime.dae_equations(artifacts, task, directory)
        elif kind in ('fmu_cs', 'fmu_equations'):
            result = runtime.fmu_run(artifacts, task, directory, equations=kind == 'fmu_equations')
        else:
            result = runtime.native_run(artifacts, kind, task, directory)
        result['status'] = 'passed'
    except Exception as exc:
        import traceback
        traceback.print_exc()
        result = dict(status='failed', reason=str(exc), error_type=type(exc).__name__)
    result['worker_seconds'] = time.perf_counter() - started
    write_json(directory / 'measurement.json', result)


def profile(output: Path, *, repeats: int, duration: float, timeout: float,
            nonlinear_solver: str | None = None, native_solver: str = 'dassl', tolerance: float = 1e-6) -> Path:
    """Run interleaved fresh workers serially, with one BLAS thread each."""
    from .representation_runtime import CASES

    verify_artifacts(output)
    directory = output / ('measurements-' + time.strftime('%Y%m%d-%H%M%S'))
    directory.mkdir()
    tasks = [dict(kind=kind, case=case, inputs=list(inputs), repeat=repeat, duration=duration,
                  interval=.002, tolerance=tolerance, timeout=timeout)
             for repeat in range(repeats) for case, inputs in CASES.items()
             for kind in ('native_' + native_solver, 'fmu_cs')]
    random.Random(27).shuffle(tasks)
    tasks += [dict(kind='dae_ida', case=case, inputs=list(inputs), repeat=0, duration=duration,
                   interval=.002, tolerance=tolerance, timeout=timeout) for case, inputs in CASES.items()]
    tasks += [dict(kind=kind, case='coast', inputs=list(CASES['coast']), repeat=0,
                   duration=duration, interval=.002, tolerance=tolerance, timeout=timeout)
              for kind in ('native_ida', 'dae_equations', 'fmu_equations')]
    for task in tasks:
        task['cpu'] = max(os.sched_getaffinity(0))
        if nonlinear_solver and task['kind'] in ('native_dassl', 'native_cvode', 'native_ida', 'dae_ida'):
            task['nonlinear_solver'] = nonlinear_solver
    write_json(directory / 'protocol.json', dict(
        schema='bobsim.representation-benchmark.v1', tasks=tasks, initial_speed_mps=15, native_solver=native_solver,
        order_seed=27, workers=1, threads=1, input_policy='Constant commands, equal at every time',
        model_scope='Default standalone VehicleFMI; not current app vehicle calibration',
        timing_scope='Fresh process; warm filesystem caches; compilation excluded',
        environment=dict(platform=platform.platform(), python=sys.version,
                         packages={name: importlib.metadata.version(name) for name in ('numpy', 'scipy', 'fmpy')},
                         cpu_affinity=sorted(os.sched_getaffinity(0)), load_average=os.getloadavg()),
        benchmark_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(Path(__file__).parent.glob('*.py'))},
        sources=json.loads((output / 'identity.json').read_text())))
    harness = directory / 'harness'
    harness.mkdir()
    for source in Path(__file__).parent.glob('*.py'):
        (harness / source.name).write_bytes(source.read_bytes())
    return execute_profile(output, directory)


def execute_profile(output: Path, directory: Path) -> Path:
    """Resume a saved queue and skip additional repeats of a failed case/runtime."""
    verify_artifacts(output)
    protocol = json.loads((directory / 'protocol.json').read_text())
    if protocol['sources'] != json.loads((output / 'identity.json').read_text()):
        raise ValueError('The saved profile belongs to different sources')
    runtime = Path(__file__).with_name('representation_runtime.py')
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != protocol['benchmark_sha256'][runtime.name]:
        raise ValueError('Runtime measurement implementation changed; start a new profile')
    tasks = protocol['tasks']
    saved = directory / 'measurements.json'
    records = json.loads(saved.read_text()) if saved.exists() else []
    if any(record['task'] != tasks[i] for i, record in enumerate(records)):
        raise ValueError('Saved task order changed')
    if records:
        write_json(directory / ('resume-' + time.strftime('%H%M%S') + '.json'), dict(
            completed=len(records), policy='Skip subsequent repeats of failed case/runtime pairs',
            coordinator_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))
    for index in range(len(records), len(tasks)):
        task = tasks[index]
        target = directory / f"{index:02d}-{task['case']}-{task['kind']}"
        if target.exists():
            target.rename(target.with_name(target.name + '-aborted-' + time.strftime('%H%M%S')))
        target.mkdir()
        request = target / 'request.json'
        write_json(request, task)
        command = [sys.executable, '-m', 'bobsim.analyses.benchmarks.representations', 'worker',
                   '--output', str(output), '--request', str(request)]
        started = time.perf_counter()
        failed = any(e['task']['case'] == task['case'] and e['task']['kind'] == task['kind']
                     and e['measurement']['status'] == 'failed' for e in records)
        with (target / 'worker.log').open('w') as log:
            try:
                if failed:
                    raise RuntimeError('Skipped repeat after an earlier failure for this case/runtime')
                done = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                                      timeout=task['timeout'] + 20, start_new_session=True)
                if done.returncode or not (target / 'measurement.json').exists():
                    raise RuntimeError(f'Worker exited with code {done.returncode}')
                measured = json.loads((target / 'measurement.json').read_text())
            except (subprocess.TimeoutExpired, RuntimeError) as exc:
                measured = dict(status='skipped' if failed else 'failed', reason=str(exc))
        measured['process_seconds'] = time.perf_counter() - started
        records.append(dict(task=task, measurement=measured, directory=target.as_posix()))
        write_json(directory / 'measurements.json', records)
        print(f"{index+1}/{len(tasks)} {task['case']} {task['kind']}: "
              f"{measured['status']} {measured['process_seconds']:.3f}s", flush=True)
    verify_artifacts(output)
    from .representation_report import report
    report(directory)
    return directory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'profile', 'resume', 'worker', 'report'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--request', type=Path)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--duration', type=float, default=2.)
    parser.add_argument('--timeout', type=float, default=90.)
    parser.add_argument('--tolerance', type=float, default=1e-6)
    parser.add_argument('--native-solver', choices=('dassl', 'cvode'), default='dassl')
    parser.add_argument('--nonlinear-solver', choices=('hybrid', 'kinsol', 'homotopy', 'mixed'),
                        help='Explicit native nonlinear-solver policy; BobSim uses hybrid')
    args = parser.parse_args()
    if args.repeats < 1 or args.duration <= 0 or args.timeout <= 0 or args.tolerance <= 0:
        parser.error('Use positive repeats, duration, timeout and tolerance')
    os.environ.update(OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
    output = args.output.resolve()
    if args.action == 'build':
        build(output)
    elif args.action == 'profile':
        print(profile(output, repeats=args.repeats, duration=args.duration, timeout=args.timeout,
                      nonlinear_solver=args.nonlinear_solver, native_solver=args.native_solver,
                      tolerance=args.tolerance))
    elif args.action == 'resume':
        if args.request is None:
            parser.error('resume requires --request pointing to the measurements directory')
        print(execute_profile(output, args.request.resolve()))
    elif args.action == 'worker':
        if args.request is None:
            parser.error('worker requires --request')
        worker(output, args.request)
    else:
        from .representation_report import report
        report(output)


if __name__ == '__main__':
    main()
