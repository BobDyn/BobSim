"""Prepare and package alternative execution formats for one Modelica model.

Native executables and native DAE exports are supported. FMI exports belong in
the same format map when their wrapper and calibration parity are implemented;
the existing standalone FMU exporter is not silently treated as an equivalent.
"""
from __future__ import annotations

from pathlib import Path
import time

from bobsim.build import dae_artifacts as dae, knc_catalog, native_artifacts as native

FORMATS = ("native", "dae")


def validate_formats(formats: tuple[str, ...]) -> None:
    """Reject missing, duplicate, or unsupported format requests before building."""
    if not formats or len(set(formats)) != len(formats) or any(item not in FORMATS for item in formats):
        raise ValueError("Supported model formats are native and dae; FMU pairing is not implemented yet")


def prepare(selection: dict, kind: str, formats: tuple[str, ...] = FORMATS) -> dict[str, Path]:
    """Build requested formats sequentially, sharing the exact model wrapper."""
    validate_formats(formats)
    expected = native.identity(selection, kind)
    paths = {}
    for format_name in formats:
        if format_name == "native":
            directory = native.build(selection, kind)
            actual = native.checked_manifest(directory)["identity"]
        else:
            directory = dae.build(selection, kind)
            actual = dae.checked_manifest(directory)["identity"]["model_identity"]
        if actual != expected or native.identity(selection, kind) != expected:
            raise RuntimeError("Model sources changed between format builds")
        paths[format_name] = directory
    return paths


def generate(entry: dict, output: Path, formats: tuple[str, ...] = FORMATS) -> dict:
    """Archive each requested format under one shared catalog model identity."""
    validate_formats(formats)
    started = time.monotonic()
    expected = native.identity(entry["selection"], entry["kind"])
    artifacts: dict[str, dict] = {}
    for format_name in formats:
        if format_name == "native":
            result = knc_catalog.generate(entry, output)
            if result["status"] != "ready":
                return {**entry, "status": "failed", "formats": artifacts, "failed_format": format_name,
                        "log": result.get("log"), "returncode": result.get("returncode")}
        else:
            directory = dae.build(entry["selection"], entry["kind"])
            manifest = dae.checked_manifest(directory)
            if manifest["identity"]["model_identity"] != expected:
                raise RuntimeError("DAE model identity differs from the requested model")
            files = sorted([*manifest["file_sha256"], "manifest.json"])
            archive = knc_catalog.archive_bundle(directory, files, output)
            result = {"status": "ready", "identity": manifest["identity"], "cache_key": directory.name,
                      "archive": archive.name, "runtime_bytes": sum((directory / f).stat().st_size for f in files),
                      "compressed_bytes": archive.stat().st_size, "validation": manifest["validation"]}
        actual = result["identity"] if format_name == "native" else result["identity"]["model_identity"]
        if actual != expected or native.identity(entry["selection"], entry["kind"]) != expected:
            raise RuntimeError("Model sources changed between format builds")
        artifacts[format_name] = {**result, "archive_sha256": dae.digest(output / result["archive"])}
    return {**entry, "status": "ready", "identity": expected, "formats": artifacts,
            "seconds": round(time.monotonic() - started, 2),
            "runtime_bytes": sum(a["runtime_bytes"] for a in artifacts.values()),
            "compressed_bytes": sum(a["compressed_bytes"] for a in artifacts.values())}
