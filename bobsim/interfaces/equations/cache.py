"""Content keys for local BobLib operating-point results."""

from __future__ import annotations

import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile


LITE_LIBRARIES = ("libSimulationRuntimeC.so", "libOpenModelicaRuntimeC.so", "libomcgc.so", "libmoo.so")


def shared_library(name: str) -> bool:
    """Whether a packaged file is a runtime library. Its exact name depends on the OpenModelica build."""
    return re.fullmatch(r"lib[\w+-]+\.so(\.\d+)*", name) is not None


def digest(path: Path) -> str:
    """Hash the bytes actually used by the DAE worker."""
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def key(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def solver_sources(boblib: Path, study: str) -> list[str]:
    """Fingerprint the actual trim equations, including the pre-split BobLib pin."""
    scripts = ["Tools/python_system.py", "Tests/benchmark_python_operating_points.py", "Tests/benchmark_python_ggv.py"]
    if (boblib / "Tools/native/native_trim.py").is_file():
        native = "Tools/native"
        scripts.extend(["Tools/native/native_trim.py", "Tools/native/operating_point_layout.py", "Tests/tool_paths.py"])
    else:
        native = "Tests"
        scripts.append("Tests/benchmark_native_operating_points.py")
    scripts.append(f"{native}/native_ggv_boundary.py")
    if study == "ymd":
        scripts.append(f"{native}/native_ymd.py")
    else:
        scripts.extend(["Tests/benchmark_native_ggv.py", "Tests/benchmark_native_ggv_batches.py"])
    return scripts


def identity(package: Path, boblib: Path, study: str) -> dict:
    """Include calibration, generated code, runtime and numerical dependencies."""
    metadata = json.loads((package / "system.json").read_text())
    if metadata.get("interface") != "native_dae" or metadata.get("library", "bridge.so") != "bridge.so":
        raise ValueError("Expected a local BobLib native DAE export")
    files = ["system.json", "_runtime.py", "_build/System.mo", "_build/bridge.so",
             "_build/model_init.xml", "_build/model_info.json"]
    allowed = {"bridge.so", "model_init.xml", "model_16dae.c"}
    if metadata.get("assembly") == "LiteDirect":
        files.remove("_build/System.mo")
        files.append("_build/model_JacLSJac1.bin")
        libraries = [name for name in metadata["sha256"] if shared_library(name)]
        files.extend("_build/" + lib for lib in libraries)
        allowed = {"bridge.so", "model_init.xml", "model_info.json", "model_JacLSJac1.bin", *libraries}
    hashes = {name: digest(package / name) for name in files}
    expected = metadata.get("sha256", {})
    if not {"bridge.so", "model_init.xml"} <= expected.keys():
        raise ValueError("Missing DAE calibration hashes")
    for name, checksum in expected.items():
        if name not in allowed:
            raise ValueError(f"Unexpected DAE artifact {name}")
        if (hashes.get("_build/" + name) or digest(package / "_build" / name)) != checksum:
            raise ValueError(f"{name} differs from the compiled calibration in system.json")
    scripts = solver_sources(boblib, study)
    return dict(schema=1, study=study, model=metadata["model"], files=hashes,
                solvers={name: digest(boblib / name) for name in scripts},
                python=sys.version, numpy=version("numpy"), scipy=version("scipy"))


def write_json(path: Path, data: object) -> None:
    """Publish complete JSON even if two studies finish at the same time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(data, stream, allow_nan=False)
        except Exception:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    os.replace(temp, path)


def read_result(path: Path, request: dict) -> dict | None:
    """A partial, damaged or unrelated entry is a cache miss."""
    try:
        entry = json.loads(path.read_bytes())
        if entry["request"] == request and entry["checksum"] == key(entry["result"]):
            return entry["result"]
    except (OSError, TypeError, ValueError, KeyError):
        pass
    return None


def save_result(path: Path, request: dict, result: dict) -> None:
    write_json(path, dict(request=request, checksum=key(result), result=result))
