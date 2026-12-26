"""Paused scene rendering resumes for every visible change."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(shutil.which('node') is None, reason='Viewer checks require Node.js')
def test_viewer_redraw_lifecycle():
    """Verify idle frames, visual invalidation and continuous playback."""
    subprocess.run(['node', 'app/tests/visual_rendering.cjs'],
                   cwd=Path(__file__).resolve().parents[1], check=True)
