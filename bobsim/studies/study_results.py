"""Portable result storage and read-only adaptation of older result archives."""
from __future__ import annotations

import json
import csv

from bobsim.studies import study_metrics
from bobsim.reporting.metrics import scalar
from bobsim.results.assemble import assemble
from bobsim.results.schema import validate

LABEL = 'Study Results'


def collect(run: dict, resolve) -> dict:
    """Read the saved contract or adapt a legacy archive without rewriting it."""
    entry = next((f for f in run.get('files', []) if f['label'] == LABEL), None)
    if entry:
        return validate(json.loads(resolve(entry['path']).read_text(encoding='utf-8')))
    return build(run, resolve, study_metrics.collect(run, resolve))


def build(run: dict, resolve, metrics: dict) -> dict:
    """Save curve declarations with scalars; large processed arrays stay in report data."""
    report = next((f for f in run.get('files', []) if f['label'] == 'Report Data'), None)
    pages = []
    if report and resolve(report['path']).is_file():
        data = json.loads(resolve(report['path']).read_text(encoding='utf-8'))
        pages = [dict(id=key, title=spec.get('title', key), conditions=spec.get('conditions', {}))
                 for key, spec in data.get('config', {}).get('plots', {}).items() if spec.get('enabled', True)]
    elif metrics['workflow'] in {'ggv', 'lap-qss', 'lap-transient', 'racing-line'} or (
            metrics["workflow"] == "ymd" and (run.get("model") or {}).get("engine") == "BobLib.LiteDirect"):
        tables = {}
        for entry in run.get('files', []):
            if entry['kind'] == 'csv' and entry['label'] in {'Raw CSV', 'QSS lap', 'Transient lap', 'Signals'}:
                path = resolve(entry['path'])
                if path.is_file():
                    with path.open(newline='', encoding='utf-8') as stream:
                        tables[entry['label']] = [{k: scalar(v) for k, v in row.items()}
                                                  for row in csv.DictReader(stream)]
        if metrics["workflow"] == "ymd":
            from bobsim.reporting.envelope_results import compiled_ymd, ymd
            plots, _ = ymd(compiled_ymd(tables.get("Raw CSV", [])))
        elif metrics['workflow'] == 'ggv':
            from bobsim.reporting.envelope_results import ggv
            plots, _ = ggv(tables.get('Raw CSV', []))
        else:
            from bobsim.reporting.lap_results import lap
            plots, _ = lap(tables)
        pages = [dict(id=key, title=spec['title'], conditions=spec.get('conditions', {}))
                 for key, spec in plots.items()]
    return assemble(metrics, pages)
