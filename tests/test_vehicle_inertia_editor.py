"""Scientific-notation inertia entries retain the numeric matrix editor."""
import copy

import yaml
import pytest

from app.server import data_services
from app.server.contracts import FieldSpec


def test_tie_rod_inertia_with_yaml_exponents_is_a_numeric_matrix():
    data = yaml.safe_load('''inertia_kg_m2:
      - [0.00178949, -8.3e-07, -1e-07]
      - [-8.3e-07, 2.994e-05, 0.00021109]
      - [-1e-07, 0.000211, 0.001764]
    ''')
    before = copy.deepcopy(data)
    field = FieldSpec(path=('inertia_kg_m2',), label='Inertia', kind='auto')
    payload = data_services._vehicle_field_payload(field, data)
    assert payload['array_shape'] == [3, 3]
    assert payload['array_element_kind'] == 'number'
    assert payload['value'] == before['inertia_kg_m2']
    assert data == before


@pytest.mark.parametrize('name,value,shape', [
    ('cg_m', [0, '1e-07', 0.2], [3]),
    ('drag_table_n', [[0, '1e2'], [100, 200]], [2, 2]),
])
def test_physical_arrays_with_numeric_strings_keep_structured_editors(name, value, shape):
    data = {name: value}
    field = FieldSpec(path=(name,), label=name, kind='auto')
    payload = data_services._vehicle_field_payload(field, data)
    assert payload['array_shape'] == shape
    assert payload['array_element_kind'] == 'number'
    assert payload['value'] == value


def test_curve_numeric_strings_are_numeric_but_invalid_text_is_not_hidden():
    field = FieldSpec(path=('damper_table', 'table'), label='Damping', kind='auto')
    data = {'damper_table': {'table': [[0, 0], [1, '1e3']]}}
    assert data_services._vehicle_field_payload(field, data)['array_element_kind'] == 'number'
    data['damper_table']['table'][1][1] = 'invalid'
    assert data_services._vehicle_field_payload(field, data)['array_element_kind'] == 'mixed'
