"""Theme changes retain one palette across startup and asynchronous previews."""

from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(shutil.which('node') is None, reason='Theme checks require Node.js')
def test_theme_lifecycle():
    """Exercise saved preferences, canvas redraws and late preview responses."""
    subprocess.run(['node', 'app/tests/app_theme.cjs'],
                   cwd=Path(__file__).resolve().parents[1], check=True)
