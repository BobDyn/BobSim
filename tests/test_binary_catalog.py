"""Coverage and publication barriers for native catalog releases."""
import hashlib
import json

import pytest

from bobsim.build import binary_catalog as catalog, dae_artifacts as dae, native_artifacts as native


def test_full_catalog_has_distinct_structural_wrappers():
    plan = catalog.entries()
    assert len(plan) == 894
    assert sum(entry['kind'] == 'maneuver' for entry in plan) == 864
    keys = {(entry['kind'], native.wrapper(entry['selection'], entry['kind'])[1]) for entry in plan}
    assert len(keys) == len(plan)


def test_rod_selection_reaches_model_and_ignores_unused_axle():
    entry = next(row for row in catalog.entries() if row['kind'] == 'maneuver')
    selection = {**entry['selection'], 'front_rod_to': 'upper', 'rear_rod_to': 'lower'}
    source = native.wrapper(selection, 'maneuver')[1]
    assert 'frontAxle(actuation(rodToLower=false,' in source
    assert 'rearAxle(actuation(rodToLower=true,' in source
    front = native.wrapper(selection, 'knc-front')
    assert native.wrapper({**selection, 'rear_rod_to': 'upper'}, 'knc-front') == front
    assert native.wrapper({**selection, 'front_rod_to': 'lower'}, 'knc-front') != front


@pytest.fixture
def release(tmp_path, monkeypatch):
    entry = catalog.entries()[0]
    identity = {'test': 'identity'}
    dae_identity = {'model_identity': identity, 'format': 'dae'}
    monkeypatch.setattr(catalog, 'entries', lambda: [entry])
    monkeypatch.setattr(native, 'identity', lambda *args: identity)
    monkeypatch.setattr(dae, 'identity', lambda *args: dae_identity)
    archive = tmp_path / 'bundle.tar.gz'
    archive.write_bytes(b'bundle')
    dae_archive = tmp_path / 'dae.tar.gz'
    dae_archive.write_bytes(b'dae')
    row = {**entry, 'identity': identity, 'status': 'ready', 'formats': {
        'native': {'status': 'ready', 'identity': identity, 'archive': archive.name,
                   'archive_sha256': hashlib.sha256(b'bundle').hexdigest()},
        'dae': {'status': 'ready', 'identity': dae_identity, 'archive': dae_archive.name,
                'archive_sha256': hashlib.sha256(b'dae').hexdigest()}}}
    (tmp_path / 'index.json').write_text(json.dumps({
        'schema_version': 2, 'formats': ['native', 'dae'], 'entries': [row]}))
    calls = []
    monkeypatch.setattr(catalog.subprocess, 'run', lambda command, **kwargs: calls.append(command))
    return tmp_path, calls


def test_publish_catalog_last_and_preview_does_not_upload(release):
    output, calls = release
    catalog.publish(output, 'bobdyn-binaries-prod', 'native/v1', dry_run=True)
    assert not calls
    assert not (output / 'publish-index.json').exists()
    catalog.publish(output, 'bobdyn-binaries-prod', 'native/v1')
    assert len(calls) == 3
    assert '/artifacts/' in calls[0][4]
    assert '/artifacts/' in calls[1][4]
    assert '/catalogs/' in calls[2][4]


def test_tampering_prevents_any_upload(release):
    output, calls = release
    (output / 'bundle.tar.gz').write_bytes(b'corrupted')
    with pytest.raises(ValueError, match='checksum'):
        catalog.publish(output, 'bobdyn-binaries-prod', 'native/v1')
    assert not calls


@pytest.mark.parametrize('damage', ['missing', 'stale', 'corrupt', 'legacy'])
def test_invalid_dae_prevents_even_native_upload(release, damage):
    output, calls = release
    path = output / 'index.json'
    data = json.loads(path.read_text())
    row = data['entries'][0]
    if damage == 'missing':
        del row['formats']['dae']
    elif damage == 'stale':
        row['formats']['dae']['identity']['model_identity'] = {'test': 'other vehicle'}
    elif damage == 'legacy':
        data['schema_version'] = 1
    else:
        (output / 'dae.tar.gz').write_bytes(b'corrupt')
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        catalog.publish(output, 'bobdyn-binaries-prod', 'native/v1')
    assert not calls


def test_incomplete_catalog_prevents_any_upload(release):
    output, calls = release
    (output / 'index.json').write_text(json.dumps({'entries': []}))
    with pytest.raises(ValueError, match='incomplete'):
        catalog.publish(output, 'bobdyn-binaries-prod', 'native/v1')
    assert not calls
