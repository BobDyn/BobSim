"""Variant labels remain stable across setup, retained archives and package copies."""
import copy
import json

from app.server import studies
from app.server.study_variants import changes, configurations, next_number, normalize


def document():
    baseline = dict(id='base', name='Baseline', vehicle={'mass': 8}, baseline={'mass': 8})
    variants = [dict(id=f'v{i}', name=f'Baseline · front.masses.unsprung.mass_kg={mass}',
                     vehicle={'mass': mass}, baseline={'mass': 8})
                for i, mass in enumerate([1, 5.5, 10], 1)]
    batch = dict(id='run', vehicles=[baseline, *variants], analyses=[dict(id='sim', name='Four post')],
                 cases=[dict(vehicle_id=v['id'], analysis_id='sim') for v in [baseline, *variants]])
    return dict(vehicles=copy.deepcopy([baseline, *variants]), batches=[batch, copy.deepcopy(batch)])


def test_legacy_names_are_consistent_and_inputs_unchanged(tmp_path, monkeypatch):
    study = document()
    original = copy.deepcopy(study)
    identity = 'a' * 32
    monkeypatch.setattr(studies, 'root', lambda: tmp_path)
    studies._write(studies._path(identity), study)
    stored = studies._path(identity).read_bytes()
    result = studies._read(identity)
    assert [v['name'] for v in result['vehicles']] == ['Baseline', 'Variant 1', 'Variant 2', 'Variant 3']
    for group in [result['vehicles'], *[b['vehicles'] for b in result['batches']]]:
        assert [v['name'] for v in group] == ['Baseline', 'Variant 1', 'Variant 2', 'Variant 3']
        assert [v['vehicle'] for v in group] == [v['vehicle'] for v in original['vehicles']]
        assert [v['baseline'] for v in group] == [v['baseline'] for v in original['vehicles']]
    assert result['batches'][0]['cases'][2]['label'] == 'Variant 2 / Four post'
    assert studies._path(identity).read_bytes() == stored
    assert normalize(copy.deepcopy(result)) == result


def test_numbers_survive_removal_and_custom_names():
    study = normalize(document())
    study['vehicles'] = study['vehicles'][:1]
    assert next_number(study) == 4
    study['batches'][0]['vehicles'][2]['name'] = 'Soft front'
    assert normalize(study)['batches'][0]['vehicles'][2]['name'] == 'Soft front'
    assert next_number(study) == 4
    # Renumbered package IDs retain the recorded variant identities.
    copied = json.loads(json.dumps(study))
    for batch in copied['batches']:
        for vehicle in batch['vehicles']:
            vehicle['id'] = 'import-' + vehicle['id']
    assert next_number(normalize(copied)) == 4


def test_configuration_table_ignores_numeric_yaml_spelling_only():
    baseline = {'mass': 8, 'inertia': [['-1e-7', 2], [3, 4]]}
    actual = {'mass': 8.0, 'inertia': [[-1e-7, 2], [3, 4]]}
    assert changes(baseline, actual) == []
    variant = dict(actual, mass=1)
    assert changes(baseline, variant) == [dict(path='vehicle.mass', before=8, after=1)]
    rows = configurations([dict(id='base', name='Baseline', vehicle=actual, baseline=baseline),
                           dict(id='v1', name='Variant 1', vehicle=variant, baseline=baseline)])
    assert rows[0]['changes'] == []
    assert rows[1]['source'] == 'Baseline'
    assert rows[1]['changes'][0]['after'] == 1
    assert changes({'label': 'foo'}, {'label': 'bar'})
