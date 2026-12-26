"""Run compiled studies against trusted, host-selected BobLib exports."""

from __future__ import annotations

import math
import os
from pathlib import Path
import re
import sys
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from app.server import actions
from app.server.contracts import ActionSpec
from bobsim.build.lite_build import base_directory
from bobsim.vehicle.vehicle_io import load_yaml, repo_root
from bobsim.interfaces.equations import cache

from bobsim.analyses.envelope import lite_setup
from bobsim.analyses.envelope.catalog import (
    RUN, directory, result as result, sources, summary, tracks, validate_directions, validate_speeds,
)

STUDIES = {"ggv": "GGV", "ymd": "Yaw moment", "lap": "QSS lap", "driver": "Michigan flying lap"}


def setup_option(base: Path, study_id: str = "", variant_id: str = "") -> dict:
    """Bind the current editable vehicle to its base archive, including tire data."""
    from bobsim.analyses.racing_line.racing_line_sim import vehicle_width_m

    if study_id or variant_id:
        from app.server.studies import saved_vehicle

        if not all(re.fullmatch("[0-9a-f]{32}", key) for key in (study_id, variant_id)):
            raise ValueError("Invalid Study vehicle selection")
        variant = saved_vehicle(study_id, variant_id)
        saved = variant["vehicle"]
        label = f"Study · {variant['name']}"
    else:
        saved = load_yaml(repo_root() / "vehicle.yml")
        label = "Current Setup"
    try:
        width = vehicle_width_m(saved, repo_root())
    except (OSError, ValueError, KeyError):
        width = None
    managed = base == base_directory() and (base / "bobsim-build.json").is_file()
    pending = base == base_directory() and not (base / "LiteDirect.fmu").is_file()
    if managed:
        from bobsim.build.lite_build import current

        pending = not current(base)
    if pending:
        fields = lite_setup.inputs(saved)
        prefix = "variant-" if variant_id else "setup-"
        return dict(id=prefix + "pending-" + cache.key(fields), name=label, display_name=label, base="auto",
                    pending=True, study_id=study_id, variant_id=variant_id, archive=None, width_m=width)
    _, report, _ = lite_setup.plan(base, saved)
    identity = lite_setup.setup_id(report)
    try:
        archive = lite_setup.cached_export(base, directory(), report)
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, ParseError):
        # A failed integrity check is repairable only in the owned Setup cache.
        archive = None
    key = ("variant-" if variant_id else "setup-") + identity
    return dict(id=key, name=label + " · " + base.name, display_name=label, base=report["base_sha256"],
                study_id=study_id, variant_id=variant_id,
                archive=cache.digest(archive) if archive else None, changed=len(report["changed"]),
                editable=report["editable"], fixed=len(report["fixed"]), width_m=width)


def catalog(study_id: str = "", variant_id: str = "") -> dict:
    """List trusted calibrations, tracks and archived studies independently of Setup."""
    runs = []
    for folder in directory().glob("*-*"):
        if RUN.fullmatch(folder.name):
            try:
                runs.append(summary(folder))
            except (ValueError, OSError, KeyError, TypeError):
                continue
    vehicles = []
    for key, path in sources().items():
        base = path.parent
        option = dict(id=key, name=base.name, archive=key)
        if (base.with_name(base.name + ".native") / "direct/system.json").is_file():
            if study_id or variant_id:
                try:
                    vehicles.append(setup_option(base, study_id, variant_id))
                except (ValueError, OSError, TypeError, KeyError, BadZipFile, ParseError) as exc:
                    option["variant_error"] = str(exc)
            try:
                vehicles.append(setup_option(base))
            except (ValueError, OSError, TypeError, KeyError, BadZipFile, ParseError) as exc:
                option["setup_error"] = str(exc)
        vehicles.append(option)
    issues = []
    if not vehicles and sys.platform == "linux" and "BOBSIM_LITE_BUILDS" not in os.environ:
        for ids in ([(study_id, variant_id), ("", "")] if study_id or variant_id else [("", "")]):
            try:
                vehicles.append(setup_option(base_directory(), *ids))
            except (ValueError, OSError, TypeError, KeyError, BadZipFile, ParseError) as exc:
                issues.append(str(exc))
    from bobsim.analyses.driver.compiled import COURSES, resources

    years = []
    for year in COURSES:
        try:
            resources(year)
            years.append(year)
        except (OSError, ValueError):
            continue
    return dict(vehicles=vehicles, issues=issues, tracks=list(tracks()), driver_years=years,
                runs=sorted(runs, key=lambda run: run["created"], reverse=True))


def command(body: dict) -> ActionSpec:
    """Resolve opaque vehicle and track IDs to a bounded native CLI job."""
    if sys.platform != "linux":
        raise ValueError("Lite studies currently require Linux x86-64")
    vehicle = str(body.get("vehicle", ""))
    builds = sources()
    use_setup = vehicle.startswith(("setup-", "variant-"))
    study_id, variant_id = str(body.get("study_id", "")), str(body.get("variant_id", ""))
    archive = builds.get(str(body.get("base", "")) if use_setup else vehicle)
    if use_setup and body.get("base") == "auto" and "BOBSIM_LITE_BUILDS" not in os.environ:
        archive = base_directory() / "LiteDirect.fmu"
    if not archive:
        raise ValueError("The selected Lite build is unavailable or has changed")
    if use_setup and setup_option(archive.parent, study_id, variant_id)["id"] != vehicle:
        raise ValueError("Setup has changed. Reopen advanced studies to load its new calibration.")
    kind = str(body.get("study", ""))
    validation = body.get("validation", "auto")
    if kind not in STUDIES or validation not in ("auto", "paired", "qualified"):
        raise ValueError("Unknown study or validation mode")
    if kind == "driver":
        from bobsim.analyses.driver.compiled import resources

        year = str(body.get("year", ""))
        if validation != "auto" or body.get("speeds") or body.get("track"):
            raise ValueError("The driver requires its own course, speed profile and repeat check")
        resources(year)
        options = ["--base", str(archive.parent), "--match", vehicle.split("-", 1)[1]] if use_setup else [
            "--archive", str(archive), "--sha256", vehicle]
        if use_setup and variant_id:
            options.extend(["--study-vehicle", study_id, variant_id])
        module = "app.server.driver" if study_id else "bobsim.analyses.driver.compiled"
        argv = [actions.PYTHON, "-m", module, "--out", str(directory()),
                "--year", year, *options]
        return ActionSpec(id="lite-driver", label="Lite · Michigan " + year, argv=tuple(argv),
                          env={"BOBSIM_VEHICLE": ""},
                      requires_external_toolchain=not (repo_root() / "Build/example.json").is_file())
    speeds = body.get("speeds")
    validate_speeds(speeds)
    argv = [actions.PYTHON, "-m"]
    if use_setup:
        source = (["--study-vehicle", study_id, variant_id] if variant_id
                  else ["--vehicle", str(repo_root() / "vehicle.yml")])
        argv.extend(["app.server.lite_setup", "--base", str(archive.parent), "--cache", str(directory()),
                     *source, "--match", vehicle.split("-", 1)[1],
                     "--study", kind])
    else:
        argv.extend(["bobsim.interfaces.equations", kind, str(archive)])
    argv.extend(["--validation", validation, "--out", str(directory()), "--speeds", *map(str, speeds)])
    if body.get("front_fit", "default") != "default":
        if body["front_fit"] != "wide" or kind == "ymd" or (kind == "ggv" and body.get("method") == "fixed_ay"):
            raise ValueError("Extended front fit requires a radial envelope or lap")
        argv.append("--wide-front-fit")
    if kind == "ggv" and body.get("method", "radial") not in ("radial", "fixed_ay"):
        raise ValueError("Unknown envelope method")
    if kind == "ggv" and body.get("method") == "fixed_ay":
        limit, points = body.get("ay_max"), body.get("ay_points")
        if (type(limit) not in (int, float) or not 0 < limit <= 40
                or type(points) is not int or not 3 <= points <= 2001 or not points % 2):
            raise ValueError("Use a lateral limit in (0, 40] m/s² and an odd sample count between 3 and 2001")
        argv.extend(["--ay-max", str(limit), "--ay-points", str(points)])
    elif kind in ("lap", "ggv"):
        directions = body.get("directions", 8)
        validate_directions(directions)
        argv.extend(["--directions", str(directions)])
        if kind == "lap":
            track = tracks().get(str(body.get("track")))
            width = body.get("width")
            if (not track or len(speeds) < 2 or type(width) not in (int, float)
                    or not math.isfinite(width) or width <= 0):
                raise ValueError("A lap requires a track, vehicle width and at least two speeds")
            argv.extend(["--track", str(track), "--width", str(width)])
    return ActionSpec(id="lite-" + kind, label="Lite · " + STUDIES[kind], argv=tuple(argv),
                      env={"BOBSIM_LITE_SHA256": vehicle, "BOBSIM_VEHICLE": ""},
                      requires_external_toolchain=not (repo_root() / "Build/example.json").is_file())


def start(body: dict) -> dict:
    """Use the same execution lock, log and cancellation path as other simulations."""
    spec = command(body)
    if not actions.action_available(spec):
        raise ValueError(actions.unavailable_action_reason(spec))
    return actions._launch_job((spec,), spec.id, spec.label, list(spec.argv))
