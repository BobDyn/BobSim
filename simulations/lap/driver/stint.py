"""Validate consecutive flying laps, retaining one telemetry clip and all inputs."""

from pathlib import Path

import numpy as np

from .clearance import evaluate_lap


def verify_prefix(trace, repeat_path: Path) -> None:
    """A fresh approach and one timed lap must reproduce every simulated sample."""
    with np.load(repeat_path) as other:
        count = int(np.ceil(trace["cross"][1] * 120))
        for key, end in (("cross", 2), ("commands", count), ("raw", count + 1)):
            if not np.array_equal(other[key], trace[key][:end]):
                raise ValueError(f"Repeat mismatch in {key}")


def summarize(course, path: Path, output: Path, *, lap: int | None = None, repeat_path: Path | None = None):
    """Check every interval. Lap numbers start at one, with fastest as the default."""
    with np.load(path) as archive:
        times = archive["cross"]
        if times.ndim != 1 or len(times) < 2 or not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
            raise ValueError("Expected increasing timing crossings")
        selected = int(np.argmin(np.diff(times))) + 1 if lap is None else lap
        if not 1 <= selected < len(times):
            raise ValueError("Selected lap outside the recorded stint")
        trace = {k: archive[k] for k in ("raw", "commands", "R", "origin", "anchor", "output_names")}
    trace["cross"] = times
    raw, commands = trace["raw"], trace["commands"]
    if (
        raw.ndim != 2
        or raw.shape[1] != 90
        or commands.shape != (len(raw) - 1, 3)
        or not np.isfinite(raw).all()
        or not np.isfinite(commands).all()
    ):
        raise ValueError("Invalid or misaligned vehicle samples")
    if repeat_path is not None:
        verify_prefix(trace, repeat_path)
    laps = [
        evaluate_lap(course, trace, times[n - 1 : n + 1], output if n == selected else None)
        for n in range(1, len(times))
    ]
    return {
        **laps[selected - 1],
        "lap": selected,
        "laps": laps,
        "clean": all(item["clean"] for item in laps),
        "repeat_verified": repeat_path is not None,
    }
