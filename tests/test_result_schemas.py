"""Result contracts preserve scientific meaning, acceptance and archive boundaries."""
import copy
import json
from pathlib import Path

import pytest

from bobsim.studies import study_results
from bobsim.reporting.metrics import Metrics
from bobsim.results.assemble import assemble
from bobsim.results.calculations import derive
from bobsim.results.catalog import method
from bobsim.results.schema import validate


def observations():
    metrics = Metrics('four-post', model={'engine': 'BobLib'})
    for speed, front, rear in [(10, 300, 200), (20, 400, 0)]:
        for name, value in [('front', front), ('rear', rear)]:
            metrics.add(name, value, scope='velocity', conditions={'speed_mps': speed},
                        metadata=dict(units='N·m/rad', description=name + ' stiffness', group='stiffness'))
    return metrics.finish()


def recipe(operation='ratio'):
    return dict(id='user.roll_ratio', label='Front / rear stiffness', description='Front divided by rear stiffness',
                version=1, operation=operation, units='ratio' if operation == 'ratio' else 'N·m/rad',
                inputs=[dict(name=name, group='stiffness', units='N·m/rad') for name in ('front', 'rear')])


def test_definitions_and_values_have_distinct_identities_and_native_units():
    original = observations()
    built = assemble(original, [dict(id='motion_ratio', title='Motion ratio')])
    assert len(built['definitions']) == 2 and len(built['results']) == 4
    assert all(r['units'] == 'N·m/rad' for r in built['results'])
    assert built['results'][0]['definition'] == built['results'][2]['definition']
    assert built['results'][0]['id'] != built['results'][2]['id']
    assert built['views'][0]['definition']['kind'] == 'curve'
    assert built['views'][0]['source'] == {'kind': 'report_page', 'page': 'motion_ratio'}
    assert built['method']['correlation']['status'] == 'not_assessed'
    assert original == observations()


def test_rejection_preserves_evidence_without_presenting_a_valid_value():
    metrics = Metrics('ymd')
    metrics.add('yaw_moment_Nm', 999, validation='rejected', reason='Contact lost')
    result = assemble(metrics.finish())['results'][0]
    assert result['value'] is None and result['diagnostic_value'] == 999
    assert result['reason'] == 'Contact lost' and result['availability'] == 'unavailable'


def test_registered_units_are_checked_without_silently_scaling_values():
    from bobsim.results.catalog import METRICS, DEFINITIONS
    assert set(METRICS) == set(DEFINITIONS)
    metrics = Metrics('four-post')
    for unit in ('N*m/rad', 'N*m/deg'):
        metrics.add('elastic_roll_stiffness_front_Nm_per_rad', 300,
                    metadata=dict(units=unit, description='Producer stiffness'))
    built = assemble(metrics.finish())
    first, second = built['results']
    assert first['value'] == second['value'] == 300
    assert built['definitions'][first['definition']]['status'] == 'registered'
    assert built['presentation'][first['definition']]['primary'] is True
    assert built['definitions'][second['definition']]['status'] == 'producer_defined'
    assert built['presentation'][second['definition']]['primary'] is False


@pytest.mark.parametrize('mutation', [
    lambda d: d['results'][0].update(value=[1, 2]),
    lambda d: d['results'][0].update(value=float('nan')),
    lambda d: d['results'][0].update(units='deg'),
    lambda d: d['results'][0].update(value=None),
    lambda d: d['results'][0].update(definition='missing'),
    lambda d: d['results'].append(d['results'][0]),
    lambda d: d['results'][0].update(validation='rejected'),
    lambda d: d['results'][0].update(conditions={'speed_mps': float('inf')}),
])
def test_invalid_result_cannot_cross_standard_output_boundary(mutation):
    document = assemble(observations())
    mutation(document)
    with pytest.raises(ValueError):
        validate(document)


@pytest.mark.parametrize('mutation', [
    lambda d: d['presentation'][d['results'][0]['definition']].update(primary='yes'),
    lambda d: d['presentation'][d['results'][0]['definition']].pop('label'),
    lambda d: d['method']['correlation'].update(match_conditions='speed'),
    lambda d: d['method'].update(model=None),
    lambda d: d['results'][0].pop('frame'),
    lambda d: d['views'][0].update(conditions={'speed_mps': [1, 2]}),
    lambda d: d['views'][0]['presentation'].pop('group'),
    lambda d: d['views'][0]['definition'].update(dimensions=['time', 'time']),
    lambda d: d['views'].append(copy.deepcopy(d['views'][0])),
])
def test_result_metadata_is_safe_for_shared_consumers(mutation):
    document = assemble(observations(), [dict(id='curve', title='Recorded curve')])
    mutation(document)
    with pytest.raises(ValueError):
        validate(document)


def test_user_recipe_matches_conditions_and_marks_zero_division_unavailable():
    metrics = observations()
    original = copy.deepcopy(metrics)
    rows = derive(metrics['records'], [recipe()])
    assert rows[0]['value'] == 1.5 and rows[0]['conditions'] == {'speed_mps': 10}
    assert rows[1]['value'] is None and rows[1]['reason'] == 'Zero denominator'
    assert rows[0]['validation'] == 'unassessed'
    assert metrics == original
    metrics['context']['result_definitions'] = dict(derived=[recipe('difference')])
    built = assemble(metrics)
    assert [r['value'] for r in built['results'] if r['name'].startswith('user.')] == [100, 400]
    definition = built['definitions'][built['results'][-1]['definition']]
    assert definition['status'] == 'user_defined' and definition['calculation'] == 'derived.difference'


def test_derived_inputs_do_not_cross_units_frames_or_acceptance():
    for field, value, expected in [('units', 'N·m/deg', 'units'), ('frame', 'body', 'frame'),
                                   ('validation', 'rejected', 'rejected')]:
        rows = observations()['records']
        rows[0][field] = value
        result = derive(rows, [recipe()])[0]
        assert result['value'] is None and expected in result['reason'].lower()
    rows = observations()['records']
    rows.append(copy.deepcopy(rows[0]))
    assert derive(rows, [recipe()])[0]['value'] is None
    assert derive(rows[:1], [recipe()])[0]['value'] is None


def test_recipe_units_identity_and_version_are_enforced():
    for change in [dict(units='percent'), dict(id='front'), dict(version=2), dict(operation='eval')]:
        with pytest.raises(ValueError):
            derive(observations()['records'], [{**recipe(), **change}])


def test_qss_estimate_is_distinct_from_transient_reference_and_measured_correlation():
    qss = method('ggv', {'engine': 'DynPy', 'fidelity': '14 DOF QSS'})
    mixed = method('lap-transient', {'engine': 'DynPy', 'fidelity': 'Transient with QSS reference'})
    unknown = method('ggv', {})
    assert qss['basis'] == 'QSS estimate'
    assert mixed['basis'] == 'Transient + QSS reference'
    assert unknown['basis'] == 'Model not recorded'
    assert qss['correlation']['status'] == mixed['correlation']['status'] == 'not_assessed'
    assert 'gravity' in ' '.join(qss['correlation']['match_conditions'])


def test_legacy_read_is_nonmutating_and_saved_result_remains_authoritative(tmp_path):
    path = tmp_path / 'metrics.csv'
    path.write_text('metric,value,units,description\nscore,2,ratio,Fixture score\n')
    run = dict(workflow={'id': 'fixture'}, files=[dict(label='Metrics', kind='csv', path=path.name)])
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    document = study_results.collect(run, lambda name: tmp_path / name)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    saved = tmp_path / 'study-results.json'
    saved.write_text(json.dumps(document))
    run['files'].append(dict(label=study_results.LABEL, kind='json', path=saved.name))
    path.write_text('metric,value\nscore,999\n')
    assert study_results.collect(run, lambda name: tmp_path / name) == document


def test_public_json_schema_accepts_portable_document_and_rejects_unit_type():
    jsonschema = pytest.importorskip('jsonschema')
    schema = json.loads((Path(__file__).parents[1] / 'bobsim/results/study-results.schema.json').read_text())
    document = assemble(observations(), [dict(id='curve', title='Recorded curve')])
    jsonschema.Draft202012Validator(schema).validate(document)
    document['results'][0]['units'] = 1
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate(document)
