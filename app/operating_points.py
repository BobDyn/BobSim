"""Registered native operating-point studies and their captured vehicle states."""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
import threading
import time
from uuid import uuid4

import numpy as np
import yaml

from app import storage
from common.vehicle_io import repo_root
from simulations.envelope.native.ymd import generate
from visualization.operating_point import capture_contract, scene_config

_LOCK = threading.RLock()
_LIVE: dict = {}
_POOL = ThreadPoolExecutor(max_workers=1)


def root() -> Path:
    """Return the app-owned operating-point archive."""
    return repo_root() / storage.USER_RESULTS_ROOT / 'operating-points'


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, allow_nan=False))
    temporary.replace(path)


def _path(identity: str) -> Path:
    if not re.fullmatch(r'[a-f0-9]{32}', identity):
        raise ValueError('Invalid operating-point identifier')
    return root() / identity


def register(package: Path, boblib: Path, label: str) -> dict:
    """Register trusted local code and its compiled calibration through the CLI."""
    package, boblib = package.resolve(), boblib.resolve()
    if not (boblib / 'Tests/native_ymd.py').is_file():
        raise ValueError('BobLib checkout does not contain the native YMD runner')
    export = json.loads((package / 'system.json').read_text())
    capture = capture_contract(package)
    source = dict(id=uuid4().hex, label=label, package=package.as_posix(), boblib=boblib.as_posix(),
                  export=export, capture=capture,
                  wrapper_sha256=hashlib.sha256((package / '_build/System.mo').read_bytes()).hexdigest())
    _write(root() / 'sources' / f"{source['id']}.json", source)
    return source


def catalog() -> dict:
    """List registered calibrations and retained runs without exposing code paths."""
    sources = [json.loads(p.read_text()) for p in sorted((root() / 'sources').glob('*.json'))]
    runs = []
    from app.study_runs import native_description, unique_names
    for path in sorted(root().glob('*/run.json')):
        item = json.loads(path.read_text())
        runs.append({**{k: item[k] for k in ('id', 'label', 'created', 'speeds')},
                     **native_description(item)})
    return dict(sources=[dict(id=s['id'], label=s['label'], model=s['export']['model'],
                              wrapper_sha256=s['wrapper_sha256']) for s in sources],
                runs=sorted(unique_names(sorted(runs, key=lambda r: r['created'])),
                            key=lambda r: r['created'], reverse=True))


def _snapshot(item: dict) -> dict:
    return {k: v for k, v in item.items() if k != 'cancel'}


def validate_settings(speeds: list | None, workers: int) -> tuple[list[float], int]:
    """Validate sweep settings before saving or starting a study analysis."""
    if not isinstance(speeds, list) or not 1 <= len(speeds) <= 16:
        raise ValueError('Choose 1–16 speeds')
    speeds = [float(v) for v in speeds]
    if any(not math.isfinite(v) or not 0 < v <= 100 for v in speeds) or len(set(speeds)) != len(speeds):
        raise ValueError('Speeds must be distinct finite values between 0 and 100 m/s')
    if type(workers) is not int or workers not in (1, 2, 3, 4):
        raise ValueError('Choose 1–4 workers')
    return speeds, workers


def start(source_id: str, speeds: list, workers: int = 2, study_id: str | None = None) -> dict:
    """Start a bounded sweep of the registered compiled vehicle, not active Setup."""
    if study_id is not None:
        from app import studies
        studies.request(dict(action="get", id=study_id))
    _path(source_id)
    speeds, workers = validate_settings(speeds, workers)
    source = json.loads((root() / 'sources' / f'{source_id}.json').read_text())
    package = Path(source['package'])
    if (json.loads((package / 'system.json').read_text()) != source['export']
            or hashlib.sha256((package / '_build/System.mo').read_bytes()).hexdigest() != source['wrapper_sha256']):
        raise ValueError('The registered export changed; register the new compiled calibration')
    identity = uuid4().hex
    item = dict(id=identity, label=source['label'], source_id=source_id, export=source['export'],
                wrapper_sha256=source['wrapper_sha256'], capture=source['capture'],
                created=time.time(), speeds=speeds, workers=workers, status='running', cells={},
                progress_basis='Residual convergence; retries can decrease progress. 100% requires acceptance.',
                validation='Local transient validation has not been run for this batch.', cancel=threading.Event())
    with _LOCK:
        if any(r['status'] == 'running' for r in _LIVE.values()):
            raise ValueError('An operating-point sweep is already running')
        directory = _path(identity)
        directory.mkdir(parents=True)
        _LIVE[identity] = item
        _write(directory / 'run.json', _snapshot(item))

    def update(speed, event):
        key = f"{speed:g}/{event['beta_deg']:g}/{event['steering_deg']:g}"
        with _LOCK:
            old = item['cells'].get(key, {})
            if old.get('accepted') and not event.get('accepted'):
                return
            clean = {k: v for k, v in event.items()
                     if k in {'event', 'beta_deg', 'steering_deg', 'percent', 'accepted', 'error',
                              'residual_max', 'ay', 'yaw_moment_Nm', 'locked'}
                     and not (isinstance(v, float) and not math.isfinite(v))}
            item['cells'][key] = dict(old, **clean, speed=speed)

    def work():
        tick = time.monotonic()
        try:
            slices = generate(source, directory, speeds, workers, item['cancel'], update)
            with _LOCK:
                item['slices'] = slices
                item['status'] = ('cancelled' if item['cancel'].is_set() else
                                  'complete' if all(s['status'] == 'finished' for s in slices) else 'failed')
        except Exception as exc:
            with _LOCK:
                item.update(status='failed', error=str(exc))
        finally:
            with _LOCK:
                item['wall_s'] = time.monotonic() - tick
                item['cells'] = status(identity)['cells']
                _write(directory / 'run.json', _snapshot(item))
                from app.study_metrics import native
                from common.results.assemble import assemble
                metrics = native(_snapshot(item), directory)
                _write(directory / 'study-metrics.json', metrics)
                pages = [dict(id=f'ymd_v{v:g}', title=f'Yaw moment · {v:g} m/s') for v in item['speeds']]
                _write(directory / 'study-results.json', assemble(metrics, pages))
    try:
        if study_id is not None:
            studies.request(dict(action="attach-operating-run", id=study_id, run_id=identity))
        _POOL.submit(work)
    except Exception as exc:
        with _LOCK:
            item.update(status='failed', error=str(exc))
            _write(directory / 'run.json', _snapshot(item))
        raise
    return dict(id=identity)


def status(identity: str) -> dict:
    """Return live or archived cell states, retaining interrupted work honestly."""
    directory = _path(identity)
    with _LOCK:
        item = (dict(_snapshot(_LIVE[identity])) if identity in _LIVE
                else json.loads((directory / 'run.json').read_text()))
        item['cells'] = dict(item['cells'])
        if identity not in _LIVE and item['status'] == 'running':
            item['status'] = 'interrupted'
    if item['status'] == 'interrupted':
        # Recover files not yet recorded in the last durable job snapshot.
        for speed in item['speeds']:
            for path in (directory / f'v{speed:g}').glob('b*_d*.json'):
                row = json.loads(path.read_text())['row']
                key = f"{speed:g}/{row['beta_deg']:g}/{row['steering_deg']:g}"
                item['cells'][key] = dict(row, percent=100)
    # Older archives recorded only completion events. Recover plot coordinates
    # from their compact slice reports, never by interpolating new points.
    for speed in item['speeds']:
        report = directory / f'v{speed:g}' / 'report.json'
        if not report.exists():
            continue
        try:
            rows = json.loads(report.read_text())['cases']
        except json.JSONDecodeError:
            continue  # A live runner may be replacing its report.
        for row in rows:
            key = f"{speed:g}/{row['beta_deg']:g}/{row['steering_deg']:g}"
            cell = item['cells'].get(key)
            if cell and cell.get('accepted') and row.get('accepted'):
                item['cells'][key] = dict(cell, **{k: row[k] for k in ('ay', 'yaw_moment_Nm')
                                                  if isinstance(row.get(k), (int, float))
                                                  and math.isfinite(row[k])})
    item.pop('capture', None)
    return item


def cancel(identity: str) -> dict:
    """Cancel the batch and reap its native child processes."""
    _path(identity)
    with _LOCK:
        if identity in _LIVE:
            _LIVE[identity]['cancel'].set()
    return dict(id=identity)


def point(identity: str, speed: float, beta: float, steering: float) -> dict:
    """Load one accepted state and its exact captured geometry for BobVis."""
    item = status(identity)
    if speed not in item['speeds'] or beta not in range(-4, 5) or steering not in range(-30, 31, 5):
        raise ValueError('Point is outside the requested grid')
    path = _path(identity) / f'v{speed:g}' / f'b{beta:g}_d{steering:g}.json'
    payload = json.loads(path.read_text())
    if not payload['row']['accepted']:
        raise ValueError('Point did not pass acceptance checks')
    contract = json.loads((_path(identity) / 'run.json').read_text())['capture']
    from app.visual import scene_payload
    with tempfile.TemporaryDirectory(prefix='bobsim-point-') as temp:
        directory = Path(temp)
        config = directory / 'scene.yml'
        data = directory / 'scene.npz'
        config.write_text(yaml.safe_dump(scene_config(contract, payload['signals'])))
        np.savez(data, time=[0.0], **{k: [v] for k, v in payload['signals'].items()})  # type: ignore[arg-type]
        scene = scene_payload(config, data)
    payload['scene'] = dict(header=scene.header, buffer=base64.b64encode(scene.buffer).decode())
    payload['missing_geometry'] = contract['missing']
    payload['export'] = item['export']
    payload['wrapper_sha256'] = item['wrapper_sha256']
    return payload


def main():
    """Register a local native model for the app's operating-point view."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--boblib', type=Path, required=True)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    print(register(args.package, args.boblib, args.label)['id'])


if __name__ == '__main__':
    main()
