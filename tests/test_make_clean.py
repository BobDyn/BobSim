"""make clean against what .gitignore says is generated.

Each test copies the makefile into a temp folder, fills the generated folders,
runs make clean on the host (RUN=) and checks what is left.
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    sys.platform == 'win32' or shutil.which('make') is None or shutil.which('bash') is None,
    reason='make clean runs bash',
)

# Ignored folders that BobSim does not generate, so make clean keeps them.
NOT_GENERATED = {'.venv', 'venv', 'env', 'ENV', '.idea', '.vscode', '.claude', '.gemini'}
# Ignored folder names with no fixed place. make clean removes these at any depth.
ANY_DEPTH = {'__pycache__', '.ipynb_checkpoints', '*.egg-info', 'Build'}


def make(workspace: Path, *args: str) -> str:
    result = subprocess.run(
        ['make', '--no-print-directory', *args, 'RUN='],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def generated(workspace: Path) -> set[str]:
    return set(make(workspace, '--eval', 'print-generated: ; @echo $(GENERATED)', 'print-generated').split())


def fill(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    marker = path / 'generated.txt'
    marker.write_text('x', encoding='utf-8')
    return marker


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    shutil.copy(ROOT / 'Makefile', tmp_path / 'Makefile')
    return tmp_path


def test_every_ignored_folder_is_generated_or_kept(workspace: Path) -> None:
    listed = generated(workspace)
    missing = []
    for raw in (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line.endswith(('/', '/**')) or line.startswith(('#', '!')):
            continue
        entry = line.removesuffix('/**').strip('/')
        if entry in NOT_GENERATED or entry in ANY_DEPTH or entry == 'app/user_data':
            continue
        if entry not in listed:
            missing.append(entry)
    assert not missing, f'.gitignore names generated folders that make clean misses: {missing}'


def test_clean_removes_everything_generated(workspace: Path) -> None:
    markers = [fill(workspace / rel) for rel in generated(workspace)]
    markers += [fill(workspace / 'pkg/sub' / name) for name in ('__pycache__', '.ipynb_checkpoints', 'x.egg-info')]

    make(workspace, 'clean')

    left = sorted(str(m.relative_to(workspace)) for m in markers if m.exists())
    assert not left, f'make clean left {left}'


def test_clean_keeps_what_it_cannot_make_again(workspace: Path) -> None:
    kept = [fill(workspace / name) for name in NOT_GENERATED]
    # The app's saved vehicles, presets, settings, workspaces and results.
    kept += [
        fill(workspace / 'app/user_data' / rel)
        for rel in (
            'config/vehicles', 'config/simulations', 'config/active', 'config/app',
            'config/defaults', 'workspaces/vehicles', 'results/saved',
        )
    ]
    # BobLib's own clean owns its caches.
    kept.append(fill(workspace / 'external/BobLib/__pycache__'))
    gitkeep = workspace / 'bobsim/optimization/results/.gitkeep'
    fill(gitkeep.parent)
    gitkeep.write_text('', encoding='utf-8')
    kept.append(gitkeep)

    make(workspace, 'clean')

    left = [m for m in kept if m.exists()]
    assert left == kept
