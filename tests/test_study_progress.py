"""Progress summaries distinguish finished execution from accepted results."""
from pathlib import Path
import shutil
import subprocess

import pytest


def test_progress_status_contract():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js is unavailable')
    subprocess.run([node, str(Path(__file__).with_suffix('.cjs').with_name('study_progress.cjs'))], check=True)
