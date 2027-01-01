"""Trace the local drive and brake extrema of a native BobLib vehicle at fixed ay.

Run as an isolated process. The native runtime maintains mutable friction modes.
"""

from pathlib import Path
import sys
import json
import numpy as np
from scipy.sparse import csc_matrix, bmat, diags, vstack
from scipy.sparse.linalg import splu

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "external/BobLib/Tests"))
from benchmark_native_ggv import load_system, NativeTrim, solve_with_modes, ray  # noqa: E402
from native_ggv_boundary import RayEquations  # noqa: E402


class Fixed(RayEquations):
    def fun(self, y):
        p = y * self.scale
        self.trim.ax, self.trim.ay = p[-1], self.ay
        return self.trim.residual(p[:-1])


def start(s, v, r, pkg, *, from_ray=False):
    """Restore a checked equilibrium, keeping the mode of a freshly solved ray."""
    b = r["boundary"]
    x = np.array(b["state"][:49])
    ped, steer, _ = b["controls"]
    u = [max(0, ped), max(0, -ped), steer]
    # A consistency solve can latch the clutch before the imposed wheel
    # accelerations are restored. Only a ray solved in this same instance
    # can supply a live checkpoint. A saved state must rediscover the mode.
    lock = "driveline.differential.locked"
    preserve = from_ray and b.get("locked") == bool(s.read([lock])[lock])
    checkpoint = s.frozen_checkpoint() if preserve else None
    rec = s.solve_consistent(x=x, inputs=u)
    if preserve:
        s.restore_frozen(checkpoint)
    for _ in range(0 if preserve else 5):
        old = s.mode_signature()
        x = s.update_mode(0, rec["x"], rec["xdot"], rec["z"], u)
        if old == s.mode_signature():
            break
        rec = s.solve_consistent(x=x, inputs=u, z=rec["z"], xdot=rec["xdot"])
    tr = NativeTrim(s, pkg, v)
    seed = np.r_[x, rec["z"], rec["xdot"][tr.free], b["controls"]]
    tr, seed, row = solve_with_modes(tr, seed, b["ax"], b["ay"], pkg)
    if not row["accepted"]:
        raise ValueError("Invalid starting equilibrium")
    return tr, seed, b["ax"]


class Curve(Fixed):
    """Track a pedal limit or a smooth fold using an extrapolated Newton seed.

    The trim equations F(q,ax)=0 have one free coordinate at fixed ay. At
    a fold the tangent v satisfies Jv=0 with v_ax=0. One well-conditioned
    state derivative fixes its scale. Reuse a sparse factor within this
    branch, refreshing when the correction stops reducing the residual.
    """

    def __init__(self, tr, seed, ax, ay, active=False):
        super().__init__(tr, seed, ax, (1.0, 0.0))
        self.active = active
        self.ay = ay
        self.fac = None
        self.history = []
        if active:
            self.gauge = self.n - 4
            self.initial = self.center
        else:
            j = self.jac(self.center)
            g = np.zeros(self.n)
            g[17] = 1.0
            v = splu(vstack([j, csc_matrix(g[None, :])], format="csc")).solve(np.r_[np.zeros(self.n - 1), 1.0])
            self.gauge = int(np.argmax(abs(v[:49])))
            v /= v[self.gauge]
            self.initial = np.r_[self.center, v]
            self.weights = 1 / np.maximum(1.0, abs(j).max(axis=1).toarray().ravel())
        self.checkpoint = tr.s.frozen_checkpoint()

    def evaluate(self, q):
        y = q[: self.n]
        if self.active:
            return np.r_[self.fun(y), y[self.gauge] - 1]
        v = q[self.n :]
        h = 0.001 / max(1.0, np.linalg.norm(v))
        return np.r_[
            self.fun(y),
            self.weights * (self.fun(y + h * v) - self.fun(y - h * v)) / (2 * h),
            v[self.gauge] - 1.0,
            v[-1],
        ]

    def factor(self, q):
        y = q[: self.n]
        g = np.zeros(self.n)
        g[self.gauge] = 1.0
        j = self.jac(y)
        if self.active:
            m = vstack([j, csc_matrix(g[None, :])], format="csc")
        else:
            v = q[self.n :]
            h = 0.001 / max(1.0, np.linalg.norm(v))
            hv = (self.jac(y + h * v) - self.jac(y - h * v)) / (2 * h)
            w = diags(self.weights)
            end = np.zeros(self.n)
            end[-1] = 1.0
            m = bmat([[j, None], [w @ hv, w @ j], [None, csc_matrix(np.vstack([g, end]))]], format="csc")
        self.scale_r = 1 / np.maximum(1.0, abs(m).max(axis=1).toarray().ravel())
        self.fac = splu((diags(self.scale_r) @ m).tocsc())

    def correct(self, q):
        fresh = False
        for i in range(24):
            f = self.evaluate(q)
            # The active pedal branch has a regular Jacobian. Tighten its
            # residual because wheel angular acceleration amplifies force error.
            tolerance = 1e-7 if self.active else 9e-7
            if np.max(abs(f[: self.n - 1])) < tolerance and np.max(abs(f[self.n - 1 :])) < 1e-6:
                return q, i
            if self.fac is None or i in (7, 15):
                self.factor(q)
                fresh = True
            step = self.fac.solve(-self.scale_r * f)
            merit = np.linalg.norm(self.scale_r * f)
            for a in (1, 0.5, 0.25, 0.125, 0.0625):
                trial = q + a * step
                norm = np.linalg.norm(self.scale_r * self.evaluate(trial))
                if norm < merit or (a == 1 and np.max(abs(f)) < 0.1 and np.max(abs(step)) < 1e-4):
                    q = trial
                    if norm > 0.75 * merit:
                        self.fac = None
                    fresh = False
                    break
            else:
                if fresh:
                    raise ValueError(f"Line search failed at iteration {i}, residual {np.max(abs(f)):.3g}")
                self.fac = None
        raise ValueError("iterations")

    def take(self, ay):
        self.trim.s.restore_frozen(self.checkpoint)
        self.ay = ay
        q = self.initial
        if self.history:
            a, q = self.history[-1]
            if len(self.history) > 1:
                b, r = self.history[-2]
                q = q + (q - r) * ((ay - a) / (a - b))
        q, it = self.correct(q)
        p = q[: self.n] * self.scale
        self.check(p, ay)
        self.history.append((ay, q))
        self.history = self.history[-2:]
        return p, it

    def check(self, p, ay):
        """Reject mode changes and state resets even after a continuous solve converges."""
        tr = self.trim
        _, row = tr.solve(p[:-1], p[-1], ay)
        x, dx, z, u, _ = tr.unpack(p[:-1])
        s = tr.s
        sig = s.mode_signature()
        reset = s.update_mode(0, x, dx, z, u)
        stable = sig == s.mode_signature() and not np.any(reset != x)
        self.post = float(np.max(abs(tr.residual(p[:-1]))))
        # A relation can change without changing the clutch law or the state.
        # Accept a new checkpoint only after another identical event iteration.
        if (sig != s.mode_signature() and row["accepted"] and np.array_equal(reset, x)
                and self.post < 1e-6 and bool(s.read(["driveline.differential.locked"])[
                    "driveline.differential.locked"]) == tr.locked):
            sig = s.mode_signature()
            reset = s.update_mode(0, x, dx, z, u)
            stable = sig == s.mode_signature() and np.array_equal(reset, x)
            self.post = float(np.max(abs(tr.residual(p[:-1]))))
            if stable and self.post < 1e-6:
                _, row = tr.solve(p[:-1], p[-1], ay)
                if row["accepted"]:
                    self.checkpoint = s.frozen_checkpoint()
        if not row["accepted"] or not stable or not self.post < 1e-6:
            raise ValueError(f"check {row['accepted']} {p[-1]} {p[-4:-1]} {sig == s.mode_signature()}")
        return row

    def breakaway(self, ay, seed, package, initial):
        """Check the sliding branch at zero differential speed and a nearby interior point."""
        if self.trim.locked or not self.history:
            raise ValueError("Sliding branch unavailable")
        # In the audited 49-state layout clutch.w_rel is coordinate 41.
        self.ay = ay
        self.gauge = 41
        self.trim.s.restore_frozen(self.checkpoint)
        y, _ = self.section(seed, 0.0)
        p = y * self.scale
        self.trim.s.restore_frozen(self.checkpoint)
        neighbor, _ = self.section(y, np.copysign(0.01, seed[41]) / self.scale[41])
        inward = neighbor * self.scale
        self.check(inward, ay)
        if inward[-1] <= p[-1]:
            raise ValueError("Slide continues to stronger braking")
        self.trim.s.restore_frozen(self.checkpoint)
        # Exactly at zero slip either friction mode can be active. The final
        # equilibrium must be unchanged after the full discrete iteration.
        tr, state, result = solve_with_modes(self.trim, p[:-1], p[-1], ay, package)
        diff = result["outputs"]
        torque = abs(diff["driveline.differential.T_lock"])
        cap = diff["driveline.differential.capacity"]
        if not result["accepted"] or abs(state[41]) > 1e-6 or abs(torque - cap) > 1e-4 or len(state) != len(p) - 1:
            raise ValueError("Unverified breakaway")
        # At zero slip the static representation also has to carry this
        # torque. Reinitialize from the original locked mode and solve again,
        # including the changed set of free derivatives.
        tr.s.restore_frozen(initial)
        self.trim, state, ax = start(tr.s, tr.speed, {"boundary": result}, package)
        if not self.trim.locked or abs(state[41]) > 1e-6:
            raise ValueError("Static clutch check failed at breakaway")
        p = np.r_[state, ax]
        self.check(p, ay)
        return p


def audit(eq, p, direction):
    """Differentiate the equilibrium twice to distinguish maxima and minima."""
    y = p / eq.scale
    g = np.zeros(eq.n)
    g[eq.gauge] = 1.0
    matrix = vstack([eq.jac(y), csc_matrix(g[None, :])], format="csc")
    fac = splu(matrix)
    v = fac.solve(np.r_[np.zeros(eq.n - 1), 1.0])
    # curvature of ax along the feasible curve, in a normalized state coordinate
    h = 1.0e-3 / max(1.0, np.linalg.norm(v))
    second = (eq.fun(y + h * v) - 2 * eq.fun(y) + eq.fun(y - h * v)) / h**2
    c = fac.solve(np.r_[-second, 0.0])[-1]
    if not np.isfinite(c) or direction * c >= 0:
        raise ValueError(f"wrong curvature {c}")
    return "stationary", float(c)


def sweep(pkg, v, side, step, n):
    """Solve one signed slice, including separate sliding and sticking branches."""
    s = load_system(pkg, min(v, 15))
    cp = s.frozen_checkpoint()
    drive_seeds = {}
    rows = {1: {}, -1: {}}

    def trace(eq, indices, direction):
        origin = eq.ay

        def solve(ay, depth=0):
            prev = eq.history[-1][0] if eq.history else origin
            try:
                p, it = eq.take(ay)
            except (ValueError, RuntimeError):
                eq.fac = None
                # At wheel unloading the extrapolated drive state can leave
                # the branch. Retry from the actual last equilibrium first.
                if direction == 1 and len(eq.history) > 1:
                    eq.history = eq.history[-1:]
                    return solve(ay, depth)
                if depth >= 3 or abs(ay - prev) < 0.008:
                    raise
                solve((ay + prev) / 2, depth + 1)
                return solve(ay, depth + 1)
            return p

        for k in indices:
            ay = side * k * step
            try:
                before = eq.history[-1][1][: eq.n] if eq.history else None
                final = False
                try:
                    p = solve(ay)
                    typ, c = audit(eq, p, direction) if not eq.active else ("pedal", None)
                except (ValueError, RuntimeError):
                    if direction != -1 or eq.trim.locked or k in rows[direction] or before is None:
                        raise
                    p = eq.breakaway(ay, before, pkg, cp)
                    typ, c, final = "breakaway", None, True
                tr = eq.trim
                _, row = tr.solve(p[:-1], p[-1], ay)
                if not row["accepted"]:
                    raise ValueError("invalid")
                prev = rows[direction].get(k)
                if k <= n and (prev is None or p[-1] * direction > prev["ax"] * direction):
                    rows[direction][k] = dict(
                        ax=p[-1],
                        ay=ay,
                        kind=typ,
                        curvature=c,
                        locked=tr.locked,
                        residual=row["residual_max"],
                        post=eq.post,
                        controls=row["controls"],
                        state=row["state"],
                        outputs=row["outputs"],
                    )
                if direction == 1:
                    drive_seeds[k] = p.copy()
                if final:
                    return k
            except (ValueError, RuntimeError) as exc:
                print("stop", v, side, direction, k, round(ay, 3), str(exc)[:94], flush=True)
                return k
        return None

    def get(ang, seed_speed=v, *, feasible=False):
        r = ray(pkg, seed_speed, ang, float("inf"), 0.01, system=s, checkpoint=cp)
        print("init", v, ang, r["status"], flush=True)
        if feasible and not r["boundary"]:
            # The fold solve only needs a guess close to the limit.
            r = dict(r, boundary=r.get("best_feasible"))
        if not r["boundary"]:
            raise ValueError("No verified starting point")
        tr, seed, ax = start(s, seed_speed, r, pkg, from_ray=True)
        if seed_speed != v:
            # Rescale the velocity seed for straight braking. Only the solved
            # state at the requested speed is eligible for the output.
            ratio = v / seed_speed
            tr.speed = v
            seed[[11, 12, 13, 17, 23, 29, 35, 41, 43]] *= ratio
            seed[[5, 6, 7]] /= ratio
            seed[-1] /= ratio
        return tr, seed, ax, r["boundary"]["ay"]

    def fill(direction, angles):
        """Cross a fold or clutch transition from the other side of the gap."""
        for angle in angles:
            if len(rows[direction]) == n + 1:
                break
            try:
                tr, seed, ax, ay = get(angle if side > 0 else 360 - angle)
                down = Curve(tr, seed, ax, ay)
                up = Curve(tr, seed, ax, ay)
                k = round(abs(ay) / step)
                down.take(ay)
                up.take(ay)
                if abs(k * step - abs(ay)) < 1e-7:
                    k += 1
                trace(down, range(k, -1, -1), direction)
                trace(up, range(k + 1, n + 1), direction)
            except (ValueError, RuntimeError) as exc:
                print("combined", exc, flush=True)

    try:
        tr, seed, ax, ay = get(0.0, feasible=True)
        # The tires can limit the car before full pedal. The drive limit is then
        # a stationary point from straight ahead, like the brake limit.
        eq = Curve(tr, seed, ax, ay, bool(seed[-3] > 1 - 1e-6))
        end = trace(eq, range(n + 1), 1)
        if end:
            # A nearly unloaded tire can place the final full-pedal point
            # outside the attraction region of the next stationary maximum.
            # Retrace from earlier seeds, retaining the strongest valid limit.
            for k in range(end - 1, max(-1, end - 9), -1):
                tr.s.restore_frozen(eq.checkpoint)
                p = drive_seeds[k]
                if eq.active:
                    p[-4] = 0.99
                try:
                    fold = Curve(tr, p[:-1], p[-1], rows[1][k]["ay"])
                except (ValueError, RuntimeError):
                    continue
                if trace(fold, range(k + 1, n + 1), 1) is None:
                    break
    except (ValueError, RuntimeError) as exc:
        print("drive", exc, flush=True)
    # Near the lateral limit a saturated clutch can end the locked drive
    # branch. The combined rays provide a second, sliding starting state.
    fill(1, (76, 80, 72))
    for speed in [v, v - 1.0, v + 1.0] if v >= 16.0 else [v]:
        try:
            tr, seed, ax, ay = get(180.0, speed)
            eq = Curve(tr, seed, ax, ay)
            trace(eq, range(n + 1), -1)
            if 0 in rows[-1]:
                break
        except (ValueError, RuntimeError) as exc:
            print("brake", exc, flush=True)
    # Near-straight probes distinguish the two wheel-limited brake
    # branches, which can exchange order close to zero lateral force.
    fill(-1, (135, 170, 178, 120, 150, 112.5, 165))
    print("coverage", v, side, len(rows[1]), len(rows[-1]), flush=True)
    return rows


if __name__ == "__main__":
    package, speed, side, step, count, output = sys.argv[1:]
    result = sweep(Path(package), float(speed), int(side), float(step), int(count))
    Path(output).write_text(json.dumps(result, allow_nan=False))
