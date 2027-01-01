"""BobLib envelope reuse, physical acceptance, and lap table integration."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from bobsim.interfaces.equations import cache, ggv, ymd
from bobsim.analyses.lap.core.qss import GGVMap


def ray(speed, angle):
    radius = {0: 8, 90: 12, 180: 10, 270: 9}.get(angle, 8)
    return dict(speed=speed, angle=angle, status="verified_local_peak",
                boundary=dict(speed=speed, accepted=True, mode_valid=True, residual_max=1e-8,
                              post_event_residual_max=1e-8, controls=[], outputs={},
                              ax=round(radius * math.cos(math.radians(angle)), 12),
                              ay=round(radius * math.sin(math.radians(angle)), 12)))


def test_signed_native_map_preserves_drive_braking_and_left_right_limits(tmp_path):
    path = tmp_path / "ggv.csv"
    points = [ray(10, a) for a in range(0, 360, 45)]
    ggv.write_map(path, points)
    table = GGVMap.from_csv(path)
    assert table.lateral_limit(10.) == 12.
    assert table.lateral_limit(10., direction=-1.) == 9.
    assert table.longitudinal_limit(10., 0., "drive") == 8.
    assert table.longitudinal_limit(10., 0., "brake") == -10.
    assert table.longitudinal_limit(10., -9., "brake") == 0.
    assert table.longitudinal_limit(10., math.sqrt(32), "drive") == pytest.approx(math.sqrt(32))


def test_cache_only_solves_missing_directions_and_retries_failures(tmp_path, monkeypatch):
    jobs = []

    def solve(cmd, **kwargs):
        speeds = list(map(float, cmd[cmd.index("--speeds") + 1:]))
        angles = list(map(float, cmd[cmd.index("--angles") + 1:cmd.index("--speeds")]))
        jobs.append((speeds, angles))
        rays = [ray(speed, angle) for speed in speeds for angle in angles]
        if len(jobs) == 1:
            rays[-1].update(status="budget_exhausted", boundary=None)
        cache.write_json(Path(cmd[3]) / "report.json", dict(rays=rays, complete=len(jobs) > 1))

    monkeypatch.setattr(subprocess, "run", solve)
    args = (tmp_path, tmp_path, tmp_path / "cache")
    with pytest.raises(ValueError, match="Unresolved"):
        ggv.solve(*args, [10.], 4, 1)
    rows, hits = ggv.solve(*args, [10.], 4, 1)
    assert hits == 3 and jobs[-1] == ([10.], [270.])
    assert ggv.solve(*args, [10.], 4, 2) == (rows, 4)
    assert len(jobs) == 2
    assert ggv.solve(*args, [10.], 8, 2)[1] == 4
    assert jobs[-1] == ([10.], [45., 135., 225., 315.])
    assert ggv.solve(*args, [10., 20.], 8, 2)[1] == 8
    assert jobs[-1][0] == [20.]
    assert ggv.solve(*args, [10.], 4, 1, refresh=True)[1] == 0


def test_no_unverified_envelope_limits():
    row = ray(15, 90)
    assert ggv.accepted(row, 15, 90)
    assert not ggv.accepted(row, 15, 270)
    row.update(status="feasible_only")
    assert not ggv.accepted(row, 15, 90)
    assert ggv.accepted(row, 15, 90, inner=True)
    for k, v in (("mode_valid", False), ("accepted", False), ("post_event_residual_max", 1e-3), ("ax", math.nan)):
        assert not ggv.accepted(dict(row, boundary={**row["boundary"], k: v}), 15, 90, inner=True)


def test_results_track_compiled_calibration_and_runner_bytes(tmp_path):
    base = tmp_path / "dae"
    build = base / "_build"
    build.mkdir(parents=True)
    for name in ("System.mo", "bridge.so", "model_init.xml", "model_info.json"):
        (build / name).write_text(name)
    (base / "_runtime.py").write_text("")
    hashes = {name: cache.digest(build / name) for name in ("bridge.so", "model_init.xml")}
    cache.write_json(base / "system.json", dict(model="example", interface="native_dae", sha256=hashes))
    lib = tmp_path / "boblib"
    for name in ("Tests/benchmark_native_operating_points", "Tests/benchmark_python_operating_points",
                 "Tests/benchmark_python_ggv", "Tests/native_ggv_boundary", "Tests/native_ymd", "Tools/python_system"):
        path = lib / (name + ".py")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch()
    previous = cache.identity(base, lib, "ymd")
    (lib / "Tests/native_ymd.py").write_text("# solver changed")
    assert cache.identity(base, lib, "ymd") != previous
    native = lib / "Tools/native"
    native.mkdir()
    for name in ("native_ymd", "native_ggv_boundary"):
        (lib / f"Tests/{name}.py").rename(native / f"{name}.py")
    for script in ("native_trim", "operating_point_layout"):
        (native / f"{script}.py").touch()
    (lib / "Tests/tool_paths.py").touch()
    current = cache.identity(base, lib, "ymd")
    (native / "native_trim.py").write_text("# changed shared solver")
    assert cache.identity(base, lib, "ymd") != current
    (build / "model_init.xml").write_text("new calibration")
    with pytest.raises(ValueError, match="calibration"):
        cache.identity(base, lib, "ymd")


@pytest.mark.parametrize("folder", ["Tests", "Tools/native"])
def test_ymd_reuses_complete_grid_and_restores_captured_points(tmp_path, folder):
    runner = tmp_path / "lib" / folder / "native_ymd.py"
    adapter = tmp_path / "lib/Tools/native/dae_system.py"
    for path in (runner, adapter):
        path.parent.mkdir(parents=True, exist_ok=True)
    adapter.write_text("System = object\n")
    runner.write_text("""
from pathlib import Path
import json, sys
from native.dae_system import System  # The packaged model's runtime imports this.
output = Path(sys.argv[2])
output.mkdir()
speed = float(sys.argv[4])
cases = []
for b in range(-4, 5):
    for d in range(-30, 31, 5):
        row = dict(beta_deg=b, steering_deg=d, accepted=True, mode_valid=True, residual_max=1e-9,
                   speed=speed, ay=0., yaw_moment_Nm=0.)
        cases.append(row)
        (output / f'b{b}_d{d}.json').write_text(json.dumps(dict(row=row)))
(output / 'report.json').write_text(json.dumps(dict(cases=cases, speed=speed)))
""")
    source = dict(package=str(tmp_path), boblib=str(tmp_path / "lib"), capture=dict(signals=[]), fingerprint="model")
    events = []

    def sweep(name, speeds):
        path = tmp_path / name
        path.mkdir()
        return ymd.generate(source, path, speeds, 1, threading.Event(), lambda _, row: events.append(row))

    assert not sweep("one", [10])[0]["cached"]
    assert [r["cached"] for r in sweep("two", [10, 15])] == [True, False]
    assert len(events) == 117
    assert (tmp_path / "one/v10/b0_d0.json").read_bytes() == (tmp_path / "two/v10/b0_d0.json").read_bytes()
    (tmp_path / "one/v10/b0_d0.json").write_text("damaged")
    assert not sweep("three", [10])[0]["cached"]
    source["capture"] = dict(signals=["velX"])
    assert not sweep("four", [10])[0]["cached"]
    report = json.loads((tmp_path / "four/v10/report.json").read_bytes())
    report["cases"][0]["accepted"] = False
    assert not ymd.complete(report, 10)


def test_native_lap_imports_without_python_engines():
    subprocess.run([sys.executable, "-c", """
import sys
from bobsim.interfaces.equations.__main__ import run_lap
from bobsim.analyses.lap.core import GGVMap, TrackCorridor, optimize_racing_line, write_qss_lap_csv
assert not any(k.startswith(('engines.dynpy', 'engines.kinpy')) for k in sys.modules)
"""], check=True)


def test_native_cli_shares_rays_with_lap_and_preserves_source(tmp_path, monkeypatch):
    from bobsim.interfaces.equations import __main__ as cli

    monkeypatch.delenv("BOBSIM_VEHICLE", raising=False)
    monkeypatch.delenv("BOBSIM_OUT", raising=False)
    monkeypatch.setenv("BOBSIM_MAX_WORKERS", "1")
    source = dict(model="fixture", files={"system.json": "sha"})
    monkeypatch.setattr(cache, "identity", lambda *args: source)
    calls = []

    def batch(cmd, **kwargs):
        calls.append(cmd)
        speeds = list(map(float, cmd[cmd.index("--speeds") + 1:]))
        rays = [ray(v, a) for v in speeds for a in range(0, 360, 90)]
        cache.write_json(Path(cmd[3]) / "report.json", dict(rays=rays))

    monkeypatch.setattr(subprocess, "run", batch)
    common = ["fixture", "--out", str(tmp_path), "--speeds", "40", "5"]
    monkeypatch.setattr(sys, "argv", ["native", "ggv", *common])
    cli.main()
    monkeypatch.setattr(sys, "argv", ["native", "lap", *common, "--width", "1.42"])
    cli.main()
    assert len(calls) == 1
    lap = next(tmp_path.glob("lap-*"))
    report = json.loads((lap / "summary.json").read_bytes())
    assert report["workers"] == 1 and report["requested_workers"] == 6
    assert calls[0][calls[0].index("--workers") + 1] == "1"
    assert report["cached_rays"] == 8 and report["axial_only"]
    assert report["speeds_mps"] == [5, 40] and report["lap_time_s"] > 0
    assert (lap / "ggv.csv").read_bytes() == next(tmp_path.glob("ggv-*/ggv.csv")).read_bytes()
    assert (lap / "lap.csv").stat().st_size > 1000
    assert json.loads((lap / "source.json").read_bytes()) == source


def test_no_silent_setup_fallback(monkeypatch, capsys):
    from bobsim.interfaces.equations import __main__ as cli

    monkeypatch.setenv("BOBSIM_VEHICLE", "my-vehicle.yml")
    monkeypatch.setattr(sys, "argv", ["native", "ymd", "reference", "--speeds", "15"])
    with pytest.raises(SystemExit):
        cli.main()
    assert "BOBSIM_VEHICLE" in capsys.readouterr().err


def test_native_line_cache_tracks_geometry_and_clearance(tmp_path, monkeypatch):
    from argparse import Namespace
    from bobsim.interfaces.equations import __main__ as cli
    from bobsim.analyses.lap.core import racing_line

    track = tmp_path / "track.csv"
    track.write_bytes((cli.ROOT / "bobsim/tracks/endurance_michigan_2019.csv").read_bytes())
    args = Namespace(width=1.42, margin=.15, step=1., line="minimum_curvature", refresh=False)
    digest = cache.digest(track)
    optimize = racing_line.minimize_curvature
    calls = []

    def recorded(*a, **kw):
        calls.append(kw)
        return optimize(*a, **kw)

    monkeypatch.setattr(racing_line, "minimize_curvature", recorded)

    def build(**changes):
        return cli._lap_line(Namespace(**(vars(args) | changes)), tmp_path, track, cache.digest(track))

    first, hit = build()
    assert not hit
    second, hit = build()
    assert hit and len(calls) == 1
    assert first.curvature_per_m.tobytes() == second.curvature_per_m.tobytes()
    assert not build(line="centerline")[1] and len(calls) == 1
    entry, = (tmp_path / ".line-cache").iterdir()
    entry.write_text("{")
    assert not build()[1]
    assert not build(width=1.43)[1]
    assert not build(margin=.16)[1]
    assert not build(step=2.)[1]
    assert not build(refresh=True)[1]
    track.write_bytes(track.read_bytes() + b"\n")
    assert not build()[1]
    with pytest.raises(ValueError, match="Track changed"):
        cli._lap_line(args, tmp_path, track, digest)
