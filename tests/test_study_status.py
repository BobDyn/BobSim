"""Saved input status must not confuse old success with current configuration."""
import copy

from app.server.study_status import coverage
from app.server.study_setup import specification


def fixture():
    study = {'vehicles': [{'id': 'base', 'vehicle': {'mass': 200}}],
             'analyses': [{'id': 'ggv', 'workflow_id': 'ggv', 'config_text': 'generation: {model_dof: 14}'}]}
    batch = {**copy.deepcopy(study), 'id': 'old', 'cases': [
        {'vehicle_id': 'base', 'analysis_id': 'ggv', 'status': 'succeeded'}]}
    study['batches'] = [batch]
    return study, [{'vehicle_id': 'base', 'analysis_id': 'ggv'}]


def test_changed_and_unrun_variants_do_not_inherit_success():
    study, cases = fixture()
    assert coverage(study, cases)['matching'] == 1
    study['vehicles'][0]['vehicle']['mass'] = 201
    study['vehicles'].append({'id': 'variant', 'vehicle': {'mass': 200}})
    cases.append({'vehicle_id': 'variant', 'analysis_id': 'ggv'})
    status = coverage(study, cases)
    assert status['matching'] == 0
    assert [c['status'] for c in status['cases']] == ['changed', 'not_run']


def test_archive_uses_its_captured_inputs_and_latest_matching_attempt():
    study, cases = fixture()
    study['analyses'][0]['config_text'] = 'generation:\n  model_dof: 14\n'
    assert coverage(study, cases)['matching'] == 1  # YAML formatting is irrelevant.
    retry = copy.deepcopy(study['batches'][0])
    retry['id'] = 'retry'
    retry['cases'][0]['status'] = 'failed'
    study['batches'].append(retry)
    assert coverage(study, cases)['cases'][0]['status'] == 'failed'
    study['analyses'][0]['config_text'] = 'generation: {model_dof: 6}'
    assert coverage(study, cases)['cases'][0]['status'] == 'changed'


def test_changed_dependency_invalidates_consumer():
    study, _ = fixture()
    lap = {'id': 'lap', 'workflow_id': 'lap-qss', 'ggv_source_id': 'ggv', 'config_text': '{}'}
    study['analyses'].append(lap)
    study['batches'][0]['analyses'].append(copy.deepcopy(lap))
    study['batches'][0]['cases'].append({'vehicle_id': 'base', 'analysis_id': 'lap', 'status': 'succeeded'})
    cases = [{'vehicle_id': 'base', 'analysis_id': 'lap'}]
    assert coverage(study, cases)['matching'] == 1
    study['analyses'][0]['config_text'] = 'generation: {model_dof: 6}'
    assert coverage(study, cases)['cases'][0]['status'] == 'changed'


def test_missing_archive_inputs_cannot_establish_a_match():
    study, cases = fixture()
    study['batches'][0].pop('vehicles')
    assert coverage(study, cases)['matching'] == 0
    assert coverage(study, cases)['cases'][0]['status'] == 'unavailable'


def test_ggv_review_describes_effective_settings_not_ignored_legacy_speeds():
    summary = dict(specification({'workflow_id': 'ggv', 'config_text':
                                 'generation: {speeds_mps: [99]}\nreport: {reference_speed_mps: 12}'}))
    assert '9 slices' in summary['Speed range']
    assert '99' not in str(summary)
    assert summary['Reference speed'] == '12 m/s'


def test_saved_run_selection_contract():
    import shutil
    import subprocess
    from pathlib import Path

    import pytest

    node = shutil.which('node')
    if not node:
        pytest.skip('Node is required for the shared result selection contract')
    subprocess.run([node, 'app/tests/app_study_selection.cjs'], cwd=Path(__file__).parents[1], check=True)
