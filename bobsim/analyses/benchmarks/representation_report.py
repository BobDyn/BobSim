"""Numerical agreement and timing summaries for representation experiments."""
from __future__ import annotations

import json
from pathlib import Path
import statistics

import numpy as np

# Numerical agreement gates inherited from the standalone BobLib verifier.
# These are comparison tolerances, not physical validation or solver error bounds.
LIMITS = {'handwheelAngle': 1e-4, 'accX': .01, 'accY': .01, 'Fz_FL': .5, 'Fz_FR': .5, 'Fz_RL': .5, 'Fz_RR': .5,
          'velX': 1e-4, 'velY': 1e-4, 'yawVel': 1e-4, 'roll': 1e-4,
          'steeringAngleCommand': 1e-12, 'acceleratorPedalCommand': 1e-12, 'brakePedalCommand': 1e-12}


def phase_tables(records: list[dict]) -> list[str]:
    """Summarize successful runs without adding overlapping solver timers."""
    lines = ['', '## Runtime phases', '',
             'Native values below are medians across completed runs. The nonlinear block and '
             'its Jacobian timer are nested within the logged total; do not add these columns.', '',
             '| Case | Executable wall (s) | Logged total (s) | Largest block (s) | Its Jacobians (s) |',
             '|---|---:|---:|---:|---:|']
    groups: dict[tuple[str, str], list[dict]] = {}
    for record in records:
        if record['measurement']['status'] == 'passed':
            groups.setdefault((record['task']['case'], record['task']['kind']), []).append(record['measurement'])
    for (case, kind), entries in sorted(groups.items()):
        if kind not in ('native_dassl', 'native_cvode'):
            continue
        totals = [e['solver_statistics']['timings']['total'] for e in entries]
        blocks = [e['solver_statistics']['nonlinear_systems'][0]['metrics'] for e in entries]
        values = [statistics.median([e['execution_seconds'] for e in entries]), statistics.median(totals),
                  statistics.median([b['total time'] for b in blocks]),
                  statistics.median([b['time of jacobian evaluations'] for b in blocks])]
        lines.append(f'| {case} | ' + ' | '.join(f'{v:.3f}' for v in values) + ' |')
    lines += ['', 'Executable wall includes native startup; fresh-worker wall in the first table '
              'also includes Python startup, input preparation and result serialization.', '',
              '| Case | FMU metadata (s) | Extraction (s) | Instantiation (s) | '
              'Initialization (s) | doStep (s) | Output reads (s) |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for (case, kind), entries in sorted(groups.items()):
        if kind != 'fmu_cs':
            continue
        keys = ('metadata_seconds', 'extraction_seconds', 'instantiate_seconds', 'initialize_seconds',
                'do_step_seconds', 'output_read_seconds')
        values = [statistics.median([e[key] for e in entries]) for key in keys]
        lines.append(f'| {case} | ' + ' | '.join(f'{v:.3f}' for v in values) + ' |')
    lines += ['', 'FMU doStep includes compiled equation evaluation, algebraic solves and integration; '
              'this measurement does not separate those internal costs.', '']
    return lines


def compare(reference: Path, actual: Path, *, duration: float, interval: float) -> dict:
    """Compare the complete common grid; reject missing horizons and nonfinite data."""
    arrays = []
    names = None
    grid = np.linspace(0., duration, round(duration / interval) + 1)
    for path in (reference, actual):
        with np.load(path) as data:
            times, values, labels = data['time'], data['values'], data['names'].tolist()
        if names is not None and labels != names:
            return dict(passed=False, reason='Different output signals/order')
        names = labels
        if (len(times) < 2 or not np.isfinite(times).all() or not np.isfinite(values).all()
                or np.any(np.diff(times) < 0) or abs(times[0]) > 1e-10 or abs(times[-1] - duration) > 1e-9):
            return dict(passed=False, reason='Invalid or incomplete trajectory')
        # Last sample at a duplicate time is the post-event value.
        keep = np.r_[np.diff(times) > 0, True]
        arrays.append(np.column_stack([np.interp(grid, times[keep], values[keep, i])
                                       for i in range(len(names))]))
    assert names is not None
    delta = arrays[1] - arrays[0]
    errors = {name: dict(max_abs=float(np.max(abs(delta[:, i]))),
                         rms=float(np.sqrt(np.mean(delta[:, i] ** 2))),
                         absolute_limit=LIMITS[name], passed=bool(np.max(abs(delta[:, i])) <= LIMITS[name]))
              for i, name in enumerate(names)}
    return dict(passed=all(e['passed'] for e in errors.values()), samples=len(grid), signals=errors)


def report(directory: Path) -> dict:
    """Write timing data and numerical gates without ranking failed comparisons."""
    records = json.loads((directory / 'measurements.json').read_text())
    native_kind = next(r['task']['kind'] for r in records
                       if r['task']['kind'] in ('native_dassl', 'native_cvode'))
    reference_label = 'Native ' + native_kind.removeprefix('native_').upper()
    references: dict[str, dict] = {}
    for record in records:
        if record['task']['kind'] == native_kind and record['measurement']['status'] == 'passed':
            references.setdefault(record['task']['case'], record)
    groups: dict[tuple[str, str], list] = {}
    for record in records:
        task, measurement = record['task'], record['measurement']
        if task['kind'].endswith('equations'):
            continue
        if measurement['status'] == 'passed':
            if task['case'] in references:
                reference = Path(references[task['case']]['directory']) / 'trajectory.npz'
                measurement['agreement'] = compare(reference, Path(record['directory']) / 'trajectory.npz',
                                                    duration=task['duration'], interval=task['interval'])
            else:
                measurement['agreement'] = dict(passed=False, reason='Native reference unavailable')
        groups.setdefault((task['case'], task['kind']), []).append(record)
    cross_runtime_agreement = {}
    for case in {r['task']['case'] for r in records}:
        peers = [r for r in records if r['task']['case'] == case
                 and r['task']['kind'] in (native_kind, 'fmu_cs')]
        cross_runtime_agreement[case] = (
            {r['task']['kind'] for r in peers} == {native_kind, 'fmu_cs'} and all(
                r['measurement']['status'] == 'passed' and r['measurement']['agreement']['passed'] for r in peers))
    rows = []
    for (case, kind), entries in sorted(groups.items()):
        complete = [e for e in entries if e['measurement']['status'] == 'passed']
        values = [e['measurement']['process_seconds'] for e in complete]
        row = dict(case=case, kind=kind, completed=len(complete), attempted=len(entries),
                   numerical_agreement=len(complete) == len(entries) and all(
                       e['measurement']['agreement']['passed'] for e in complete),
                   cross_runtime_agreement=cross_runtime_agreement[case])
        if values:
            row.update(process_median_seconds=statistics.median(values),
                       process_min_seconds=min(values), process_max_seconds=max(values))
        rows.append(row)
    initial_checks = []
    for record in records:
        if record['task']['kind'] != 'dae_equations' or record['measurement']['status'] != 'passed':
            continue
        initial_reference = references.get(record['task']['case'])
        if initial_reference is None:
            continue
        with np.load(Path(initial_reference['directory']) / 'trajectory.npz') as trajectory:
            errors = {str(name): abs(float(trajectory['values'][0, i]) - record['measurement']['outputs'][name])
                      for i, name in enumerate(trajectory['names'])}
        initial_checks.append(dict(case=record['task']['case'], absolute_errors=errors,
                                   passed=all(error <= LIMITS[name] for name, error in errors.items())))
    result = dict(schema='bobsim.representation-profile.v1', summary=rows, records=records,
                  dae_initial_output_agreement=initial_checks,
                  cross_runtime_agreement=cross_runtime_agreement,
                  comparison=reference_label + ' reference; complete common output grid; no physical certification')
    diagnostics_path = directory / 'diagnostics.json'
    diagnostics = json.loads(diagnostics_path.read_text()) if diagnostics_path.exists() else None
    if diagnostics:
        result['diagnostics'] = diagnostics
    (directory / 'summary.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    lines = ['# Representation benchmark', '',
             'Fresh processes, one worker, one BLAS thread; compilation is excluded. '
             'See protocol.json for the exact source, inputs and sampling conditions.', '',
             '| Case | Runtime | Completed / scheduled | Median wall (s) | Range (s) | Cross-runtime agreement |',
             '|---|---|---:|---:|---:|---|']
    for row in rows:
        median = f"{row['process_median_seconds']:.3f}" if 'process_median_seconds' in row else '—'
        span = (f"{row['process_min_seconds']:.3f}–{row['process_max_seconds']:.3f}"
                if 'process_min_seconds' in row else '—')
        accepted = row['numerical_agreement'] and row['cross_runtime_agreement']
        lines.append(f"| {row['case']} | {row['kind']} | {row['completed']}/{row['attempted']} | "
                     f"{median} | {span} | {'Pass' if accepted else 'Not established'} |")
    lines += ['', 'Timings with failed agreement are diagnostics, not equivalent-result speedups. '
              'The DAE IDA run uses the executable generated alongside the exported residuals, '
              'not a Python transient integrator. Equation microbenchmarks and phase breakdowns '
              'are in summary.json. No result establishes agreement with a physical vehicle.', '']
    lines += ['Scheduled counts include skipped repeats after the first failure. '
              'Process wall time includes worker startup, input preparation and serialization. '
              'Native execution and FMU setup/stepping/output phases are retained separately in summary.json.', '']
    lines += ['Cross-runtime agreement requires all scheduled native and FMU trajectories to complete '
              'and agree. The native reference defines the comparison, not physical truth; agreeing '
              'with its own repeats does not independently validate it.', '']
    policies = sorted({r['task'].get('nonlinear_solver', 'implicit runtime default') for r in records
                       if r['task']['kind'] == native_kind})
    lines += [reference_label + ' nonlinear-solver selection: ' + ', '.join(f'`{p}`' for p in policies) + '.', '']
    lines += phase_tables(records)
    for record in records:
        if record['task']['kind'] != 'dae_equations' or record['measurement']['status'] != 'passed':
            continue
        measured = record['measurement']
        lines += ['## DAE equation profile', '',
                  f"{measured['states']} states, {measured['algebraics']} algebraic unknowns, "
                  f"{measured['nonzeros']} Jacobian nonzeros and {measured['colors']} colors.", '',
                  '| Operation | Median (ms) |', '|---|---:|']
        for label, key in [('Residual through Python API', 'residual_median_seconds'),
                           ('Direct bridge residual', 'direct_residual_median_seconds'),
                           ('Colored sparse Jacobian', 'jacobian_median_seconds'),
                           ('Sparse factorization', 'factorization_median_seconds'),
                           ('Solve using that factorization', 'linear_solve_median_seconds')]:
            lines.append(f"| {label} | {measured[key] * 1000:.3f} |")
        lines += ['', 'This is the consistency matrix [F_xdot, F_z] at fixed initial states and '
                  'discrete mode. It does not measure an entire integration or steady-state solve. '
                  'The FMU ME derivative microbenchmark performs different work and is not a direct '
                  'speed ratio against a DAE residual.', '']
    if diagnostics:
        lines += ['## Steering solver diagnostic', '',
                  f"The extended native DASSL run timed out after {diagnostics['native_steer_timeout_seconds']} s, "
                  f"with its last complete saved sample at {diagnostics['native_steer_last_saved_time']} "
                  "simulated seconds.",
                  '', f"The same executable with `-nls=kinsol` completed in "
                  f"{diagnostics['kinsol_native_execution_seconds']:.3f} s (executable wall time). "
                  f"Full-trajectory agreement with all {diagnostics['kinsol_complete_comparisons']} FMU steering runs: "
                  f"{'passed' if diagnostics['kinsol_fmu_full_trajectory_agreement'] else 'failed'}.", '',
                  'KINSOL diagnostics identify repeated failures of system 14970, whose tearing variable is '
                  '`chassis.rrAxleDW.leftBellcrank.revolute.phi`. The expensive 37-variable block 20836 '
                  'represents 1,430 coupled equations. Exact variables, commands, comparisons and timing '
                  'counters are retained in diagnostics.json and its referenced artifacts. '
                  'These observations locate numerical work; they do not by themselves establish a physical defect. '
                  'This single diagnostic does not change the production solver default.', '']
    (directory / 'report.md').write_text('\n'.join(lines))
    return result
