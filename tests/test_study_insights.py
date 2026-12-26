"""Sensitivity axes must describe the run's inputs and retain confounders."""
import copy
from pathlib import Path
import shutil
import subprocess

import pytest

from app.server.study_insights import parameter_comparison


def test_archived_axes_keep_categorical_changes_and_ignore_variant_names():
    base = {'vehicle': {'name': 'Original'}, 'front': {'rate': 10, 'geometry': [1, 2]},
            'architecture': {'kind': 'a'}, 'enabled': False}
    variant = copy.deepcopy(base)
    variant['vehicle']['name'] = 'Different label'
    variant['front']['rate'] = 20
    variant['front']['geometry'][1] = 3
    variant['architecture']['kind'] = 'b'
    variant['enabled'] = True
    batch = {'vehicles': [{'id': 'base', 'name': 'Base', 'vehicle': base},
                          {'id': 'variant', 'name': 'Variant', 'vehicle': variant}]}
    before = copy.deepcopy(batch)
    result = parameter_comparison(batch)
    assert batch == before
    assert len(result['inputs']) == 4
    assert {tuple(p['path']) for p in result['parameters']} == {('front', 'rate'), ('front', 'geometry', 1)}
    assert result['parameters'][0]['values']['base'] != result['parameters'][0]['values']['variant']
    assert all('vehicle' not in v for v in result['vehicles'])
    assert parameter_comparison({}) == {'vehicles': [], 'parameters': [], 'inputs': {}}


def test_sensitivity_browser_arithmetic_and_export():
    node = shutil.which('node')
    if not node:
        pytest.skip('node is required for frontend arithmetic checks')
    subprocess.run([node, str(Path(__file__).parents[1] / "app/tests" / 'app_study_insights.cjs')], check=True)


def test_yaml_scientific_notation_is_not_a_confounding_change():
    data = parameter_comparison({'vehicles': [
        {'id': 'a', 'name': 'Baseline', 'vehicle': {'front': {'inertia': -1e-7, 'mass': 1}}},
        {'id': 'b', 'name': 'Variant', 'vehicle': {'front': {'inertia': '-1e-07', 'mass': 2}}}]})
    assert len(data['inputs']) == 1
    assert data['parameters'][0]['path'] == ['front', 'mass']
