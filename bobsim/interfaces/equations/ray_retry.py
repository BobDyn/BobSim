"""Re-solve missing GGV limits by continuing in angle or speed."""

import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from section_worker import load_system, ray, solve_with_modes, start
from benchmark_native_ggv import active_bound
from native_ggv_boundary import audited_peak, RayEquations


def direction(angle):
    """Return the unit ray with exact zeros on the axes."""
    unit = np.array([np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))])
    unit[abs(unit) < 1e-12] = 0
    return unit


def pedal_limit(system, initial, package, speed, angle):
    """Continue the straight full-pedal branch into a combined turn."""
    straight = ray(package, speed, 0.0, 120, 0.02, system=system, checkpoint=initial)
    if straight["status"] != "active_control_bound" or abs(straight["boundary"]["controls"][0] - 1) > 1e-7:
        return None
    origin = system.frozen_checkpoint()
    turn = angle if angle < 180 else angle - 360
    for step in (5, 2.5):
        system.restore_frozen(origin)
        try:
            trim, seed, radius = start(system, speed, straight, package)
            for theta in np.linspace(0, turn, int(abs(turn) / step) + 2)[1:]:
                unit = direction(theta)
                equations = RayEquations(trim, seed, radius, unit)
                equations.gauge = equations.n - 4
                y, _ = equations.section(equations.center, 1.0)
                point = y * equations.scale
                seed, radius = point[:-1], point[-1]
                x, dx, z, u, _ = trim.unpack(seed)
                system.update_mode(0, x, dx, z, u)
            # The bound solve starts at 100%. Use an unsaturated pedal
            # guess for its independent check just inside that radius.
            seed[-3] = 0.99
            return active_bound(trim, seed, radius, direction(angle), trim.size - 3, 1.0,
                                package, start_on_bound=True)
        except (ValueError, RuntimeError):
            continue
    return None


def velocity_peak(system, initial, package, anchor, speed, angle, guess, *, live=False):
    """Rescale the seed only. Recheck the peak and both neighbors at every speed."""
    for steps in (1, 2, 5):
        system.restore_frozen(initial)
        previous = anchor
        boundary = guess["boundary"]
        try:
            for velocity in np.linspace(anchor, speed, steps + 1)[1:]:
                trim, seed, ax = start(system, previous, {"boundary": boundary}, package, from_ray=live)
                ratio = velocity / previous
                trim.speed = velocity
                seed[[11, 12, 13, 17, 23, 29, 35, 41, 43]] *= ratio
                seed[[5, 6, 7]] /= ratio
                seed[-1] /= ratio
                radius = np.hypot(ax, boundary["ay"])
                boundary = audited_peak(trim, seed, radius, direction(angle), package)
                previous = velocity
            return boundary
        except (RuntimeError, ValueError):
            continue
    return None


def slip_peak(trim, seed, radius, unit, package, *, steering=False, first=0.005, gauge=41):
    """Resolve a peak in one clutch mode with differential slip, steering or a wheel speed as the coordinate.

    Successive parabolic vertices only suggest the next coordinate.
    Each accepted radius comes from the original trim equations. At the
    final scale both neighbors must stay in mode and give a smaller radius.
    """
    eq = RayEquations(trim, seed, radius, unit)
    if not steering:
        eq.gauge = gauge
    index = eq.gauge
    locked = trim.locked
    checkpoint = trim.s.frozen_checkpoint()

    def check(y):
        trim.s.restore_frozen(checkpoint)
        physical = y * eq.scale
        other, state, row = solve_with_modes(trim, physical[:-1], *(physical[-1] * unit), package)
        if not row["accepted"] or other.locked != locked or np.max(abs((state - physical[:-1]) / eq.scale[:-1])) > 1e-5:
            raise ValueError("Clutch mode or branch changed")
        return dict(row, radius=float(physical[-1]))

    y = eq.center
    steps = (0.0005, 0.00025, 0.0001) if steering else (first, 0.001, 0.00025, 0.0001)
    for step in steps:
        trim.s.restore_frozen(checkpoint)
        left, _ = eq.section(y, y[index] - step)
        right, _ = eq.section(y, y[index] + step)
        curvature = left[-1] + right[-1] - 2 * y[-1]
        if curvature >= 0:
            raise ValueError("No maximum on this branch")
        offset = 0.5 * step * (left[-1] - right[-1]) / curvature
        if abs(offset) >= step:
            raise ValueError("Unbracketed maximum")
        y, _ = eq.section(y, y[index] + offset)
    center = check(y)
    if max(check(left)["radius"], check(right)["radius"]) >= center["radius"]:
        raise ValueError("Unverified slip peak")
    return center


def coast_through(system, initial, package, result):
    """Continue a deceleration ray that stopped near the coasting point.

    With no motor torque and no brake, a small accelerator pedal changes
    nothing. The trim equations are singular there, so the radial search can
    stop at the coasting deceleration, far inside the limit. Start again on
    the brake side of that gap and step outward. The boundary must pass the
    same audit as every other peak.
    """
    best = result.get("best_feasible")
    speed, angle = result["speed"], result["angle"]
    unit = direction(angle)
    if not best or unit[0] >= 0 or best["controls"][0] < -0.5:
        return None
    system.restore_frozen(initial)
    try:
        trim, seed, ax = start(system, speed, {"boundary": best}, package)
    except (ValueError, RuntimeError):
        return None
    radius = np.hypot(ax, best["ay"])
    checkpoint = system.frozen_checkpoint()

    def advance(guess, target):
        """Solve one accepted equilibrium farther out, or restore the last one."""
        system.restore_frozen(checkpoint)
        try:
            other, state, row = solve_with_modes(trim, guess, *(target * unit), package)
        except (ValueError, RuntimeError):
            return None
        return (other, state) if row["accepted"] else None

    step = 0.5
    if seed[-3] > -1e-3:
        brake = seed.copy()
        brake[-3] = -1e-3
        # Newton also fails with almost no brake, so do not start with a small step.
        for gap in (0.5, 1.0, 2.0, 0.25):
            point = advance(brake, radius + gap)
            if point and point[1][-3] < 0:
                break
        else:
            return None
        (trim, seed), radius = point, radius + gap
        checkpoint = system.frozen_checkpoint()
    while step > 1e-3 and radius + step < 40:
        point = advance(seed, radius + step)
        if point:
            (trim, seed), radius = point, radius + step
            checkpoint = system.frozen_checkpoint()
            step = min(4.0, 1.5 * step)
            continue
        if step <= 0.5:
            # Close to the peak, a longer step has no solution.
            system.restore_frozen(checkpoint)
            trim.ax, trim.ay = radius * unit
            trim.residual(seed)
            try:
                return audited_peak(trim, seed, radius, unit, package)
            except (ValueError, RuntimeError):
                pass
        step /= 2
    return None


def continue_peak(system, initial, package, result):
    """Move away from a singular radial parameterization before solving for the fold."""
    best = result.get("best_feasible")
    if not best:
        return None
    speed, angle = result["speed"], result["angle"]
    unit = direction(angle)
    system.restore_frozen(initial)
    try:
        trim, seed, ax = start(system, speed, {"boundary": best}, package)
    except (ValueError, RuntimeError):
        return None
    checkpoint = system.frozen_checkpoint()
    radius = np.hypot(ax, best["ay"])
    # When the tires limit the drive, the pedal has its maximum at the same point
    # as the acceleration, so it cannot be the coordinate of the peak there. The
    # speed of a driven wheel still changes. Coordinate 29 is the rear left wheel.
    gauge = 41 if not trim.locked else 29 if unit[0] > 0.9 else None
    if gauge:
        # Newton can stall on roundoff just above its tolerance. Another first
        # step takes a different path to the same peak and the same final check.
        for first in (0.005, 0.004, 0.003):
            system.restore_frozen(checkpoint)
            try:
                peak = slip_peak(trim, seed, radius, unit, package, first=first, gauge=gauge)
                if peak["radius"] >= radius:
                    return peak
            except (ValueError, RuntimeError):
                pass
    # Coordinate 17 in the checked BobLib layout is the first wheel speed.
    # The signed pedal also parameterizes the branch through zero drive.
    sign = 1 if unit[0] > 0 else -1
    # Near the lock transition the best stable radius can be far from the
    # peak. Advance by larger pedal increments only if local steps fail.
    for index, step in ((17, 0.001), (-4, 0.002), (-4, 0.01)):
        system.restore_frozen(checkpoint)
        eq = RayEquations(trim, seed, radius, unit)
        eq.gauge = index % eq.n
        y = eq.center
        for i in range(1, 13):
            try:
                y, _ = eq.section(y, y[eq.gauge] + sign * step)
            except (ValueError, RuntimeError):
                break
            if i < 4 or i % (2 if step == 0.01 else 4):
                continue
            p = y * eq.scale
            try:
                peak = audited_peak(trim, p[:-1], p[-1], unit, package)
                if peak["radius"] >= radius:
                    return peak
            except (ValueError, RuntimeError):
                pass
            finally:
                system.restore_frozen(checkpoint)
    return None


def adjacent_peak(system, initial, package, speed, angle, lower):
    """Bypass a failed mode transition using a nearby, independently audited fold."""
    if angle % 90:
        for offset in (1.0, -1.0, -2.0, 2.0, -5.0, 5.0, 15.0, -15.0):
            anchor = angle + offset
            if not 0 < anchor < 360 or int(anchor // 90) != int(angle // 90):
                continue
            guess = ray(package, speed, anchor, 120, 0.02, system=system, checkpoint=initial)
            if guess["status"] != "verified_local_peak":
                continue
            try:
                for target in np.linspace(anchor, angle, int(abs(offset)) + 2)[1:]:
                    trim, seed, ax = start(system, speed, guess, package, from_ray=True)
                    radius = np.hypot(ax, guess["boundary"]["ay"])
                    boundary = audited_peak(trim, seed, radius, direction(target), package)
                    guess = {"boundary": boundary}
                if boundary["radius"] + 1e-6 >= lower:
                    return boundary
            except (ValueError, RuntimeError):
                continue

    # The velocity initialization is capped at 15 m/s. Above it, adjacent
    # speeds can reuse the same native instance and its pristine checkpoint.
    for anchor in (speed - 1, speed + 1):
        if min(anchor, speed) < 15 or anchor > 100:
            continue
        guess = ray(package, anchor, angle, 120, 0.05, system=system, checkpoint=initial)
        if guess["status"] == "verified_local_peak":
            boundary = velocity_peak(system, initial, package, anchor, speed, angle, guess)
            if boundary and boundary["radius"] + 1e-6 >= lower:
                return boundary
    return None


def refit_peak(system, initial, package, speed, angle, original, output):
    """Use the default fit only to locate a branch of the same LiteDirect vehicle."""
    source = output.with_suffix(".original")
    subprocess.run([sys.executable, __file__, original, str(speed), str(angle), str(source)],
                   check=True, timeout=240)
    guess = json.loads(source.read_bytes())
    if guess["status"] != "verified_local_peak":
        return None
    # Rebuild the live clutch state on the extended fit before restoring
    # the wheel accelerations. Only the extended equations supply results.
    ray(package, speed, angle, 120, 0.05, system=system, checkpoint=initial)
    try:
        trim, seed, ax = start(system, speed, guess, package, from_ray=True)
        if trim.locked != guess["boundary"]["locked"]:
            return None
        radius = np.hypot(ax, guess["boundary"]["ay"])
        checkpoint = system.frozen_checkpoint()
        try:
            return audited_peak(trim, seed, radius, direction(angle), package)
        except (ValueError, RuntimeError):
            if not trim.locked:
                system.restore_frozen(checkpoint)
                return slip_peak(trim, seed, radius, direction(angle), package)
    except (ValueError, RuntimeError):
        pass
    return None


def retry(package, speed, angle, output, original=None, *, allow_speed=True):
    """Polish a tight bracket or use an independently solved boundary as a guess."""
    system = load_system(package, min(speed, 15.0))
    initial = system.frozen_checkpoint()
    result = ray(package, speed, angle, 120, 2e-5, system=system, checkpoint=initial)
    if result["boundary"]:
        return result
    lower = result.get("radius_lower", 0)
    if 0 < abs((angle + 180) % 360 - 180) < 90:
        boundary = pedal_limit(system, initial, package, speed, angle)
        if boundary and boundary["radius"] + 1e-6 >= lower:
            return dict(speed=speed, angle=angle, boundary=boundary, status="active_control_bound")

    boundary = coast_through(system, initial, package, result)
    if not boundary:
        boundary = continue_peak(system, initial, package, result)
    if not boundary:
        boundary = adjacent_peak(system, initial, package, speed, angle, lower)
    if boundary and not boundary.get("locked", True) and abs(direction(angle)[1]) > 0.1:
        # On a flat maximum, a small residual can still leave appreciable
        # steer uncertainty. Verify a second bracket at fixed steer. The
        # original fold remains valid when the new gauge is singular.
        try:
            trim, seed, _ = start(system, speed, {"boundary": boundary}, package, from_ray=True)
            peak = slip_peak(trim, seed, boundary["radius"], direction(angle), package, steering=True)
            if peak["radius"] + 1e-8 >= max(lower, boundary["radius"]):
                boundary = peak
        except (ValueError, RuntimeError):
            pass
    if boundary:
        return dict(speed=speed, angle=angle, boundary=boundary, status="verified_local_peak")

    if original:
        boundary = refit_peak(system, initial, package, speed, angle, original, output)
        if boundary and boundary["radius"] + 1e-6 >= lower:
            return dict(speed=speed, angle=angle, boundary=boundary, status="verified_local_peak")
    if not allow_speed:
        return result

    # A different initial speed needs an independent native instance.
    anchor = 5 * (np.floor((speed - 1e-8) / 5) if speed > 15 else np.ceil((speed + 1e-8) / 5))
    if speed == 15 or abs(anchor / speed - 1) > 0.25:
        return result
    source = output.with_suffix(".seed")
    subprocess.run(
        [sys.executable, __file__, str(package), str(anchor), str(angle), str(source), "seed"], check=True, timeout=180
    )
    guess = json.loads(source.read_bytes())
    if guess["status"] != "verified_local_peak" and speed > 15 and angle % 90:
        # Limit recursion to one anchor. Its fold may need the same event
        # handling that a cold radial search at the requested speed needed.
        subprocess.run([sys.executable, __file__, str(package), str(anchor), str(angle), str(source), "anchor"],
                       check=True, timeout=180)
        guess = json.loads(source.read_bytes())
    if guess["status"] != "verified_local_peak":
        return result
    boundary = velocity_peak(system, initial, package, anchor, speed, angle, guess)
    if not boundary and angle % 90 and guess["boundary"].get("locked") is False:
        # The cold trim can latch the clutch. A combined turn in the same
        # quadrant supplies a live sliding mode for a new speed continuation.
        diagonal = 90 * (angle // 90) + 45
        ray(package, speed, diagonal, 120, 0.05, system=system, checkpoint=initial)
        boundary = velocity_peak(system, system.frozen_checkpoint(), package, anchor, speed, angle, guess,
                                 live=True)
    if not boundary or boundary["radius"] + 1e-6 < lower:
        return result
    return dict(speed=speed, angle=angle, boundary=boundary, status="verified_local_peak")


if __name__ == "__main__":
    package, speed, angle, output, *mode = sys.argv[1:]
    if mode == ["seed"]:
        result = ray(Path(package), float(speed), float(angle), 120, 0.05)
    else:
        original = mode[1] if mode and mode[0] == "refit" else None
        result = retry(Path(package), float(speed), float(angle), Path(output), original,
                       allow_speed=mode != ["anchor"])
    Path(output).write_text(json.dumps(result))
