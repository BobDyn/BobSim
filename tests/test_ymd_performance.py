"""YMD reuse and cheaper evaluation preserve physical results and diagnostics."""

import pytest

from bobsim.vehicle.vehicle_io import repo_root
from bobsim.analyses.ymd.ymd_generation import config_to_ymd_config


@pytest.mark.parametrize('resolution,points', [('quick', 21), ('standard', 31), ('fine', 61), ('custom', 7)])
def test_sampling_presets_preserve_angle_range(resolution, points):
    config = config_to_ymd_config({'generation': {'resolution': resolution, 'beta_points': 7,
        'hwa_points': 7, 'beta_min_deg': -8, 'beta_max_deg': 8}})
    assert config.beta_points == config.hwa_points == points
    assert (config.beta_min_deg, config.beta_max_deg) == (-8, 8)


def test_ymd_setup_disclosure():
    import shutil
    import subprocess
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js is needed for the setup interaction check')
    subprocess.run([node, 'app/tests/app_ymd_setup.cjs'], cwd=repo_root(), check=True)
