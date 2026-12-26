"""Which car and which BobLib the response DOE builds, and where its sweep config lives.

The committed sweep config and the pinned BobLib describe the checked-in car. A
consumer that brings its own car (``BOBSIM_VEHICLE``) or its own output folder
(``BOBSIM_OUT``) must get a sweep of that car, written outside this checkout.
Every DOE step reads these helpers, so sampling, variant generation and
compilation agree on one car.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from bobsim.vehicle.vehicle_io import external_vehicle, output_path, output_root, repo_root, vehicle_yaml_path


# Same variable that the Modelica build scripts read (build_vehicle_sim.mos).
BOBLIB_ENV = "BOBSIM_BOBLIB"
# The committed sweep. Only a run of the checked-in car into the checkout writes it.
COMMITTED_DOE_CONFIG = repo_root() / "bobsim/optimization/response/configs/_doe_config.yaml"
# make stages an outside car's BobLib here (STAGED_BOBLIB in the makefile).
STAGED_BOBLIB = repo_root() / "bobsim/analyses/mbd/BuildBobLib/BobLib"


def active_doe_config() -> Path:
    """## Sweep Config Location

    Returns
    -------
    Path
        The committed ``_doe_config.yaml`` for the checked-in car with results
        in this checkout. Otherwise ``bobsim/optimization/Build/_doe_config.yaml``,
        moved under ``BOBSIM_OUT`` when it is set, so an outside car or an
        outside output folder never rewrites the committed sweep.
    """
    if external_vehicle() or output_root() is not None:
        return output_path(repo_root() / "bobsim/optimization/Build/_doe_config.yaml")
    return COMMITTED_DOE_CONFIG


def active_boblib_root(pinned_root: Path) -> Path:
    """## BobLib Package Directory

    Parameters
    ----------
    pinned_root : Path
        The pinned ``BobLib`` package directory that the configs name.

    Returns
    -------
    Path
        ``pinned_root`` for the checked-in car. For an outside car,
        ``BOBSIM_BOBLIB`` when set, otherwise the staged copy that holds that
        car's records, staged now if it is missing or stale.

    Notes
    -----
    ``BOBSIM_BOBLIB`` without ``BOBSIM_VEHICLE`` is ignored. The sweep config
    of the checked-in car is the committed one, and it must name the pinned
    record.
    """
    if not external_vehicle():
        return pinned_root
    staged = os.environ.get(BOBLIB_ENV, "").strip()
    if staged:
        root = Path(staged).expanduser().resolve()
        if root.is_relative_to(pinned_root.resolve()):
            raise ValueError(
                f"{BOBLIB_ENV} names the pinned BobLib ({root}). An outside car "
                "needs a staged copy that holds its records. Unset it to stage one."
            )
        return root
    return _stage_outside_car(str(vehicle_yaml_path()), str(output_path(STAGED_BOBLIB)))


def active_boblib_package(pinned_package: Path) -> Path:
    """``package.mo`` of `active_boblib_root` for the pinned ``package.mo``."""
    return active_boblib_root(pinned_package.parent) / "package.mo"


# Stage directory -> digest of the generated files last staged there by this
# process. Staging copies all of BobLib, so a study that asks many times stages
# once. The pinned BobLib does not change inside one process, so the generated
# files and the staged copy are all that can go stale.
_STAGED: dict[Path, str] = {}


def _stage_outside_car(vehicle: str, stage_dir: str) -> Path:
    """Stage ``vehicle`` into ``stage_dir`` unless this process already staged the same files there.

    Parameters
    ----------
    vehicle : str
        Vehicle YAML of the outside car.
    stage_dir : str
        Directory that becomes the staged ``BobLib`` package.

    Returns
    -------
    Path
        The staged package directory.

    Notes
    -----
    The plan is made again on every call, so an edit to the vehicle YAML or to
    a file it names gives new generated files and a new stage. A generated file
    that was changed or removed in the stage also gives a new stage.
    """
    # Imported here: only an outside car needs the generator.
    from bobsim.build.modelica_generator import plan_modelica_stack, stage_modelica_stack

    plan = plan_modelica_stack(vehicle, root=repo_root())
    stage = Path(stage_dir).resolve()
    files = _in_stage(plan.contents, plan.boblib_root, stage)
    orders = _in_stage(plan.result.package_orders, plan.boblib_root, stage)
    digest = _digest(files + orders)
    if _STAGED.get(stage) == digest and _holds(files, orders):
        return stage
    package = stage_modelica_stack(vehicle, stage, root=repo_root()).package.resolve()
    _STAGED[stage] = digest
    return package


def _in_stage(entries, boblib_root: Path, stage: Path) -> list[tuple[Path, str]]:
    """Move each planned path from the pinned package to the same place in ``stage``."""
    root = boblib_root.resolve()
    return [(stage / Path(path).resolve().relative_to(root), text) for path, text in entries]


def _digest(entries: list[tuple[Path, str]]) -> str:
    digest = hashlib.sha256()
    for path, text in sorted(entries):
        digest.update(path.as_posix().encode("utf-8") + b"\0" + text.encode("utf-8") + b"\0")
    return digest.hexdigest()


def _holds(files: list[tuple[Path, str]], orders: list[tuple[Path, str]]) -> bool:
    """Whether ``stage`` still has each generated file and each ``package.order`` entry."""
    if not all(path.is_file() and path.read_text(encoding="utf-8") == text for path, text in files):
        return False
    return all(path.is_file() and entry in path.read_text(encoding="utf-8").splitlines() for path, entry in orders)
