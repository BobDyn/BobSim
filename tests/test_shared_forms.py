"""Shared UI contracts must preserve scientific inputs across setup screens."""
from pathlib import Path
import shutil
import subprocess

import pytest


def test_shared_form_contracts():
    """Exercise reusable controls and native analysis schemas without a server."""
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js is required for frontend contract checks')
    subprocess.run([node, str(Path(__file__).parents[1] / "app/tests" / 'app_shared_forms.cjs')], check=True)
