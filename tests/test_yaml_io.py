"""The fast parser must preserve configuration values and safe loading."""
from pathlib import Path

import pytest
import yaml

from common import yaml_io

ROOT = Path(__file__).parents[1]


@pytest.mark.parametrize('path', [ROOT / 'vehicle.yml',
    *sorted((ROOT / 'common/vehicle_templates').glob('*.yml')),
    ROOT / 'simulations/envelope/ggv/ggv_config.yml',
    ROOT / 'simulations/envelope/ymd/ymd_config.yml'])
def test_configuration_values_match_python_safe_loader(path):
    text = path.read_text()
    assert yaml_io.safe_load(text) == yaml.safe_load(text)


@pytest.mark.parametrize('loader', [yaml.SafeLoader, getattr(yaml, 'CSafeLoader', yaml.SafeLoader)])
def test_safe_loaders_preserve_aliases_and_reject_objects(loader, monkeypatch):
    monkeypatch.setattr(yaml_io, '_SAFE_LOADER', loader)
    parsed = yaml_io.safe_load('base: &base [1, 2.5, true, null]\ncopy: *base\n')
    assert parsed['base'] is parsed['copy']
    with pytest.raises(yaml.constructor.ConstructorError):
        yaml_io.safe_load('!!python/object/apply:os.system ["echo unsafe"]')
    with pytest.raises(yaml.YAMLError):
        yaml_io.safe_load('key: [broken')
