"""Portable packages preserve documents and files across distinct runtime roots."""
import copy
import io
import json
from pathlib import Path
import zipfile

import pytest
import yaml

from app.server import packages, studies


@pytest.fixture
def source(tmp_path, monkeypatch):
    from app.server import app, visual
    app._sync_data_services_runtime()
    root = tmp_path / 'sender'
    root.mkdir()
    monkeypatch.setattr(studies.data, 'ROOT', root)
    monkeypatch.setattr(visual, 'available_runs', lambda _: [])
    repo = Path(__file__).parents[1]
    vehicle = yaml.safe_load((repo / 'vehicle.yml').read_text())
    tires = root / 'bobsim/vehicle/tires'
    tires.mkdir(parents=True)
    for axle in ('front', 'rear'):
        name = studies.data.tire_template_name(vehicle, vehicle[axle])
        (tires / f'{name}.tir').write_text('PROPERTY_FILE_FORMAT = TIR\n')
    (root / 'vehicle.yml').write_text(yaml.safe_dump(vehicle))
    return root


def sample_result(root):
    directory = root / 'app/user_data/results/saved/original'
    (directory / 'files').mkdir(parents=True)
    (directory / 'files/signals.csv').write_text('time,roll\n0,0\n1,1\n')
    (directory / 'report-layout.json').write_text('{"plots": {}}')
    (directory / 'vehicle.yml').write_bytes((root / 'vehicle.yml').read_bytes())
    return {'id': 'original', 'workflow': {'id': 'four-post'}, 'label': 'Original run',
            'workspace_result_path': directory.relative_to(root).as_posix(),
            'vehicle_snapshot': (directory / 'vehicle.yml').relative_to(root).as_posix(),
            'files': [{'kind': 'csv', 'label': 'Signals',
                       'path': (directory / 'files/signals.csv').relative_to(root).as_posix()}]}


def receive(monkeypatch, source, payload):
    target = source.parent / 'receiver'
    target.mkdir(exist_ok=True)
    (target / 'vehicle.yml').write_text('untouched: true\n')
    monkeypatch.setattr(studies.data, 'ROOT', target)
    result = packages.import_package(io.BytesIO(payload))
    assert (target / 'vehicle.yml').read_text() == 'untouched: true\n'
    return target, result


def test_study_roundtrip_tires_configs_results_and_layout(source, monkeypatch):
    study = studies.request({'action': 'create', 'name': 'Shared study'})
    study['analyses'] = [{'id': 'analysis', 'name': 'Four post', 'workflow_id': 'four-post',
                          'config_text': 'procedure:\n  heaveMagnitude: 0.03\n',
                          'vehicle_ids': [study['vehicles'][0]['id']]}]
    result = sample_result(source)
    study['batches'] = [{'id': 'batch', 'status': 'succeeded', 'vehicles': copy.deepcopy(study['vehicles']),
                        'analyses': copy.deepcopy(study['analyses']), 'cases': [
                            {'vehicle_id': study['vehicles'][0]['id'], 'analysis_id': 'analysis',
                             'label': 'Baseline', 'status': 'succeeded', 'result': result}]}]
    studies._write(studies._path(study['id']), study)
    exported = packages.export_package('study', study['id'])
    blob = (source / exported['path']).read_bytes()
    target, imported = receive(monkeypatch, source, blob)
    assert imported['id'] != study['id']
    loaded = studies._read(imported['id'])
    assert loaded['analyses'][0]['config_text'] == study['analyses'][0]['config_text']
    assert loaded['analyses'][0]['vehicle_ids'] == [loaded['vehicles'][0]['id']]
    vehicle = loaded['vehicles'][0]['vehicle']
    assert vehicle['paths']['boblib'] == 'external/BobLib/BobLib'
    tire_root = target / vehicle['paths']['tire_templates']
    assert list(tire_root.glob('*.tir'))
    saved = loaded['batches'][0]['cases'][0]['result']
    assert (target / saved['files'][0]['path']).read_text() == 'time,roll\n0,0\n1,1\n'
    assert (target / saved['workspace_result_path'] / 'report-layout.json').exists()
    series = studies.series({'id': imported['id'], 'batch': 'batch', 'analysis_id': 'analysis',
                             'vehicles': [study['vehicles'][0]['id']], 'source': 'Signals',
                             'x_axis': 'time', 'signal': 'roll'})
    assert series['traces'][0]['y'] == [0, 1]
    # The imported document can itself be shared, with no sender filesystem present.
    again = packages.export_package('study', imported['id'])
    assert (target / again['path']).is_file()


def test_simulation_roundtrip_links_results_and_unique_workspace(source, monkeypatch):
    workspace = studies.data._vehicle_workspace_dir()
    simulations = [{'id': 'ggv', 'workflow_id': 'ggv', 'name': 'GGV',
                    'config_text': 'vehicle_template: ../../../vehicle.yml\ngeneration:\n  model_dof: 14\n'},
                   {'id': 'lap', 'workflow_id': 'lap-qss', 'name': 'Lap', 'ggv_source_id': 'ggv',
                    'config_text': 'vehicle: vehicle.yml\nqss:\n  generate_if_missing: true\n'}]
    (workspace / 'simulations.json').write_text(json.dumps(simulations))
    result = sample_result(source)
    result['simulation'] = {'id': 'ggv', 'name': 'GGV'}
    result['vehicle_key'] = studies.data._active_vehicle_workspace_key()
    destination = workspace / 'results/original'
    import shutil
    shutil.copytree(source / result['workspace_result_path'], destination)
    result['workspace_result_path'] = destination.relative_to(source).as_posix()
    for file in result['files']:
        file['path'] = (destination / 'files/signals.csv').relative_to(source).as_posix()
    result['vehicle_snapshot'] = (destination / 'vehicle.yml').relative_to(source).as_posix()
    (destination / 'manifest.json').write_text(json.dumps(result))
    exported = packages.export_package('simulation')
    blob = (source / exported['path']).read_bytes()
    target, imported = receive(monkeypatch, source, blob)
    new_workspace = studies.data._vehicle_workspace_dir(imported['vehicle_key'])
    loaded = json.loads((new_workspace / 'simulations.json').read_text())
    assert loaded[0]['id'] != 'ggv'
    assert loaded[1]['ggv_source_id'] == loaded[0]['id']
    config = yaml.safe_load(loaded[0]['config_text'])
    assert config['vehicle_template'] == (target / 'vehicle.yml').as_posix()
    saved = studies.data.saved_results_payload(imported['vehicle_key'])['results'][0]
    assert saved['simulation']['id'] == loaded[0]['id']
    assert saved['id'] != 'original'
    assert (target / saved['files'][0]['path']).exists()
    second = packages.import_package(io.BytesIO(blob))
    assert second['vehicle_key'] != imported['vehicle_key']


def test_checksum_corruption_and_traversal_are_rejected(source, monkeypatch):
    study = studies.request({'action': 'create'})
    exported = packages.export_package('study', study['id'])
    with zipfile.ZipFile(source / exported['path']) as archive:
        contents = {n: archive.read(n) for n in archive.namelist()}
    asset = next(n for n in contents if n != 'package.json')
    contents[asset] += b'corrupt'
    broken = io.BytesIO()
    with zipfile.ZipFile(broken, 'w') as archive:
        for name, blob in contents.items():
            archive.writestr(name, blob)
    broken.seek(0)
    with pytest.raises(ValueError, match='checksum'):
        packages.import_package(broken)
    malicious = io.BytesIO()
    with zipfile.ZipFile(malicious, 'w') as archive:
        archive.writestr('../outside', b'no')
    malicious.seek(0)
    with pytest.raises(ValueError, match='Unsafe'):
        packages.import_package(malicious)
    assert not (source.parent / 'outside').exists()


def test_missing_dependency_fails_instead_of_exporting_incomplete_document(source):
    builder = packages.Builder()
    with pytest.raises(FileNotFoundError, match='boundary_csv'):
        builder.config('track:\n  boundary_csv: missing.csv\n', 'lap-qss')


def test_track_input_roundtrip_and_animation_pair(source, monkeypatch):
    from app.server import visual
    track = source / 'custom-track.csv'
    track.write_text('x,y\n0,0\n1,0\n')
    builder = packages.Builder()
    text = builder.config('track:\n  boundary_csv: custom-track.csv\n', 'racing-line')
    assert 'bundle://' in text
    study = studies.request({'action': 'create'})
    study['analyses'] = [{'id': 'line', 'name': 'Track', 'workflow_id': 'racing-line',
                          'config_text': 'track:\n  boundary_csv: custom-track.csv\n'}]
    result = sample_result(source)
    study['batches'] = [{'id': 'batch', 'status': 'succeeded', 'vehicles': copy.deepcopy(study['vehicles']),
                        'analyses': [], 'cases': [{'result': result, 'status': 'succeeded'}]}]
    studies._write(studies._path(study['id']), study)
    scenes = source / 'bobsim/visualization/results'
    scenes.mkdir(parents=True)
    (scenes / 'scene.yml').write_text('source:\n  result_id: original\n  simulation_id: line\n')
    (scenes / 'scene.npz').write_bytes(b'animation fixture')
    monkeypatch.setattr(visual, 'available_runs', lambda _: [{
        'id': 'scene', 'result_id': 'original', 'config': 'bobsim/visualization/results/scene.yml',
        'data': 'bobsim/visualization/results/scene.npz'}])
    exported = packages.export_package('study', study['id'])
    target, imported = receive(monkeypatch, source, (source / exported['path']).read_bytes())
    loaded = studies._read(imported['id'])
    config = yaml.safe_load(loaded['analyses'][0]['config_text'])
    assert (target / config['track']['boundary_csv']).read_bytes() == track.read_bytes()
    visual_config = next((target / 'bobsim/visualization/results').glob('imported_*.yml'))
    assert visual_config.with_suffix('.npz').read_bytes() == b'animation fixture'


def test_study_lap_dependency_ownership_roundtrip(source, monkeypatch):
    study = studies.request({'action': 'create', 'name': 'Lap study'})
    study['analyses'] = [
        {'id': 'a' * 32, 'name': 'Lap', 'workflow_id': 'lap-qss', 'config_text': '{}',
         'ggv_source_id': 'b' * 32, 'racing_line_source_id': 'c' * 32},
        {'id': 'b' * 32, 'name': 'GGV', 'workflow_id': 'ggv', 'config_text': '{}', 'parent_analysis_id': 'a' * 32},
        {'id': 'c' * 32, 'name': 'Line', 'workflow_id': 'racing-line', 'config_text': '{}',
         'parent_analysis_id': 'a' * 32}]
    studies._write(studies._path(study['id']), study)
    exported = packages.export_package('study', study['id'])
    _, imported = receive(monkeypatch, source, (source / exported['path']).read_bytes())
    loaded = studies._read(imported['id'])['analyses']
    lap, ggv, line = loaded
    assert imported['id'] != study['id']
    assert ggv['parent_analysis_id'] == line['parent_analysis_id'] == lap['id']
    assert lap['ggv_source_id'] == ggv['id']
    assert lap['racing_line_source_id'] == line['id']


def named_batch(source):
    study = studies.request({'action': 'create', 'name': 'Reference study'})
    study = studies._read(study['id'])
    analysis = {'id': 'analysis', 'name': 'Four post', 'workflow_id': 'four-post',
                'config_text': 'procedure:\n  heaveMagnitude: 0.03\n'}
    study['analyses'] = [analysis]
    study['batches'] = [dict(id='batch', status='succeeded', created_at=123,
        vehicles=copy.deepcopy(study['vehicles']), analyses=[copy.deepcopy(analysis)],
        cases=[dict(vehicle_id=study['vehicles'][0]['id'], analysis_id='analysis',
                    label='Baseline / Four post', status='succeeded', result=sample_result(source))])]
    studies._write(studies._path(study['id']), study)
    return study


def test_named_result_set_import_preserves_setup_and_rebases_results(source, monkeypatch):
    from app.server import study_runs
    study = named_batch(source)
    original = copy.deepcopy(study['batches'][0])
    payload = dict(id=study['id'], run_id='batch', kind='batch', name='Soft front springs',
                   description='Front roll stiffness comparison; nominal rear setup.')
    info = study_runs.update(payload)['runs'][0]
    assert info['name'] == payload['name']
    assert len(info['configuration']) == 64
    saved = studies._read(study['id'])['batches'][0]
    assert {k: v for k, v in saved.items() if k not in {'name', 'description'}} == original
    with pytest.raises(ValueError, match='name'):
        study_runs.update(dict(payload, name='   '))
    exported = packages.export_package('run', study['id'], 'batch')
    blob = (source / exported['path']).read_bytes()
    receiver = source.parent / 'run-receiver'
    receiver.mkdir()
    (receiver / 'vehicle.yml').write_bytes((source / 'vehicle.yml').read_bytes())
    monkeypatch.setattr(studies.data, 'ROOT', receiver)
    target = studies.request({'action': 'create', 'name': 'Current setup'})
    before = studies._read(target['id'])
    imported = packages.import_package(io.BytesIO(blob), target['id'])
    loaded = studies._read(target['id'])
    assert loaded['vehicles'] == before['vehicles']
    assert loaded['analyses'] == before['analyses']
    batch = loaded['batches'][0]
    assert batch['id'] != 'batch'
    assert batch['name'] == payload['name'] and batch['description'] == payload['description']
    assert batch['cases'][0]['vehicle_id'] == batch['vehicles'][0]['id']
    assert batch['cases'][0]['analysis_id'] == batch['analyses'][0]['id'] != 'analysis'
    case = batch['cases'][0]
    series = studies.series(dict(id=target['id'], batch=batch['id'], analysis_id=case['analysis_id'],
        vehicles=[case['vehicle_id']], source='Signals', x_axis='time', signal='roll'))
    assert series['traces'][0]['y'] == [0, 1]
    duplicate = packages.import_package(io.BytesIO(blob), target['id'])
    assert duplicate['run_id'] != imported['run_id']
    names = [r['selector_label'] for r in study_runs.catalog(target['id'])['runs']]
    assert names == ['Soft front springs', 'Soft front springs · 2']
    again = packages.export_package('run', target['id'], imported['run_id'])
    assert (receiver / again['path']).exists()


def test_native_result_set_roundtrip_captures_without_registering_code(source, monkeypatch):
    from app.server import operating_points, study_runs
    monkeypatch.setattr(operating_points, 'root', lambda: studies.data.ROOT / 'app/user_data/results/operating-points')
    study = studies.request({'action': 'create'})
    identity = 'a' * 32
    directory = operating_points._path(identity)
    directory.mkdir(parents=True)
    run = dict(id=identity, source_id='b'*32, label='Compiled vehicle', name='High speed YMD',
               description='Nominal tire and differential calibration', speeds=[20, 25],
               status='complete', cells={}, created=123, capture={'contract':'preserved'})
    (directory / 'run.json').write_text(json.dumps(run))
    (directory / 'v20').mkdir()
    (directory / 'v20/b0_d0.json').write_text('{"row":{"beta_deg":0},"state":[1,2,3]}')
    study = studies._read(study['id'])
    study['operating_points'] = dict(run_ids=[identity])
    studies._write(studies._path(study['id']), study)
    exported = packages.export_package('run', study['id'], identity, 'native')
    blob = (source / exported['path']).read_bytes()
    recipient = studies.request({'action': 'create', 'name': 'Imported calibration'})
    imported = packages.import_package(io.BytesIO(blob), recipient['id'])
    new_id = imported['run_id']
    assert new_id != identity
    assert studies._read(recipient['id'])['operating_points']['run_ids'] == [new_id]
    captured = json.loads((operating_points._path(new_id) / 'run.json').read_text())
    assert captured['capture'] == run['capture'] and captured['name'] == run['name']
    point = json.loads((operating_points._path(new_id) / 'v20/b0_d0.json').read_text())
    assert point == json.loads((directory / 'v20/b0_d0.json').read_text())
    assert operating_points.catalog()['sources'] == []
    assert study_runs.catalog(recipient['id'])['runs'][0]['name'] == 'High speed YMD'
    study_runs.update(dict(id=recipient['id'], run_id=new_id, kind='native',
                          name='Imported YMD', description='Comparison'))
    assert operating_points.catalog()['runs'][0]['name'] in {'High speed YMD', 'Imported YMD'}
    full = packages.export_package('study', recipient['id'])
    received = packages.import_package(io.BytesIO((source / full['path']).read_bytes()))
    assert study_runs.catalog(received['id'])['runs'][0]['name'] == 'Imported YMD'


def test_result_import_rejects_bad_archive_without_mutating_study(source):
    study = named_batch(source)
    exported = packages.export_package('run', study['id'], 'batch')
    blob = (source / exported['path']).read_bytes()
    before = studies._path(study['id']).read_bytes()
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        entries = {n: archive.read(n) for n in archive.namelist()}
    asset = next(n for n in entries if n != 'package.json')
    entries[asset] += b'corrupt'
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, 'w') as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    bad.seek(0)
    with pytest.raises(ValueError, match='checksum'):
        packages.import_package(bad, study['id'])
    assert studies._path(study['id']).read_bytes() == before
    with pytest.raises(ValueError, match='Open a study'):
        packages.import_package(io.BytesIO(blob))


def test_metric_artifact_survives_result_package_roundtrip(source, monkeypatch):
    from bobsim.reporting.metrics import Metrics
    from bobsim.studies.study_metrics import collect
    study = studies.request({'action': 'create', 'name': 'Metric archive'})
    result = sample_result(source)
    metrics = Metrics('four-post')
    metrics.add('elastic_roll_stiffness_front_Nm_per_rad', 20000)
    document = metrics.finish()
    path = source / result['workspace_result_path'] / 'files/study-metrics.json'
    path.write_text(json.dumps(document))
    result['files'].append(dict(label='Study Metrics', kind='json', path=path.relative_to(source).as_posix()))
    from bobsim.results.assemble import assemble
    results = assemble(document)
    result_path = path.with_name('study-results.json')
    result_path.write_text(json.dumps(results))
    result['files'].append(dict(label='Study Results', kind='json', path=result_path.relative_to(source).as_posix()))
    study['analyses'] = [dict(id='analysis', name='Four Post', workflow_id='four-post', config_text='{}')]
    study['batches'] = [dict(id='batch', status='succeeded', vehicles=copy.deepcopy(study['vehicles']),
                            analyses=copy.deepcopy(study['analyses']), cases=[dict(
                                vehicle_id=study['vehicles'][0]['id'], analysis_id='analysis',
                                label='Baseline', status='succeeded', result=result)])]
    studies._write(studies._path(study['id']), study)
    exported = packages.export_package('study', study['id'])
    payload = (source / exported['path']).read_bytes()
    target, imported = receive(monkeypatch, source, payload)
    run = studies._read(imported['id'])['batches'][0]['cases'][0]['result']
    assert collect(run, lambda s: target / s) == document
    from bobsim.studies.study_results import collect as collect_results
    assert collect_results(run, lambda s: target / s) == results
