"""Archive adapters for the common study-metric contract."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from bobsim.vehicle.yaml_io import safe_load

from bobsim.reporting.metrics import SCHEMA, Metrics, definition  # noqa: F401 -- public legacy adapter
from bobsim.reporting.metric_extractors import recorded_metrics, ggv_metrics, native_ymd_metrics

LABEL = 'Study Metrics'


def collect(run: dict, resolve) -> dict:
    """Load durable metrics, or reconstruct legacy records without changing files."""
    saved = next((f for f in run.get('files', []) if f['label'] == LABEL), None)
    if saved:
        document = json.loads(resolve(saved['path']).read_text(encoding='utf-8'))
        if document.get('schema') != SCHEMA:
            raise ValueError('Unsupported study metrics schema')
        return document
    return build(run, resolve)


def build(run: dict, resolve) -> dict:
    """Extract metrics from the exact archived outputs and input provenance."""
    metrics = Metrics(run.get('workflow', {}).get('id', 'unknown'), model=run.get('model'),
                      context={key: run[key] for key in ('simulation', 'action_wall_time_s', 'input_capture_phase')
                               if run.get(key) is not None})
    tables: list[tuple[str, list[dict]]] = []
    raw: list[tuple[str, list[dict]]] = []
    summaries: list[tuple[str, dict]] = []
    reports: list[tuple[str, dict]] = []
    for entry in run.get('files', []):
        label, kind = entry['label'], entry['kind']
        if not ((kind == 'csv' and ('metric' in label.lower() or label == 'Raw CSV'))
                or (kind == 'json' and label in {'Summary', 'Report Data', 'Racing line', 'Binary provenance'})):
            continue
        path = resolve(entry['path'])
        if not path.is_file():
            metrics.document['warnings'].append(f'Missing source: {label}')
            continue
        source = Path(entry['path']).name
        metrics.document['sources'].append(dict(file=source, label=label,
                                                sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        if kind == 'csv':
            with path.open(newline='', encoding='utf-8') as stream:
                rows = list(csv.DictReader(stream))
            (raw if label == 'Raw CSV' else tables).append((source, rows))
        else:
            data = json.loads(path.read_text(encoding='utf-8'))
            if label == 'Report Data':
                reports.append((source, data))
            elif label != 'Binary provenance':
                summaries.append((source, data))
    for key in ('vehicle_snapshot', 'config_snapshot'):
        if run.get(key):
            path = resolve(run[key])
            if path.is_file():
                metrics.document['sources'].append(dict(file=path.name, label=key,
                                                        sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
                if key == 'config_snapshot':
                    config = safe_load(path.read_text(encoding='utf-8')) or {}
                    metrics.document['context']['result_definitions'] = config.get('results', {})
                    metrics.document['context']['analysis_settings'] = {
                        k: config[k] for k in ('simulation', 'test', 'procedure', 'analysis', 'validation', 'sweep')
                        if k in config}
                    metrics.document['context']['report_selection'] = {
                        k: v for k, v in config.get('report', {}).items()
                        if any(word in k for word in ('metric_', 'representative', 'reference', 'fit_', 'window'))}
    recorded_metrics(metrics, tables, summaries, reports)
    if metrics.document['workflow'] == 'ggv':
        for source, rows in raw:
            ggv_metrics(metrics, rows, source)
    if metrics.document["workflow"] == "ymd" and (run.get("model") or {}).get("engine") == "BobLib.LiteDirect":
        from bobsim.reporting.envelope_results import compiled_ymd
        for source, rows in raw:
            native_ymd_metrics(metrics, compiled_ymd(rows))
    return metrics.finish()


def native(run: dict, directory: Path | None = None) -> dict:
    """Extract native YMD observations without loading heavy captured scenes."""
    metrics = Metrics('ymd', model=dict(engine='BobLib', method='native DAE',
                                       export=run.get('export'), wrapper_sha256=run.get('wrapper_sha256')),
                      context=dict(status=run['status'], speeds_mps=run['speeds'],
                                   cell_resolution='run.json with accepted coordinates from per-speed report.json',
                                   transient_validation=run.get('validation', 'Not recorded')))
    if directory is not None:
        for path in [directory / 'run.json', *sorted(directory.glob('v*/report.json'))]:
            if path.is_file():
                metrics.document['sources'].append(dict(file=path.relative_to(directory).as_posix(),
                                                        sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    native_ymd_metrics(metrics, run)
    return metrics.finish()
