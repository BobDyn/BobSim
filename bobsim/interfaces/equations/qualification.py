"""Local evidence for using a matched LiteDirect vehicle on a new grid."""

from __future__ import annotations

import json
from pathlib import Path

from bobsim.interfaces.equations import cache, parity, ymd
from bobsim.interfaces.equations.lite import LIMITS


def contract(args, archive_sha256: str, lite_key: str, reference_key: str) -> dict:
    """Bind the evidence to both compiled models, numerical code and study family."""
    method = "ymd"
    if args.ay_max is not None:
        method = "fixed_ay"
    elif args.study != "ymd":
        method = "axial" if args.directions == 4 else "combined"
    files = [Path(__file__), Path(parity.__file__), Path(__file__).with_name("__main__.py")]
    if method == "ymd":
        files.append(Path(ymd.__file__))
    if args.study == "lap":
        core = Path(__file__).resolve().parents[2] / "analyses/lap/core"
        files.extend(core / name for name in ("io.py", "qss.py", "racing_line.py", "track.py"))
    return dict(study=args.study, method=method, archive_sha256=archive_sha256,
                fingerprint=lite_key, reference_fingerprint=reference_key, limits=LIMITS,
                code={file.name: cache.digest(file) for file in files})


def domain(args) -> dict:
    """Only interpolate within a single matched run. Never join disjoint ranges."""
    radial = args.study != "ymd" and args.ay_max is None
    return dict(min_speed_mps=min(args.speeds), max_speed_mps=max(args.speeds),
                ay_max_mps2=args.ay_max, directions=args.directions if radial else None,
                radial_speeds_mps=sorted(args.speeds) if radial else None)


def covers(verified: dict, requested: dict) -> bool:
    """Require prior comparison at each requested radial speed and angle.

    A new intermediate speed can switch clutch branches or exceed control
    tolerances even with apparently identical lap times.

    Uniform directions start at zero. A 12-ray and an 8-ray polygon have
    different combined-load directions despite sharing the four axes.
    """
    return (verified["min_speed_mps"] <= requested["min_speed_mps"]
            and requested["max_speed_mps"] <= verified["max_speed_mps"]
            and (requested["ay_max_mps2"] is None or requested["ay_max_mps2"] <= verified["ay_max_mps2"])
            and (requested["directions"] is None or (
                verified["directions"] % requested["directions"] == 0
                and set(requested["radial_speeds_mps"]).issubset(verified["radial_speeds_mps"]))))


def record(folder: Path, contract: dict, domain: dict) -> None:
    """Index an atomic publication only after the full comparison succeeded."""
    proof = folder / "parity.json"
    entry = dict(run=folder.name, domain=domain, sha256=cache.digest(proof))
    cache.save_result(folder.parent / ".qualifications" / cache.key(contract) / cache.key(domain), contract, entry)


def find(root: Path, contract: dict, domain: dict) -> dict | None:
    """Return the prior evidence, without attributing prior errors to a new solve."""
    directory = root / ".qualifications" / cache.key(contract)
    for path in sorted(directory.glob("*")):
        try:
            entry = cache.read_result(path, contract)
            if not entry or not covers(entry["domain"], domain):
                continue
            run = entry["run"]
            if not run.startswith(contract["study"] + "-") or Path(run).name != run:
                continue
            proof = root / run / "parity.json"
            if cache.digest(proof) != entry["sha256"]:
                continue
            check = json.loads(proof.read_bytes())
            if check["passed"] is not True or check["mode_or_bound_mismatches"]:
                continue
            fields = ("archive_sha256", "fingerprint", "reference_fingerprint", "limits")
            if any(check[k] != contract[k] for k in fields):
                continue
            return dict(**entry, compared_points=check["points"])
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            continue
    return None


def revoke(root: Path, contract: dict) -> None:
    """Retire all earlier grants for a solver pair after a failed comparison."""
    from uuid import uuid4

    directory = root / ".qualifications" / cache.key(contract)
    if directory.is_dir():
        directory.rename(directory.with_name("revoked-" + uuid4().hex))
