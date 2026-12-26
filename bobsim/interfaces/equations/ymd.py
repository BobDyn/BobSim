"""Run registered BobLib DAE slices in isolated processes with live point events."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time

from bobsim.interfaces.equations import cache


def complete(report: dict, speed: float) -> bool:
    """Only the entire physical 9 by 13 grid is reusable."""
    rows = report["cases"]
    grid = {(b, d) for b in range(-4, 5) for d in range(-30, 31, 5)}
    return (len(rows) == len(grid) and report["speed"] == speed
            and all(r["accepted"] and r["mode_valid"] and r["speed"] == speed
                    and 0 <= r["residual_max"] < 1e-6
                    and math.isfinite(r["ay"]) and math.isfinite(r["yaw_moment_Nm"]) for r in rows)
            and {(round(r["beta_deg"], 9), round(r["steering_deg"], 9)) for r in rows} == grid)


def _restore(index: Path, request: dict, target: Path) -> bool:
    """The index points to a previous completed local run in the same archive."""
    entry = cache.read_result(index, request)
    if not isinstance(entry, dict):
        return False
    run = entry.get("run")
    if not isinstance(run, str) or run in ("", ".", "..") or Path(run).name != run:
        return False
    origin = index.parent.parent / run / target.name
    if origin.parent.is_symlink() or origin.is_symlink() or not origin.is_dir():
        return False
    try:
        with TemporaryDirectory(dir=target.parent) as work:
            stage = Path(work) / target.name
            stage.mkdir()
            for path in origin.iterdir():
                if path.suffix in (".json", ".npz"):
                    if path.is_symlink() or not path.is_file():
                        return False
                    shutil.copyfile(path, stage / path.name)
            if {p.name: cache.digest(p) for p in stage.iterdir()} != entry["files"]:
                return False
            if not complete(json.loads((stage / "report.json").read_bytes()), request["speed"]):
                return False
            stage.rename(target)
    except (OSError, KeyError, ValueError, TypeError):
        return False
    return True


def runner_path(boblib: Path) -> Path:
    """Resolve the public runner or its location in older BobLib checkouts."""
    for relative in ("Tools/native/native_ymd.py", "Tests/native_ymd.py"):
        runner = boblib / relative
        if runner.is_file():
            return runner
    raise ValueError("BobLib checkout does not contain the native YMD runner")


def generate(source: dict, directory: Path, speeds: list[float], workers: int,
             cancel: threading.Event, update) -> list[dict]:
    """Stream solver events and retain diagnostics while bounding concurrency."""
    runner = runner_path(Path(source['boblib']))
    signals = directory / 'capture-signals.json'
    capture = source.get('capture')
    if capture is not None:
        signals.write_text(json.dumps(capture['signals']))
    fingerprint = source.get('fingerprint')
    if not fingerprint and 'export' in source:
        fingerprint = cache.key(cache.identity(Path(source['package']), Path(source['boblib']), 'ymd'))
    # The runner's own folder is on its path. The packaged model also imports native.dae_system.
    tools = str(Path(source['boblib']) / 'Tools')
    env = dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1',
               PYTHONPATH=os.pathsep.join(filter(None, [tools, os.getenv('PYTHONPATH')])))

    def run(speed):
        output = directory / f'v{speed:g}'
        if cancel.is_set():
            return dict(speed=speed, status='cancelled')
        started = time.monotonic()
        request = dict(fingerprint=fingerprint, speed=speed, capture=capture)
        index = directory.parent / '.ymd-cache' / cache.key(request)
        if fingerprint and not source.get('refresh') and _restore(index, request, output):
            for row in json.loads((output / 'report.json').read_bytes())['cases']:
                update(speed, dict(row, event='point', percent=100))
            return dict(speed=speed, exit_code=0, status='finished', cached=True, wall_s=time.monotonic() - started)
        command = [sys.executable, runner.as_posix(),
                   source['package'], output.as_posix(), '--speed', str(speed), '--jacobian-cache']
        if capture is not None:
            command.extend(['--capture-signals', signals.as_posix()])
        with (directory / f'v{speed:g}.log').open('w') as log:
            process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, bufsize=1)
            finished = threading.Event()
            def monitor():
                while not finished.wait(.1):
                    if cancel.is_set() or time.monotonic() - started > 300:
                        process.kill()
                        return
            watcher = threading.Thread(target=monitor, daemon=True)
            watcher.start()
            try:
                assert process.stdout is not None
                for line in process.stdout:
                    log.write(line)
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(event, dict) and 'beta_deg' in event:
                        update(speed, event)
                process.wait()
            finally:
                finished.set()
                if process.poll() is None:
                    process.kill()
                process.wait()
                if process.stdout:
                    process.stdout.close()
                watcher.join()
        if fingerprint and process.returncode == 0 and not cancel.is_set():
            report = json.loads((output / 'report.json').read_bytes())
            if not complete(report, speed):
                raise ValueError(f'Incomplete native YMD grid at {speed:g} m/s')
            files = {p.name: cache.digest(p) for p in output.iterdir() if p.suffix in ('.json', '.npz')}
            if capture is None or len(list(output.glob('b*_d*.json'))) == len(report['cases']):
                cache.save_result(index, request, dict(run=source.get("published_run", directory.name), files=files))
        return dict(speed=speed, exit_code=process.returncode, cached=False, wall_s=time.monotonic() - started,
                    status='cancelled' if cancel.is_set() else 'finished' if process.returncode == 0 else 'failed')

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run, speeds))
