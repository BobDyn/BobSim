"""Portable, versioned Simulation and Study packages with verified attachments."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import tempfile
from typing import BinaryIO
from uuid import uuid4
import zipfile

import yaml

from bobsim.build.modelica_generator import BUILD_BOBLIB_DIR

from app.server import data_services as data, studies
from bobsim.vehicle.vehicle_io import dump_vehicle

SCHEMA = "bobsim.package.v1"
MAX_BYTES = 4 * 1024**3
MAX_FILES = 20000
TOKEN = "bundle://"
INPUT_KEYS = {"boundary_csv", "centerline_csv", "ggv_csv", "racing_line_json", "track_csv", "data_file"}


def _map(value, function):
    if isinstance(value, dict):
        return {key: _map(child, function) for key, child in value.items()}
    if isinstance(value, list):
        return [_map(child, function) for child in value]
    return function(value) if isinstance(value, str) else value


def _remap_ids(value, identities):
    if isinstance(value, list):
        return [_remap_ids(child, identities) for child in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, child in value.items():
        if isinstance(child, str) and key in {"id", "simulation_id", "run_id", "result_id", "source_id",
                                             "vehicle_id", "analysis_id", "parent_id",
                                             "parent_analysis_id", "ggv_source_id", "racing_line_source_id",
                                             "baseline_run_id", "child_id"}:
            if child.startswith("saved-") and child[6:] in identities:
                child = "saved-" + identities[child[6:]]
            else:
                child = identities.get(child, child)
        if key in {'vehicle_ids', 'run_ids'} and isinstance(child, list):
            child = [identities.get(item, item) for item in child]
        result[key] = _remap_ids(child, identities)
    return result


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class Builder:
    """Gather only declared vehicle, analysis, result and animation dependencies."""

    def __init__(self) -> None:
        self.files: dict[str, Path | bytes] = {}
        self.aliases: dict[str, str] = {}
        self.folders: dict[Path, str] = {}

    def alias(self, path: Path, token: str) -> None:
        path = path.resolve()
        self.aliases[path.as_posix()] = token
        if path.is_relative_to(data.ROOT):
            self.aliases[path.relative_to(data.ROOT).as_posix()] = token

    def folder(self, path: Path) -> str:
        path = path.resolve()
        if path not in self.folders:
            parent = next((p for p in sorted(self.folders, key=lambda p: len(p.parts), reverse=True)
                           if path.is_relative_to(p)), None)
            self.folders[path] = (self.folders[parent] + "/" + path.relative_to(parent).as_posix()
                                  if parent else f"{TOKEN}assets/{len(self.folders):04d}")
            self.alias(path, self.folders[path])
        return self.folders[path]

    def file(self, path: Path, document=None) -> str:
        path = path.resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Package input is missing: {path.name}")
        token = self.folder(path.parent) + "/" + path.name
        self.alias(path, token)
        self.files[token.removeprefix(TOKEN)] = (
            yaml.safe_dump(document, sort_keys=False).encode() if document is not None else path)
        return token

    def vehicle(self, vehicle: dict) -> dict:
        vehicle = copy.deepcopy(vehicle)
        paths = vehicle.setdefault("paths", {})
        tire_root = (data.ROOT / paths.get("tire_templates", "bobsim/vehicle/tires")).resolve()
        for axle in ("front", "rear"):
            if axle in vehicle:
                name = data.tire_template_name(vehicle, vehicle[axle])
                self.file(tire_root / f"{name}.tir")
        paths["tire_templates"] = self.folder(tire_root)
        # BobLib is installed with the recipient's app; it is not a document attachment.
        paths["boblib"] = BUILD_BOBLIB_DIR
        return vehicle

    def config(self, text: str, workflow_id: str) -> str:
        workflow = data._workflow_by_id(workflow_id)
        config = yaml.safe_load(text)
        if not isinstance(config, dict):
            raise ValueError("Analysis configuration must be a mapping")
        base = (data.ROOT / workflow.config).parent if workflow.config else data.ROOT
        envelope = workflow_id in {"ggv", "ymd"}

        def walk(value):
            if not isinstance(value, dict):
                return
            for key, child in list(value.items()):
                if isinstance(child, dict):
                    walk(child)
                elif isinstance(child, str) and key in {"vehicle", "vehicle_template", *INPUT_KEYS}:
                    raw = child.format(model_dof=config.get("model_dof", 14))
                    path = ((base if envelope else data.ROOT) / raw).resolve()
                    if key in {"vehicle", "vehicle_template"} and path == data.ROOT / "vehicle.yml":
                        value[key] = TOKEN + "active-vehicle"
                    elif path.is_file():
                        document = self.vehicle(yaml.safe_load(path.read_text())) if key in {
                            "vehicle", "vehicle_template"} else None
                        value[key] = self.file(path, document)
                    elif key == "ggv_csv" and config.get("qss", {}).get("generate_if_missing", True):
                        # An ungenerated envelope is a dependency to compute, not a missing attachment.
                        continue
                    else:
                        raise FileNotFoundError(f"Missing {key} input: {child}")
        walk(config)
        return yaml.safe_dump(config, sort_keys=False)

    def result(self, result: dict) -> dict:
        result = copy.deepcopy(result)
        workflow = result["workflow"]["id"]
        directory = data._safe_repo_path(result["workspace_result_path"])
        if not directory.is_dir():
            raise FileNotFoundError("A saved result directory is missing")
        self.folder(directory)
        # Include report-layout.json, tires, signals, PDFs and report data, not just displayed files.
        for path in directory.rglob("*"):
            if path.is_symlink():
                raise ValueError("Result attachments cannot be symbolic links")
            if path.is_file() and path.name != "manifest.json":
                document = None
                if path == directory / "vehicle.yml":
                    document = self.vehicle(yaml.safe_load(path.read_text()))
                if path == directory / "config.yml":
                    document = yaml.safe_load(self.config(path.read_text(), workflow))
                self.file(path, document)
        return result

    def rewrite(self, value):
        aliases = sorted(self.aliases, key=len, reverse=True)
        def replace(text):
            if text.startswith(TOKEN):
                return text
            for old in aliases:
                if text == old or text.startswith(old + "/"):
                    return self.aliases[old] + text[len(old):]
            return text
        return _map(value, replace)


def export_package(kind: str, identity: str | None = None,
                   run_id: str | None = None, run_kind: str = 'batch') -> dict:
    """Create a portable document without embedding platform-specific executables."""
    builder = Builder()
    if kind in {"study", "run"}:
        definition = studies._read(str(identity))
        if kind == 'run':
            from app.server.study_runs import snapshot
            definition = snapshot(definition, str(run_id), run_kind)
        if any(batch["status"] in {"queued", "running"} for batch in definition["batches"]):
            raise ValueError("Wait for the study batch to finish before exporting")
        from app.server.study_runs import describe
        for batch in definition['batches']:
            batch.setdefault('configuration', describe(batch)['configuration'])
        for group in [definition, *definition["batches"]]:
            for variant in group.get("vehicles", []):
                variant["vehicle"] = builder.vehicle(variant["vehicle"])
                variant["baseline"] = builder.vehicle(variant["baseline"])
            for analysis in group.get("analyses", []):
                analysis["config_text"] = builder.config(analysis["config_text"], analysis["workflow_id"])
            for case in group.get("cases", []):
                if case.get("result"):
                    case["result"] = builder.result(case["result"])
        from app.server import operating_points
        from app.server.study_runs import native_description
        native_runs = []
        for native_id in definition.get('operating_points', {}).get('run_ids', []):
            run = operating_points.status(native_id)
            if run['status'] == 'running':
                raise ValueError('Wait for the operating-point run to finish before exporting')
            directory = operating_points._path(native_id)
            builder.folder(directory)
            for path in directory.rglob('*'):
                if path.is_symlink():
                    raise ValueError('Result attachments cannot be symbolic links')
                if path.is_file():
                    builder.file(path)
            native_runs.append(dict(id=native_id, directory=builder.folder(directory)))
            if kind == 'run':
                definition['name'] = native_description(run)['name']
        definition['native_runs'] = native_runs
        name = definition["name"]
        results = [c["result"] for b in definition["batches"] for c in b["cases"] if c.get("result")]
    elif kind == "simulation":
        workspace = data._vehicle_workspace_dir()
        path = workspace / "simulations.json"
        analyses = json.loads(path.read_text()) if path.exists() else []
        for analysis in analyses:
            analysis["config_text"] = builder.config(analysis["config_text"], analysis["workflow_id"])
        saved = data.saved_results_payload(data._active_vehicle_workspace_key())["results"]
        results = [builder.result(r) for r in saved]
        vehicle = builder.vehicle(data._load_vehicle_yaml_file(data.ROOT / "vehicle.yml"))
        name = vehicle.get("vehicle", {}).get("name", "Simulation")
        definition = {"vehicle": vehicle, "simulations": analyses, "results": results,
                      "groups": {filename: json.loads((workspace / filename).read_text())
                                 for filename in ("analysis_groups.json", "group_order.json")
                                 if (workspace / filename).exists()}}
    else:
        raise ValueError("Choose simulation, study, or run")
    # Capture existing animations as attachments; no solver is needed to view imported scenes.
    animations = []
    from app.server import visual
    result_ids = {r["id"] for r in results}
    for scene in visual.available_runs(data.ROOT):
        if scene.get("result_id") not in result_ids:
            continue
        animations.append({"id": scene["id"], "config": builder.file(data._safe_repo_path(scene["config"])),
                           "data": builder.file(data._safe_repo_path(scene["data"]))})
    package = {"schema": SCHEMA, "kind": kind, "name": name, "definition": builder.rewrite(definition),
               "animations": animations, "files": {},
               "requirements": {"binaries": "Resolve matching artifacts on the receiving platform"}}
    output = data.ROOT / "app/user_data/results/exports" / (uuid4().hex + ".bobsim")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            for name, source in builder.files.items():
                if isinstance(source, bytes):
                    blob = source
                elif source.suffix.lower() in {".json", ".yml", ".yaml"}:
                    try:
                        text = source.read_text()
                        obj = json.loads(text) if source.suffix == ".json" else yaml.safe_load(text)
                        obj = builder.rewrite(obj)
                        blob = (json.dumps(obj) if source.suffix == ".json" else yaml.safe_dump(obj)).encode()
                    except (ValueError, yaml.YAMLError, UnicodeError):
                        blob = source.read_bytes()
                else:
                    archive.write(source, name)
                    package["files"][name] = {"sha256": _hash(source), "size": source.stat().st_size}
                    continue
                archive.writestr(name, blob)
                package["files"][name] = {"sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob)}
            archive.writestr("package.json", json.dumps(package, allow_nan=False))
        if len(package["files"]) > MAX_FILES or sum(f["size"] for f in package["files"].values()) > MAX_BYTES:
            raise ValueError("Package exceeds the 4 GiB / 20,000 attachment limit")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {"path": output.relative_to(data.ROOT).as_posix(), "bytes": output.stat().st_size,
            "filename": data._saved_vehicle_id(str(package["name"])) + f".{kind}.bobsim"}


def _checked_archive(archive: zipfile.ZipFile) -> dict:
    infos = archive.infolist()
    if len(infos) > MAX_FILES + 1 or sum(i.file_size for i in infos) > MAX_BYTES:
        raise ValueError("Package exceeds the 4 GiB / 20,000 attachment limit")
    names = [i.filename for i in infos]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate archive paths")
    for info in infos:
        path = PurePosixPath(info.filename)
        if path.is_absolute() or ".." in path.parts or "\\" in info.filename or ":" in info.filename:
            raise ValueError("Unsafe archive path")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError("Symbolic links are not allowed in a package")
    if "package.json" not in names or archive.getinfo("package.json").file_size > 128 * 1024**2:
        raise ValueError("Missing or oversized package manifest")
    package = json.loads(archive.read("package.json"))
    if package.get("schema") != SCHEMA or package.get("kind") not in {"simulation", "study", "run"}:
        raise ValueError("Unsupported BobSim package format/version")
    if set(names) != {"package.json", *package["files"]}:
        raise ValueError("Package attachments do not match its manifest")
    if any(not name.startswith("assets/") for name in package["files"]):
        raise ValueError("Attachments must be under assets/")
    return package


def import_package(stream: BinaryIO, study_id: str | None = None) -> dict:
    """Validate and import into new storage; never overwrite an existing workspace."""
    identity = uuid4().hex
    storage = data.ROOT / "app/user_data/results/imported"
    storage.mkdir(parents=True, exist_ok=True)
    destination = storage / identity
    with zipfile.ZipFile(stream) as archive, tempfile.TemporaryDirectory(dir=storage) as temporary:
        stage = Path(temporary)
        package = _checked_archive(archive)
        if package['kind'] == 'run' and not study_id:
            raise ValueError('Open a study and use Import results to add this result set')
        if study_id and package['kind'] != 'run':
            raise ValueError('Choose a result-set package; whole studies use Import study')
        recipient = studies._read(study_id) if study_id else None
        for name, spec in package["files"].items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(name) as source, path.open("wb") as target:
                shutil.copyfileobj(source, target, 1024 * 1024)
            if path.stat().st_size != spec["size"] or _hash(path) != spec["sha256"]:
                raise ValueError(f"Attachment checksum mismatch: {name}")
        ids = {}
        raw_definition = package["definition"]
        native_ids = {n['id'] for n in raw_definition.get('native_runs', [])}
        if set(raw_definition.get('operating_points', {}).get('run_ids', [])) - native_ids:
            raise ValueError('Package is missing native result attachments; export it again from the source study')
        if package['kind'] == 'run':
            for batch in raw_definition.get('batches', []):
                ids[batch['id']] = uuid4().hex
                for entry in [*batch['vehicles'], *batch['analyses']]:
                    ids[entry['id']] = uuid4().hex
                for case in batch['cases']:
                    if case.get('result'):
                        ids[case['result']['id']] = 'import-' + uuid4().hex
        for native in raw_definition.get('native_runs', []):
            ids[native['id']] = uuid4().hex
        if package["kind"] == "simulation":
            for analysis in raw_definition["simulations"]:
                ids[analysis["id"]] = uuid4().hex
                for child in analysis.get("visualizations", []):
                    ids[child["id"]] = uuid4().hex
            for run in raw_definition["results"]:
                ids[run["id"]] = "import-" + uuid4().hex
        for scene in package.get("animations", []):
            ids[scene["id"]] = "imported_" + uuid4().hex

        def resolve(text):
            if text == TOKEN + "active-vehicle":
                return (data.ROOT / "vehicle.yml").as_posix()
            if text.startswith(TOKEN):
                member = text.removeprefix(TOKEN)
                path = PurePosixPath(member)
                if path.is_absolute() or ".." in path.parts or "\\" in member or not member.startswith("assets/"):
                    raise ValueError("Invalid attachment reference")
                if not (stage / member).exists():
                    raise ValueError("Package refers to a missing attachment")
                return (destination / member).relative_to(data.ROOT).as_posix()
            return text
        # Runtime result paths must refer to attachments, never recipient files.
        raw_results = (raw_definition.get("results", []) if package["kind"] == "simulation" else
                       [c["result"] for b in raw_definition.get("batches", [])
                        for c in b.get("cases", []) if c.get("result")])
        for run in raw_results:
            if not str(run.get("workspace_result_path", "")).startswith(TOKEN):
                raise ValueError("A result directory must be included in the package")
            if any(not str(f.get("path", "")).startswith(TOKEN) for f in run.get("files", [])):
                raise ValueError("A result attachment is missing from the package")
        definition = _remap_ids(_map(package["definition"], resolve), ids)
        # Embedded YAML is parsed rather than using textual substitution.
        groups = [definition, *definition.get("batches", [])]
        for group in groups:
            for analysis in group.get("analyses", group.get("simulations", [])):
                if analysis["workflow_id"] not in {w.id for w in data.WORKFLOWS}:
                    raise ValueError("This app does not support a packaged workflow")
                config = _remap_ids(_map(yaml.safe_load(analysis["config_text"]), resolve), ids)
                # Envelope paths are relative to the seed config; make attached inputs absolute.
                if analysis["workflow_id"] in {"ggv", "ymd"}:
                    config = _map(config, lambda s: (data.ROOT / s).as_posix()
                                  if s.startswith("app/user_data/results/imported/") else s)
                analysis["config_text"] = yaml.safe_dump(config, sort_keys=False)
        for name in package["files"]:
            path = stage / name
            if path.suffix not in {".json", ".yml", ".yaml"}:
                continue
            original = path.read_text(encoding="utf-8")
            obj = json.loads(original) if path.suffix == ".json" else yaml.safe_load(original)
            obj = _remap_ids(_map(obj, resolve), ids)
            path.write_text(json.dumps(obj) if path.suffix == ".json" else yaml.safe_dump(obj, sort_keys=False))
        # Validate structures before publishing any imported workspace.
        from app.server import operating_points
        native_installs = []
        for raw_native in raw_definition.get('native_runs', []):
            member = str(raw_native['directory'])
            if not member.startswith(TOKEN):
                raise ValueError('Native result directory must be included in the package')
            resolve(member)
            native_source = stage / member.removeprefix(TOKEN)
            native_run = json.loads((native_source / 'run.json').read_text())
            new_id = ids[raw_native['id']]
            native_run.update(id=new_id)
            if native_run['status'] == 'running':
                native_run['status'] = 'interrupted'
            (native_source / 'run.json').write_text(json.dumps(native_run, allow_nan=False))
            native_installs.append((native_source, operating_points._path(new_id)))
        if package["kind"] in {"study", "run"}:
            if len(definition["vehicles"]) > studies.LIMIT:
                raise ValueError("Too many study vehicles")
            for variant in definition["vehicles"]:
                studies.fields(variant["vehicle"])
            definition["id"] = uuid4().hex
            definition["name"] = str(definition["name"]) + " (imported)"
            for batch in definition["batches"]:
                batch.pop("job_id", None)
                if batch["status"] in {"running", "queued"}:
                    batch["status"] = "interrupted"
            if recipient is not None:
                if any(b['status'] in {'queued', 'running'} for b in recipient['batches']):
                    raise ValueError('Wait for the study batch to finish before importing results')
                batches = definition['batches']
                imported_native_ids = [ids[n['id']] for n in raw_definition.get('native_runs', [])]
                if len(batches) + len(imported_native_ids) != 1:
                    raise ValueError('A result-set package must contain exactly one result set')
                recipient['batches'].extend(batches)
                if imported_native_ids:
                    recipient.setdefault('operating_points', {'run_ids': []})['run_ids'].extend(imported_native_ids)
                definition = recipient
                result = dict(kind='run', id=study_id, run_id=batches[0]['id'] if batches else imported_native_ids[0],
                              run_kind='batch' if batches else 'native')
            else:
                result = {"kind": "study", "id": definition["id"]}
            target = studies._path(definition["id"])
        else:
            vehicle = definition["vehicle"]
            original_name = str(vehicle.get("vehicle", {}).get("name") or "Vehicle")
            key = data._saved_vehicle_id(original_name + "-import-" + identity[:8])
            vehicle.setdefault("vehicle", {})["name"] = original_name + " import " + identity[:8]
            key = data._vehicle_workspace_key_from_data(vehicle)
            target = data._safe_repo_path(data.VEHICLE_WORKSPACE_ROOT / key)
            if target.exists() or data._saved_vehicle_path(key).exists():
                raise ValueError("Imported workspace name already exists")
            studies.fields(vehicle)
            result = {"kind": "simulation", "source_id": "saved:" + key, "vehicle_key": key}
        # Import IDs are distinct; internal graph IDs remain stable within their new workspace.
        shutil.copytree(stage, destination)
        installed_native = []
        try:
            for native_source, native_target in native_installs:
                shutil.copytree(native_source, native_target)
                installed_native.append(native_target)
            if package["kind"] in {"study", "run"}:
                # Publish only after attachments and animations are installed.
                _install_animations(_remap_ids(package.get("animations", []), ids), resolve, result)
                studies._write(target, definition)
            else:
                _install_simulation(definition, target, key)
                result["study_id"] = _simulation_as_study(definition, key)
                _install_animations(_remap_ids(package.get("animations", []), ids), resolve, result)
        except BaseException:
            for native_target in installed_native:
                shutil.rmtree(native_target, ignore_errors=True)
            if package["kind"] == "study":
                target.unlink(missing_ok=True)
            elif package['kind'] == 'simulation':
                shutil.rmtree(target, ignore_errors=True)
                data._saved_vehicle_path(key).unlink(missing_ok=True)
                if result.get("study_id"):
                    studies._path(result["study_id"]).unlink(missing_ok=True)
            shutil.rmtree(destination, ignore_errors=True)
            raise
    return result


def _simulation_as_study(definition: dict, key: str) -> str:
    """Open an older simulation workspace as a study, preserving individual runs."""
    vehicle = studies._new_vehicle("Baseline", definition["vehicle"])
    study = {"id": uuid4().hex, "name": definition["vehicle"]["vehicle"]["name"],
             "vehicles": [vehicle], "analyses": [], "batches": []}
    for simulation in definition["simulations"]:
        study["analyses"].append({k: simulation[k] for k in ("id", "name", "workflow_id", "config_text")})
    for run in data.saved_results_payload(key)["results"]:
        analysis = next((a for a in study["analyses"] if a["id"] == (run.get("simulation") or {}).get("id")), None)
        if analysis is None:
            continue
        snapshot = copy.deepcopy(vehicle)
        if run.get("vehicle_snapshot"):
            snapshot["vehicle"] = data._load_vehicle_yaml_file(data._safe_repo_path(run["vehicle_snapshot"]))
            snapshot["baseline"] = copy.deepcopy(snapshot["vehicle"])
        setup = copy.deepcopy(analysis)
        if run.get("config_snapshot"):
            setup["config_text"] = data._safe_repo_path(run["config_snapshot"]).read_text()
        study["batches"].append({"id": uuid4().hex, "created_at": run.get("created_at", 0),
            "status": "succeeded", "vehicles": [snapshot], "analyses": [setup], "cases": [{
                "vehicle_id": vehicle["id"], "analysis_id": analysis["id"], "label": run["label"],
                "status": "succeeded", "result": run}]})
    study["batches"].sort(key=lambda batch: batch["created_at"])
    studies._write(studies._path(study["id"]), study)
    return study["id"]


def _install_simulation(definition: dict, target: Path, key: str) -> None:
    target.mkdir(parents=True)
    (target / "config").mkdir()
    vehicle = definition["vehicle"]
    text = dump_vehicle(vehicle)
    saved = data._saved_vehicle_path(key)
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_text(text)
    (target / "config/vehicle.yml").write_text(text)
    (target / "simulations.json").write_text(json.dumps(definition["simulations"]))
    for name, content in definition.get("groups", {}).items():
        if name not in {"analysis_groups.json", "group_order.json"}:
            raise ValueError("Unexpected workspace file")
        (target / name).write_text(json.dumps(content))
    for run in definition["results"]:
        run["id"] = data._validated_result_id(run["id"])
        directory = target / "results" / run["id"]
        source = data._safe_repo_path(run["workspace_result_path"])
        shutil.copytree(source, directory)
        old = run["workspace_result_path"]
        new = directory.relative_to(data.ROOT).as_posix()
        run = _map(run, lambda s: new + s[len(old):] if s == old or s.startswith(old + "/") else s)
        run.update(vehicle_key=key, vehicle_name=vehicle["vehicle"]["name"])
        (directory / "manifest.json").write_text(json.dumps(run))
        # Preserve checksums of rebased JSON outputs used by linked analyses.
        for output in run.get("files", []):
            if output.get("sha256"):
                output["sha256"] = _hash(data._safe_repo_path(output["path"]))
        (directory / "manifest.json").write_text(json.dumps(run))


def _install_animations(animations: list, resolve, result: dict) -> None:
    output = data.ROOT / "bobsim/visualization/results"
    for scene in animations:
        config = yaml.safe_load(data._safe_repo_path(resolve(scene["config"])).read_text())
        config = _map(config, resolve)
        if result["kind"] == "simulation":
            config.setdefault("source", {})["vehicle_key"] = result["vehicle_key"]
        output.mkdir(parents=True, exist_ok=True)
        path = output / f"{scene['id']}.yml"
        shutil.copy2(data._safe_repo_path(resolve(scene["data"])), path.with_suffix(".npz"))
        path.write_text(yaml.safe_dump(config, sort_keys=False))
