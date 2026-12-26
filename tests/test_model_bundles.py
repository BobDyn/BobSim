"""Model provenance, cache integrity, and multi-format preparation barriers."""
import hashlib
import json
import tarfile

import pytest

from bobsim.build import dae_artifacts as dae, knc_catalog, model_bundles as bundles, native_artifacts as native


def test_dae_identity_tracks_wrapper_bridge_and_compiler(monkeypatch, tmp_path):
    for name in dae.EXPORT_FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    monkeypatch.setattr(native, 'BOBLIB', tmp_path)
    monkeypatch.setattr(native, 'identity', lambda *a: {'model': 'vehicle'})
    monkeypatch.setattr(native, 'wrapper', lambda *a: ('Vehicle', 'model Vehicle end Vehicle;'))
    monkeypatch.setattr(dae, 'toolchain', lambda: {'omc': 'version A'})
    baseline = dae.identity({}, 'maneuver')
    (tmp_path / 'Tools/native/dae_bridge.c').write_text('changed bridge')
    changed = dae.identity({}, 'maneuver')
    assert dae.artifact_dir(changed) != dae.artifact_dir(baseline)
    monkeypatch.setattr(dae, 'toolchain', lambda: {'omc': 'version B'})
    assert dae.identity({}, 'maneuver') != changed
    monkeypatch.setattr(native, 'wrapper', lambda *a: ('Vehicle', 'model Vehicle parameter Real m=400; end Vehicle;'))
    assert dae.identity({}, 'maneuver')['wrapper_sha256'] != baseline['wrapper_sha256']


@pytest.mark.parametrize('folder', ['lib/omc', 'lib/x86_64-linux-gnu/omc'])
def test_toolchain_finds_the_runtime_of_each_packaging(monkeypatch, tmp_path, folder):
    compiler = tmp_path / 'bin/omc'
    compiler.parent.mkdir()
    compiler.touch()
    (tmp_path / folder).mkdir(parents=True)
    for name in ('libSimulationRuntimeC.so', 'libOpenModelicaRuntimeC.so', 'libomcgc.so'):
        (tmp_path / folder / name).write_text(name)
    monkeypatch.setattr(dae.shutil, 'which', lambda name: str(compiler))
    monkeypatch.setattr(dae.subprocess, 'check_output', lambda *a, **k: 'version 1\n')
    assert set(dae.toolchain()['runtime_sha256']) == {
        'libSimulationRuntimeC.so', 'libOpenModelicaRuntimeC.so', 'libomcgc.so'}


def test_toolchain_names_a_missing_runtime(monkeypatch, tmp_path):
    (tmp_path / 'bin').mkdir()
    monkeypatch.setattr(dae.shutil, 'which', lambda name: str(tmp_path / 'bin/omc'))
    with pytest.raises(ValueError, match='No OpenModelica runtime'):
        dae.toolchain()


@pytest.fixture
def package(tmp_path):
    directory = tmp_path / 'cached'
    names = ['system/__init__.py', 'system/_runtime.py', 'system/system.json', 'system/_build/System.mo',
             'system/_build/bridge.so', 'system/_build/model_init.xml', 'system/_build/model_16dae.c']
    for name in names:
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    hashes = {name: dae.digest(directory / name) for name in names}
    manifest = {'identity': {'wrapper_sha256': hashes['system/_build/System.mo']},
                'validation': {'status': 'passed', 'consistent_residual_max': 1e-10}, 'file_sha256': hashes}
    (directory / 'manifest.json').write_text(json.dumps(manifest))
    return directory, manifest


@pytest.mark.parametrize('damage', ['python', 'source', 'library', 'missing', 'escape', 'unvalidated', 'wrapper'])
def test_dae_bundle_rejects_damaged_or_unvalidated_artifacts(package, damage):
    directory, manifest = package
    assert dae.checked_manifest(directory) == manifest
    if damage in ('python', 'source', 'library'):
        name = {'python': 'system/_runtime.py', 'source': 'system/_build/model_16dae.c',
                'library': 'system/_build/bridge.so'}[damage]
        (directory / name).write_text('changed')
    elif damage == 'missing':
        del manifest['file_sha256']['system/__init__.py']
    elif damage == 'escape':
        manifest['file_sha256']['../secret'] = 'x'
    elif damage == 'unvalidated':
        manifest['validation']['status'] = 'failed'
    else:
        manifest['identity']['wrapper_sha256'] = 'different model'
    (directory / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        dae.checked_manifest(directory)


def test_dae_archive_preserves_python_package_and_generated_equations(package, tmp_path):
    directory, manifest = package
    output = tmp_path / 'archives'
    output.mkdir()
    files = sorted([*manifest['file_sha256'], 'manifest.json'])
    archive = knc_catalog.archive_bundle(directory, files, output)
    original = dae.digest(archive)
    assert dae.digest(knc_catalog.archive_bundle(directory, files, output)) == original
    with tarfile.open(archive) as bundle:
        for name in files:
            member = bundle.extractfile(f'{directory.name}/{name}')
            assert member is not None
            assert hashlib.sha256(member.read()).hexdigest() == dae.digest(directory / name)


def test_requested_formats_build_in_order_and_share_identity(monkeypatch, tmp_path):
    expected = {'model': 'one'}
    calls = []
    monkeypatch.setattr(native, 'identity', lambda *a: expected)
    monkeypatch.setattr(native, 'build', lambda *a: calls.append('native') or tmp_path / 'native')
    monkeypatch.setattr(dae, 'build', lambda *a: calls.append('dae') or tmp_path / 'dae')
    monkeypatch.setattr(native, 'checked_manifest', lambda p: {'identity': expected})
    monkeypatch.setattr(dae, 'checked_manifest', lambda p: {'identity': {'model_identity': expected}})
    assert set(bundles.prepare({}, 'maneuver')) == {'native', 'dae'}
    assert calls == ['native', 'dae']
    monkeypatch.setattr(dae, 'checked_manifest', lambda p: {'identity': {'model_identity': {'model': 'other'}}})
    with pytest.raises(RuntimeError, match='sources changed'):
        bundles.prepare({}, 'maneuver')


@pytest.mark.parametrize('formats', [(), ('native', 'native'), ('native', 'fmu')])
def test_unsupported_formats_fail_before_any_build(monkeypatch, formats):
    def unexpected(*args):
        pytest.fail('Invalid request reached the builder')
    monkeypatch.setattr(native, 'build', unexpected)
    with pytest.raises(ValueError, match='Supported model formats'):
        bundles.prepare({}, 'maneuver', formats)


def test_valid_cached_dae_does_not_recompile(package, monkeypatch):
    directory, manifest = package
    monkeypatch.setattr(dae, 'identity', lambda *a: manifest['identity'])
    monkeypatch.setattr(dae, 'artifact_dir', lambda *a: directory)
    assert dae.build({}, 'maneuver') == directory
