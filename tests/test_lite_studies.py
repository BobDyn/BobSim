"""Physical coordinate consistency and the LiteDirect publication boundary."""

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from bobsim.build.native_artifacts import BOBLIB
from bobsim.interfaces.equations import cache, lite, parity, scalar_runtime


def test_body_rates_and_velocity_chain_rule():
    q = np.array([0.22, -0.31, 0.17])
    dq = np.array([-0.2, 0.1, 0.35])
    rotation, rates, derivative = scalar_runtime.frames(q, dq)
    eps = 1e-6
    plus = scalar_runtime.frames(q + eps * dq, dq)
    minus = scalar_runtime.frames(q - eps * dq, dq)
    np.testing.assert_allclose(derivative, (plus[1] - minus[1]) / (2 * eps), atol=1e-9)
    np.testing.assert_allclose(rotation.T @ rotation, np.eye(3), atol=1e-14)
    body = np.array([11.0, -2.0, 0.3])
    np.testing.assert_allclose(
        (plus[0] - minus[0]) @ body / (2 * eps), rotation @ np.cross(rates @ dq, body), atol=1e-8
    )


@pytest.mark.parametrize("compact", [True, False])
def test_trim_transform_inverts_both_state_and_derivative(compact):
    system = scalar_runtime.System.__new__(scalar_runtime.System)
    system.lite = compact
    system.gear = 3.31
    names, system.idx = scalar_runtime.order(compact)
    assert len(set(names)) == 49 and sorted(system.idx) == list(range(49))
    system.rev = np.argsort(system.idx)
    x, dx = np.random.default_rng(1234).normal(size=(2, 49))
    dx[2:5] = x[5:8]
    z, dz = system.pack(x, dx)
    np.testing.assert_allclose(system.unpack(z, dz), [x, dx], atol=1e-12)
    h = 1e-6
    numeric = (system.pack(x + h * dx, dx)[0] - system.pack(x - h * dx, dx)[0]) / (2 * h)
    np.testing.assert_allclose(numeric, dz, atol=1e-8)


def test_yaw_fixture_uses_translation_specific_rows():
    items = [
        dict(
            section="residuals",
            tag="assign",
            defines=[f"$DAEres{row}"],
            equation=[f"chassis.core.massMatrix[{i},12] * a + chassis.core.bias[{i}] - chassis.core.externalLoad[{i}]"],
        )
        for i, row in [(5, 0), (4, 7), (6, 2)]
    ]
    assert lite.torque_rows(dict(equations=items)) == [7, 0, 2]
    items[0]["equation"] = ["unsupported"]
    with pytest.raises(ValueError, match="momentum"):
        lite.torque_rows(dict(equations=items))


def test_bad_archive_fails_before_loading_code(tmp_path):
    fmu = tmp_path / "bad.fmu"
    with ZipFile(fmu, "w") as out:
        out.writestr(
            "resources/boblib-build.json",
            json.dumps(
                dict(
                    backend="direct-fmu",
                    packaged_sha256={"resources/bridge.so": hashlib.sha256(b"expected").hexdigest()},
                )
            ),
        )
        out.writestr("resources/bridge.so", b"changed")
    with pytest.raises(ValueError, match="checksum"):
        lite.extract(fmu, tmp_path / "test", "ggv")


def test_missing_snapshot_or_changed_model_fails(tmp_path):
    source = tmp_path / "before"
    source.mkdir()
    (source / "PortVehicle.mo").write_text("changed")
    with pytest.raises(ValueError, match="differs"):
        lite.snapshot(source, tmp_path / "after", dict(model_sources_sha256={"PortVehicle.mo": "stale"}))


def point():
    return dict(
        locked=True,
        kind="stationary",
        controls=[-0.5, 0.0, 0.0],
        ax=-12.0,
        ay=0.0,
        outputs={f"Fz_{corner}": 600.0 for corner in ("FL", "FR", "RL", "RR")},
    )


@pytest.mark.parametrize("fault", ["mode", "boundary", "load", "control", "acceleration"])
def test_reject_wrong_equilibrium(tmp_path: Path, fault):
    baseline = tmp_path / "ref"
    baseline.mkdir()
    report = dict(
        study="ggv",
        method="fixed_ay",
        samples_per_speed=1,
        speeds_mps=[15.0],
        fingerprint="fixture",
        archive_sha256="abc",
    )
    (baseline / "summary.json").write_text(json.dumps(report))
    row = dict(speed_mps=15.0, ay_mps2=0.0, brake=point(), drive=point())
    (baseline / "sections.json").write_text(json.dumps([row]))
    (tmp_path / "sections.json").write_text(json.dumps([row]))
    assert parity.audit(tmp_path, report, baseline)["passed"]
    brake = row["brake"]
    if fault == "mode":
        brake["locked"] = False
    elif fault == "boundary":
        brake["kind"] = "breakaway"
    elif fault == "load":
        brake["outputs"]["Fz_FR"] += 2.0
    elif fault == "control":
        brake["controls"][0] += 0.1
    else:
        brake["ax"] += 0.01
    (tmp_path / "sections.json").write_text(json.dumps([row]))
    with pytest.raises(ValueError, match="comparison"):
        parity.audit(tmp_path, report, baseline)
    assert not json.loads((tmp_path / "parity.json").read_bytes())["passed"]


def test_unmatched_and_nonfinite_points_fail():
    with pytest.raises(ValueError, match="grids"):
        parity.compare({0: point()}, {1: point()})
    with pytest.raises(ValueError, match="Non-finite"):
        parity.compare({0: point()}, {0: dict(point(), ax=float("nan"))})


@pytest.mark.parametrize("field", ["yaw_rate", "holding_torque_Nm", "yaw_moment_Nm"])
def test_yaw_solution_includes_reaction_and_yaw_rate(field):
    row = dict(point(), pedal=0.1, yaw_rate=0.5, holding_torque_Nm=-10.0, yaw_moment_Nm=10.0)
    changed = dict(row, **{field: row[field] + 0.25})
    result = parity.compare({0: row}, {0: changed})
    metric = "controls" if field == "yaw_rate" else "yaw_moment"
    assert result["maxima"][metric] > lite.LIMITS[metric]


@pytest.mark.parametrize("mismatch", [False, True])
def test_cli_publishes_only_passing_fmu_runs(tmp_path, monkeypatch, mismatch):
    import sys

    from bobsim.interfaces.equations import __main__ as cli

    archive = tmp_path / "car.fmu"
    archive.write_bytes(b"fixture")
    pair = tmp_path / "lite", tmp_path / "reference"
    for pkg in pair:
        pkg.mkdir()
        cli.cache.write_json(pkg / "system.json", dict(archive_sha256=cli.cache.digest(archive)))

    calls = []

    def solve(package, folder, directory, speeds, limit, samples, workers, refresh):
        calls.append(package)
        (directory / "ggv.csv").write_text("speed_mps,ay_mps2,ax_accel_mps2,ax_brake_mps2\n")
        rows = []
        for ay in (-limit, 0, limit):
            drive = dict(point(), ay=ay, ax=8.0)
            if mismatch and package == pair[0] and ay == 0:
                drive["ax"] += 0.01
            rows.append(dict(speed_mps=speeds[0], ay_mps2=ay, drive=drive, brake=dict(point(), ay=ay)))
        cli.cache.write_json(directory / "sections.json", rows)
        return dict(method="fixed_ay", samples_per_speed=samples)

    monkeypatch.delenv("BOBSIM_VEHICLE", raising=False)
    monkeypatch.setattr(lite, "prepare", lambda *args: pair)
    monkeypatch.setattr(cli.cache, "identity", lambda pkg, *_: dict(model=pkg.name))
    monkeypatch.setattr(cli.sections, "solve", solve)
    monkeypatch.setattr(cli, "output_path", lambda path: tmp_path)
    monkeypatch.setattr(sys, "argv", [
        "native", "ggv", str(archive), "--speeds", "15", "--ay-max", "1", "--ay-points", "3"
    ])
    if mismatch:
        with pytest.raises(SystemExit, match="2"):
            cli.main()
        assert len(list(tmp_path.glob(".pending-ggv-*/parity.json"))) == 1
        assert not list(tmp_path.glob("ggv-*/parity.json"))
    else:
        cli.main()
        [report] = tmp_path.glob("ggv-*/parity.json")
        assert json.loads(report.read_bytes())["passed"]
        assert not list(tmp_path.glob(".pending-ggv-*"))
        assert calls == [pair[1], pair[0]]
        calls.clear()
        sys.argv[sys.argv.index("--ay-max") + 1] = "0.5"
        cli.main()
        assert calls == [pair[0]]
        summaries = [json.loads(p.read_bytes()) for p in tmp_path.glob("ggv-*/summary.json")]
        assert {s.get("validation") for s in summaries} >= {"qualified", "paired"}
        mismatch = True
        sys.argv.extend(["--validation", "paired"])
        with pytest.raises(SystemExit, match="2"):
            cli.main()
        sys.argv[-1] = "qualified"
        calls.clear()
        with pytest.raises(SystemExit, match="2"):
            cli.main()
        assert not calls


def test_reuse_needs_matching_comparison_and_domain(tmp_path):
    from argparse import Namespace
    from bobsim.interfaces.equations import qualification as q

    def settings(**overrides):
        return Namespace(**(dict(study="ggv", speeds=[10, 15, 30], directions=8, ay_max=None) | overrides))

    args = settings()
    assert q.covers(q.domain(settings(directions=16)), q.domain(args))
    assert not q.covers(q.domain(settings(directions=12)), q.domain(args))
    assert not q.covers(q.domain(settings(directions=16)), q.domain(settings(directions=12)))
    request = q.contract(args, "archive", "lite", "full")
    coverage = q.domain(args)
    output = tmp_path / "ggv-fixture"
    output.mkdir()
    proof = output / "parity.json"
    proof.write_text(json.dumps(dict(request, passed=True, points=24, mode_or_bound_mismatches=[])))
    q.record(output, request, coverage)
    inside = q.domain(settings(speeds=[10, 30]))
    # Min/max speeds alone cannot qualify untested combined braking roots.
    assert not q.find(tmp_path, request, q.domain(settings(speeds=[10, 18, 30])))
    assert q.find(tmp_path, request, inside)["compared_points"] == 24
    for change in (dict(speeds=[9]), dict(speeds=[31]), dict(directions=16)):
        assert q.find(tmp_path, request, q.domain(settings(**change))) is None
    for change in (dict(directions=4), dict(ay_max=9), dict(study="lap"), dict(study="ymd")):
        other = settings(**change)
        assert q.find(tmp_path, q.contract(other, "archive", "lite", "full"), q.domain(other)) is None
    for field in ("archive_sha256", "fingerprint", "reference_fingerprint", "limits", "code"):
        assert q.find(tmp_path, dict(request, **{field: "changed"}), inside) is None
    original = proof.read_bytes()
    proof.write_text("{}")
    assert q.find(tmp_path, request, inside) is None
    proof.write_bytes(original)
    assert q.find(tmp_path, request, inside)
    q.revoke(tmp_path, request)
    assert q.find(tmp_path, request, inside) is None


def test_fixed_ay_qualification_can_change_resolution_but_not_extend_the_domain():
    from argparse import Namespace
    from bobsim.interfaces.equations import qualification as q

    args = Namespace(speeds=[15.0], study="ggv", ay_max=12.0, ay_points=321)
    verified = q.domain(args)
    args.ay_points = 123
    assert q.covers(verified, q.domain(args))
    args.ay_max = 12.01
    assert not q.covers(verified, q.domain(args))


def test_wide_front_is_separate_and_checked(tmp_path, monkeypatch):
    from bobsim.interfaces.equations import actuation, cache

    package = tmp_path / "lite"
    (package / "_build").mkdir(parents=True)
    meta = {"assembly": "LiteDirect", "recipe": {"pVehicle.spring": 15.0}}
    cache.write_json(package / "system.json", meta)
    model = package / "_build/model_init.xml"
    model.write_text('<Model><ScalarVariable name="chassis.front.upper" isValueChangeable="false">'
                     '<Real start="0.18"/></ScalarVariable></Model>')

    def identity(folder, *args):
        return {"files": {key: cache.digest(folder / key) for key in ("system.json", "_build/model_init.xml")}}

    monkeypatch.setattr(cache, "identity", identity)
    with pytest.raises(ValueError, match="adjustable"):
        actuation.wide_front(package, tmp_path)
    model.write_text(model.read_text().replace("false", "true"))
    copy = actuation.wide_front(package, tmp_path)
    assert copy != package and copy == actuation.wide_front(package, tmp_path)
    assert json.loads((package / "system.json").read_bytes()) == meta
    assert json.loads((copy / "system.json").read_bytes())["recipe"] == {
        "pVehicle.spring": 15.0, "chassis.front.upper": 0.2,
    }
    (copy / "_build/model_init.xml").write_text("<changed/>")
    with pytest.raises(ValueError, match="differs"):
        actuation.wide_front(package, tmp_path)


def test_extract_takes_the_runtime_libraries_that_the_package_has(tmp_path):
    """Ubuntu's OpenModelica names its libraries differently and links fewer of them."""
    fmu = tmp_path / "ubuntu.fmu"
    core = ["bridge.so", "model_init.xml", "model_info.json", "model_JacLSJac1.bin", "libSimulationRuntimeC.so"]
    libraries = ["libSimulationRuntimeC.so", "libomcgc.so.1", "libsundials_cvode.so.5"]
    names = {*core, *libraries, "stepper.so"}
    with ZipFile(fmu, "w") as out:
        packaged = {}
        for name in names:
            out.writestr("resources/" + name, name)
            packaged["resources/" + name] = hashlib.sha256(name.encode()).hexdigest()
        out.writestr("resources/boblib-build.json", json.dumps(dict(
            backend="direct-fmu", packaged_sha256=packaged, recipe_calibration={})))
    package = tmp_path / "package"
    lite.extract(fmu, package, "ggv")
    assert {path.name for path in (package / "_build").iterdir()} == names - {"stepper.so"}
    files = cache.identity(package, BOBLIB, "ggv")["files"]
    assert {"_build/" + name for name in libraries} <= files.keys()
