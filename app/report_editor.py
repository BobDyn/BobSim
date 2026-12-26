"""Edit report layouts and render archived signals without running a solver."""
from __future__ import annotations

import base64
from collections import OrderedDict
import copy
from io import BytesIO
import json
from pathlib import Path
import threading
import sys
from typing import Any
from uuid import uuid4

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import pandas as pd
import yaml

from common.plotting.plot_engine import PlotEngine
from common.reporting.editable import validate_plots
from common.file_cache import file_stamp
from common.yaml_io import safe_load

_RENDER_LOCK = threading.RLock()
_INPUT_LOCK = threading.RLock()
_INPUT_CACHE: OrderedDict[tuple, tuple[tuple[dict, dict, list[str]], int]] = OrderedDict()
_INPUT_CACHE_BYTES = 64 * 1024 * 1024


def _input_size(value: Any) -> int:
    """Measure retained input containers once, without counting shared objects twice."""
    seen: set[int] = set()
    pending = [value]
    size = 0
    while pending:
        item = pending.pop()
        identity = id(item)
        if identity in seen:
            continue
        seen.add(identity)
        size += sys.getsizeof(item)
        if isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, (list, tuple)):
            pending.extend(item)
    return size


def _context(body: dict) -> tuple[Any, dict | None, dict | None, Path]:
    from app import data_services as ds
    key = ds._active_vehicle_workspace_key()
    if body.get("vehicle_key") != key:
        raise ValueError("The active vehicle changed. Reopen the report editor.")
    runs = ds.saved_results_payload(key)["results"]
    run = next((r for r in runs if r["id"] == body.get("result_id")), None)
    if body.get("result_id") and run is None:
        raise ValueError("Saved run not found for this vehicle.")
    sim_path = ds._vehicle_workspace_dir(key) / "simulations.json"
    simulations = json.loads(sim_path.read_text()) if sim_path.exists() else []
    sim = next((s for s in simulations if s["id"] == body.get("simulation_id")), None)
    if body.get("simulation_id") and sim is None:
        raise ValueError("Simulation no longer exists.")
    if sim and run and (run.get("simulation") or {}).get("id") != sim["id"]:
        raise ValueError("Choose a saved run from this simulation.")
    if not run and not sim:
        raise ValueError("Choose a simulation or saved run.")
    directory = (ds._safe_repo_path(run["workspace_result_path"]) if run else
                 ds._vehicle_workspace_dir(key) / "report-layouts" / sim["id"])
    return ds, run, sim, directory


def _inputs(ds: Any, run: dict | None, sim: dict | None) -> tuple[dict, dict, list[str]]:
    if run is None:
        return _read_inputs(ds, run, sim)
    paths = [ds._safe_repo_path(f["path"]) for f in run["files"] if f["kind"] in {"json", "csv"}]
    paths += [ds._safe_repo_path(run[k]) for k in ("config_snapshot", "vehicle_snapshot") if run.get(k)]
    key = (str(ds.ROOT), json.dumps(run, sort_keys=True), tuple((str(p), file_stamp(p)) for p in paths))
    with _INPUT_LOCK:
        cached = _INPUT_CACHE.get(key)
        if cached is not None:
            _INPUT_CACHE.move_to_end(key)
    if cached is None:
        value = _read_inputs(ds, run, sim)
        size = _input_size(value)
        # A comparison supports twelve vehicles. Three entries caused every page
        # of a four-vehicle report to evict and reread the preceding page's data.
        if size <= _INPUT_CACHE_BYTES and key[-1] == tuple((str(p), file_stamp(p)) for p in paths):
            with _INPUT_LOCK:
                _INPUT_CACHE.pop(key, None)
                while _INPUT_CACHE and (len(_INPUT_CACHE) >= 12 or
                        sum(entry[1] for entry in _INPUT_CACHE.values()) + size > _INPUT_CACHE_BYTES):
                    _INPUT_CACHE.popitem(last=False)
                _INPUT_CACHE[key] = (value, size)
    else:
        value = cached[0]
    config, result, warnings = value
    return copy.deepcopy(config), result, list(warnings)


def _read_inputs(ds: Any, run: dict | None, sim: dict | None) -> tuple[dict, dict, list[str]]:
    config = safe_load(sim["config_text"]) if sim else {}
    workflow = (run or {}).get("workflow", {}).get("id") or (sim or {}).get("workflow_id")
    envelope_rows = None
    lap_tables = {}
    result: dict = {"series": {}}
    warnings: list[str] = []
    if run:
        bundle = next((f for f in run["files"] if f["label"] == "Report Data"), None)
        if bundle:
            data = json.loads(ds._safe_repo_path(bundle["path"]).read_text())
            config, result = data["config"], data["result"]
        else:
            config = (safe_load(ds._safe_repo_path(run["config_snapshot"]).read_text())
                      if run.get("config_snapshot") else {})
            warnings.append("This older run has no processed report snapshot. Recorded CSV signals are available; "
                            "missing processed signals are marked below.")
        if not bundle and run.get("workflow", {}).get("id") == "four-post":
            signals = next((f for f in run["files"] if f["label"] == "Signals"), None)
            provenance = next((f for f in run["files"] if f["label"].lower() == "binary provenance"), None)
            if signals and provenance and run.get("vehicle_snapshot"):
                from simulations.response.native.four_post import apply_force_results
                from simulations.response.mbd.four_post.four_post_eval_sim import FourPostEvalSim
                recorded = pd.read_csv(ds._safe_repo_path(signals["path"]))
                vehicle = safe_load(ds._safe_repo_path(run["vehicle_snapshot"]).read_text())
                native = json.loads(ds._safe_repo_path(provenance["path"]).read_text())
                if native.get("iterations") and native.get("force_based"):
                    summary, series = FourPostEvalSim(config).summarize(
                        {str(k): v for k, v in recorded.to_dict("list").items()}, vehicle=vehicle)
                    result = {"summary": summary, "series": series}
                    apply_force_results(result, native["iterations"][-1], native["force_based"])
                    warnings = ["Plot data reconstructed from this run's archived signals, vehicle and force results."]
        for file in run["files"]:
            if file["kind"] != "csv" or "metric" in file["label"].lower():
                continue
            frame = pd.read_csv(ds._safe_repo_path(file["path"]))
            if workflow in {'lap-qss', 'lap-transient', 'racing-line'} and file['label'] in {
                    'QSS lap', 'Transient lap', 'Signals'}:
                lap_tables[file['label']] = frame.apply(pd.to_numeric, errors='coerce').to_dict('records')
            if (workflow == "ymd" and file["label"] == "Raw CSV"
                    and (run.get("model") or {}).get("engine") == "BobLib.LiteDirect"):
                from common.reporting.envelope_results import compiled_ymd, ymd
                plots, native_grid = ymd(compiled_ymd(frame.to_dict("records")))
                config["plots"] = {**plots, **config.get("plots", {})}
                result["series"].update(native_grid["series"])
                warnings = []
            if workflow == 'ggv' and file['label'] == 'Raw CSV':
                envelope_rows = frame.apply(pd.to_numeric, errors='coerce').to_dict('records')
            numeric = frame.apply(pd.to_numeric, errors="coerce").dropna(axis=1, how="all")
            prefix = "raw:" if file["label"] == "Signals" else f"raw:{file['label']}:"
            result["series"].update({prefix + str(k): v for k, v in numeric.to_dict("list").items()})
    if lap_tables:
        from common.reporting.lap_results import lap
        lap_plots, lap_recorded = lap(lap_tables)
        config['plots'] = {**lap_plots, **config.get('plots', {})}
        result['series'].update(lap_recorded['series'])
        warnings = ['Curves use archived coordinates and SI values. QSS path-axis acceleration and '
                    'transient body-axis acceleration remain separate; '
                    'no frame conversion or measured alignment applied.']
    if workflow == "ggv" and envelope_rows is not None:
        from common.reporting.envelope_results import ggv
        envelope_plots, envelope = ggv(envelope_rows)
        config['plots'] = {**envelope_plots, **config.get('plots', {})}
        # Older snapshots lack velocity metadata. Retain their saved axis/style
        # definitions while attaching coordinates to matching recorded curves.
        speeds = {curve['x']['key']: curve.get('speed_mps')
                  for page in envelope_plots.values() for curve in [page, *page.get('overlay', [])]}
        for name, page in config['plots'].items():
            if name in envelope_plots:
                page['conditions'] = envelope_plots[name].get('conditions', {})
            for curve in [page, *page.get('overlay', [])]:
                speed = speeds.get(curve.get('x', {}).get('key'))
                if speed is not None:
                    curve['speed_mps'] = speed
        result['series'].update(envelope['series'])
        result['envelope_topology'] = envelope['envelope_topology']
        warnings = ['GGV plots reconstructed from archived samples. '
                    'Feasibility flags and missing-point gaps are retained.']
    if workflow == "four-post" and not config.get("report", {}).get("custom_plots"):
        from simulations.response.native.four_post import report_plots
        config["plots"] = report_plots(config)
        if run and "lltd_cornering_equilibrium_vs_roll" not in result["series"] and run.get("vehicle_snapshot"):
            archived_signals = {key[4:]: value for key, value in result["series"].items() if key.startswith("raw:")}
            if "time" in archived_signals and "frKnC.fy" in archived_signals:
                from simulations.response.mbd.four_post.four_post_eval_sim import FourPostEvalSim
                vehicle = safe_load(ds._safe_repo_path(run["vehicle_snapshot"]).read_text())
                _, updated = FourPostEvalSim(config).summarize(archived_signals, vehicle=vehicle)
                for key, values in updated.items():
                    if key.startswith("lltd_equilibrium_") or key in (
                            "lltd_nominal_elastic_vs_roll", "lltd_cornering_equilibrium_vs_roll"):
                        result["series"][key] = values
                warnings.append("LLTD equilibrium reconstructed from archived MBD rig responses. "
                                "Uses force-linear response at nominal ride height and lumped axle masses; "
                                "it is not a full-vehicle DAE trim or tire-grip limit.")
    return config, result, warnings


def _references(page: dict) -> set[str]:
    keys = set()
    for sub in page.get("subplots", [page]):
        overlays = sub.get("overlay", [])
        if isinstance(overlays, dict):
            overlays = [overlays]
        for curve in [sub, *overlays]:
            for axis in ("x", "y"):
                key = curve.get(axis, {}).get("key")
                if key:
                    keys.add(key)
    return keys


def report_editor(body: dict) -> dict:
    """Load, save, preview or export the editable report for a saved run."""
    from app import data_services as data_services
    with data_services._SIMULATION_LOCK:
        ds, run, sim, directory = _context(body)
        config, result, warnings = _inputs(ds, run, sim)
        recipe = directory / "report-layout.json"
        action = body.get("action", "load")
        if body.get("from_setup") and sim:
            config = yaml.safe_load(sim["config_text"])
            if sim["workflow_id"] == "four-post":
                from simulations.response.native.four_post import report_plots
                config["plots"] = report_plots(config)
        if action == "load":
            plots = (json.loads(recipe.read_text())["plots"]
                     if recipe.exists() and not body.get("from_setup") else config.get("plots", {}))
            signals = [{"key": k, "grouped": isinstance(v, dict),
                        "samples": sum(len(a) for a in v.values()) if isinstance(v, dict) else len(v)}
                       for k, v in result["series"].items() if isinstance(v, (dict, list)) or hasattr(v, "shape")]
            missing = (sorted(set().union(*(_references(p) for p in plots.values())) - result["series"].keys())
                       if plots else [])
            return {"plots": plots, "defaults": config.get("plots", {}), "signals": signals,
                    "warnings": warnings, "missing": missing, "has_results": bool(run),
                    "can_reuse": bool(sim) and ((sim or {}).get("workflow_id") in
                        {"four-post", "steady-state", "ramp-steer", "transient", "mbd-step-steer"}),
                    "title": (run or sim or {}).get("label", (sim or {}).get("name", "Report"))}
        if action == "yaml":
            return {"yaml": yaml.safe_dump(body.get("plots", {}), sort_keys=False)}
        if action == "parse-yaml":
            return {"plots": validate_plots(yaml.safe_load(body.get("yaml", "")))}
        plots = validate_plots(body.get("plots"))
        if action == "save":
            if body.get("reuse"):
                if not sim:
                    raise ValueError("Select a simulation to reuse this layout.")
                ds.simulation_workspace("report-layout",
                                        {"id": sim["id"], "vehicle_key": body["vehicle_key"], "plots": plots})
            directory.mkdir(parents=True, exist_ok=True)
            temporary = recipe.with_suffix(".tmp")
            temporary.write_text(json.dumps({"plots": plots}, indent=2, allow_nan=False))
            temporary.replace(recipe)
            return {"saved": True}
        if action not in {"preview", "export"}:
            raise ValueError("Unknown report editor action.")
        if not run:
            raise ValueError("Run the simulation to preview recorded signals.")
        selected = body.get("page")
        render_plots = {selected: plots[selected]} if action == "preview" and selected in plots else plots
        render_plots = copy.deepcopy(render_plots)
        for name, page in render_plots.items():
            if action == "preview":
                page["enabled"] = True
            if page.get("enabled", True):
                missing = _references(page) - result["series"].keys()
                if missing:
                    raise ValueError(f"{name}: signals not recorded in this run: " + ", ".join(sorted(missing)))
                page.pop("skip_if_missing", None)
        with _RENDER_LOCK:
            figures = []
            try:
                before_figures = set(plt.get_fignums())
                figures = list(PlotEngine({"plots": render_plots}).render(result))
                if not figures:
                    raise ValueError("Enable at least one report page.")
                if action == "preview":
                    fig = figures[0][1]
                    theme = body.get("theme")
                    if theme in {"dark", "light"}:
                        _preview_theme(fig, theme)
                    fig.set_dpi(125)
                    fig.canvas.draw()
                    renderer = fig.canvas.get_renderer()
                    labels = []
                    for index, ax in enumerate(fig.axes):
                        for kind, label in (("title", ax.title), ("x", ax.xaxis.label), ("y", ax.yaxis.label)):
                            bounds = label.get_window_extent(renderer).transformed(fig.transFigure.inverted())
                            labels.append({"sub": index, "kind": kind, "x": bounds.x0, "y": 1 - bounds.y1,
                                           "width": bounds.width, "height": bounds.height})
                    buffer = BytesIO()
                    fig.savefig(buffer, format="png", dpi=125)
                    boxes = [{"x": ax.get_position().x0, "y": 1 - ax.get_position().y1,
                              "width": ax.get_position().width, "height": ax.get_position().height}
                             for ax in fig.axes]
                    return {"image": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode(),
                            "axes": boxes, "labels": labels}
                output_dir = directory / "report-exports" / uuid4().hex
                output_dir.mkdir(parents=True)
                target = output_dir / "report.pdf"
                with PdfPages(target) as pdf:
                    for _, fig in figures:
                        pdf.savefig(fig)
                (output_dir / "layout.yml").write_text(yaml.safe_dump(plots, sort_keys=False))
                return {"path": target.relative_to(ds.ROOT).as_posix(),
                        "layout_path": (output_dir / "layout.yml").relative_to(ds.ROOT).as_posix()}
            finally:
                for number in set(plt.get_fignums()) - before_figures:
                    plt.close(number)


def _preview_theme(fig: Any, theme: str) -> None:
    """Style only the interactive preview; PDF figures retain print styling."""
    dark = theme == "dark"
    surface, ink, muted, border = (("#131720", "#dfdfd6", "#98989f", "#2e3340") if dark else
                                   ("#ffffff", "#26262c", "#67676c", "#e2e2e3"))
    fig.set_facecolor(surface)
    if fig._suptitle:
        fig._suptitle.set_visible(False)
    from matplotlib.colors import to_hex
    colors = dict(zip(["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd"],
                      ["#4ea1ff", "#f9b44e", "#3dd68c", "#f66f81", "#e879a8"])) if dark else {}
    for ax in fig.axes:
        ax.set_facecolor(surface)
        for line in ax.lines:
            color = to_hex(line.get_color())
            if color in colors:
                line.set_color(colors[color])
        ax.tick_params(colors=muted, labelsize=9)
        ax.title.set_color(ink)
        ax.title.set_fontsize(11)
        ax.xaxis.label.set_color(muted)
        ax.yaxis.label.set_color(muted)
        for spine in ax.spines.values():
            spine.set_color(border)
        for line in [*ax.get_xgridlines(), *ax.get_ygridlines()]:
            line.set_color(border)
            line.set_alpha(.65)
        for annotation in ax.texts:
            if annotation.get_gid() == "linear-fit-equation":
                annotation.set_color(ink)
                annotation.get_bbox_patch().set_facecolor(surface)
        legend = ax.get_legend()
        if legend:
            legend.get_frame().set_facecolor(surface)
            legend.get_frame().set_edgecolor(border)
            for text in legend.get_texts():
                text.set_color(ink)
