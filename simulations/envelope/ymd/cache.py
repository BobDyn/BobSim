"""Reusable YMD speed slices keyed by vehicle, tire, solver and code inputs."""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

import numpy as np
import scipy

from common.physics_provenance import ggv_physics_sha256
from common.vehicle_io import repo_root, tire_template_name, tire_templates_root
from simulations.envelope.ymd.ymd_generation import YMDResult


def input_digest(vehicle_path: Path) -> str | None:
    """Fingerprint calculation inputs; disable reuse in unversioned frozen builds."""
    if getattr(sys, 'frozen', False):
        return None
    from simulations.envelope.vehicle_yaml import load_vehicle_yaml, _resolve_tire_path
    root = repo_root()
    vehicle = load_vehicle_yaml(vehicle_path)
    paths = {_resolve_tire_path(vehicle, root)}
    paths.update(tire_templates_root(vehicle) / f'{tire_template_name(vehicle, vehicle[side])}.tir'
                 for side in ('front', 'rear'))
    paths.update((root / 'simulations/envelope/ymd').glob('*.py'))
    paths.add(root / 'simulations/envelope/speed_grid.py')
    digest = hashlib.sha256(ggv_physics_sha256(root).encode())
    digest.update(f'{np.__version__}:{scipy.__version__}'.encode())
    # Run snapshots have different paths but identical vehicle contents.
    digest.update(vehicle_path.read_bytes())
    for path in sorted(paths):
        digest.update(path.resolve().as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def slice_path(directory: Path, fingerprint: str, settings: dict) -> Path:
    """Address a slice by its physical and numerical settings, excluding logging."""
    numerical = {key: value for key, value in settings.items()
                 if key not in ('verbose', 'warn_tire_load_range')}
    key = hashlib.sha256(json.dumps([fingerprint, numerical], sort_keys=True).encode()).hexdigest()
    return directory / f'{key}.npz'


def load(path: Path) -> YMDResult | None:
    """Read numeric arrays without pickle; damaged or incomplete files are misses."""
    try:
        with np.load(path, allow_pickle=False) as arrays:
            result = YMDResult(float(arrays['speed']), arrays['beta'], arrays['hwa'],
                               arrays['ay'], arrays['mz'], arrays['converged'],
                               {key[5:]: arrays[key] for key in arrays.files if key.startswith('diag_')})
        shape = (len(result.beta), len(result.hwa))
        if (result.ay.shape != shape or result.mz.shape != shape or result.converged.shape != shape
                or result.converged.dtype != np.bool_
                or any(value.shape != shape for value in (result.diagnostics or {}).values())):
            return None
        return result
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
        return None


def save(path: Path, result: YMDResult) -> None:
    """Atomically persist a completed speed slice, including rejection diagnostics."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays = asdict(result)
    diagnostics = arrays.pop('diagnostics') or {}
    arrays.update({'diag_' + key: value for key, value in diagnostics.items()})
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix='.npz', delete=False) as stream:
            temporary = Path(stream.name)
            np.savez_compressed(stream, **arrays)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
