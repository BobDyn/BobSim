"""Descriptive identities for archived result sets, independent of their dates."""
from __future__ import annotations

import copy
import hashlib
import json

from app.server import studies


def describe(batch: dict) -> dict:
    """Describe the immutable inputs of a standard study result set."""
    vehicle_ids = {c.get('vehicle_id') for c in batch['cases']}
    analysis_ids = {c.get('analysis_id') for c in batch['cases']}
    vehicles = [v for v in batch.get('vehicles', []) if v['id'] in vehicle_ids]
    analyses = [a for a in batch.get('analyses', []) if a['id'] in analysis_ids]
    vehicle_names = [v['name'] for v in vehicles]
    analysis_names = [a['name'] for a in analyses]
    config = {'vehicles': [v['vehicle'] for v in vehicles],
              'analyses': [a['config_text'] for a in analyses]}
    digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    from app.server.study_variants import configurations
    return dict(id=batch['id'], kind='batch', name=batch.get('name') or
                (', '.join(analysis_names) or 'Archived results'),
                description=batch.get('description', ''), vehicles=vehicle_names,
                variants=configurations(vehicles),
                analyses=analysis_names, workflow_ids=list(dict.fromkeys(a['workflow_id'] for a in analyses)),
                configuration=batch.get('configuration') or digest, status=batch['status'],
                created=batch.get('created_at'), duration_s=batch.get('duration_s'),
                started_at=batch.get('started_at'), ended_at=batch.get('ended_at'),
                cases=len(batch['cases']), setups=[dict(name=a['name'], config=a['config_text']) for a in analyses])


def native_description(run: dict) -> dict:
    """Describe an archived native calibration and its operating range."""
    speeds = ', '.join(f'{v:g}' for v in run['speeds']) + ' m/s'
    return dict(id=run['id'], kind='native', name=run.get('name') or f"{run['label']} · {speeds}",
                description=run.get('description', ''), vehicles=[run['label']], analyses=['YMD'],
                workflow_ids=['ymd'],
                configuration=run.get('wrapper_sha256', ''), status=run['status'],
                created=run.get('created'), duration_s=run.get('wall_s'),
                setups=[dict(name='Operating range', config=speeds)])


def unique_names(entries: list[dict]) -> list[dict]:
    """Distinguish repeated names with stable list ordinals, never timestamps."""
    counts: dict[str, int] = {}
    for entry in entries:
        name = entry['name']
        counts[name] = counts.get(name, 0) + 1
        entry['selector_label'] = name if counts[name] == 1 else f'{name} · {counts[name]}'
    return entries


def catalog(identity: str) -> dict:
    """List result sets attached to a study without loading plot data."""
    study = studies._read(identity)
    entries = [describe(b) for b in study['batches']]
    entries.extend(native_entries(study))
    return {'runs': unique_names(entries)}


def native_entries(study: dict) -> list[dict]:
    """Read native archive metadata without constructing points or plots."""
    from app.server import operating_points
    entries = []
    for run_id in study.get('operating_points', {}).get('run_ids', []):
        run = json.loads((operating_points._path(run_id) / 'run.json').read_text())
        entries.append(native_description(run))
    return entries


def update(payload: dict) -> dict:
    """Edit descriptive metadata only; archived inputs and outputs stay immutable."""
    from app.server import operating_points
    name, description = payload.get('name'), payload.get('description', '')
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 180:
        raise ValueError('Enter a result-set name of 1–180 characters')
    if not isinstance(description, str) or len(description) > 4000:
        raise ValueError('Description must be at most 4,000 characters')
    with studies._LOCK:
        study = studies._read(payload['id'])
        if payload['kind'] == 'batch':
            entry = studies._find(study['batches'], payload['run_id'])
            if entry['status'] in {'queued', 'running'}:
                raise ValueError('Wait for this result set to finish')
            entry.update(name=name.strip(), description=description.strip())
            studies._write(studies._path(study['id']), study)
        elif payload['kind'] == 'native':
            if payload['run_id'] not in study.get('operating_points', {}).get('run_ids', []):
                raise ValueError('Result set is not in this study')
            with operating_points._LOCK:
                entry = operating_points.status(payload['run_id'])
                if entry['status'] == 'running':
                    raise ValueError('Wait for this result set to finish')
                path = operating_points._path(entry['id']) / 'run.json'
                saved = json.loads(path.read_text())
                saved.update(name=name.strip(), description=description.strip())
                operating_points._write(path, saved)
                if entry['id'] in operating_points._LIVE:
                    operating_points._LIVE[entry['id']].update(name=name.strip(), description=description.strip())
        else:
            raise ValueError('Unknown result-set kind')
    return catalog(payload['id'])


def snapshot(study: dict, run_id: str, kind: str) -> dict:
    """Build a package containing only the selected archived result set."""
    result = dict(id=study['id'], name=study['name'], vehicles=[], analyses=[], batches=[])
    if kind == 'batch':
        batch = copy.deepcopy(studies._find(study['batches'], run_id))
        metadata = describe(batch)
        batch.setdefault('name', metadata['name'])
        batch.setdefault('configuration', metadata['configuration'])
        result.update(name=batch['name'], batches=[batch])
    elif kind == 'native' and run_id in study.get('operating_points', {}).get('run_ids', []):
        result['operating_points'] = {'run_ids': [run_id]}
    else:
        raise ValueError('Result set is not in this study')
    return result
