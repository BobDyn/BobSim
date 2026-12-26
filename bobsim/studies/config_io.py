"""Shipped study configs, and the per-user copy the app edits.

A study config under ``bobsim/analyses/response/mbd/`` plays one role: it is the *seed*,
checked in, reviewed, and the thing a clean clone runs. What the app edits is a
copy under ``app/user_data/config/active/``, which is runtime state and
gitignored like everything else there.

Before this split the two roles shared one file. The app wrote the tracked
config in place, so normal use dirtied the working tree, and a pristine copy had
to be kept in ``app/sim_configs/_defaults/`` for "Default" to restore --
copies that silently drifted from their sources.

``resolve`` keeps the CLI behaving exactly as it did: with no active copy it
returns the seed, and once the app has written one, ``make standard-eval-*``
picks up the same config the app is running. Only configs whose own values are
repo-relative can move like this; ``bobsim/analyses/envelope`` and ``optimization`` configs
resolve ``../`` paths against their own directory and stay where they are.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
import shutil
from typing import Any

from bobsim.results.storage import ACTIVE_SIM_CONFIG_ROOT as ACTIVE_CONFIG_ROOT
from bobsim.vehicle.vehicle_io import output_path, output_root, repo_root

# Set while the regression baseline is being regenerated, to pin every study to
# its seed.
#
# The baseline is a property of the checked-in repo: it has to mean the same
# thing on every machine, and `tests/test_simulation_regression.py` proves which
# inputs produced it by digesting the seed configs. The runs behind it must
# therefore read those same seeds. Without this, anyone who had ever opened a
# config in the app would regenerate the baseline from their own active copy
# while the recorded digest described the untouched seed -- and the provenance
# gate, whose whole job is to catch exactly that, would pass.
SEED_ONLY_ENV = "BOBSIM_SEED_CONFIGS"

_TRUTHY = {"1", "true", "yes", "on"}


def seed_only() -> bool:
    """True when the active copy must be ignored and the seed read directly."""
    return os.environ.get(SEED_ONLY_ENV, "").strip().lower() in _TRUTHY


def active_config_path(seed_path: str | Path, *, root: str | Path | None = None) -> Path:
    """Where the app's editable copy of ``seed_path`` lives. May not exist yet."""
    base = Path(root) if root is not None else repo_root()
    name = Path(seed_path).name
    active = base / ACTIVE_CONFIG_ROOT / name
    if name in {"lap_time_eval_config.yml", "maneuver_config.yml"}:
        # The old files can represent roadwheel angles or reduced-model laps.
        # Preserve them on upgrade and use a separate copy for BobLib.
        current = active.parent / "boblib" / name
        if current.exists() or not active.is_file():
            return current
        from yaml import safe_load
        previous = safe_load(active.read_text(encoding="utf-8"))
        if isinstance(previous, dict) and ("model_dof" in previous or "kinematics_mode" in previous):
            return current
    return active


def resolve(seed_path: str | Path, *, root: str | Path | None = None) -> Path:
    """The config to actually read: the active copy when one exists, else the seed.

    ``BOBSIM_SEED_CONFIGS`` forces the seed regardless, so a baseline run cannot
    silently pick up a config that is not in the repo.
    """
    base = Path(root) if root is not None else repo_root()
    seed = Path(seed_path)
    if not seed.is_absolute():
        seed = base / seed
    if seed_only():
        return seed
    active = active_config_path(seed_path, root=base)
    return active if active.is_file() else seed


def ensure_active(seed_path: str | Path, *, root: str | Path | None = None) -> Path:
    """Return the active copy, seeding it from ``seed_path`` the first time."""
    base = Path(root) if root is not None else repo_root()
    seed = Path(seed_path)
    if not seed.is_absolute():
        seed = base / seed
    active = active_config_path(seed_path, root=base)
    if not active.is_file():
        if not seed.is_file():
            raise FileNotFoundError(seed)
        active.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(seed, active)
    return active


# The config keys that name generated files. BOBSIM_OUT moves each of them.
OUTPUT_KEYS = (
    ("simulation", "build_dir"),
    ("report", "output_path"),
    ("report", "metrics_csv_path"),
)


def relocate_outputs(config: dict[str, Any]) -> dict[str, Any]:
    """Return ``config`` with its generated paths under ``BOBSIM_OUT``.

    The seed configs name ``bobsim/analyses/mbd/...`` paths. With ``BOBSIM_OUT``
    unset this returns ``config`` itself; with it set, a copy whose
    ``OUTPUT_KEYS`` point under the output folder (see
    ``bobsim.vehicle.vehicle_io.output_path``). Calling it twice changes nothing more.
    """
    if output_root() is None:
        return config
    relocated = copy.deepcopy(config)
    for section, key in OUTPUT_KEYS:
        block = relocated.get(section)
        if isinstance(block, dict) and block.get(key):
            block[key] = str(output_path(block[key]))
    return relocated
