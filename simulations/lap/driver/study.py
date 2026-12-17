"""Fit a speed cap on a first pass, then time a flying lap with a fresh FMU."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d

from .clearance import evaluate
from .controller import run
from .geometry import Course
from .vehicle import Car


def speed_cap(path):
    """Reduce the allowable lateral acceleration where the first pass tracked poorly."""
    with np.load(path) as z:
        i, j = np.rint(z["cross"] * 120).astype(int)
        s = z["stats"][i:j].copy()
        s[:, 0] -= z["D"]
        x = np.arange(0, z["D"], 0.125)
        error = maximum_filter1d(np.interp(x, s[:, 0], abs(s[:, 5])), size=180, mode="wrap")
        k = np.interp(x, np.arange(len(z["k"])) * z["D"] / len(z["k"]), abs(z["k"]))
    # Local limits are in metres along the optimized Michigan line.
    ay = np.interp(error, [0, 0.2, 0.3, 0.5], [17.0, 17.0, 16.55, 16.1])
    ay[(x > 1390) & (x < 1480)] = 15.8
    ay[(x > 1190) & (x < 1230)] = 16
    ay[(x > 265) & (x < 350)] = 15.5
    cap = np.minimum(29.4, np.sqrt(ay / np.maximum(k, 0.0001)))
    return x, np.minimum(cap, 24 + 0.08 * np.maximum(0, abs(x - 1287) - 5) ** 2)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    """Use the Michigan driving calibration on a trusted BobLib LiteDirect build."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("course", "line", "build", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--plugin", type=Path, required=True)
    parser.add_argument("--rate", type=float, default=300.0, help="Final handwheel slew limit in degrees/s")
    parser.add_argument(
        "--baseline-rate", type=float, default=300.0, help="Calibration pass handwheel slew in degrees/s"
    )
    parser.add_argument("--baseline-pace", type=float, default=0.94)
    parser.add_argument("--pace", type=float, default=0.94, help="Fraction of the fitted speed envelope")
    args = parser.parse_args()
    b, f = args.baseline_pace, args.pace
    if not (0 < b <= 1 and 0 < f <= 1):
        parser.error("Both pace scales must be in (0, 1]")
    if not (0 < args.rate <= 720 and 0 < args.baseline_rate <= 720):
        parser.error("Choose a positive steering rate through 720 degrees/s")
    if digest(args.course) != "35237555f83808f07cbfbcf572c1037f4cf1dd81e2c4a501056162a1a510b756":
        parser.error("This station-specific controller requires the Michigan 2019 SAE marker course")
    course = Course(args.course)
    with np.load(args.line) as line_file:
        line = line_file["p"]
    if not np.isfinite(line).all() or not 2010 < np.linalg.norm(np.diff(line, axis=0), axis=1).sum() < 2030:
        parser.error("Expected the Michigan driver line")
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    settings = dict(
        brakegain=26.0,
        delay=0.06,
        speedp=4.5,
        offsetgain=0.0017,
        drag=0.0029,
        gain=0.011,
        limitsteer=0.48,
        yawfb=0.15,
        lock=90.0,
        start=1850.0,
        fade=0.50,
        tc=0.66,
        trackgain=5.0,
    )
    with closing(Car(args.build, args.plugin, 8.0)) as car:
        first = run(
            car,
            course,
            output / "baseline.npz",
            line,
            top=29.0 * b,
            rate=np.radians(args.baseline_rate),
            ay=16.0 * b * b,
            brake=11.0 * b * b,
            acc=10.0 * b * b,
            pv=0.115,
            **settings,
        )
    station, cap = speed_cap(output / "baseline.npz")
    with closing(Car(args.build, args.plugin, 8.0)) as car:
        lap = run(
            car,
            course,
            output / "lap.npz",
            line,
            top=30.0 * f,
            rate=np.radians(args.rate),
            ay=20.0 * f * f,
            brake=11.6 * f * f,
            acc=10.1 * f * f,
            pv=0.095,
            profile=(station, cap * f),
            **settings,
        )
    result = dict(
        baseline_s=first,
        baseline_pace=b,
        pace=f,
        baseline_steering_deg_s=args.baseline_rate,
        lap_s=lap,
        steering_deg_s=args.rate,
        course_sha256=digest(args.course),
        plugin_sha256=digest(args.plugin),
        fmu_sha256=digest(args.build / "LiteDirect.fmu"),
        line_sha256=digest(args.line),
        trace_sha256=digest(output / "lap.npz"),
    )
    result.update(evaluate(course, output / "lap.npz", output))
    result["telemetry_sha256"] = digest(output / "telemetry.csv")
    (output / "timing.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
    if not result["clean"]:
        raise SystemExit("Lap failed clearance or marker side checks")


if __name__ == "__main__":
    main()
