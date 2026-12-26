"""Fit a speed cap on a first pass, then time a continuous stint with a fresh FMU."""

import argparse
from contextlib import closing
import hashlib
import inspect
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d

from .stint import summarize
from .controller import run
from .geometry import Course
from .vehicle import Car


MICHIGAN_2019 = "35237555f83808f07cbfbcf572c1037f4cf1dd81e2c4a501056162a1a510b756"
MICHIGAN_2022 = "9c701df73e73a64db5e0f80396200089e33e18e5eebfb83a29614463baf0ae31"


def speed_cap(path, *, michigan_2019=True):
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
    if michigan_2019:
        ay[(x > 1390) & (x < 1480)] = 15.8
        ay[(x > 1190) & (x < 1230)] = 16
        ay[(x > 265) & (x < 350)] = 15.5
    cap = np.minimum(29.4, np.sqrt(ay / np.maximum(k, 0.0001)))
    if not michigan_2019:
        return x, cap
    return x, np.minimum(cap, 24 + 0.08 * np.maximum(0, abs(x - 1287) - 5) ** 2)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def saved_settings(path: Path, line: Path, profile: Path | None, distance: float):
    """Read numeric settings only. External data paths must be supplied explicitly."""
    settings = json.loads(path.read_text())
    if not isinstance(settings, dict):
        raise ValueError("Expected a JSON object of driver settings")
    # Historical settings name the line and speed profile by stem and count crossings.
    if settings.pop("line", line.stem) != line.stem:
        raise ValueError("Expected the saved driver line")
    settings.pop("laps", None)
    expected = settings.pop("profile", None)
    if expected and (profile is None or profile.stem != expected):
        raise ValueError("Expected the saved speed profile with --profile")
    defaults = inspect.signature(run).parameters
    for name, value in settings.items():
        if name != "initial" and (name not in defaults or defaults[name].default is inspect.Parameter.empty):
            raise ValueError(f"Unknown controller setting {name}")
        if type(value) not in (int, float) or not np.isfinite(value):
            raise ValueError(f"Expected a finite scalar for {name}")
    initial = settings.pop("initial", 8.0)
    settings.setdefault("start", distance - 135.0)
    if not 0 <= settings["start"] < distance or initial <= 0:
        raise ValueError("Expected a start on the line and positive initial speed")
    if any(settings.get(k, defaults[k].default) <= 0 for k in ("ay", "acc", "brake", "top", "rate", "lock", "sm")):
        raise ValueError("Expected positive controller limits")
    rate = np.degrees(settings.get("rate", defaults["rate"].default))
    if rate > 720 or settings.get("lock", 90) > 90:
        raise ValueError("Steering limits exceed the playback range")
    metadata = dict(controller_sha256=digest(path), steering_deg_s=float(rate))
    if profile is not None:
        data = np.load(profile, allow_pickle=False)
        if (
            not isinstance(data, np.ndarray)
            or data.ndim != 2
            or data.shape[0] != 2
            or data.shape[1] < 2
            or not np.isfinite(data).all()
            or np.any(np.diff(data[0]) <= 0)
            or np.any(data[1] <= 0)
        ):
            raise ValueError("Expected two rows of increasing stations and positive speed limits")
        settings["profile"] = data
        metadata["profile_sha256"] = digest(profile)
    return initial, settings, metadata


def calibrate(args, course, line, distance):
    """Fit a speed envelope from the tracking error in a separate approach and lap."""
    output = args.output
    legacy = course.sha256 == MICHIGAN_2019
    b, f = args.baseline_pace, args.pace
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
        start=1850.0 if legacy else distance - 135.0,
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
    station, cap = speed_cap(output / "baseline.npz", michigan_2019=legacy)
    final = dict(
        top=30.0 * f,
        rate=np.radians(args.rate),
        ay=20.0 * f * f,
        brake=11.6 * f * f,
        acc=10.1 * f * f,
        pv=0.095,
        profile=(station, cap * f),
        **settings,
    )
    return final, dict(
        baseline_s=first,
        baseline_pace=b,
        pace=f,
        baseline_steering_deg_s=args.baseline_rate,
        steering_deg_s=args.rate,
    )


def main(argv: list[str] | None = None) -> None:
    """Use the Michigan driving calibration on a trusted BobLib LiteDirect build."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("course", "line", "build", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--plugin", type=Path, required=True)
    parser.add_argument("--rate", type=float, help="Final handwheel slew limit in degrees/s")
    parser.add_argument("--baseline-rate", type=float, help="Calibration pass handwheel slew in degrees/s")
    parser.add_argument("--baseline-pace", type=float)
    parser.add_argument("--pace", type=float, help="Fraction of the fitted speed envelope")
    parser.add_argument("--laps", type=int, default=1, help="Number of consecutive timed laps")
    parser.add_argument("--lap", type=int, help="One-based lap to export (default fastest)")
    parser.add_argument("--repeat", action="store_true", help="Reproduce the approach and first lap in a fresh FMU")
    parser.add_argument("--controller", type=Path, help="Use local JSON settings instead of fitting a speed cap")
    parser.add_argument("--profile", type=Path, help="Local station and speed rows (.npy) for a saved controller")
    args = parser.parse_args(argv)
    if args.controller and any(x is not None for x in (args.rate, args.baseline_rate, args.pace, args.baseline_pace)):
        parser.error("Choose either saved settings or two-pass pace and steering options")
    if args.profile and not args.controller:
        parser.error("--profile requires --controller")
    for key, default in (("rate", 300.0), ("baseline_rate", 300.0), ("pace", 0.94), ("baseline_pace", 0.94)):
        if getattr(args, key) is None:
            setattr(args, key, default)
    if args.laps < 1 or (args.lap is not None and not 1 <= args.lap <= args.laps):
        parser.error("Expected a positive lap count and a selection within the stint")
    b, f = args.baseline_pace, args.pace
    if not (0 < b <= 1 and 0 < f <= 1):
        parser.error("Both pace scales must be in (0, 1]")
    if not (0 < args.rate <= 720 and 0 < args.baseline_rate <= 720):
        parser.error("Choose a positive steering rate through 720 degrees/s")
    course = Course(args.course)
    legacy = course.sha256 == MICHIGAN_2019
    if not legacy and course.sha256 != MICHIGAN_2022:
        parser.error("Expected the Michigan 2019 or 2022 SAE marker course")
    with np.load(args.line) as line_file:
        line = line_file["p"]
        if "course_sha256" in line_file and str(line_file["course_sha256"]) != course.sha256:
            parser.error("The optimized line belongs to a different course")
    if line.ndim != 2 or line.shape[1] != 2 or not np.isfinite(line).all():
        parser.error("Expected finite planar line coordinates")
    distance = np.linalg.norm(np.diff(line, axis=0), axis=1).sum()
    if not (2010 < distance < 2030 if legacy else 1030 < distance < 1070):
        parser.error("Unexpected Michigan driver line length")
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    if args.controller:
        initial, final, result = saved_settings(args.controller, args.line, args.profile, distance)
    else:
        initial = 8.0
        final, result = calibrate(args, course, line, distance)
    with closing(Car(args.build, args.plugin, initial)) as car:
        run(car, course, output / "lap.npz", line, laps=args.laps + 1, **final)
    repeat = output / "repeat.npz" if args.repeat else None
    if repeat is not None:
        with closing(Car(args.build, args.plugin, initial)) as car:
            run(car, course, repeat, line, laps=2, **final)
    result.update(
        course_sha256=digest(args.course),
        plugin_sha256=digest(args.plugin),
        fmu_sha256=digest(args.build / "LiteDirect.fmu"),
        line_sha256=digest(args.line),
        trace_sha256=digest(output / "lap.npz"),
    )
    result.update(summarize(course, output / "lap.npz", output, lap=args.lap, repeat_path=repeat))
    if repeat is not None:
        result["repeat_sha256"] = digest(repeat)
    result["telemetry_sha256"] = digest(output / "telemetry.csv")
    (output / "timing.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
    if not result["clean"]:
        raise SystemExit("Stint failed clearance or marker side checks")


if __name__ == "__main__":
    main()
