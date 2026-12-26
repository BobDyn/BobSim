"""Discover local BobLib exports and validate compiled study inputs and results."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile



from bobsim.build.lite_build import check_export
from bobsim.vehicle.vehicle_io import output_path, output_root, repo_root
from bobsim.interfaces.equations import cache

RUN = re.compile(r"(ggv|ymd|lap|driver)-[0-9a-f]{32}")


def directory() -> Path:
    """Share the CLI's local comparison and solver caches."""
    override = os.getenv("BOBSIM_LITE_RESULTS")
    if override:
        return Path(override).resolve()
    return output_path(repo_root() / "bobsim/analyses/envelope/Build/native")


def sources() -> dict[str, Path]:
    """Only host-configured builds can supply executable code."""
    default = (output_root() or repo_root() / "Build") / "driving"
    builds = os.environ.get("BOBSIM_LITE_BUILDS", str(default)).split(os.pathsep)
    archives = {}
    for build in filter(None, builds):
        path = Path(build).resolve()
        if not (path / "LiteDirect.fmu").is_file():
            continue
        try:
            archive = check_export(path)
            archives[cache.digest(archive)] = archive
        except (OSError, ValueError, KeyError, BadZipFile, ParseError, TypeError):
            continue
    return archives


def tracks() -> dict[str, Path]:
    """Expose repository track names without accepting a path from the browser."""
    return {file.stem: file for file in sorted((repo_root() / "bobsim/tracks").glob("*.csv"))}


def summary(folder: Path) -> dict:
    """Read only published FMU studies with a successful comparison or qualification."""
    match = RUN.fullmatch(folder.name)
    if not match or folder.is_symlink() or (folder / "summary.json").is_symlink():
        raise ValueError("Invalid compiled run")
    report = json.loads((folder / "summary.json").read_bytes())
    method = report.get("validation")
    paired = method == "paired" and report.get("parity", {}).get("passed") is True
    qualified = method == "qualified" and bool(report.get("qualification", {}).get("run"))
    verified = paired or qualified
    if match[1] == "driver":
        timing = folder / "stint/timing.json"
        if ((folder / "stint").is_symlink() or timing.is_symlink() or method != "repeat"
                or cache.digest(timing) != report.get("timing_sha256")):
            raise ValueError("Missing driver verification")
        receipt = json.loads(timing.read_bytes())
        verified = (receipt["clean"] is True and receipt["repeat_verified"] is True
                    and receipt["telemetry_sha256"] == report["csv_sha256"]
                    and receipt["fmu_sha256"] == report["archive_sha256"]
                    and receipt["lap_s"] == report["lap_time_s"])
    if (not verified or report["study"] != match[1]
            or report.get("model") != "BobLib.LiteDirect"):
        raise ValueError("Expected a completed Lite study")
    keys = ("study", "min_gap_m", "frames", "csv_sha256", "archive_sha256", "speeds_mps", "method", "directions",
            "front_fit_upper_rad", "samples_per_speed",
            "ay_max_mps2", "validation", "wall_s", "study_s", "lap_time_s", "track", "grid_limited", "width_m")
    return dict(id=folder.name, created=(folder / "summary.json").stat().st_mtime,
                evidence=report.get("qualification", {}).get("run", folder.name),
                **{k: report[k] for k in keys if k in report})


def result(identity: str) -> Path:
    """Serve only the corresponding study table, never a client-provided file."""
    if not RUN.fullmatch(identity):
        raise ValueError("Invalid compiled run")
    folder = directory() / identity
    run = summary(folder)
    kind = run["study"]
    csv = folder / f"{kind}.csv"
    if csv.is_symlink() or not csv.is_file():
        raise ValueError("Missing compiled study table")
    if "csv_sha256" in run and cache.digest(csv) != run["csv_sha256"]:
        raise ValueError("Compiled study table has changed")
    return csv


def validate_speeds(speeds: object) -> None:
    """Keep separate speed slices distinct at the solver's output precision."""
    if (not isinstance(speeds, list) or not 1 <= len(speeds) <= 32
            or any(type(v) not in (int, float) or not 0 < v <= 100 for v in speeds)
            or len({f"{v:g}" for v in speeds}) != len(speeds)):
        raise ValueError("Specify 1–32 distinct speeds in (0, 100] m/s")


def validate_directions(directions: object) -> None:
    """Require both signed lateral and longitudinal axes in every radial map."""
    if type(directions) is not int or not 4 <= directions <= 360 or directions % 4:
        raise ValueError("Use 4–360 directions in multiples of four")
