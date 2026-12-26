"""Replay native GGV states through a trusted, matching FMI 2.0 Model Exchange vehicle."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import numpy as np
from bobsim.interfaces.equations import cache

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "external/BobLib/Tests"))
from benchmark_python_ggv import GGVTrim, LOADS, System, commands, path_accelerations  # noqa: E402
from benchmark_python_operating_points import check_state_layout, locked, update_mode  # noqa: E402


def evaluate(system, p):
    """Apply the state and settle the FMU's discrete equations."""
    system.rhs(0.0, p[:49], commands(p))
    _, terminate = system._fmu.completedIntegratorStep()
    if terminate:
        raise RuntimeError("FMU requested termination")
    update_mode(system)
    return system.rhs(0.0, p[:49], commands(p))


def release(system, branch, index):
    """Initialize clutch slip from the FMU's own breakaway acceleration.

    Jumping directly to a sliding state can leave the FMU stuck in static
    friction. Use the nearby cornering states at zero relative speed to
    establish the release event. Intermediate states are only mode seeds.
    """
    for row in branch[index : index + 8]:
        trial = np.array(row["state"])
        trial[41] = 0.0
        derivative = evaluate(system, trial)
        if not locked(system):
            for slip in (1e-6, 1e-4, 1e-3, 0.02):
                trial[41] = np.sign(derivative[41]) * slip
                evaluate(system, trial)
            return


def verify(system, records):
    """Compare independent derivatives, longitudinal and lateral acceleration and wheel loads."""
    check_state_layout(system.state_names)
    groups = defaultdict(list)
    for item in records:
        groups[item["speed_mps"], -1 if item["ay_mps2"] < 0 else 1].append(item)
    checks = []
    for (speed, side), items in sorted(groups.items()):
        with system.initialize(start_values={"initialVel": min(speed, 15.0)}):
            trim = GGVTrim(system, speed, float("inf"))
            for mode in ("drive", "brake"):
                branch = [r[mode] for r in sorted(items, key=lambda r: abs(r["ay_mps2"]))]
                for i, row in enumerate(branch):
                    state = np.array(row["state"])
                    if not row["locked"] and locked(system):
                        release(system, branch, i)
                    derivative = evaluate(system, state)
                    outputs = system.read(LOADS)
                    trim.ax, trim.ay = row["ax"], row["ay"]
                    trim.begin()
                    residual = trim.residual(state / trim.scale)
                    err = path_accelerations(state, derivative) - [row["ax"], row["ay"]]
                    load = max(abs(outputs[name] - row["outputs"][name]) for name in LOADS)
                    if not np.isfinite([*err, load, *residual]).all():
                        raise ValueError("Non-finite FMU results")
                    checks.append(
                        dict(
                            speed=speed,
                            ay=row["ay"],
                            mode=mode,
                            kind=row["kind"],
                            mode_match=locked(system) == row["locked"],
                            acceleration_error_mps2=float(max(abs(err))),
                            load_error_n=float(load),
                            trim_residual=float(max(abs(residual))),
                        )
                    )
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("fmu", type=Path)
    args = parser.parse_args()
    source = args.directory / "sections.json"
    records = json.loads(source.read_bytes())
    digest = cache.digest(args.fmu)
    with TemporaryDirectory() as temp:
        root = Path(temp)
        shutil.copyfile(args.fmu, root / "model.fmu")
        cache.write_json(root / "system.json", dict(files={"model.fmu": digest}))
        checks = verify(System(root), records)
    if not checks:
        raise ValueError("No operating points")
    maxima = {k: max(r[k] for r in checks) for k in ("acceleration_error_mps2", "load_error_n", "trim_residual")}
    mismatches = [r for r in checks if not r["mode_match"]]
    report = dict(
        fmu_sha256=digest,
        sections_sha256=cache.digest(source),
        points=len(checks),
        maxima=maxima,
        mode_mismatches=mismatches,
    )
    cache.write_json(args.directory / "fmu-comparison.json", dict(report, checks=checks))
    print(json.dumps(report, indent=2))
    if mismatches or max(maxima.values()) >= 1e-6:
        raise SystemExit("FMU and native equilibria differ. See fmu-comparison.json.")


if __name__ == "__main__":
    main()
