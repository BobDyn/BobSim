"""Navigation reuses verification only within one fresh status inspection."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.server import app
from bobsim.build import native_artifacts as native


@pytest.mark.skipif(shutil.which('node') is None, reason='Navigation checks require Node.js')
def test_vehicle_navigation_keeps_identity_and_edits():
    subprocess.run(['node', 'app/tests/app_vehicle_navigation.cjs'],
                   cwd=Path(__file__).resolve().parents[1], check=True)


def test_ui_reuses_unchanged_digests_but_execution_rehashes(tmp_path, monkeypatch):
    executable = tmp_path / 'simulation'
    executable.write_bytes(b'original')
    manifest = {'executable': 'simulation', 'runtime_file_sha256': {
        'simulation': hashlib.sha256(executable.read_bytes()).hexdigest()}}
    (tmp_path / 'manifest.json').write_text(json.dumps(manifest))
    reads = []
    original = type(executable).read_bytes
    def read(path):
        reads.append(path)
        return original(path)
    monkeypatch.setattr(type(executable), 'read_bytes', read)
    for _ in range(2):
        with native.inspection(reuse_file_digests=True):
            assert native.checked_manifest(tmp_path) == manifest
    assert reads.count(executable) == 1
    native.checked_manifest(tmp_path)
    assert reads.count(executable) == 2, 'Execution always reads the bytes'
    before = executable.stat()
    executable.write_bytes(b'changed!')
    os.utime(executable, ns=(before.st_atime_ns, before.st_mtime_ns))
    with native.inspection(reuse_file_digests=True), pytest.raises(ValueError, match='changed runtime'):
        native.checked_manifest(tmp_path)
    executable.unlink()
    with native.inspection(reuse_file_digests=True), pytest.raises(ValueError, match='changed runtime'):
        native.checked_manifest(tmp_path)


def test_build_source_fingerprint_is_shared_only_within_status(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(app.app_runtime, '_fingerprint_paths', lambda *args: calls.append(args) or {'digest': 'ok'})
    def payload():
        return [app._fingerprint_paths(tmp_path, ('model.mo',)) for _ in range(2)]
    monkeypatch.setattr(app, '_status_payload', payload)
    app.status_payload()
    assert len(calls) == 1
    app.status_payload()
    assert len(calls) == 2
    app._fingerprint_paths(tmp_path, ('model.mo',))
    assert len(calls) == 3


def test_inspection_reuses_manifest_but_next_request_detects_changes(tmp_path, monkeypatch):
    executable = tmp_path / 'simulation'
    executable.write_bytes(b'original')
    manifest = {'executable': 'simulation', 'runtime_file_sha256': {
        'simulation': hashlib.sha256(executable.read_bytes()).hexdigest()}}
    (tmp_path / 'manifest.json').write_text(json.dumps(manifest))
    reads = []
    original = type(executable).read_bytes

    def read(path):
        reads.append(path)
        return original(path)

    monkeypatch.setattr(type(executable), 'read_bytes', read)
    with native.inspection():
        assert native.checked_manifest(tmp_path) == manifest
        assert native.checked_manifest(tmp_path) == manifest
    assert reads.count(executable) == 1
    executable.write_bytes(b'changed!')
    with native.inspection(), pytest.raises(ValueError, match='changed runtime'):
        native.checked_manifest(tmp_path)
    with pytest.raises(ValueError, match='changed runtime'):
        native.checked_manifest(tmp_path)


def test_status_checks_are_request_scoped_and_isolated(monkeypatch):
    action = next(iter(app.ACTION_SPECS.values()))
    calls = []
    barrier = Barrier(2)

    def reason(action):
        calls.append(action.id)
        return 'Not ready'

    def payload():
        barrier.wait(timeout=5)
        return [app.unavailable_action_reason(action) for _ in range(4)]

    monkeypatch.setattr(app, '_unavailable_action_reason', reason)
    monkeypatch.setattr(app, '_status_payload', payload)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: app.status_payload(), range(2))) == [['Not ready'] * 4] * 2
    assert calls == [action.id, action.id]
    # Execution outside a status inspection must continue checking every time.
    app.unavailable_action_reason(action)
    app.unavailable_action_reason(action)
    assert len(calls) == 4
