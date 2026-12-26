"""Shared envelope rendering must preserve sample identity and curve gaps."""
from pathlib import Path
import shutil
import subprocess

import pytest


def test_envelope_plot_contract():
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js is required for envelope renderer checks')
    subprocess.run([node, str(Path(__file__).parents[1] / "app/tests" / 'app_envelope_plot.cjs')], check=True)
