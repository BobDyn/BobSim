"""Preview steering and longitudinal speed planning for the practice EV."""

from math import sin, cos, atan2, pi
import time
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
from .geometry import dot, left, loop, unit


def run(
    car,
    course,
    destination,
    line,
    ay=13.0,
    brake=8.0,
    acc=7.5,
    top=34.0,
    rate=10.0,
    lock=90.0,
    look=0.17,
    gain=0.009,
    pv=0.085,
    sm=1.0,
    basegain=6.25,
    speedp=3.0,
    start=1850.0,
    laps=2,
    delay=0.08,
    drag=0.0036,
    brakegain=53.0,
    turn=0.0,
    yawfb=0.0,
    flex=0.0,
    lat=0.0,
    profile=None,
    fade=0.0,
    offsetgain=0.0,
    limitsteer=0.0,
    slow=1.0,
    tc=0.0,
    trackgain=0.0,
):
    """Plan speeds and integrate a continuous approach plus laps - 1 timed laps."""
    if laps < 2:
        raise ValueError("Expected at least two timing crossings")
    guide, timing = course.guide, course.timing
    path = loop(line)
    D = path.x[-1]
    N = round(D * 8)
    dx = D / N
    x = np.arange(N) * dx
    p = path(x)
    t = unit(path(x, 1))
    k = gaussian_filter1d(dot(path(x, 2), left(t)), sm / dx, mode="wrap")
    vmax = np.minimum(top, np.sqrt((ay + flex / np.maximum(abs(k), 0.01)) / np.maximum(abs(k), 0.001)))
    if profile is not None:
        vmax = np.minimum(vmax, np.interp(x, *profile))
    vm = vmax.copy()
    if slow != 1:
        vm *= np.where(x < 180, slow, 1.0)

    # Propagate braking and traction limits across the closed-loop seam.
    for j in range(2 * N - 1, -1, -1):
        i = j % N
        vm[i] = min(vm[i], (vm[(i + 1) % N] ** 2 + 2 * brake * dx) ** 0.5)
    for j in range(2 * N):
        i = j % N
        vm[i] = min(
            vm[i],
            (
                vm[i - 1] ** 2
                + 2
                * min(
                    max(1.0, acc - fade * abs(k[i - 1]) * vm[i - 1] ** 2),
                    262 / max(vm[i - 1], 1) - drag * vm[i - 1] ** 2,
                )
                * dx
            )
            ** 0.5,
        )
    vm = gaussian_filter1d(vm, 9, mode="wrap")
    ac = gaussian_filter1d((np.roll(vm, -1) ** 2 - np.roll(vm, 1) ** 2) / 4 / dx, 9, mode="wrap")
    tr = cKDTree(p)

    def rot(y):
        return np.array([[cos(y), -sin(y)], [sin(y), cos(y)]])

    def interp(val, s):
        j = (s % D) / dx
        i = int(j)
        return val[i % N] + (j - i) * (val[(i + 1) % N] - val[i % N])

    def wrap(x):
        return (x + pi) % (2 * pi) - pi

    def nearest(h):
        j = tr.query(h)[1]
        z = h - p[j]
        sta = j * dx + z @ t[j]
        return sta, t[j, 0] * z[1] - t[j, 1] * z[0], atan2(t[j, 1], t[j, 0])

    r = car.raw

    def rear(r):
        return (r[-6:-4] + r[-3:-1]) * 0.5

    offset = np.array([-0.7747, 0, 0.3]) - car.reference

    def mid(r):
        return r[:2] + offset[0] * r[3:5] + offset[2] * r[6:8]

    if start:
        ori = atan2(*path(start, 1)[::-1])
        anchor = path(start)
        origin = rear(r)
    else:
        ori = atan2(*guide[1, ::-1])
        anchor = guide[0]
        origin = mid(r)
    R = rot(ori)

    def world(q):
        return (q - origin) @ R.T + anchor

    Z = np.zeros(3)
    target = np.zeros(3)
    errint = 0.0
    prevStation = start
    progress = start
    raws = [r]
    stats = []
    controls = []
    ts = []
    nextLog = start
    startline = unit(left(timing[1] - timing[0]))
    lastFinish = 0
    crosses = []

    print(destination.name, "planned", round(sum(dx / vm), 2), "m/s", vm.max(), flush=True)
    for i in range(120 * 350 * laps):
        xy = world(mid(r))
        rearxy = world(rear(r))
        sta, err, ang = nearest(rearxy)
        progress += ((sta - prevStation + 0.5 * D) % D) - 0.5 * D
        prevStation = sta
        if abs(err) > 2.7 or (i > 600 and r[9] < -0.05):
            raise RuntimeError("lost line")
        yaw = ori + atan2(r[4], r[3])
        v = max(r[9], 0.0)
        ref = interp(vm, sta)
        feed = interp(ac, sta + v * delay)
        curv = interp(k, sta + 0.10 + v * pv)
        h = wrap(ang - yaw)
        preview = 1.4 + look * v
        h += offsetgain * v * v * interp(k, sta)
        # Preview curvature, heading, rear cross-track error and yaw-rate feedback.
        steer = (basegain + gain * v * v) * (
            curv + turn * curv**3 + 1.6 * h / preview - 1.75 * err / (preview * preview)
        ) + yawfb * (v * curv - r[12])
        if limitsteer and v > 5:
            center = 3.96 * atan2(r[10] + 0.81 * r[12], v)
            steer = np.clip(steer, center - limitsteer, center + limitsteer)
        steer = max(-lock * pi / 180, min(lock * pi / 180, steer))
        errv = ref - v
        errint = min(0.75, max(-0.75, errint + errv / 120)) if abs(errv) < 1.6 else 0.0
        required = (
            feed + speedp * errv + 0.85 * errint + 0.11 + drag * v * v + 1.0 * r[30] ** 2 + lat * (v * r[12]) ** 2
        )
        if tc:
            required = min(required, 12.7 - tc * max(0, abs(r[52]) - 5) - trackgain * max(0, abs(err) - 0.12))
        target[:] = (
            min(1.0, max(0.0, required / min(12.75, 265 / max(v, 1)))),
            min(0.52, max(0.0, -required / brakegain)),
            steer,
        )
        limit = rate / 120
        Z = Z + np.clip(
            (target - Z) * np.array([0.30, 0.30, 0.48]), -np.array([0.05, 0.04, limit]), np.array([0.05, 0.04, limit])
        )
        if progress >= nextLog:
            print(
                "%6.2fs  s=%7.2f  v=%5.2f  ref=%5.2f  ey=%5.2f  steer=%5.2f  k=%5.2f"
                % (i / 120, progress, v, ref, err, Z[2], curv),
                flush=True,
            )
            nextLog = progress + 50
        begin = time.perf_counter()
        r = car.step(Z)
        end = time.perf_counter()
        ts.append(end - begin)
        controls.append(Z)
        raws.append(r)
        stats.append((progress, *xy, *rearxy, err, h, ref, curv, yaw))
        finish = (world(mid(r)) - timing[0]) @ startline
        if progress > (len(crosses) + 1) * D - 6 and lastFinish < 0 <= finish:
            crosses.append((i + (-lastFinish) / (finish - lastFinish)) / 120)
            if len(crosses) >= laps:
                break
        lastFinish = finish
    if len(crosses) != laps:
        raise RuntimeError("Driver did not complete the lap")
    np.savez(
        destination,
        raw=raws,
        output_names=car.names,
        commands=controls,
        stats=stats,
        timing=ts,
        origin=origin,
        anchor=anchor,
        R=R,
        p=p,
        k=k,
        vm=vm,
        D=D,
        cross=crosses,
    )
    return crosses[1] - crosses[0]
