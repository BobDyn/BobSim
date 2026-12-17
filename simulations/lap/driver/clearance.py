"""Measure progress and swept body and tire clearances on a flying lap."""

import numpy as np
from scipy.spatial import cKDTree
from .geometry import dot, grad, left, near, norm, unit


def footprint(course, xy, heading, hubs, wheels):
    """Approximate the oriented car and tire envelopes at ten subdivisions of each physics step."""
    hits = cKDTree(xy[:-1]).sparse_distance_matrix(cKDTree(course.cones), 3.3, output_type="coo_matrix")
    i, b = hits.row, hits.col
    gap = np.full(len(i), np.inf)
    if len(i) == 0 or norm(np.diff(xy, axis=0)).max() > 1.0:
        raise ValueError("Missing course markers or discontinuous trajectory")

    def distance(positions, headings, half_length, half_width, f):
        delta = course.cones[b] - (positions[i] * (1 - f) + positions[i + 1] * f)
        axis = unit(headings[i] * (1 - f) + headings[i + 1] * f)
        return np.hypot(
            np.maximum(0, abs(dot(delta, axis)) - half_length), np.maximum(0, abs(dot(delta, left(axis))) - half_width)
        )

    for fraction in np.linspace(0, 1, 11):
        dist = distance(xy, heading, 1.66, 0.724, fraction)
        for k in range(4):
            dist = np.minimum(dist, distance(hubs[:, k], wheels[:, k], 0.205, 0.107, fraction))
        gap = np.minimum(gap, dist - np.where(course.pointers[b], 0.31, 0.21))
    if not np.isfinite(gap).all():
        raise ValueError("Invalid wheel or body pose")
    margin = np.full(len(xy), 5.0)
    np.minimum.at(margin, i, gap)
    margin[-1] = margin[-2]
    return margin, int(b[gap.argmin()])


def evaluate(course, path, output):
    """Return the stripe-to-stripe trajectory and estimated pass criteria for this vehicle."""
    with np.load(path) as z:
        return evaluate_lap(course, z, z["cross"], output)


def evaluate_lap(course, z, crossings, output=None):
    """Measure one interval, optionally exporting its telemetry and the full command stream."""
    if len(crossings) != 2 or crossings[1] <= crossings[0]:
        raise ValueError("Expected two consecutive timing crossings")
    i, j = int(np.floor(crossings[0] * 120)), int(np.ceil(crossings[1] * 120))
    if i < 1 or j >= len(z["raw"]) or j <= i:
        raise ValueError("Timing crossings outside the command stream")
    start = crossings[0] - i / 120
    duration = float(np.diff(crossings)[0])
    r = z["raw"][i : j + 1]
    u = z["commands"][i - 1 : j]
    rotation = z["R"]

    def world(p):
        return (p - z["origin"]) @ rotation.T + z["anchor"]

    hubs = world(r[:, -12:].reshape(-1, 4, 3)[:, :, :2])
    heading = unit(r[:, 3:5] @ rotation.T)
    wheels = unit(r[:, 18:30].reshape(-1, 4, 3)[:, :, :2] @ rotation.T)
    offset = np.array([-0.7747, 0, 0.3]) - r[0, 32:35]
    xy = world(r[:, :2] + offset[0] * r[:, 3:5] + offset[2] * r[:, 6:8])
    stripe = course.timing[1] - course.timing[0]
    for index, frac in [(0, start * 120), (-2, (duration + start) * 120 - (j - i - 1))]:
        point = xy[index] * (1 - frac) + xy[index + 1] * frac
        delta = point - course.timing[0]
        if not 0 < delta @ stripe / (stripe @ stripe) < 1 or abs(delta @ left(unit(stripe))) > 1.0e-5:
            raise ValueError("Missed timing stripe")
    nearest, portion, _ = near(xy, course.guide)
    station = course.curve.x[nearest] + portion * norm(grad(course.guide))[nearest]
    progress = np.unwrap(station, period=course.length)
    if np.min(np.diff(progress)) < -0.1 or abs(progress[-1] - progress[0] - course.length) > 0.55:
        raise ValueError("Incomplete course progress")
    nearest, _, delta = near(course.cones, xy[:-1])
    wrong = int(np.count_nonzero(dot(delta, left(heading[nearest])) * course.side < 0))
    margin, marker = footprint(course, xy, heading, hubs, wheels)
    timestamps = np.arange(len(r)) / 120 - start
    dist = np.r_[0, norm(np.diff(xy, axis=0)).cumsum()]
    dist -= np.interp(0, timestamps, dist)
    if output is not None:
        columns = [
            "time_s",
            "distance_m",
            "plan_x_m",
            "plan_y_m",
            "throttle",
            "brake",
            "steering_request_rad",
            "gap_m_capped_at_5",
            *z["output_names"],
        ]
        np.savetxt(
            output / "telemetry.csv",
            np.c_[timestamps, dist, xy, u, margin, r],
            delimiter=",",
            header=",".join('"' + c + '"' for c in columns),
            comments="",
            fmt="%.12g",
        )
        np.savetxt(
            output / "commands.csv",
            np.c_[np.arange(1, len(z["raw"])) / 120, z["commands"]],
            delimiter=",",
            header="sim_s,accelerator,brake,steer_rad",
            comments="",
            fmt="%.17g",
        )
    return dict(
        clean=bool(margin.min() > 0 and wrong == 0),
        lap_s=duration,
        path_m=float(np.interp(duration, timestamps, dist)),
        max_kmh=float(r[:, 9].max() * 3.6),
        steering_max_deg=float(np.degrees(abs(r[:, 30]).max())),
        slew_max_deg_s=float(np.degrees(abs(np.diff(u[:, 2])).max() * 120)),
        marker_count=len(course.cones),
        min_gap_m=float(margin.min()),
        nearest_marker=marker,
        wrong_side=wrong,
        frames=len(r),
    )
