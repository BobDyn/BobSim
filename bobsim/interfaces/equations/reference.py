"""Build the audited full-vehicle operating-point fixtures from the BobLib pin."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from bobsim.build import dae_artifacts, native_artifacts
from bobsim.interfaces.equations import cache


def prepare(root: Path, kind: str) -> Path:
    """Reuse matching exports across track changes and GGV/QSS requests."""
    boblib = native_artifacts.BOBLIB
    exporter = native_artifacts.exporter()
    name, source = exporter.vehicle_model("stabar", "stabar", rotor_effects=True,
                                          front_brakes="Outboard", rear_brakes="Outboard")
    sources = [*dae_artifacts.EXPORT_FILES, dae_artifacts.yaw_exporter(boblib)]
    build = dict(kind=kind, wrapper=cache.key(source), toolchain=dae_artifacts.toolchain(),
                 library=exporter.source_fingerprint(boblib)["sha256"],
                 exporter={f: cache.digest(boblib / f) for f in sources})
    directory = root / "exports" / cache.key(build)
    package = directory / "system"
    if not directory.exists():
        directory.parent.mkdir(parents=True, exist_ok=True)
        print(f"Compiling BobLib {kind.upper()} reference vehicle", flush=True)
        with TemporaryDirectory(dir=directory.parent) as work:
            stage = Path(work) / "export"
            stage.mkdir()
            wrapper = stage / "Plant.mo"
            wrapper.write_text(source)
            target = stage / "system"
            if kind == "ymd":
                args = [boblib / dae_artifacts.yaw_exporter(boblib), wrapper, name, target]
            else:
                args = [boblib / "Tools/export_dae_system.py", name, target, "--source", wrapper, "--lto"]
            subprocess.run([sys.executable, *args], check=True)
            cache.write_json(stage / "build.json", build)
            try:
                stage.rename(directory)
            except OSError:
                if not package.is_dir():
                    raise
    if json.loads((directory / "build.json").read_bytes()) != build or (directory / "Plant.mo").read_text() != source:
        raise ValueError(f"Reference export does not match the requested vehicle in {directory}")
    if kind == "ymd":
        metadata = json.loads((package / "system.json").read_bytes())
        if metadata.get("base_wrapper_sha256") != cache.digest(directory / "Plant.mo"):
            raise ValueError("YMD export differs from the reference vehicle")
    elif (package / "_build/System.mo").read_text() != source:
        raise ValueError("GGV export differs from the reference vehicle")
    return package
