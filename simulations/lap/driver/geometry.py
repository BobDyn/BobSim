"""Geometry utilities in the BobSim horizontal frame, x forward and y left."""

from pathlib import Path
import hashlib
import numpy as np
import json
from scipy.spatial import cKDTree
from scipy.interpolate import CubicSpline


def xy(m):
    return [m["x"], m["y"]]


def norm(q):
    return np.linalg.norm(q, axis=-1)


def unit(q):
    return q / norm(q)[..., None]


def left(q):
    return np.stack((-q[..., 1], q[..., 0]), axis=-1)


def dot(a, b):
    return (a * b).sum(-1)


def grad(x):
    return np.roll(x, -1, axis=0) - x


def adj(x):
    return np.roll(x, 1, axis=0) - x


def loop(p):
    return CubicSpline(np.r_[0, norm(grad(p)).cumsum()], np.vstack([p, p[:1]]), bc_type="periodic")


def near(x, p):
    e = grad(p)
    j = cKDTree(p + 0.5 * e).query(x, k=8)[1]
    o = x[:, None, :] - p[j]
    a = np.clip(dot(o, e[j]) / dot(e[j], e[j]), 0, 1)
    h = o - e[j] * a[..., None]
    ix = np.arange(len(x)), norm(h).argmin(1)
    return j[ix], a[ix], h[ix]


class Course:
    """Independent cone markers, nominal progress guide and finite timing stripe."""

    def __init__(self, path: Path):
        source = path.read_bytes()
        self.sha256 = hashlib.sha256(source).hexdigest()
        track = json.loads(source)
        if (
            track.get("schema") != "bobdil.markers.v1"
            or not track.get("closed")
            or track.get("coordinate_system") != "bobsim_xy_metres"
        ):
            raise ValueError("Expected a closed BobDIL marker course in BobSim metres")
        self.guide = np.array(list(map(xy, track["guide"])), dtype=float)
        self.timing = np.array(list(map(xy, track["timing"])), dtype=float)
        self.cones = np.array([xy(m["position"]) for m in track["markers"]], dtype=float)
        self.pointers = np.array([m["pointer"] for m in track["markers"]], dtype=bool)
        if len(self.guide) < 8 or len(self.cones) < 2 or self.timing.shape != (2, 2):
            raise ValueError("Incomplete guide, markers or timing stripe")
        if (
            not np.isfinite(np.vstack([self.guide, self.timing, self.cones])).all()
            or norm(self.timing[1] - self.timing[0]) < 1.0e-6
            or norm(grad(self.guide)).min() < 1.0e-6
        ):
            raise ValueError("Invalid geometry or duplicate guide points")
        self.curve = loop(self.guide)
        self.length = self.curve.x[-1]
        idx, f, diff = near(self.cones, self.guide)
        self.station = self.curve.x[idx] + f * norm(grad(self.guide))[idx]
        self.side = np.sign(dot(diff, left(grad(self.guide)[idx])))
        if not self.side.all():
            raise ValueError("Marker lies on the guide")
