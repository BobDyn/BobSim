"""YMD configuration membership is independent from its retained result archive."""
import copy

import pytest

from app.server import operating_points, studies


@pytest.fixture
def stored(tmp_path, monkeypatch):
    document = dict(id='a' * 32, name='Test', vehicles=[], analyses=[], batches=[])
    monkeypatch.setattr(studies, 'root', lambda: tmp_path)
    monkeypatch.setattr(studies, '_view', lambda value, *_: copy.deepcopy(value))
    monkeypatch.setattr(operating_points, 'catalog', lambda: {'sources': [{'id': 'b' * 32}]})
    studies._write(studies._path(document['id']), document)
    return document['id']


def test_add_is_idempotent_and_remove_preserves_archives(stored, monkeypatch):
    added = studies.request(dict(id=stored, action='add-operating-analysis'))
    settings = added['operating_points']
    assert settings['enabled'] and settings['source_id'] == 'b' * 32
    settings.update(speeds=[12, 18], run_ids=['c' * 32])
    studies._write(studies._path(stored), added)
    monkeypatch.setattr(operating_points, 'status', lambda _: {'status': 'complete'})
    removed = studies.request(dict(id=stored, action='remove-operating-analysis'))
    assert removed['operating_points'] == {**settings, 'enabled': False}
    restored = studies.request(dict(id=stored, action='add-operating-analysis'))
    assert restored['operating_points'] == settings
    assert studies.request(dict(id=stored, action='add-operating-analysis')) == restored


def test_missing_export_leaves_editable_unconfigured_model(stored, monkeypatch):
    monkeypatch.setattr(operating_points, 'catalog', lambda: {'sources': []})
    added = studies.request(dict(id=stored, action='add-operating-analysis'))
    assert added['operating_points']['source_id'] == ''
    assert added['operating_points']['speeds'] == [10, 15, 20, 25]


def test_active_analysis_cannot_be_removed(stored, monkeypatch):
    added = studies.request(dict(id=stored, action='add-operating-analysis'))
    added['operating_points']['run_ids'] = ['c' * 32]
    studies._write(studies._path(stored), added)
    monkeypatch.setattr(operating_points, 'status', lambda _: {'status': 'running'})
    with pytest.raises(ValueError, match='Stop YMD'):
        studies.request(dict(id=stored, action='remove-operating-analysis'))
    assert studies._read(stored)['operating_points']['enabled']
