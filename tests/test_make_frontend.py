"""Which npm the frontend targets use: the Node container or the host's."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    sys.platform == 'win32' or shutil.which('make') is None,
    reason='make -n with the POSIX branch of the makefile',
)


def dry_run(*args: str) -> str:
    result = subprocess.run(
        ['make', '--no-print-directory', '-n', *args, 'FRONTEND_OWNER=1000:1000'],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_docker_mode_builds_in_the_node_container() -> None:
    # A set RUN is the Docker mode that make app uses by default.
    out = dry_run('frontend-build', 'RUN=compose-run')

    assert 'docker run --rm' in out
    assert '@sha256:' in out, 'the Node image must be pinned by digest'
    assert '--outDir /workspace/app/static/dist' in out
    assert 'chown -R 1000:1000 /workspace/app/static/dist' in out
    # The host's node_modules can hold packages for another platform.
    assert 'npm --prefix frontend' not in out
    assert '--exclude=./node_modules' in out


def test_app_builds_the_frontend_in_docker_mode() -> None:
    out = dry_run('app', 'RUN=compose-run')

    assert 'docker run --rm' in out
    assert 'npm --prefix frontend' not in out


@pytest.mark.parametrize('override', ['RUN=', 'FRONTEND_DOCKER='])
def test_host_mode_uses_host_npm(override: str) -> None:
    out = dry_run('frontend-build', 'RUN=compose-run', override)

    assert 'npm --prefix frontend run build' in out
    assert 'docker run' not in out


def test_frontend_tests_use_host_npm() -> None:
    out = dry_run('frontend-test', 'RUN=compose-run')

    assert 'npm --prefix frontend test' in out
    assert 'docker run' not in out
