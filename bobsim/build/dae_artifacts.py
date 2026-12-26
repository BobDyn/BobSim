"""Cache Python-loadable DAE companions to native experiment executables."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from bobsim.build import native_artifacts as native

EXPORT_FILES = ("Tools/export_dae_system.py", "Tools/native/dae_bridge.c", "Tools/native/dae_system.py")


def yaw_exporter(boblib: Path) -> str:
    """Use the shipped yaw fixture or its location in the pinned 7870671 checkout."""
    tool = "Tools/export_native_ymd.py"
    return tool if (boblib / tool).is_file() else "Tests/export_native_ymd.py"


def digest(path: Path) -> str:
    """Hash artifact bytes without retaining them in memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def toolchain() -> dict:
    """Identify the compiler and exact OpenModelica shared runtime ABI."""
    compiler = shutil.which("omc")
    if not compiler:
        raise ValueError("OpenModelica is required to prepare a DAE export")
    libraries = ("libSimulationRuntimeC.so", "libOpenModelicaRuntimeC.so", "libomcgc.so")
    prefix = Path(compiler).resolve().parent.parent
    # Debian and Ubuntu packages install the runtime in lib/<multiarch triplet>/omc.
    found = [path.parent for pattern in ("lib/omc", "lib/*/omc")
             for path in sorted(prefix.glob(f"{pattern}/{libraries[0]}"))]
    if not found:
        raise ValueError(f"No OpenModelica runtime ({libraries[0]}) in {prefix}/lib")
    runtime = found[0]
    return {"omc": subprocess.check_output([compiler, "--version"], text=True).strip(),
            "cc": subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
            "system": platform.system(), "machine": platform.machine(), "libc": list(platform.libc_ver()),
            "runtime_sha256": {name: digest(runtime / name) for name in libraries}}


def identity(selection: dict, kind: str) -> dict:
    """Include the exact wrapper, physics sources, bridge, and compiler settings."""
    return {"schema_version": 1, "format": "dae", "model_identity": native.identity(selection, kind),
            "wrapper_sha256": hashlib.sha256(native.wrapper(selection, kind)[1].encode()).hexdigest(),
            "exporter_sha256": {name: digest(native.BOBLIB / name) for name in EXPORT_FILES},
            "toolchain": toolchain(), "lto": True, "compiler_jobs": 2}


def artifact_dir(expected: dict) -> Path:
    """Locate a separate immutable cache entry for this format."""
    key = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
    return native.CACHE.parent / "dae" / key


def checked_manifest(directory: Path) -> dict:
    """Verify the entire distributable package before reuse or publication."""
    manifest = json.loads((directory / "manifest.json").read_text())
    files = manifest["file_sha256"]
    required = {"system/__init__.py", "system/_runtime.py", "system/system.json",
                "system/_build/System.mo", "system/_build/bridge.so", "system/_build/model_init.xml",
                "system/_build/model_16dae.c"}
    if not required <= files.keys() or manifest.get("validation", {}).get("status") != "passed":
        raise ValueError("Incomplete DAE package")
    residual = manifest["validation"].get("consistent_residual_max", math.inf)
    if not math.isfinite(residual) or residual > 1e-7:
        raise ValueError("DAE consistency validation is missing or failed")
    for name, checksum in files.items():
        path = directory / name
        if (Path(name).is_absolute() or ".." in Path(name).parts
                or not path.resolve().is_relative_to(directory.resolve())):
            raise ValueError("Invalid DAE artifact path")
        if not path.is_file() or path.is_symlink() or digest(path) != checksum:
            raise ValueError(f"Missing or changed DAE file: {name}")
    source = directory / "system/_build/System.mo"
    if digest(source) != manifest["identity"]["wrapper_sha256"]:
        raise ValueError("DAE model wrapper does not match its identity")
    return manifest


def probe(package: Path, output: Path) -> dict:
    """Initialize and evaluate residuals/Jacobians in a fresh worker process.

    This checks runtime integrity, not steady-state acceptance or transient
    reproduction. No integration or operating-envelope sweep is performed.
    """
    script = '''
import importlib.util, json, pathlib, sys
import numpy as np
p = pathlib.Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("dae_runtime", p / "_runtime.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
s = m.System(p)
x, dx, z = s.initial_state, s.initial_derivative, s.initial_algebraic
u = np.zeros(s.nu)
r = s.residual(0., x, dx, z, u)
point = s.solve_consistent(inputs=u, tolerance=1e-7)
dx, z = point['xdot'], point['z']
j = s.jacobian(0., x, dx, z, u)
assert s.nr > 0 and s.nx + s.nz == s.nr
assert np.isfinite(r).all() and np.isfinite(j.data).all()
consistent = s.residual(0., x, dx, z, u)
np.testing.assert_allclose(s.residual(0., x, dx, z, u), consistent, rtol=0, atol=0)
assert np.max(np.abs(consistent)) <= 1e-7
pathlib.Path(sys.argv[2]).write_text(json.dumps(dict(status="passed", states=s.nx,
    algebraics=s.nz, residuals=s.nr, inputs=s.nu, jacobian_nonzeros=j.nnz,
    consistent_residual_max=float(np.max(np.abs(consistent))),
    consistency_iterations=point['iterations'], consistency_seconds=point['wall_s'],
    initial_residual_max=float(np.max(np.abs(r))))))
'''
    completed = subprocess.run([sys.executable, "-c", script, str(package), str(output)],
                               env={**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
                               capture_output=True, text=True, timeout=120, cwd=package.parent)
    (output.parent / "validation.log").write_text(completed.stdout + completed.stderr)
    if completed.returncode:
        raise RuntimeError("DAE initialization/residual validation failed; see validation.log")
    return json.loads(output.read_text())


def build(selection: dict, kind: str) -> Path:
    """Build a companion using exactly the native executable's model wrapper."""
    expected = identity(selection, kind)
    destination = artifact_dir(expected)
    if destination.exists():
        try:
            if checked_manifest(destination)["identity"] == expected:
                return destination
        except (OSError, ValueError, KeyError):
            pass
        destination.rename(destination.with_name("invalid-" + uuid.uuid4().hex))
    destination.parent.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location("boblib_dae_export", native.BOBLIB / EXPORT_FILES[0])
    if spec is None or spec.loader is None:
        raise ValueError("BobLib does not provide the native DAE exporter")
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="build-", dir=destination.parent) as temporary:
        work = Path(temporary)
        try:
            name, source = native.wrapper(selection, kind)
            package = exporter.export_system(name, work / "system", source=source, jobs=2, lto=True)
            # Object files are build intermediates; retain generated C, headers,
            # sparsity/variable metadata, runtime resources and Modelica wrapper.
            for path in (package / "_build").glob("*.o"):
                path.unlink()
            # Relocation is part of acceptance: a build-directory-only success
            # must never produce a distributable cache entry.
            with tempfile.TemporaryDirectory(prefix="dae-relocation-") as relocated:
                moved = Path(relocated) / "system"
                shutil.copytree(package, moved)
                validation = probe(moved, work / "validation.json")
            if identity(selection, kind) != expected:
                raise RuntimeError("Sources or toolchain changed during DAE build")
            manifest = {"identity": expected, "package": "system", "format": "dae",
                        "portable": False, "validation": validation,
                        "build_seconds": time.perf_counter() - started,
                        "file_sha256": {p.relative_to(work).as_posix(): digest(p)
                                        for p in sorted(package.rglob("*")) if p.is_file()}}
            (work / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            checked_manifest(work)
            work.rename(destination)
        except Exception:
            shutil.copytree(work, destination.parent / ("failed-" + uuid.uuid4().hex))
            raise
    return destination
