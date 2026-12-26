"""Build a calibrated LiteDirect FMU from Setup and a trusted local driver build."""

from __future__ import annotations

from collections import defaultdict
from contextlib import redirect_stdout
import io
import json
import math
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from bobsim.interfaces.native.calibration import calibration_fields
from bobsim.build.lite_build import check_export, ensure_base as ensure_base
from bobsim.build.native_artifacts import architecture
from bobsim.vehicle.vehicle_io import repo_root
from bobsim.interfaces.equations import cache, lite

# The pinned direct vehicle has one structural configuration. Its rotors
# contribute scalar inertias to both sides of the comparison.
SUPPORTED = dict(front="stabar", rear="stabar", front_rod_to="lower", rear_rod_to="upper",
                 differential="ClutchLSD", front_brakes="Outboard", rear_brakes="Outboard", rotor_effects=True)
FIELD = re.compile(r"(pVehicle\.[a-zA-Z0-9_.]+)(?:\[([0-9,]+)\])?")


def scalar(text: str | None) -> float:
    if text is None:
        raise ValueError("Missing compiled default")
    if text in ("true", "false"):
        return float(text == "true")
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Non-finite vehicle calibration")
    return value


def nested(changes: dict[str, float], parameters: dict[str, float]) -> dict:
    """Expand changed table cells into BobLib's complete one-based array recipe."""
    arrays: dict[str, dict[tuple[int, ...], float]] = defaultdict(dict)
    records: dict = {}
    for key in changes:
        match = FIELD.fullmatch(key)
        if not match:
            raise ValueError(f"Invalid record name {key}")
        name = match[1]
        if match[2]:
            arrays[name] = {}
        else:
            arrays[name][()] = changes[key]
    for key, default in parameters.items():
        match = FIELD.fullmatch(key)
        if match and match[2] and match[1] in arrays:
            arrays[match[1]][tuple(map(int, match[2].split(",")))] = changes.get(key, default)

    def expand(values, index=()):
        if index in values:
            return values[index]
        children = {k[len(index)] for k in values if k[:len(index)] == index}
        if not children or children != set(range(1, len(children) + 1)):
            raise ValueError("Incomplete compiled calibration array")
        return [expand(values, (*index, i)) for i in sorted(children)]

    for name, values in sorted(arrays.items()):
        target = records
        *prefix, leaf = name.split(".")
        for element in prefix:
            target = target.setdefault(element, {})
        target[leaf] = expand(values)
    return records


def compare(fields: dict, parameters: dict, defaults: dict) -> tuple[dict, list[str]]:
    """Require every requested fixed or inactive field to equal the compiled value."""
    changes = {}
    fixed = []
    for name, value in fields.items():
        if type(value) not in (bool, int, float) or not math.isfinite(value):
            raise ValueError(f"Invalid Setup value for {name}")
        if name in parameters:
            if float(value) != parameters[name]:
                changes[name] = float(value)
        elif name not in defaults or scalar(defaults[name]) != value:
            raise ValueError(f"Setup requires a different build for {name}")
        else:
            fixed.append(name)
    return changes, sorted(fixed)


def inputs(vehicle: dict) -> dict:
    """Validate structural choices before a potentially expensive translation."""
    if architecture(vehicle) != SUPPORTED:
        raise ValueError("LiteDirect requires the practice EV architecture with two stabilizer bars, "
                         "a clutch differential and outboard brakes. Other architectures support native MBD studies.")
    return calibration_fields(vehicle, "maneuver", repo_root())


def plan(base: Path, vehicle: dict) -> tuple[dict, dict, dict]:
    """Read the two parameter contracts without executing the archive."""
    fields = inputs(vehicle)
    archive = check_export(base)
    with ZipFile(archive) as z:
        meta = json.loads(z.read("resources/boblib-build.json"))
        if meta["backend"] != "direct-fmu" or meta["recipe_calibration"]:
            raise ValueError("Setup requires a base LiteDirect export with the original defaults")
        xml = ET.fromstring(z.read("modelDescription.xml"))
        parameters = {
            v.attrib["name"]: scalar(v.find("Real").get("start"))
            for v in xml.findall("ModelVariables/ScalarVariable")
            if v.get("causality") == "parameter" and v.get("name", "").startswith("pVehicle.")
            and v.find("Real") is not None
        }
        model = ET.fromstring(z.read("resources/model_init.xml"))
        defaults = {v.attrib["name"]: v[0].get("start") for v in model.iter("ScalarVariable") if len(v)}
    changes, fixed = compare(fields, parameters, defaults)
    recipe = nested(changes, parameters)
    report = dict(base_sha256=cache.digest(archive), fields_sha256=cache.key(fields),
                  editable=len(fields) - len(fixed), fixed=fixed, changed=sorted(changes))
    return recipe, report, meta


def packager() -> Path:
    """Find BobLib's Lite packager, including pins from before it moved out of Tests."""
    boblib = repo_root() / "external/BobLib"
    for folder in ("Tools/lite", "Tests"):
        path = boblib / folder / "build_lite_direct_fmu.py"
        if path.is_file():
            return path
    raise ValueError("The pinned BobLib has no Lite packager. Initialize the submodule with make init")


def setup_id(report: dict) -> str:
    """Separate calibrations, changed builders and base FMUs in the local cache."""
    return cache.key(dict(base=report["base_sha256"], fields=report["fields_sha256"],
                          builder=cache.digest(repo_root() / "bobsim/analyses/envelope/lite_setup.py"),
                          packager=cache.digest(packager())))


def cached_export(base: Path, root: Path, report: dict) -> Path | None:
    """Reuse a matching checked package without republishing a new FMU GUID."""
    if not report["changed"]:
        return check_export(base)
    output = root / "vehicles" / setup_id(report)
    if not output.exists():
        return None
    if output.is_symlink() or json.loads((output / "setup.json").read_bytes()) != report:
        raise ValueError("Cached Setup differs from the requested calibration")
    archive = check_export(output)
    if cache.digest(archive) != (output / "archive.sha256").read_text().strip():
        raise ValueError("Cached Setup archive has changed")
    return archive


def build(base: Path, vehicle: dict, output: Path, expected: str | None = None) -> Path:
    """Reuse the pinned translation and package the new calibration in a fresh FMU."""
    recipe, report, meta = plan(base, vehicle)
    if expected and expected != setup_id(report):
        raise ValueError("Setup or the base build changed during preparation")
    work = base.with_name(base.name + ".native")
    source = work / "model/source"
    direct = work / "direct"
    launch = work / "launch"
    snapshot = output.with_name(output.name + ".native")
    if output.exists() or snapshot.exists():
        raise ValueError("Choose an unused Setup output directory")
    # BobLib patches the bridge's library search path and rebuilds the
    # stepper during packaging. Verify each input against its build record.
    build_info = json.loads((base / "build.json").read_bytes())
    if cache.digest(direct / "_build/bridge.so") != build_info["model_sha256"]:
        raise ValueError("The original bridge has changed")
    for path in (direct / "system.json", launch / "stepper_config.h"):
        if cache.digest(path) != meta["source_sha256"][path.name]:
            raise ValueError(f"Local build differs from the supplied archive at {path.name}")
    for name in ("model_init.xml", "model_info.json", "model_JacLSJac1.bin"):
        if cache.digest(direct / "_build" / name) != meta["packaged_sha256"]["resources/" + name]:
            raise ValueError(f"Local build differs from the supplied archive at {name}")
    sys.path.insert(0, str(packager().parent))
    from build_lite_direct_fmu import build as package
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "vehicle"
        model = Path(tmp) / "vehicle.native"
        # A study applies the low-speed option when it builds its reference.
        lite.snapshot(source, model / "model/source", dict(meta, low_speed_relaxation=False))
        # A managed build is atomically moved after translation. The BobLib
        # screen records its absolute working path, so bind a temporary copy
        # only after verifying the whole candidate and its screen inputs.
        screen = json.loads((launch / "report.json").read_bytes())
        if Path(screen["package"]).resolve() != direct.resolve():
            if screen["system_metadata"] != json.loads((direct / "system.json").read_bytes()):
                raise ValueError("Solver screen belongs to another native translation")
            local = Path(tmp) / "launch"
            local.mkdir()
            for name in ("stepper_config.h", "stepper.so"):
                if cache.digest(launch / name) != screen["source_hashes"][name]:
                    raise ValueError(f"Solver screen changed at {name}")
                shutil.copy2(launch / name, local / name)
            cache.write_json(local / "report.json", dict(screen, package=str(direct.resolve())))
            launch = local
        # The upstream packager prints the complete vehicle record.
        with redirect_stdout(io.StringIO()):
            package(direct, launch, stage, command_jacobian=meta["command_jacobian"], recipe=recipe,
                    model_sources=meta["model_sources_sha256"], state_scales=meta["state_scales"],
                    low_speed_relaxation=meta["low_speed_relaxation"])
        archive = check_export(stage)
        (stage / "archive.sha256").write_text(cache.digest(archive))
        if cache.digest(stage / "archive/resources/bridge.so") != meta["packaged_sha256"]["resources/bridge.so"]:
            raise ValueError("Repackaged vehicle uses a different bridge")
        cache.write_json(stage / "setup.json", report)
        cache.write_json(stage / "recipe.json", recipe)
        model.rename(snapshot)
        stage.rename(output)
    return output / "LiteDirect.fmu"


def resolve(base: Path, root: Path, vehicle: dict, report: dict) -> Path:
    """Serialize publication and keep replaced calibration artifacts for inspection."""
    import fcntl
    from uuid import uuid4

    identity = setup_id(report)
    output = root / "vehicles" / identity
    snapshot = output.with_name(identity + ".native")
    output.parent.mkdir(parents=True, exist_ok=True)
    with (output.parent / (identity + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if output.is_symlink() or snapshot.is_symlink():
            raise ValueError("Invalid Setup cache path")
        try:
            archive = cached_export(base, root, report)
            if archive:
                return archive
        except (ValueError, OSError, KeyError, TypeError, BadZipFile, ET.ParseError):
            if not report["changed"]:
                raise
        if output.exists() or snapshot.exists():
            backup = output.parent / (".replaced-" + uuid4().hex)
            backup.mkdir()
            for item in (output, snapshot):
                if item.exists():
                    item.rename(backup / item.name)
        return build(base, vehicle, output, identity)
