"""Code identity for generated GGV envelopes."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
import sys

GGV_PHYSICS_DIGEST_FILE = "ggv-physics.sha256"
GGV_SOURCES = (
    "simulations/lap/lap_time_eval_sim.py",
    "simulations/envelope/ggv/ggv_generation.py",
    "simulations/envelope/compiled_case.py",
    "simulations/envelope/catalog.py",
    "simulations/envelope/lite_setup.py",
    "simulations/response/native/calibration.py",
    "common/vehicle_io.py",
    "common/differentials.py",
    "common/modelica_generator.py",
    "common/lite_build.py",
    "common/native_artifacts.py",
    "common/dae_artifacts.py",
    "common/physics_provenance.py",
)


def ggv_physics_sha256(source_root: Path) -> str:
    """## GGV Physics Fingerprint

    Parameters
    ----------
    source_root : Path
        Checkout containing the physics sources when running from source.

    Returns
    -------
    str
        Source digest, or the build-time digest shipped with a frozen app.
    """
    if getattr(sys, "frozen", False):
        package_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        digest = (package_root / GGV_PHYSICS_DIGEST_FILE).read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError("Invalid bundled GGV physics fingerprint. Rebuild or reinstall BobSim.")
        return digest

    inputs = [source_root / path for path in GGV_SOURCES]
    for relative in ("simulations/envelope/native", "simulations/lap/core"):
        sources = sorted((source_root / relative).rglob("*.py"))
        if not sources:
            raise FileNotFoundError(f"Missing physics sources: {source_root / relative}")
        inputs.extend(sources)
    digest_builder = hashlib.sha256()
    for source in inputs:
        digest_builder.update(source.relative_to(source_root).as_posix().encode("utf-8"))
        digest_builder.update(b"\0")
        digest_builder.update(source.read_bytes())
        digest_builder.update(b"\0")
    return digest_builder.hexdigest()
