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
        ['make', '--no-print-directory', '-n', *args],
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
    assert 'sh /workspace/app/ui/build-container.sh' in out
    assert '--user ' in out, 'the container must write as your user'
    # The host's node_modules can hold packages for another platform.
    assert 'npm --prefix app/ui' not in out
    script = (ROOT / 'app/ui/build-container.sh').read_text()
    assert 'tar -C /workspace/app/ui ' in script
    assert '--exclude=./node_modules' in script
    assert '--outDir /workspace/app/ui/static/dist' in script


def test_windows_host_passes_one_command_without_shell_pipeline() -> None:
    out = dry_run('frontend-build', 'OS=Windows_NT', 'RUN=compose-run')
    assert len(out.splitlines()) == 1
    assert out.strip().endswith('sh /workspace/app/ui/build-container.sh')
    assert '|' not in out and "'" not in out
    assert '--user ' not in out


def test_app_builds_the_frontend_in_docker_mode() -> None:
    out = dry_run('app', 'RUN=compose-run')

    assert 'docker run --rm' in out
    assert 'npm --prefix app/ui' not in out


def test_host_mode_uses_host_npm() -> None:
    out = dry_run('frontend-build', 'RUN=')

    assert 'npm --prefix app/ui run build' in out
    assert 'docker run' not in out


def test_frontend_tests_use_host_npm() -> None:
    out = dry_run('frontend-test', 'RUN=compose-run')

    assert 'npm --prefix app/ui test' in out
    assert 'docker run' not in out


def test_clean_checkout_prepares_desktop_assets_before_pytest(tmp_path: Path) -> None:
    shutil.copyfile(ROOT / 'Makefile', tmp_path / 'Makefile')
    dist = tmp_path / 'app/ui/static/dist'
    dist.mkdir(parents=True)

    def plan() -> str:
        return dry_run('-C', str(tmp_path), 'test', 'RUN=compose-run')

    command = plan()
    assert command.index('build-container.sh') < command.index('-m pytest')
    (dist / 'study.js').touch()
    assert 'build-container.sh' in plan()
    (dist / 'study.css').touch()
    assert 'build-container.sh' not in plan()
