"""Render study comparisons with the same archived definitions as simulation reports."""
from __future__ import annotations

import base64
import copy
from io import BytesIO
import json
import re
import time
from uuid import uuid4

from app.server import studies, report_editor as editor
from bobsim.plotting.plot_engine import PlotEngine
from bobsim.plotting.plot_types.signal_plot import SignalPlot
from bobsim.results.assemble import assemble, project, view_definition

COLORS = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b",
          "#e377c2", "#7f7f7f", "#bcbd22", "#17becf", "#393b79", "#637939"]


def _runs(body: dict) -> tuple[dict, list[dict]]:
    study = studies._read(body["id"])
    batch = studies._find(study["batches"], body["batch"])
    batch.setdefault("study_name", study.get("name", "Study"))
    available = [c for c in batch["cases"] if c["analysis_id"] == body["analysis_id"] and c.get("result")]
    selected = body.get("vehicles", [c["vehicle_id"] for c in available][:12])
    if not isinstance(selected, list) or not 1 <= len(selected) <= 12:
        raise ValueError("Select between one and twelve vehicles")
    cases = [c for c in available if c["vehicle_id"] in selected]
    if len(cases) != len(set(selected)):
        raise ValueError("Some selected vehicles have no saved results for this simulation")
    reference = body.get("reference")
    if reference is not None:
        if reference not in selected:
            raise ValueError("The reference vehicle must be included in the comparison")
        cases.sort(key=lambda case: case["vehicle_id"] != reference)
    return batch, cases


def _inputs(case: dict) -> tuple[dict, dict, list]:
    config, result, warnings = editor._inputs(studies.data, case["result"], None)
    directory = case["result"].get("workspace_result_path")
    recipe = studies.data._safe_repo_path(directory) / "report-layout.json" if directory else None
    if recipe and recipe.is_file():
        config["plots"] = json.loads(recipe.read_text())["plots"]
    return config, result, warnings


def _group_notices(entries: list[tuple[str, str]], labels: list[str]) -> list[str]:
    """Group identical method notes without losing their vehicle scope."""
    grouped: dict[str, list[str]] = {}
    for label, notice in entries:
        if label not in grouped.setdefault(notice, []):
            grouped[notice].append(label)
    return [("All selected vehicles" if set(owners) == set(labels) else "; ".join(owners)) + ": " + notice
            for notice, owners in grouped.items()]


def comparison_page(batch: dict, cases: list[dict], name: str) -> tuple[dict, dict, list[str]]:
    """Compare each vehicle's recorded curves under compatible archived axes.

    Notes
    -----
    Reference layout is preferred. A page recorded only for another selected
    vehicle remains available, with missing cases explicitly identified. Curves
    and operating conditions always come from their owning vehicle.
    """
    inputs = [(case, *_inputs(case)) for case in cases]
    template = next((config['plots'][name] for _, config, _, _ in inputs
                     if name in config.get('plots', {}) and config['plots'][name].get('enabled', True)), None)
    if template is None:
        raise ValueError("Choose an available report page")
    page = copy.deepcopy(template)
    page["enabled"] = True
    page.pop("skip_if_missing", None)
    original = copy.deepcopy(page.get("subplots", [page]))
    destination = page.get("subplots", [page])
    series: dict = {}
    warnings: list[str] = []
    input_notices: list[tuple[str, str]] = []
    vehicles = {v["id"]: v["name"] for v in batch.get("vehicles", [])}
    color_index = {v["id"]: i for i, v in enumerate(batch.get("vehicles", []))}
    curves: list[list[dict]] = [[] for _ in original]
    for case, config, result, notices in inputs:
        label = vehicles.get(case["vehicle_id"], case["label"])
        input_notices.extend((case["label"], notice) for notice in notices)
        source_page = config.get('plots', {}).get(name)
        if source_page is None or not source_page.get('enabled', True):
            warnings.append(f'{label}: this quantity was not recorded or is disabled')
            continue
        source_panels = source_page.get('subplots', [source_page])
        if len(source_panels) != len(original) or source_page.get('conditions', {}) != page.get('conditions', {}):
            warnings.append(f'{label}: plot layout or operating conditions differ; comparison omitted')
            continue
        for index, sub in enumerate(original):
            source_sub = source_panels[index]
            # Axis labels and conversions are the archived unit contract. Do not
            # put differently transformed coordinates on a shared axis.
            def axes(spec):
                return [(spec[a].get('label', spec[a]['key']), spec[a].get('scale', 1),
                         spec[a].get('offset', 0)) for a in ('x', 'y')]
            if axes(source_sub) != axes(sub):
                warnings.append(f"{label} / {sub.get('title', name)}: axis definitions differ; comparison omitted")
                continue
            try:
                items = SignalPlot().get_xy(result, source_sub)
            except (KeyError, TypeError, ValueError) as error:
                warnings.append(f"{label} / {sub.get('title', name)}: unavailable ({error})")
                continue
            if not any(len(item["x"]) for item in items):
                warnings.append(f"{label} / {sub.get('title', name)}: no finite recorded samples")
            for number, item in enumerate(items):
                if not len(item["x"]):
                    continue
                prefix = f"{case['vehicle_id']}:{index}:{number}"
                series[prefix + ':x'], series[prefix + ':y'] = item['x'], item['y']
                styles = ('style', 'fit', 'alpha', 'marker', 'markersize', 'linewidth',
                          'linestyle', 'speed_mps', 'envelope')
                curve = {key: item[key] for key in styles
                         if item.get(key) is not None}
                curve.update(x={**sub['x'], 'key': prefix + ':x', 'scale': 1, 'offset': 0},
                             y={**sub['y'], 'key': prefix + ':y', 'scale': 1, 'offset': 0},
                             vehicle_label=label, label=label + (f" · {item['label']}" if item.get('label') else ''),
                             color=(item.get('color') if len(cases) == 1 and item.get('color') else
                                    COLORS[color_index.get(case['vehicle_id'], 0) % len(COLORS)]))
                curves[index].append(curve)
    for index, sub in enumerate(destination):
        if not curves[index]:
            raise ValueError(f"{sub.get('title', name)} has no recorded data in the selected vehicles")
        sub.update(curves[index][0])
        sub['overlay'] = curves[index][1:]
    warnings.extend(_group_notices(input_notices, [case['label'] for case in cases]))
    return page, {'series': series}, list(dict.fromkeys(warnings))


def report(body: dict) -> dict:
    """List, preview or export report pages without changing archived results."""
    if body.get('run_kind') == 'native':
        return _native_report(body)
    batch, cases = _runs(body)
    if body.get('action') == 'metrics':
        from bobsim.studies.study_metrics import collect
        return {'cases': [dict(vehicle_id=c['vehicle_id'], label=c['label'],
                               metrics=collect(c['result'], studies.data._safe_repo_path)) for c in cases]}
    if body.get('action') == 'results':
        from bobsim.studies.study_results import collect
        return {'cases': [dict(vehicle_id=c['vehicle_id'], label=c['label'],
                               results=project(collect(c['result'], studies.data._safe_repo_path),
                                               body.get('scope', 'all'))) for c in cases]}
    if body.get('action') == 'data':
        from bobsim.reporting.interactive import plot_data
        page, result, notices = comparison_page(batch, cases, body['page'])
        return {**plot_data(page, result), 'warnings': notices}
    inputs = [_inputs(case) for case in cases]
    warnings: list[str] = []
    plots: dict = {}
    for config, _, _ in inputs:
        for key, page in config.get('plots', {}).items():
            if page.get('enabled', True):
                plots.setdefault(key, page)
    pages = [{'id': key, 'title': page.get('title', key), 'layout': page.get('layout', 'single'),
              'conditions': page.get('conditions', {})}
             for key, page in plots.items() if page.get('enabled', True)]
    workflow = cases[0]['result'].get('workflow', {}).get('id', 'unknown')
    for page in pages:
        page['quantity'] = view_definition(workflow, page)
    if body.get('action', 'load') == 'load':
        diagnostics = []
        input_notices: list[tuple[str, str]] = []
        for case, (case_config, result, notices) in zip(cases, inputs):
            summary = result.get("summary", {})
            metrics = [(key, value) for key, value in summary.items()
                       if re.search(r"settled|converg|residual|accept|reject|fail|contact|valid", key, re.I)
                       and isinstance(value, (int, float, str, bool))]
            diagnostics.append({"vehicle": case["label"], "metrics": metrics,
                                "criteria": case_config.get("validation") or {},
                                "notes": case_config.get("report", {}).get("notes") or []})
            input_notices.extend((case["label"], notice) for notice in notices)
        warnings.extend(_group_notices(input_notices, [case["label"] for case in cases]))
        return {'pages': pages, 'warnings': list(dict.fromkeys(warnings)), 'diagnostics': diagnostics,
                'reference': cases[0]['label'], 'has_report': bool(pages)}
    return _render(body, pages, lambda name: comparison_page(batch, cases, name),
                   overview=(batch, cases))


def _overview(pdf, batch: dict, cases: list[dict]) -> None:
    """Identify the selected archived configurations and key results ahead of the plots."""
    from matplotlib.figure import Figure
    from app.server.study_variants import changes

    vehicles = {v["id"]: v for v in batch.get("vehicles", [])}
    analysis = next((a["name"] for a in batch.get("analyses", []) if a["id"] == cases[0]["analysis_id"]),
                    cases[0]["label"].partition(" / ")[2] or "Simulation")
    stamp = time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(batch["created_at"])) if "created_at" in batch else ""
    for start in range(0, len(cases), 4):
        fig = Figure(figsize=(11.7, 8.3))

        def line(y, value, size=11, limit=90):
            text = " ".join(str(value).split())
            fig.text(.07, y, text if len(text) <= limit else text[:limit-1] + "…",
                     fontsize=size, color="#152a40", parse_math=False)

        line(.92, f"BobSim    /    Run {batch['id'][:8]}    /    {stamp}", 10)
        line(.84, batch["study_name"], 20, 45)
        line(.78, analysis, 14, 64)
        for index, case in enumerate(cases[start:start + 4]):
            entry = vehicles.get(case["vehicle_id"], {})
            vehicle = entry.get("vehicle", {})
            y = .69 - .17 * index
            line(y, entry.get("name", case["label"]), 14, 65)
            details = [vehicle.get("vehicle", {}).get("name", "")]
            mass = vehicle.get("sprung_mass", {}).get("mass_kg")
            if mass is not None:
                details.append(f"Sprung mass {mass} kg")
            for file in case["result"].get("files", []):
                if file.get("label") == "Summary":
                    path = studies.data._safe_repo_path(file["path"])
                    if path.is_file():
                        lap = json.loads(path.read_bytes()).get("optimized_qss_lap_time_s")
                        if isinstance(lap, (int, float)):
                            details.insert(0, f"QSS lap time {lap:.3f} s")
                    break
            line(y - .04, "   ·   ".join(filter(None, details)))
            delta = changes(entry.get("baseline", vehicle), vehicle)
            for i, item in enumerate(delta[:2]):
                field = item["path"].removeprefix("vehicle.")
                line(y - .078 - .032*i, f"{field}    {item['before']} → {item['after']}", 10)
            if len(delta) > 2:
                line(y - .14, f"{len(delta) - 2} additional changes in the archived vehicle", 9)
        pdf.savefig(fig)


def _render(body: dict, pages: list[dict], page_inputs, *, description: str = '', overview=None) -> dict:
    """Render the same selected plot definitions for every result source."""
    from matplotlib import pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    warnings: list[str] = []
    action = body.get('action')
    if action not in {'preview', 'export'}:
        raise ValueError('Unknown study report action')
    names = [body['page']] if action == 'preview' else [p['id'] for p in pages]
    if not names:
        raise ValueError('This saved run has no editable report pages; open its archived PDF instead')
    with editor._RENDER_LOCK:
        before = set(plt.get_fignums())
        try:
            figures = []
            for name in names:
                page, result, notices = page_inputs(name)
                warnings.extend(notices)
                figures.extend(PlotEngine({'plots': {name: page}}).render(result))
            if action == 'preview':
                fig = figures[0][1]
                if body.get('theme') in {'dark', 'light'}:
                    editor._preview_theme(fig, body['theme'])
                buffer = BytesIO()
                fig.savefig(buffer, format='png', dpi=110)
                return {'image': 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode(),
                        'warnings': list(dict.fromkeys(warnings))}
            directory = studies.root() / 'exports' / uuid4().hex
            directory.mkdir(parents=True)
            target = directory / 'study-report.pdf'
            with PdfPages(target) as pdf:
                pdf.infodict()['Title'] = 'BobSim study results'
                pdf.infodict()['Subject'] = description
                if overview:
                    _overview(pdf, *overview)
                for _, fig in figures:
                    if description:
                        fig.text(.04, .025, description, fontsize=7, wrap=True)
                    pdf.savefig(fig)
            return {'path': target.relative_to(studies.data.ROOT).as_posix(),
                    'warnings': list(dict.fromkeys(warnings))}
        finally:
            for number in set(plt.get_fignums()) - before:
                plt.close(number)


def _native_report(body: dict) -> dict:
    """Adapt an attached native calibration to the common report contract."""
    from app.server import operating_points
    from bobsim.reporting.envelope_results import ymd
    study = studies._read(body['id'])
    if body.get('batch') not in study.get('operating_points', {}).get('run_ids', []):
        raise ValueError('This result archive is not attached to the study')
    run = operating_points.status(body['batch'])
    if run['status'] in {'queued', 'running'}:
        raise ValueError('Wait for the run to finish before exporting its report')
    if body.get('action') in {'metrics', 'results'}:
        from bobsim.studies.study_metrics import native
        path = operating_points._path(run['id']) / 'study-metrics.json'
        metrics = json.loads(path.read_text()) if path.exists() else native(run, path.parent)
        if body['action'] == 'results':
            from bobsim.results.schema import validate
            saved = path.with_name('study-results.json')
            pages = [dict(id=f'ymd_v{v:g}', title=f'Yaw moment · {v:g} m/s') for v in run['speeds']]
            result = validate(json.loads(saved.read_text())) if saved.exists() else assemble(metrics, pages)
            return {'cases': [dict(vehicle_id=run['id'], label=run['label'],
                                  results=project(result, body.get('scope', 'all')))]}
        return {'cases': [dict(vehicle_id=run['id'], label=run['label'],
                               metrics=metrics)]}
    plots, result = ymd(run)
    pages = [dict(id=key, title=page['title'], layout=page['layout']) for key, page in plots.items()]
    accepted = sum(c.get('accepted') is True for c in run['cells'].values())
    note = (f"{run['label']} · compiled calibration · {run['status']} · "
            f"{accepted}/{len(run['speeds']) * 117} accepted points. "
            'DAE residual and physical acceptance; transient validation is separate.')
    if body.get('action', 'load') == 'load':
        return dict(pages=pages, warnings=[note], diagnostics=[], reference=run['label'], has_report=bool(pages))

    def inputs(name):
        if name not in plots:
            raise ValueError('Choose an available report page')
        return plots[name], result, [note]

    return _render(body, pages, inputs, description=note)
