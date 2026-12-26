"""Result discovery must preserve the conditions and identities of observations."""
import shutil
import subprocess

import pytest

from bobsim.results.assemble import view_definition
from bobsim.vehicle.vehicle_io import repo_root


def test_browser_result_selection():
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js is not installed')
    subprocess.run([node, 'app/tests/app_result_catalog.cjs'], cwd=repo_root(), check=True)


@pytest.mark.parametrize('workflow,page,group,dimensions,description', [
    ('four-post', 'motion_ratio', 'Motion ratios', ['heave'], 'Spring actuation'),
    ('four-post', 'lltd_roll', 'Load transfer', ['roll'], 'cornering-equilibrium'),
    ('four-post', 'camber_roll', 'Kinematics', ['roll'], 'each wheel'),
    ('transient', 'freq_response_gain', 'Frequency response', ['frequency'], 'amplitude'),
    ('ggv', 'ggv_envelope', 'Acceleration envelope', ['lateral_acceleration', 'speed'], 'interpolate'),
    ('ymd', 'ymd_v10', 'Yaw balance', ['steering', 'sideslip'], 'off-trim'),
    ('lap-qss', 'qss_ay_mps2', 'Acceleration', ['path_station'], 'path axes'),
    ('lap-transient', 'transient_ay_mps2', 'Acceleration', ['path_station'], 'body axes'),
    ('unknown', 'custom', 'Other outputs', ['abscissa'], 'archived procedure'),
])
def test_view_meaning_is_independent_of_layout(workflow, page, group, dimensions, description):
    view = view_definition(workflow, dict(id=page, title='Custom plot title'))
    assert view['presentation'] == dict(label='Custom plot title', group=group)
    assert view['definition']['dimensions'] == dimensions
    assert description in view['definition']['description']
    assert view['source']['page'] == page
