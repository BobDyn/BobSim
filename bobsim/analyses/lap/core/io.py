"""CSV serialization for QSS lap results."""

from __future__ import annotations

import csv
from pathlib import Path


from bobsim.analyses.lap.core.qss import QSSLapResult


def write_qss_lap_csv(path: str | Path, result: QSSLapResult) -> None:
    """Write the path, speed profile, and acceleration history."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            (
                "station_m",
                "x_m",
                "y_m",
                "curvature_per_m",
                "speed_mps",
                "ax_mps2",
                "ay_mps2",
                "dt_s",
            )
        )
        for values in zip(
            result.line.station_m,
            result.line.x_m,
            result.line.y_m,
            result.line.curvature_per_m,
            result.speed_mps,
            result.longitudinal_acceleration_mps2,
            result.lateral_acceleration_mps2,
            result.segment_time_s,
        ):
            writer.writerow(tuple(float(value) for value in values))
