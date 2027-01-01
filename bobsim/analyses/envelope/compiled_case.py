"""BobLib envelope cases for the simulation library and linked Study graph."""

from __future__ import annotations

from argparse import Namespace
import json
import os
from pathlib import Path
import shutil
import sys

import yaml

from bobsim.analyses.envelope import catalog as compiled_studies, lite_setup
from bobsim.build.lite_build import base_directory
from bobsim.vehicle.vehicle_io import load_yaml, output_path, repo_root
from bobsim.interfaces.equations import cache

ENGINE = "BobLib.LiteDirect"
SPEEDS = [5, 6, 10, 13, 14, 15, 30, 35]


def model() -> dict:
    """Identify an equilibrium study independently of reduced DOF counts."""
    return dict(engine=ENGINE, fidelity="LiteDirect QSS", runtime="Native", method="QSS", model_dofs=[])


def select(item: dict, vehicles: list[dict]) -> None:
    """Choose one trusted base for a new analysis shared by all assigned vehicles."""
    kind = item["workflow_id"]
    if kind not in {"ggv", "ymd"} or not vehicles or sys.platform != "linux":
        return
    key = "auto"
    for candidate, path in compiled_studies.sources().items():
        try:
            for vehicle in vehicles:
                lite_setup.plan(path.parent, vehicle)
        except (KeyError, TypeError, ValueError, OSError):
            continue
        key = candidate if path.parent != base_directory() else "auto"
        break
    else:
        try:
            for vehicle in vehicles:
                lite_setup.inputs(vehicle)
        except (KeyError, TypeError, ValueError, OSError):
            return
    generation = dict(speeds_mps=SPEEDS, directions=8) if kind == "ggv" else dict(speeds_mps=[15])
    config = dict(engine=ENGINE, base=key, vehicle_template="../../../vehicle.yml", generation=generation)
    item.update(model=model(), config_text=yaml.safe_dump(config, sort_keys=False))


def require_current(kind: str, config: dict) -> None:
    """Keep saved legacy settings readable without silently changing their equations."""
    if not isinstance(config, dict) or not isinstance(config.get("generation", {}), dict):
        raise ValueError("Study settings and generation settings must be mappings.")
    if (config.get("engine") != ENGINE or "model_dof" in config or "kinematics_mode" in config
            or "model_dof" in config.get("generation", {})):
        raise ValueError("Archived DynPy settings. Create a new Lite study or use BobSim revision 80d06c0.")
    if kind in {"ggv", "ymd"}:
        settings(kind, config)


def settings(kind: str, config: dict) -> Namespace:
    """Validate the same bounded speed and direction grids as the compiled dialog."""
    generation = config.get("generation")
    if "model_dof" in config or config.get("engine") != ENGINE:
        raise ValueError("Archived DynPy settings. Create a new Lite analysis.")
    if not isinstance(generation, dict):
        raise ValueError("Missing Lite generation settings")
    speeds = generation.get("speeds_mps")
    compiled_studies.validate_speeds(speeds)
    keys = {"speeds_mps", "directions"} if kind == "ggv" else {"speeds_mps"}
    if kind not in {"ggv", "ymd"} or set(generation) != keys or config.get("engine") != ENGINE:
        raise ValueError("Unsupported Lite analysis settings")
    directions = generation.get("directions", 4)
    compiled_studies.validate_directions(directions)
    return Namespace(study=kind, speeds=sorted(map(float, speeds)), directions=directions, workers=6,
                     validation="auto", out=compiled_studies.directory(), fmu_source=None, refresh=False,
                     wide_front_fit=False, ay_max=None, ay_points=None, allow_inner=False)


def _plan(config: dict, vehicle: Path) -> tuple[Path, dict]:
    if vehicle.resolve() != (repo_root() / "vehicle.yml").resolve():
        raise ValueError("This study requires the original Lite build and workspace vehicle")
    return _plan_calibration(config, load_yaml(vehicle))


def _plan_calibration(config: dict, data: dict) -> tuple[Path, dict]:
    archive = (base_directory() / "LiteDirect.fmu" if config["base"] == "auto"
               else compiled_studies.sources().get(config["base"]))
    if archive is None:
        raise ValueError("This study requires the original Lite build and workspace vehicle")
    _, report, _ = lite_setup.plan(archive.parent, data)
    return archive.parent, report


def signature(config: dict, vehicle: Path) -> str:
    """Bind a graph edge to its calibration, tire parameters and saved grid."""
    if config["base"] == "auto":
        fields = lite_setup.inputs(load_yaml(vehicle))
        setup = cache.key(dict(base="auto", fields=fields))
    else:
        _, plan = _plan(config, vehicle)
        setup = lite_setup.setup_id(plan)
    return cache.key(dict(setup=setup, vehicle=cache.digest(vehicle), generation=config["generation"]))


def verify(config: dict, vehicle: Path, run_id: str, digest: str) -> None:
    """Recheck the archived map and live qualification for the current solver pair."""
    from bobsim.interfaces.equations import lite, qualification
    from bobsim.interfaces.equations.__main__ import BOBLIB, study_identity

    args = settings("ggv", config)
    base, report = _plan(config, vehicle)
    archive = lite_setup.cached_export(base, args.out, report)
    if archive is None or not run_id.startswith("ggv-") or cache.digest(compiled_studies.result(run_id)) != digest:
        raise ValueError("Compiled GGV archive missing or changed")
    info = compiled_studies.summary(args.out / run_id)
    if (cache.digest(archive) != info["archive_sha256"] or info.get("directions") != args.directions
            or info["speeds_mps"] != args.speeds or "front_fit_upper_rad" in info):
        raise ValueError("Compiled GGV calibration or grid changed")
    package, full = lite.prepare(archive, args.out, "ggv", BOBLIB, None)
    pair = [cache.key(study_identity(args, p, "ggv", True)) for p in (package, full)]
    contract = qualification.contract(args, info["archive_sha256"], *pair)
    original = json.loads((args.out / run_id / "summary.json").read_bytes())
    if original["fingerprint"] != pair[0] or not qualification.find(args.out, contract, qualification.domain(args)):
        raise ValueError("GGV qualification changed. Rerun the connected envelope.")


def solve(kind: str, config: dict, vehicle: Path) -> tuple[Path, dict, str]:
    """Resolve the calibration and return a qualified study artifact."""
    if os.getenv("BOBSIM_VEHICLE") or vehicle.resolve() != (repo_root() / "vehicle.yml").resolve():
        raise ValueError("Linked Lite studies require the saved workspace vehicle")
    return solve_calibration(kind, config, load_yaml(vehicle))


def solve_calibration(kind: str, config: dict, data: dict) -> tuple[Path, dict, str]:
    """Solve an explicit vehicle snapshot without replacing the active vehicle."""
    from bobsim.interfaces.equations.__main__ import run

    if sys.platform != "linux":
        raise ValueError("Compiled Lite studies require Linux x86-64")
    args = settings(kind, config)
    if config["base"] == "auto":
        lite_setup.inputs(data)
        lite_setup.ensure_base(base_directory())
    base, report = _plan_calibration(config, data)
    identity = lite_setup.setup_id(report)
    args.package = lite_setup.resolve(base, args.out, data, report)
    folder = run(args)
    source = compiled_studies.result(folder.name)
    receipt = compiled_studies.summary(folder)
    if receipt["archive_sha256"] != cache.digest(args.package):
        raise ValueError("Compiled archive changed during execution")
    return source, receipt, identity


def execute(kind: str, config: dict, vehicle: Path) -> None:
    """Publish a verified solve to the standard report and result locations."""
    source, receipt, identity = solve(kind, config, vehicle)
    root = repo_root() / "bobsim/analyses/envelope"
    raw = output_path(root / f"Build/{kind.upper()}/{kind}_first_principles.csv")
    results = output_path(root / f"results/{kind}_compiled.json")
    raw.parent.mkdir(parents=True, exist_ok=True)
    results.parent.mkdir(parents=True, exist_ok=True)
    _report(kind, source, results.parent, receipt)
    shutil.copyfile(source, raw)
    cache.write_json(results, dict(**receipt, setup=identity, engine=ENGINE))


def _report(kind: str, source: Path, root: Path, receipt: dict) -> None:
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure
    import pandas as pd

    frame = pd.read_csv(source)
    metrics = []
    with PdfPages(root / f"{kind}_report.pdf") as pdf:
        for speed, group in frame.groupby("speed_mps" if kind == "ggv" else "speed"):
            figure = Figure(figsize=(8.27, 6), layout="constrained")
            axis = figure.subplots()
            axis.set_title(f"BobLib Lite   /   {kind.upper()}   /   {speed:g} m/s", loc="left")
            axis.set_xlabel("Lateral acceleration (m/s²)")
            axis.grid(alpha=0.2)
            if kind == "ggv":
                axis.set_ylabel("Longitudinal acceleration (m/s²)")
                axis.plot(group.ay_mps2, group.ax_accel_mps2, ".-", label="Drive")
                axis.plot(group.ay_mps2, group.ax_brake_mps2, ".-", label="Braking")
                metrics.append(dict(speed_mps=speed, lateral_max_mps2=group.ay_mps2.abs().max(),
                                    drive_max_mps2=group.ax_accel_mps2.max(), brake_min_mps2=group.ax_brake_mps2.min()))
            else:
                axis.set_ylabel("Yaw moment (N m)")
                for field, other, label, color in (("beta_deg", "steering_deg", "Sideslip", "#285778"),
                                                    ("steering_deg", "beta_deg", "Steering", "#b66029")):
                    for i, (_, line) in enumerate(group.groupby(field)):
                        line = line.sort_values(other)
                        axis.plot(line.ay, line.yaw_moment_Nm, ".-", color=color, label=label if i == 0 else None)
                metrics.append(dict(speed_mps=speed, yaw_min_nm=group.yaw_moment_Nm.min(),
                                    yaw_max_nm=group.yaw_moment_Nm.max(), residual_max=group.residual_max.max()))
            axis.legend(title=f"Validation · {receipt['validation']}")
            pdf.savefig(figure)
    pd.DataFrame(metrics).to_csv(root / f"{kind}_report_metrics.csv", index=False)
