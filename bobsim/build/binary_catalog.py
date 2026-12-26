"""Build the complete native catalog and publish verified bundles to private S3."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import itertools
import json
from pathlib import Path
import re
import subprocess

from bobsim.build import dae_artifacts as dae, knc_catalog, model_bundles, native_artifacts as native


def entries() -> list[dict]:
    """Enumerate all supported structural combinations for the current platform."""
    catalog = json.loads((native.BOBLIB / "Tools/architectures.json").read_text())
    keys = ("front", "rear", "differential", "front_brakes", "rear_brakes",
            "rotor_effects", "front_rod_to", "rear_rod_to")
    choices = (catalog["axles"], catalog["axles"], catalog["differentials"],
               catalog["front_brakes"], catalog["rear_brakes"], (True,),
               ("lower", "upper"), ("lower", "upper"))
    result = knc_catalog.entries()
    for values in itertools.product(*choices):
        selection = dict(zip(keys, values))
        result.append({"name": "maneuver-" + "-".join(map(str, values)),
                       "kind": "maneuver", "selection": selection})
    return result


def digest(path: Path) -> str:
    """Hash a file without loading its full contents into memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(output: Path, jobs: int, formats: tuple[str, ...] = model_bundles.FORMATS) -> int:
    """Build with bounded concurrency and checkpoint successful and failed entries."""
    model_bundles.validate_formats(formats)
    output.mkdir(parents=True, exist_ok=True)
    plan = entries()
    results = []
    with ThreadPoolExecutor(max_workers=jobs) as executor:
        pending = {executor.submit(model_bundles.generate, entry, output, formats): entry for entry in plan}
        for future in as_completed(pending):
            entry = pending[future]
            try:
                result = future.result()
            except Exception as exc:
                result = {**entry, "status": "failed", "error": str(exc)}
            results.append(result)
            report = {"schema_version": 2, "formats": list(formats), "count": len(plan), "completed": len(results),
                      "ready": sum(row["status"] == "ready" for row in results),
                      "runtime_bytes": sum(row.get("runtime_bytes", 0) for row in results),
                      "compressed_bytes": sum(row.get("compressed_bytes", 0) for row in results),
                      "entries": sorted(results, key=lambda row: row["name"])}
            temporary = output / "index.tmp"
            temporary.write_text(json.dumps(report, indent=2) + "\n")
            temporary.replace(output / "index.json")
            print(f"[{len(results)}/{len(plan)}] {entry['name']}: {result['status']}", flush=True)
    return int(any(row["status"] != "ready" for row in results))


def publish(output: Path, bucket: str, prefix: str, dry_run: bool = False,
            formats: tuple[str, ...] = model_bundles.FORMATS) -> None:
    """Upload content-addressed bundles first, then a complete catalog last.

    Parameters
    ----------
    output : Path
        Directory containing a completed index and archives.
    bucket : str
        Existing S3 bucket; AWS CLI credentials and profile come from the environment.
    prefix : str
        Object prefix separating this catalog from unrelated bucket content.
    dry_run : bool
        Validate files and print commands without contacting AWS.
    formats : tuple of str
        Required formats; a partial or older executable-only catalog cannot
        silently satisfy a request for native plus DAE exports.
    """
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
        raise ValueError("Provide a valid S3 bucket name")
    if not re.fullmatch(r"[A-Za-z0-9/_-]+", prefix) or ".." in prefix:
        raise ValueError("Invalid object prefix")
    report = json.loads((output / "index.json").read_text())
    model_bundles.validate_formats(formats)
    if report.get("schema_version") != 2 or set(report.get("formats", [])) != set(formats):
        raise ValueError("Catalog format set is incomplete or outdated; rebuild the requested formats")
    plan = {entry["name"]: entry for entry in entries()}
    rows = report["entries"]
    if len(rows) != len(plan) or {row["name"] for row in rows} != set(plan):
        raise ValueError("Catalog is incomplete")
    commands = []
    for row in rows:
        expected = plan[row["name"]]
        if row["status"] != "ready" or row["selection"] != expected["selection"]:
            raise ValueError("Catalog contains failed or unexpected entries")
        if row["identity"] != native.identity(expected["selection"], expected["kind"]):
            raise ValueError("Catalog is stale or belongs to a different platform")
        if set(row.get("formats", {})) != set(formats):
            raise ValueError("Catalog entry is missing a requested format")
        for format_name in formats:
            artifact = row["formats"][format_name]
            expected_identity = (row["identity"] if format_name == "native" else
                                 dae.identity(expected["selection"], expected["kind"]))
            if artifact["status"] != "ready" or artifact["identity"] != expected_identity:
                raise ValueError(f"Stale or incomplete {format_name} artifact")
            filename = artifact["archive"]
            if Path(filename).name != filename:
                raise ValueError("Invalid archive filename")
            archive = output / filename
            if digest(archive) != artifact["archive_sha256"]:
                raise ValueError("Archive checksum mismatch")
            key = f"{prefix.strip('/')}/artifacts/{artifact['archive_sha256']}.tar.gz"
            artifact["object_key"] = key
            commands.append(["aws", "s3", "cp", str(archive), f"s3://{bucket}/{key}",
                             "--cache-control", "public,max-age=31536000,immutable", "--only-show-errors"])
    payload = json.dumps(report, sort_keys=True, indent=2) + "\n"
    catalog_hash = hashlib.sha256(payload.encode()).hexdigest()
    catalog_path = output / "publish-index.json"
    catalog_key = f"{prefix.strip('/')}/catalogs/{catalog_hash}.json"
    commands.append(["aws", "s3", "cp", str(catalog_path), f"s3://{bucket}/{catalog_key}",
                     "--content-type", "application/json", "--cache-control",
                     "public,max-age=31536000,immutable", "--only-show-errors"])
    if not dry_run:
        catalog_path.write_text(payload)
    for command in commands:
        print(" ".join(command), flush=True)
        if not dry_run:
            subprocess.run(command, check=True)
    print(f"Catalog: https://binaries.bobdyn.com/{catalog_key}")


def main() -> int:
    """Plan, build, or publish the full platform catalog."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "build", "publish"))
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--output", type=Path, default=native.CACHE.parent / "binary_catalog")
    parser.add_argument("--bucket", default="bobdyn-binaries-prod")
    parser.add_argument("--prefix", default="native/v1")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--formats", nargs="+", choices=model_bundles.FORMATS, default=list(model_bundles.FORMATS))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.action == "plan":
        plan = entries()
        print(json.dumps({"count": len(plan), "formats": args.formats, "entries": plan}, indent=2))
        return 0
    if args.action == "build":
        return build(args.output, args.jobs, tuple(args.formats))
    publish(args.output, args.bucket, args.prefix, args.dry_run, tuple(args.formats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
