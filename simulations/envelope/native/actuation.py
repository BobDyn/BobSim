"""Prepare a separate native study with an extended front suspension fit."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from simulations.envelope.native import cache

UPPER_RAD = 0.20
PARAMETER = "chassis.front.upper"


def wide_front(package: Path, boblib: Path) -> Path:
    """Change the fit interval before initialization, preserving the FMU and its default study."""
    files = cache.identity(package, boblib, "ggv")["files"]
    meta = json.loads((package / "system.json").read_bytes())
    if meta["assembly"] != "LiteDirect" or PARAMETER in meta["recipe"]:
        raise ValueError("Expected the original LiteDirect front actuation fit")
    target = package.parent / "front-020"
    original = files.pop("system.json")
    meta["recipe"][PARAMETER] = UPPER_RAD
    meta["study_fit"] = dict(source=original, upper_rad=UPPER_RAD)
    if not target.exists():
        model = ET.parse(package / "_build/model_init.xml")
        parameter = model.find(f".//ScalarVariable[@name='{PARAMETER}']")
        if (parameter is None or parameter.get("isValueChangeable") != "true"
                or float(parameter[0].get("start", "nan")) != 0.18):
            raise ValueError("The compiled front actuation fit has no supported adjustable upper bound")
        with TemporaryDirectory(dir=package.parent) as work:
            staged = Path(work) / "lite"
            for name in files:
                (staged / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(package / name, staged / name)
            cache.write_json(staged / "system.json", meta)
            try:
                staged.rename(target)
            except OSError:
                if not target.is_dir():
                    raise
    actual = cache.identity(target, boblib, "ggv")["files"]
    actual.pop("system.json")
    if actual != files or json.loads((target / "system.json").read_bytes()) != meta:
        raise ValueError("Front actuation study differs from the verified FMU")
    return target
