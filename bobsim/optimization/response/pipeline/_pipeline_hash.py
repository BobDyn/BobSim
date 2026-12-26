"""pipeline_hash.py — Track pipeline state to detect stale artifacts.

Computes a hash of all inputs that affect compiled executables:
  - response/configs/_doe_config.yaml
  - response/configs/vehicle_architecture.yaml
  - response/configs/compiler_config.yaml
  - SteadyStateEval wrapper/config inputs
  - BobLib submodule SHA   (upstream model changes)

Stores the hash in population/.pipeline.hash on each fresh run.
On subsequent runs, compares current hash to stored hash.
If mismatch — raises loud error telling user to clean and rerun.

Per-variant hashes:
  - variant.mo             (generator output, one hash per variant)
Stored in population/variant_XXXX/.variant.hash
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import yaml

from bobsim.vehicle.vehicle_io import repo_root

HASH_FILE = ".pipeline.hash"
VARIANT_HASH_FILE = ".variant.hash"


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _hash_string(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _boblib_sha(boblib_path: Path) -> str:
    """Get the git commit SHA of the BobLib submodule.

    A staged copy for an outside car (``active_inputs``) is not a git checkout.
    ``git rev-parse`` there would give the commit of the repo around it, which
    changes on every commit and says nothing about the models. So a staged
    copy hashes its ``package.mo`` here, and ``_working_tree_digest`` covers
    the rest of its content.
    """
    pinned = (repo_root() / "external/BobLib").resolve()
    if not boblib_path.resolve().is_relative_to(pinned):
        return _package_digest(boblib_path)
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            cwd=str(boblib_path.parent),
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return _package_digest(boblib_path)


def _package_digest(boblib_path: Path) -> str:
    pkg = boblib_path if boblib_path.is_file() else boblib_path / "package.mo"
    if pkg.exists():
        return _hash_file(pkg)
    return "unknown"



def _referenced_inputs(doe_config: Path) -> tuple[Path, ...]:
    config = yaml.safe_load(doe_config.read_text())
    if not isinstance(config, dict):
        return ()
    paths = []
    if config.get("baseline_mo"):
        paths.append((doe_config.parent / config["baseline_mo"]).resolve())
    template = (config.get("architecture") or {}).get("template")
    if template:
        paths.append((doe_config.parent.parent / template).resolve())
    return tuple(paths)


def _working_tree_digest(boblib_path: Path) -> str:
    root = boblib_path.parent if boblib_path.suffix == ".mo" else boblib_path
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file() and (path.suffix == ".mo" or path.name == "package.order"):
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()

def compute_pipeline_hash(
    doe_config: Path,
    compiler_config: Path,
    boblib_path: Path,
    architecture_config: Path | None = None,
    extra_inputs: tuple[Path, ...] = (),
) -> str:
    parts = [
        f"doe:{_hash_file(doe_config)}",
        f"compiler:{_hash_file(compiler_config)}",
        f"boblib:{_boblib_sha(boblib_path)}",
        f"boblib-working-tree:{_working_tree_digest(boblib_path)}",
    ]
    if architecture_config is not None and architecture_config.exists():
        parts.append(f"architecture:{_hash_file(architecture_config)}")
    for index, path in enumerate((*_referenced_inputs(doe_config), *extra_inputs)):
        value = _hash_file(path) if path.is_file() else "missing"
        parts.append(f"extra:{index}:{path.name}:{value}")
    combined = "|".join(parts)
    return _hash_string(combined)


def write_pipeline_hash(
    population_dir: Path,
    doe_config: Path,
    compiler_config: Path,
    boblib_path: Path,
    architecture_config: Path | None = None,
    extra_inputs: tuple[Path, ...] = (),
) -> str:
    h = compute_pipeline_hash(
        doe_config,
        compiler_config,
        boblib_path,
        architecture_config,
        extra_inputs,
    )
    (population_dir / HASH_FILE).write_text(h)
    return h


def check_pipeline_hash(
    population_dir: Path,
    doe_config: Path,
    compiler_config: Path,
    boblib_path: Path,
    architecture_config: Path | None = None,
    extra_inputs: tuple[Path, ...] = (),
) -> None:
    """Raise RuntimeError if pipeline inputs have changed since last run.

    A first run may lack a hash only when no compiled variant build exists.
    """
    hash_path = population_dir / HASH_FILE
    if not hash_path.exists():
        if any(population_dir.glob("variant_*/build")):
            raise RuntimeError("Compiled population has no input fingerprint; rebuild it.")
        return

    stored = hash_path.read_text().strip()
    current = compute_pipeline_hash(
        doe_config,
        compiler_config,
        boblib_path,
        architecture_config,
        extra_inputs,
    )

    if stored != current:
        raise RuntimeError(
            "\nPipeline inputs have changed since last compilation.\n"
            "Compiled artifacts are stale and cannot be reused.\n"
            "Run 'make clean' then rerun the pipeline.\n\n"
            "Changes detected in one or more of:\n"
            "  - response/configs/_doe_config.yaml\n"
            "  - response/configs/vehicle_architecture.yaml\n"
            "  - response/configs/compiler_config.yaml\n"
            "  - bobsim/analyses/response/mbd/steady_state/steady_state_eval_sim.py\n"
            "  - bobsim/analyses/response/mbd/steady_state/steady_state_eval_config.yml\n"
            "  - bobsim/analyses/response/mbd/_modelica_runner.py\n"
            "  - Referenced baseline record and vehicle template\n"
            "  - Compiler/generator tooling, build template, and FourPost metrics\n"
            "  - BobLib commit and working-tree Modelica sources\n"
        )


def write_variant_hash(variant_dir: Path) -> str:
    """Hash variant.mo and write to variant_XXXX/.variant.hash."""
    variant_mo = variant_dir / "variant.mo"
    h = _hash_file(variant_mo)
    (variant_dir / VARIANT_HASH_FILE).write_text(h)
    return h


def variant_is_stale(variant_dir: Path) -> bool:
    """Return True if variant.mo has changed since last compile.

    Returns False (not stale) if no hash file exists yet.
    """
    hash_path = variant_dir / VARIANT_HASH_FILE
    if not hash_path.exists():
        return False

    stored = hash_path.read_text().strip()
    variant_mo = variant_dir / "variant.mo"
    if not variant_mo.exists():
        return False

    current = _hash_file(variant_mo)
    return stored != current
