"""Verify neutral sprung-load support with fresh native axle fixture reactions.

The gravity-free KnC rigs isolate suspension support. This is a zero-speed,
zero-aero spring-preload calibration, not a full-vehicle gravity/dynamic trim.
"""
from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
import csv
import math
from pathlib import Path
from typing import Callable

import numpy as np

from bobsim.interfaces.native import runs as native_runs
from bobsim.build import native_artifacts
from bobsim.studies.compute_budget import worker_budget
from bobsim.analyses.four_post.four_post_eval_sim import _sprung_corner_loads


def solve(targets: tuple[float, float], initial: float, evaluate: Callable) -> tuple[float, dict, list]:
    """Find one shared axle free length and verify both corner reactions."""
    target = float(np.mean(targets))
    limits = np.maximum(2.0, np.abs(targets) * .005)
    if not all(math.isfinite(t) and t > 0 for t in targets):
        raise ValueError("Neutral spring setup requires positive supported corner loads")
    if abs(targets[0] - targets[1]) > 2 * float(min(limits)):
        raise ValueError("This lateral weight distribution requires independent corner preload; "
                         "the binary has only one spring free length per axle")
    length, previous = initial, None
    history = []
    for _ in range(10):
        if not math.isfinite(length) or not 0 < length < 2:
            raise ValueError("Neutral spring setup requires an invalid effective free length")
        observation = evaluate(length)
        measured = np.asarray(observation['reactions_n'], dtype=float)
        if measured.shape != (2,) or not np.isfinite(measured).all():
            raise ValueError("Neutral fixture returned invalid corner reactions")
        error = float(np.mean(measured)) - target
        history.append({'effective_free_length_m': length, **observation})
        if np.all(np.abs(measured - targets) <= limits):
            return length, {**observation, 'target_reactions_n': list(targets),
                            'residuals_n': (measured - targets).tolist(),
                            'tolerances_n': limits.tolist()}, history
        if previous is None:
            candidate = length + .001
        else:
            old_length, old_error = previous
            slope = (error - old_error) / (length - old_length)
            if not math.isfinite(slope) or slope <= 1e-6:
                raise ValueError("Spring preload did not produce a positive measured support response")
            # Bound each correction so nonlinear springs cannot take a wild secant step.
            candidate = length - float(np.clip(error / slope, -.05, .05))
            if abs(candidate - length) < 1e-10:
                raise ValueError("One shared axle preload cannot balance both corners")
        previous = length, error
        length = candidate
    raise ValueError("Neutral spring setup did not converge after ten measured evaluations")


def calibrate(vehicle: dict, root: Path) -> tuple[dict, dict]:
    """Derive isolated runtime free lengths, retaining saved inputs and measured evidence."""
    effective = copy.deepcopy(vehicle)
    targets = _sprung_corner_loads(vehicle)
    record: dict = {'method': 'native-neutral-sprung-support-v1',
              'scope': 'Zero-speed sprung-load support at the neutral axle fixture pose; '
                       'not a full-vehicle gravity or aerodynamic equilibrium trim.',
              'axles': {}}
    for side in ('front', 'rear'):
        kind = 'knc-' + side
        selection = native_artifacts.architecture(vehicle)
        if not native_artifacts.artifact_dir(selection, kind).is_dir():
            native_artifacts.build(selection, kind)
    def balance(side):
        local_vehicle = copy.deepcopy(vehicle)
        kind = 'knc-' + side
        shock = local_vehicle[side]['actuation']['shock']
        saved_length = float(shock['free_length_m'])
        def evaluate(length):
            shock['free_length_m'] = length
            run = native_runs.run(local_vehicle, kind, neutral_setup=True)
            with (root / run['csv']).open() as stream:
                rows = [row for row in csv.DictReader(stream) if .4 <= float(row['time']) <= .8]
            if not rows:
                raise ValueError('Neutral fixture returned no settled samples')
            def mean(signal):
                return float(np.mean([float(row['knc.' + signal]) for row in rows]))
            if any(abs(mean(key)) > 1e-8 for key in ('heave', 'roll', 'fx', 'fy')):
                raise ValueError('Spring setup fixture was not at unloaded neutral pose')
            for wheel in ('left', 'right'):
                values = [float(row['knc.' + wheel + 'Fz']) for row in rows]
                if max(values) - min(values) > max(.5, abs(float(np.mean(values))) * .001):
                    raise ValueError('Neutral fixture reactions have not settled')
            samples = [{key: float(row[key]) for key in ('time', 'knc.heave', 'knc.roll', 'knc.fx', 'knc.fy',
                       'knc.leftFz', 'knc.rightFz', 'knc.leftSpringLength', 'knc.rightSpringLength')} for row in rows]
            return {'neutral_samples': samples,
                    'reactions_n': [mean(wheel + 'Fz') for wheel in ('left', 'right')],
                    'installed_lengths_m': [mean(wheel + 'SpringLength') for wheel in ('left', 'right')],
                    'native_run': run}
        print(f'Balancing {side} springs at neutral pose…', flush=True)
        length, verification, history = solve(targets[side], saved_length, evaluate)
        shock['free_length_m'] = length
        evidence = {'saved_free_length_m': saved_length, 'effective_free_length_m': length,
                                 **verification, 'evaluations': history}
        print(f'{side.title()} effective free length: {length:.7f} m; '
              f'corner residuals: {verification["residuals_n"]} N', flush=True)
        return side, length, evidence
    count = worker_budget(2, memory_per_worker=512 * 1024**2)['workers']
    with ThreadPoolExecutor(max_workers=count) as pool:
        for side, length, evidence in pool.map(balance, ('front', 'rear')):
            effective[side]['actuation']['shock']['free_length_m'] = length
            record['axles'][side] = evidence
    return effective, record
