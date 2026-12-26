"""Run registered BobLib DAE slices in isolated processes with live point events."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time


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
    signals.write_text(json.dumps(source['capture']['signals']))
    env = dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')

    def run(speed):
        output = directory / f'v{speed:g}'
        if cancel.is_set():
            return dict(speed=speed, status='cancelled')
        command = [sys.executable, runner.as_posix(),
                   source['package'], output.as_posix(), '--speed', str(speed), '--jacobian-cache',
                   '--capture-signals', signals.as_posix()]
        started = time.monotonic()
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
        return dict(speed=speed, exit_code=process.returncode, wall_s=time.monotonic() - started,
                    status='cancelled' if cancel.is_set() else 'finished' if process.returncode == 0 else 'failed')

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run, speeds))
