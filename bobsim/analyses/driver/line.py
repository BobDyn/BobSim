"""Regularized periodic spline with curvature and signed cone clearance costs."""

from pathlib import Path
import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix
from .geometry import Course, adj, dot, grad, left, loop, near, norm, unit


def optimize(course: Course, destination: Path, margin=1.24, reg=0.00007, wheelbase=1.55):
    """Fit the rear axle line using soft penalties on both axle traces.

    The line objective penalizes curvature and excessive control-point spacing.
    Clearance includes an additional 0.1 m for directional markers. A simulated
    lap must still pass an independent check of the driven footprint.
    """
    L, G, station = course.length, course.curve, course.station
    cones, side, pointers = course.cones, course.side, course.pointers
    if not np.isfinite([margin, reg, wheelbase]).all() or L < 20 or margin <= 0 or reg < 0 or wheelbase <= 0:
        raise ValueError("Check course length and objective weights")
    n = round(L / 1.6)
    ns = 8
    j = np.arange(n * ns)
    f = (j % ns) / ns
    weights = np.array([(1 - f) ** 3, 4 - 6 * f * f + 3 * f**3, 1 + 3 * f + 3 * f * f - 3 * f**3, f**3]).T / 6
    B = csr_matrix(
        (weights.ravel(), (np.repeat(j, 4), ((j[:, None] // ns + np.arange(-1, 3)) % n).ravel())), shape=(len(j), n)
    )
    S = j * L / len(j)
    ctr = G(S[::ns])

    def cost(x):
        ctrl = x.reshape(-1, 2)
        z = B @ ctrl
        e = grad(ctrl)
        segments = norm(e)
        t = e / segments[:, None]
        h = grad(t)
        m = norm(h)
        r = 0.5 * (segments + np.roll(segments, -1))
        v = np.maximum(m / r - 0.196, 0.0)
        delta = ctrl - ctr
        d = norm(delta)
        pen = np.maximum(d - 3.6, 0.0)
        w = 0.85
        obj = np.sum(
            (m * m + 23 * v * v) / r + w * (segments - L / n) ** 2 + reg * d * d + 0.5 * pen**2 + 0.006 * segments
        )
        dm = 2 * h / r[:, None] * (1 + 23 * v / r / np.maximum(1e-12, m))[:, None]
        dr = -(m * m + 23 * v * v + 46 * v * m / r) / r**2
        g = adj(dm)
        gradp = (
            adj(
                (g - t * dot(g, t)[:, None]) / segments[:, None]
                + (2 * w * (segments - L / n) + 0.006 + 0.5 * (dr + np.roll(dr, 1)))[:, None] * t
            )
            + (2 * reg + pen / np.maximum(d, 1e-9))[:, None] * delta
        )
        vec = np.roll(z, -1, axis=0) - np.roll(z, 1, axis=0)
        unitv = unit(vec)
        der = np.zeros_like(z)
        # constrain signed distance at closest point on each axle trace
        for advance in (0.0, wheelbase):
            q = z + advance * unitv
            v0 = q[inds] - cones[:, None, :]
            nearest = dot(v0, v0).argmin(1)
            ii = inds[range(len(cones)), nearest]
            dr = v0[range(len(cones)), nearest]
            sign = np.sign(-side * dot(dr, left(unitv[ii])))
            normal = dr / np.maximum(1.0e-7, norm(dr))[:, None] * sign[:, None]
            gap = norm(dr) * sign - margin - 0.10 * pointers
            err = np.minimum(gap, 0)
            soft = np.minimum(gap - 0.22, 0)
            obj += np.sum(hard * err**2 + 0.045 * soft**2)
            dq = np.zeros_like(z)
            np.add.at(dq, ii, normal * (2 * hard * err + 0.09 * soft)[:, None])
            der += dq
            if advance:
                df = (dq - unitv * dot(dq, unitv)[:, None]) * (advance / norm(vec))[:, None]
                der += np.roll(df, 1, axis=0) - np.roll(df, -1, axis=0)
        gradp += B.T @ der
        return obj, gradp.ravel()

    inds = (np.round(station[:, None] / L * len(j)).astype(int) + np.arange(-45, 43)) % len(j)
    x = ctr.ravel()
    for hard, count in [(0.45, 170), (4, 240)]:
        res = minimize(cost, x, jac=True, method="L-BFGS-B", options=dict(maxiter=count, ftol=2e-10, maxcor=22))
        x = res.x
        p = np.asarray(B @ x.reshape(-1, 2))
        path = loop(p)
        ds = path.x
        k = dot(path(ds, 2), left(unit(path(ds, 1))))
        gaps = []
        for a in [0, wheelbase]:
            q = p + a * unit(path(ds[:-1], 1))
            i, _, off = near(cones, q)
            gaps.append(norm(off) * np.sign(side * dot(off, left(grad(q)[i]))))
        gap = np.min(gaps, 0)
        print(
            res.nit,
            res.fun,
            "D",
            round(ds[-1], 2),
            "curv",
            np.round(np.percentile(abs(k), [50, 90, 99, 100]), 4),
            "gap",
            gap.min(),
            "bad",
            [(i, round(station[i]), round(gap[i], 2)) for i in np.where(gap < margin)[0][:16]],
            flush=True,
        )

    if not np.isfinite(p).all() or gap.min() <= 0:
        raise ValueError("Line crosses a marker or has invalid geometry")
    np.savez(
        destination,
        p=p,
        ctrl=x.reshape(-1, 2),
        gap=gap,
        sg=S,
        course_sha256=course.sha256,
        margin=margin,
        reg=reg,
        wheelbase=wheelbase,
    )


def main() -> None:
    """Write a line and per-marker axle clearances for a closed BobDIL course."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("course", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--margin", type=float, default=1.24)
    parser.add_argument("--wheelbase", type=float, default=1.55)
    parser.add_argument("--regularization", type=float, default=0.00007)
    args = parser.parse_args()
    if args.output.exists() or args.output.suffix != ".npz":
        parser.error("Choose a fresh .npz destination")
    optimize(Course(args.course), args.output, margin=args.margin, reg=args.regularization, wheelbase=args.wheelbase)


if __name__ == "__main__":
    main()
