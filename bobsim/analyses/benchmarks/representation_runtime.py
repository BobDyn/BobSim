"""Fresh-process workers for the locked representation benchmark."""
from __future__ import annotations

import csv
import ctypes
import importlib.util
import json
from pathlib import Path
import re
import resource
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET

import numpy as np

SIGNALS = ('handwheelAngle', 'accX', 'accY', 'velX', 'velY', 'yawVel', 'roll', 'Fz_FL', 'Fz_FR', 'Fz_RL', 'Fz_RR',
           'steeringAngleCommand', 'acceleratorPedalCommand', 'brakePedalCommand')
INPUTS = ('steeringAngleCommand', 'acceleratorPedalCommand', 'brakePedalCommand')
CASES = {'coast': (0., 0., 0.), 'steer': (.2, 0., 0.), 'drive': (0., .1, 0.)}


def native_statistics(log: str) -> dict:
    """Retain disjoint headline timings and nested nonlinear-solver diagnostics."""
    timings = {}
    number = r'(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
    headline = {'reading init.xml', 'reading info.xml', 'pre-initialization', 'initialization',
                'steps', 'solver (excl. callbacks)', 'creating output-file', 'event-handling',
                'overhead', 'simulation', 'total'}
    for seconds, label in re.findall(r'(' + number + r')s\s+(?:\[\s*[\d.]+%\] )?([^\n]+)', log):
        if label.strip() in headline:
            timings[label.strip()] = float(seconds)
    blocks = re.split(r'Non-linear system (\d+) of size (\d+) solver statistics:', log)
    systems = []
    for i in range(1, len(blocks), 3):
        metrics = dict((label.strip(), float(value)) for label, value in re.findall(
            r'\|\s+([^|:\n]+?)\s+: (' + number + r')', blocks[i + 2].split('LOG_SUCCESS')[0]))
        systems.append(dict(id=int(blocks[i]), size=int(blocks[i + 1]), metrics=metrics))
    counters = {label: [int(n) for n in re.findall(r'(\d+) ' + re.escape(label), log)]
                for label in ('steps taken', 'calls of functionODE', 'evaluations of jacobian',
                              'state events', 'time events', 'error test failures', 'convergence test failures')}
    return dict(timings=timings, counters=counters,
                nonlinear_systems=sorted(systems, key=lambda s: s['metrics'].get('total time', 0), reverse=True))


def load_runtime(package: Path):
    """Import the runtime shipped with the measured DAE artifact."""
    spec = importlib.util.spec_from_file_location('measured_dae', package / '_runtime.py')
    if spec is None or spec.loader is None:
        raise ValueError(f'Cannot load runtime: {package}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def native_run(artifacts: dict, kind: str, case: dict, output: Path) -> dict:
    """Measure process execution and retain OpenModelica's internal solver stats."""
    if kind == 'dae_ida':
        executable = Path(artifacts['dae']['path']) / '_build/model'
    else:
        executable = Path(artifacts['native']['path'])
    tree = ET.parse(executable.parent / (executable.name + '_init.xml'))
    experiment = tree.find('DefaultExperiment')
    if experiment is None:
        raise ValueError('Missing native default experiment')
    experiment.set('startTime', '0')
    experiment.set('stopTime', str(case['duration']))
    experiment.set('stepSize', str(case['interval']))
    experiment.set('tolerance', str(case['tolerance']))
    tree.write(output / 'run_init.xml')
    (output / 'overrides.txt').write_text('initialVel=15\n')
    np.savetxt(output / 'inputs.csv', [[0., *case['inputs']], [case['duration'], *case['inputs']]],
               delimiter=',', header=','.join(('time', *INPUTS)), comments='')
    for path in [*executable.parent.glob('*.bin'),
                 executable.parent / (executable.name + '_info.json')]:
        shutil.copy2(path, output / path.name)
    solver = {'native_dassl': 'dassl', 'native_cvode': 'cvode',
              'native_ida': 'ida', 'dae_ida': 'ida'}[kind]
    command = [str(executable), '-f=' + str(output / 'run_init.xml'),
               '-inputPath=' + str(output), '-csvInput=inputs.csv',
               '-overrideFile=' + str(output / 'overrides.txt'), '-r=' + str(output / 'trajectory.csv'),
               '-outputFormat=csv', '-s=' + solver, '-lv=LOG_STATS,LOG_STATS_V', '-noEventEmit',
               '-variableFilter=^(' + '|'.join(re.escape(n) for n in SIGNALS) + ')$']
    if kind == 'native_ida':
        command += ['-idaLS=dense', '-jacobian=internalNumerical']
    elif kind == 'dae_ida':
        command += ['-idaLS=klu', '-jacobian=coloredNumerical']
    else:
        command += ['-jacobian=internalNumerical']
    if case.get('nonlinear_solver'):
        command.append('-nls=' + case['nonlinear_solver'])
    (output / 'command.json').write_text(json.dumps(command, indent=2))
    start = time.perf_counter()
    try:
        run = subprocess.run(command, cwd=output, capture_output=True, text=True, timeout=case['timeout'])
    except subprocess.TimeoutExpired as exc:
        # TimeoutExpired can carry bytes even with text=True. Preserve partial
        # solver diagnostics before the worker records the failed capability.
        parts = [part.decode(errors='replace') if isinstance(part, bytes) else (part or '')
                 for part in (exc.stdout, exc.stderr)]
        (output / 'runtime.log').write_text(''.join(parts))
        raise
    elapsed = time.perf_counter() - start
    log = run.stdout + run.stderr
    (output / 'runtime.log').write_text(log)
    # OpenModelica can print success after CVODE's fatal tiny-step assertion.
    # Recovered IDA retries use a different message and remain admissible.
    if (run.returncode or 'simulation finished successfully' not in log
            or '##cvode## desired step to small' in log.lower()):
        raise RuntimeError('Native execution failed; see runtime.log')
    with (output / 'trajectory.csv').open() as stream:
        rows = list(csv.DictReader(stream))
    times = np.array([float(row['time']) for row in rows])
    values = np.array([[float(row[name]) for name in SIGNALS] for row in rows])
    np.savez(output / 'trajectory.npz', time=times, values=values, names=SIGNALS)
    return dict(execution_seconds=elapsed, max_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                samples=len(times), final_time=float(times[-1]), finite=bool(np.isfinite(values).all()),
                solver_statistics=native_statistics(log))


def fmu_run(artifacts: dict, case: dict, output: Path, *, equations=False) -> dict:
    """Measure extraction, parsing, initialization, stepping and output sampling separately."""
    from fmpy import extract, read_model_description
    from fmpy.fmi2 import FMU2Model, FMU2Slave

    phases: dict = {}
    start = time.perf_counter()
    archive = artifacts['fmu']['path']
    description = read_model_description(archive, validate=True)
    phases['metadata_seconds'] = time.perf_counter() - start
    variables = {v.name: v for v in description.modelVariables}
    start = time.perf_counter()
    unpacked = extract(archive, unzipdir=str(output / 'unpacked'))
    phases['extraction_seconds'] = time.perf_counter() - start
    start = time.perf_counter()
    interface = description.modelExchange if equations else description.coSimulation
    klass = FMU2Model if equations else FMU2Slave
    fmu = klass(guid=description.guid, unzipDirectory=unpacked,
                modelIdentifier=interface.modelIdentifier, instanceName='benchmark')
    fmu.instantiate()
    phases['instantiate_seconds'] = time.perf_counter() - start
    refs = [variables[name].valueReference for name in SIGNALS]
    urefs = [variables[name].valueReference for name in INPUTS]
    start = time.perf_counter()
    fmu.setupExperiment(tolerance=case['tolerance'], startTime=0., stopTime=case['duration'])
    fmu.setReal([variables['initialVel'].valueReference], [15.])
    fmu.setReal(urefs, case['inputs'])
    fmu.enterInitializationMode()
    fmu.exitInitializationMode()
    if equations:
        update = True
        while update:
            update, terminate, _, _, _, _ = fmu.newDiscreteStates()
            if terminate:
                raise RuntimeError('FMU requested termination during initialization')
        fmu.enterContinuousTimeMode()
    phases['initialize_seconds'] = time.perf_counter() - start
    if equations:
        derivatives = np.empty(description.numberOfContinuousStates)
        ptr = derivatives.ctypes.data_as(ctypes.POINTER(ctypes.c_double))
        states = np.empty_like(derivatives)
        state_ptr = states.ctypes.data_as(ctypes.POINTER(ctypes.c_double))
        fmu.getContinuousStates(state_ptr, len(states))
        # Invalidate the FMI derivative cache before each timed evaluation.
        samples = []
        for _ in range(100):
            fmu.setContinuousStates(state_ptr, len(states))
            start = time.perf_counter()
            fmu.getDerivatives(ptr, len(derivatives))
            samples.append(time.perf_counter() - start)
        phases.update(rhs_median_seconds=float(np.median(samples)), rhs_calls=len(samples),
                      states=len(derivatives), finite=bool(np.isfinite(derivatives).all()),
                      interpretation='ME derivative evaluation includes generated algebraic solves; not integration')
    else:
        count = round(case['duration'] / case['interval'])
        times = np.linspace(0., case['duration'], count + 1)
        values = [fmu.getReal(refs)]
        stepping = sampling = 0.
        start_loop = time.perf_counter()
        for index in range(count):
            start = time.perf_counter()
            fmu.doStep(currentCommunicationPoint=float(times[index]),
                       communicationStepSize=float(times[index + 1] - times[index]))
            stepping += time.perf_counter() - start
            start = time.perf_counter()
            values.append(fmu.getReal(refs))
            sampling += time.perf_counter() - start
        phases.update(loop_seconds=time.perf_counter() - start_loop, do_step_seconds=stepping,
                      output_read_seconds=sampling, communication_steps=count, samples=count + 1,
                      final_time=float(times[-1]), finite=bool(np.isfinite(values).all()))
        np.savez(output / 'trajectory.npz', time=times, values=values, names=SIGNALS)
    start = time.perf_counter()
    fmu.terminate()
    fmu.freeInstance()
    phases['terminate_seconds'] = time.perf_counter() - start
    phases['max_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return phases


def dae_equations(artifacts: dict, case: dict, output: Path) -> dict:
    """Profile fixed-mode consistency, residuals, sparse Jacobians and sparse LU."""
    from scipy.sparse import diags
    from scipy.sparse.linalg import splu

    started = time.perf_counter()
    system = load_runtime(Path(artifacts['dae']['path'])).System(
        Path(artifacts['dae']['path']), overrides={'initialVel': 15.})
    initialized = time.perf_counter() - started
    u = np.array([dict(zip(INPUTS, case['inputs'], strict=True))[name] for name in system.input_names],
                 dtype=np.float64)
    point = system.solve_consistent(inputs=u, tolerance=1e-7)
    x, dx, z = (point[k] for k in ('x', 'xdot', 'z'))
    start = time.perf_counter()
    system.jacobian(0., x, dx, z, u, state_factor=0, derivative_factor=1)
    first = time.perf_counter() - start
    residual, raw_residual, jacobian, factorization, solve = [], [], [], [], []
    buffer = np.empty(system.nr)
    for index in range(100):
        start = time.perf_counter()
        r = system.residual(0., x, dx, z, u)
        residual.append(time.perf_counter() - start)
        start = time.perf_counter()
        code = system._lib.bob_res(0., x, dx, z, u, buffer)
        raw_residual.append(time.perf_counter() - start)
        if code or not np.allclose(buffer, r, rtol=0, atol=0):
            raise RuntimeError('Raw residual disagrees with the public API')
        if index >= 20:
            continue
        start = time.perf_counter()
        j = system.jacobian(0., x, dx, z, u, state_factor=0, derivative_factor=1)
        jacobian.append(time.perf_counter() - start)
        scale = 1 / np.maximum(1, abs(j).max(axis=1).toarray().ravel())
        scaled = (diags(scale) @ j).tocsc()
        start = time.perf_counter()
        lu = splu(scaled)
        factorization.append(time.perf_counter() - start)
        start = time.perf_counter()
        correction = lu.solve(-scale * r)
        solve.append(time.perf_counter() - start)
        if not np.isfinite(correction).all():
            raise RuntimeError('Nonfinite linear correction')
    return dict(initialize_seconds=initialized, consistency_seconds=point['wall_s'],
                consistency_iterations=point['iterations'], first_jacobian_seconds=first,
                residual_median_seconds=float(np.median(residual)),
                direct_residual_median_seconds=float(np.median(raw_residual)),
                jacobian_median_seconds=float(np.median(jacobian)),
                factorization_median_seconds=float(np.median(factorization)),
                linear_solve_median_seconds=float(np.median(solve)),
                residual_max=float(np.max(abs(r))), states=system.nx, algebraics=system.nz,
                residuals=system.nr, nonzeros=j.nnz, colors=int(max(system.colors)),
                mode_signature=system.mode_signature(),
                outputs=system.read(SIGNALS),
                interpretation='Fixed discrete mode at initialization; consistency is not steady state',
                max_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
