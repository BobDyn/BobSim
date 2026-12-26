"""Exercise edited runtime inputs and archived results inside the built app."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from zipfile import ZipFile

import numpy as np
import pandas as pd
import yaml

from app.server import app, runtime
from bobsim.results.physics_provenance import ggv_physics_sha256


def _native(vehicle: dict) -> dict:
    """Exercise the production MBD maneuver, archived signals and native replay."""
    from app.server.visual import scene_payload
    from bobsim.visualization.from_results import convert

    root = app.ROOT
    workflow = "mbd-maneuver"
    config = yaml.safe_load((root / "bobsim/analyses/maneuver/maneuver_config.yml").read_text())
    config.update(maneuver="step", amplitude_deg=5., start_time_s=.05, stop_time_s=.75,
                  speed_mps=8., sample_period_s=.01)
    app.save_raw_config(workflow, yaml.safe_dump(config))
    inputs = app.capture_workflow_inputs(workflow)
    job = "native-smoke"
    env = dict(os.environ, BOBSIM_JOB_ID=job, BOBSIM_WORKFLOW_ID=workflow)
    subprocess.run([sys.executable, "--run-module", "app.server.python_simulations", workflow],
                   env=env, cwd=root, check=True, timeout=240)
    saved = app.save_active_results(workflow, input_snapshot=inputs, job_id=job)["saved"]
    files = {item["label"]: root / item["path"] for item in saved["files"]}
    assert files["Report"].read_bytes().startswith(b"%PDF") and files["Metrics"].stat().st_size
    archived = root / saved["vehicle_snapshot"]
    assert yaml.safe_load(archived.read_text()) == vehicle
    run, = saved["analysis"]["runs"]
    signals = root / "smoke-signals.csv"
    with ZipFile(files["Signal Archive"]) as archive:
        signals.write_bytes(archive.read(run["signals_file"]))
        overrides = dict(line.split("=", 1) for line in archive.read(run["overrides_file"]).decode().splitlines())
    assert np.isclose(float(overrides["pVehicle.chassis.frame.baseMass.m"]), vehicle["sprung_mass"]["mass_kg"])
    frame = pd.read_csv(signals)
    assert len(frame) >= 75 and .75 - 1e-6 <= frame.time.iloc[-1] <= .76 + 1e-6
    assert np.isclose(frame.velX.iloc[0], 8., atol=.001)
    assert frame.accY.abs().max() > .1 and frame.yawVel.abs().max() > .01
    loads = frame[["Fz_" + side for side in ("FL", "FR", "RL", "RR")]]
    assert np.isfinite(loads.to_numpy()).all() and (loads.tail(10) > 0).all().all()
    data, template, _ = convert(signals, root / "scene.npz", root / "scene.yml", vehicle_yaml=archived)
    scene = scene_payload(template, data)
    assert scene.buffer and scene.header["grip"] and scene.header["frames"] > 1
    return dict(success=True, engine="BobLib", samples=len(frame), final_speed_mps=float(frame.velX.iloc[-1]))


def main() -> None:
    """## Bundled Simulation Check

    Run a short edited-vehicle simulation in the release check's temporary home.
    """
    if not getattr(sys, "frozen", False) or os.environ.get("BOBSIM_BUNDLE_SMOKE") != "1":
        raise RuntimeError("This check requires a bundled app and an isolated smoke-test home.")
    root = app.ROOT
    assert root != runtime.PACKAGE_ROOT
    assert len(ggv_physics_sha256(runtime.PACKAGE_ROOT)) == 64
    vehicle = yaml.safe_load((root / "vehicle.yml").read_text())
    vehicle["vehicle"]["name"] = "Bundle smoke vehicle"
    vehicle["sprung_mass"]["mass_kg"] += 20
    for key, table in vehicle["aero"].items():
        if "_table_" in key:
            vehicle["aero"][key] = np.zeros_like(table).tolist()
    app.save_raw_config("vehicle", yaml.safe_dump(vehicle))
    if os.getenv("BOBSIM_NATIVE_SMOKE") == "1":
        result = _native(vehicle)
        (root / "bundle-smoke-passed.json").write_text(json.dumps(result), encoding="utf-8")
        print("Bundled BobLib maneuver, report, signals, and replay checks passed.", flush=True)
        return
    workflow = "racing-line"
    inputs = app.capture_workflow_inputs(workflow)
    subprocess.run([sys.executable, "--run-module", "app.server.python_simulations", workflow],
                   cwd=root, check=True, timeout=180)
    saved = app.save_active_results(workflow, input_snapshot=inputs)["saved"]
    files = {item["label"]: root / item["path"] for item in saved["files"]}
    assert files["Report"].read_bytes().startswith(b"%PDF")
    frame = pd.read_csv(files["Signals"])
    assert len(frame) > 100 and np.isfinite(frame.select_dtypes("number")).all().all()
    assert yaml.safe_load((root / saved["vehicle_snapshot"]).read_text()) == vehicle
    assert json.loads(files["Racing line"].read_text())
    summary = dict(workflow=workflow, samples=len(frame))
    (root / "bundle-smoke-passed.json").write_text(json.dumps(summary), encoding="utf-8")
    print("Bundled racing line, report, signals and vehicle archive checks passed.", flush=True)


if __name__ == "__main__":
    main()
