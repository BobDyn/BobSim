from __future__ import annotations

import hashlib
import json
import os
import platform
from pathlib import Path
import shutil
import sys
import time
from typing import Any, Iterable

from bobsim.results import storage as app_storage
from bobsim.vehicle.vehicle_io import (
    APP_NAME as APP_NAME,
    PROJECT_NAME as PROJECT_NAME,
    PRIMARY_HOME_ENV as PRIMARY_HOME_ENV,
    LEGACY_HOME_ENV as LEGACY_HOME_ENV,
    default_runtime_root as _default_runtime_root,
)

PACKAGE_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])).resolve()
FROZEN_APP = bool(getattr(sys, "frozen", False))
APP_RUNTIME_SEED_SCHEMA_VERSION = 5

APP_SEED_RUNTIME_PATHS = (
    "vehicle.yml",
    "bobsim/vehicle/dampers/ttx25_mkii_c12_r12_pdf_v1.json",
    "external/BobLib/BobLib",
    "external/BobLib/Tools",
    "external/BobLib/Tests",
    "external/BobLib/development/prototypes",
    "bobsim/analyses/envelope/lite_setup.py",
    "bobsim/plotting",
    "bobsim/reporting",
    "bobsim/vehicle/tires",
    "bobsim/vehicle/templates",
    "bobsim/visualization/visual_templates",
    "bobsim/results/archives/reduced_order_eval_config.yml",
    "bobsim/results/archives/ramp_steer_config.yml",
    "bobsim/analyses/lap/lap_time_eval_config.yml",
    "bobsim/analyses/racing_line/racing_line_config.yml",
    "bobsim/analyses/maneuver/maneuver_config.yml",
    "bobsim/tracks",
    "bobsim/analyses/ggv/ggv_config.yml",
    "bobsim/analyses/ymd/ymd_config.yml",
    "bobsim/analyses/envelope/vehicle_review/vehicle_review_config.yml",
    "bobsim/analyses/response/mbd/build_vehicle_sim.mos",
    "bobsim/analyses/response/mbd/build_four_post_sim.mos",
    "bobsim/analyses/four_post/four_post_eval_config.yml",
    "bobsim/analyses/response/mbd/ramp_steer/ramp_steer_eval_config.yml",
    "bobsim/analyses/response/mbd/steady_state/steady_state_eval_config.yml",
    "bobsim/analyses/response/mbd/transient/transient_eval_config.yml",
    "bobsim/analyses/response/mbd/transient/step_steer_config.yml",
    "bobsim/optimization/envelope/config.yml",
    "bobsim/optimization/response/configs",
)


def _runtime_copy_ignore(_: str, names: list[str]) -> set[str]:
    ignored = {
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".coverage",
        "htmlcov",
    }
    return {name for name in names if name in ignored or name.endswith((".pyc", ".pyo"))}


APP_REFRESH_RUNTIME_PATHS = {
    "bobsim/vehicle/dampers/ttx25_mkii_c12_r12_pdf_v1.json",
    "external/BobLib/BobLib",
    "external/BobLib/Tools",
    "external/BobLib/Tests",
    "external/BobLib/development/prototypes",
    "bobsim/analyses/envelope/lite_setup.py",
    "bobsim/plotting",
    "bobsim/reporting",
    "bobsim/analyses/four_post/four_post_eval_config.yml",
    "bobsim/analyses/response/mbd/ramp_steer/ramp_steer_eval_config.yml",
    "bobsim/analyses/response/mbd/steady_state/steady_state_eval_config.yml",
    "bobsim/analyses/response/mbd/transient/transient_eval_config.yml",
    "bobsim/analyses/response/mbd/transient/step_steer_config.yml",
    "bobsim/analyses/response/mbd/build_vehicle_sim.mos",
    "bobsim/analyses/response/mbd/build_four_post_sim.mos",
}

APP_MERGE_RUNTIME_DIRS = {
    "bobsim/vehicle/tires",
    "bobsim/vehicle/templates",
}

APP_RUNTIME_SEED_MANIFEST_PATH = app_storage.RUNTIME_SEED_MANIFEST_PATH
APP_RESET_ON_RUNTIME_SEED_CHANGE_PATHS = (
    "bobsim/analyses/mbd/Build",
    "bobsim/analyses/mbd/BuildBobLib",
    "bobsim/analyses/mbd/generated_results",
    "bobsim/analyses/mbd/results",
    app_storage.MODELICA_BUILD_CACHE_ROOT.as_posix(),
)
APP_MODELICA_BUILD_FINGERPRINT_PATHS = (
    "external/BobLib/BobLib",
    "bobsim/analyses/response/mbd/build_vehicle_sim.mos",
    "bobsim/analyses/response/mbd/build_four_post_sim.mos",
)
RUNTIME_SEED_WARNINGS: list[str] = []
WINDOWS_LOCKED_FILE_ERRORS = {5, 32, 33}


def _is_locked_file_error(exc: OSError) -> bool:
    return isinstance(exc, PermissionError) or (
        platform.system() == "Windows"
        and getattr(exc, "winerror", None) in WINDOWS_LOCKED_FILE_ERRORS
    )


def _runtime_seed_warning(message: str) -> None:
    RUNTIME_SEED_WARNINGS.append(message)
    print(f"Runtime update warning: {message}", file=sys.stderr, flush=True)


def _retry_runtime_io(description: str, operation: Any) -> bool:
    last_error: OSError | None = None
    for attempt in range(6):
        try:
            operation()
            return True
        except OSError as exc:
            if not _is_locked_file_error(exc):
                raise
            last_error = exc
            time.sleep(0.15 * (attempt + 1))
    _runtime_seed_warning(f"{description} failed because a file is in use: {last_error}")
    return False


def _remove_runtime_path(path: Path) -> bool:
    if not path.exists() and not path.is_symlink():
        return True
    if path.is_dir() and not path.is_symlink():
        return _retry_runtime_io(f"Remove {path}", lambda: shutil.rmtree(path))
    return _retry_runtime_io(f"Remove {path}", lambda: path.unlink(missing_ok=True))


def _copy_runtime_file(source: Path, target: Path) -> bool:
    target.parent.mkdir(parents=True, exist_ok=True)
    return _retry_runtime_io(f"Copy {source} to {target}", lambda: shutil.copy2(source, target))


def _copy_runtime_tree(source: Path, target: Path, *, merge: bool = False) -> bool:
    def ignore(directory: str, names: list[str]) -> set[str]:
        ignored = _runtime_copy_ignore(directory, names)
        if merge:
            for name in names:
                original = Path(directory) / name
                existing = target / original.relative_to(source)
                if existing.exists() or existing.is_symlink():
                    if (not original.is_dir() or not existing.is_dir()
                            or original.is_symlink() or existing.is_symlink()):
                        ignored.add(name)
        return ignored

    target.parent.mkdir(parents=True, exist_ok=True)
    return _retry_runtime_io(
        f"Copy {source} to {target}",
        lambda: shutil.copytree(
            source,
            target,
            symlinks=True,
            ignore=ignore,
            dirs_exist_ok=merge,
        ),
    )


def _same_file_content(source: Path, target: Path) -> bool:
    try:
        return source.read_bytes() == target.read_bytes()
    except OSError:
        return False


def _source_path_current(source: Path, target: Path) -> bool:
    if not target.exists():
        return False
    if source.is_file():
        return target.is_file() and _same_file_content(source, target)
    if not source.is_dir() or not target.is_dir():
        return False

    for source_file in sorted(item for item in source.rglob("*") if item.is_file()):
        if _runtime_copy_ignore(str(source_file.parent), [source_file.name]):
            continue
        target_file = target / source_file.relative_to(source)
        if not target_file.is_file() or not _same_file_content(source_file, target_file):
            return False
    return True


def _fingerprint_paths(root: Path, rel_paths: Iterable[str]) -> dict[str, Any]:
    digest = hashlib.sha256()
    files: list[str] = []
    for rel_path in sorted(set(rel_paths)):
        path = root / rel_path
        if not path.exists():
            digest.update(f"missing:{rel_path}\n".encode("utf-8"))
            continue
        candidates = [path] if path.is_file() else sorted(item for item in path.rglob("*") if item.is_file())
        for candidate in candidates:
            rel = candidate.relative_to(root).as_posix()
            if _runtime_copy_ignore(str(candidate.parent), [candidate.name]):
                continue
            digest.update(f"path:{rel}\n".encode("utf-8"))
            try:
                digest.update(candidate.read_bytes())
            except OSError:
                digest.update(b"<unreadable>")
            digest.update(b"\n")
            files.append(rel)
    return {
        "digest": digest.hexdigest(),
        "file_count": len(files),
    }


def _runtime_seed_manifest(package_root: Path | None = None) -> dict[str, Any]:
    package_root = package_root or PACKAGE_ROOT
    fingerprint = _fingerprint_paths(package_root, APP_REFRESH_RUNTIME_PATHS)
    return {
        "schema": APP_RUNTIME_SEED_SCHEMA_VERSION,
        "digest": fingerprint["digest"],
        "file_count": fingerprint["file_count"],
    }


def _read_runtime_seed_manifest(runtime_root: Path) -> dict[str, Any] | None:
    manifest_path = runtime_root / APP_RUNTIME_SEED_MANIFEST_PATH
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _write_runtime_seed_manifest(runtime_root: Path, manifest: dict[str, Any]) -> None:
    manifest_path = runtime_root / APP_RUNTIME_SEED_MANIFEST_PATH
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def _runtime_seed_changed(previous: dict[str, Any] | None, current: dict[str, Any]) -> bool:
    if not previous:
        return True
    return (
        previous.get("schema") != current.get("schema")
        or previous.get("digest") != current.get("digest")
    )


def _seed_runtime_root(
    runtime_root: Path,
    *,
    package_root: Path | None = None,
    remove_runtime_path: Any | None = None,
) -> None:
    package_root = package_root or PACKAGE_ROOT
    remove_runtime_path = remove_runtime_path or _remove_runtime_path
    runtime_output_dirs = (
        "bobsim/analyses/lap/results",
        "bobsim/analyses/envelope/Build",
        "bobsim/analyses/envelope/results",
        "bobsim/analyses/mbd/Build",
        "bobsim/analyses/mbd/BuildBobLib",
        "bobsim/analyses/mbd/generated_results",
        "bobsim/analyses/mbd/results",
        "bobsim/optimization/Build",
        "bobsim/optimization/results",
        "bobsim/optimization/envelope/results",
        "bobsim/optimization/response/results",
        "bobsim/optimization/population",
        "bobsim/optimization/population_refined",
        *(path.as_posix() for path in app_storage.USER_DATA_DIRS),
    )
    runtime_root.mkdir(parents=True, exist_ok=True)
    current_seed = _runtime_seed_manifest(package_root)
    if _runtime_seed_changed(_read_runtime_seed_manifest(runtime_root), current_seed):
        for rel_path in APP_RESET_ON_RUNTIME_SEED_CHANGE_PATHS:
            remove_runtime_path(runtime_root / rel_path)

    for rel_path in APP_SEED_RUNTIME_PATHS:
        source = package_root / rel_path
        target = runtime_root / rel_path
        if not source.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        refresh = rel_path in APP_REFRESH_RUNTIME_PATHS
        merge = rel_path in APP_MERGE_RUNTIME_DIRS
        current = _source_path_current(source, target)
        if merge and (target.is_symlink() or (target.exists() and not target.is_dir())):
            continue
        if source.is_dir():
            if target.exists() and not target.is_dir():
                if not remove_runtime_path(target):
                    continue
            if refresh and target.exists() and not current:
                if not remove_runtime_path(target):
                    continue
            if target.exists():
                if merge:
                    _copy_runtime_tree(source, target, merge=True)
                continue
            _copy_runtime_tree(source, target)
        else:
            if target.is_dir():
                if not remove_runtime_path(target):
                    continue
            if target.exists() and (not refresh or current):
                continue
            _copy_runtime_file(source, target)
    for rel_path in runtime_output_dirs:
        (runtime_root / rel_path).mkdir(parents=True, exist_ok=True)
    _write_runtime_seed_manifest(runtime_root, current_seed)


def _prepare_runtime_root() -> Path:
    if not getattr(sys, "frozen", False):
        return PACKAGE_ROOT

    runtime_root = _default_runtime_root()
    _seed_runtime_root(runtime_root)
    os.environ[PRIMARY_HOME_ENV] = runtime_root.as_posix()
    os.chdir(runtime_root)
    return runtime_root
