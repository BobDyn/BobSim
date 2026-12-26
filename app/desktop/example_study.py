"""Create and verify the Michigan example in its own desktop workspace."""

from __future__ import annotations

import json
import math
from pathlib import Path
import time

from app.server import app, studies


def run(root: Path) -> dict:
    """Run the real Study graph and check the archived dependencies."""
    marker = root / "Build/example.json"
    if not marker.is_file() or root != app.ROOT:
        raise ValueError("The example runner requires its packaged workspace")
    app._sync_data_services_runtime()
    app._sync_actions_runtime()
    meta = json.loads(marker.read_bytes())
    identity = meta.get("study_id")
    if identity is None:
        identity = studies.request(dict(action="create", name="Michigan 2019 · Practice EV"))["id"]
        for workflow in ("lap-qss", "ymd"):
            studies.data.simulation_workspace("create", dict(study_id=identity, workflow_id=workflow))
        meta["study_id"] = identity
        marker.write_text(json.dumps(meta, indent=2))
    vehicle = (root / "vehicle.yml").read_bytes()
    job = studies.start(identity)
    while True:
        status = studies.actions.JOBS.get(job["id"])
        if status["status"] not in {"queued", "running"}:
            break
        time.sleep(.1)
    if (root / "vehicle.yml").read_bytes() != vehicle:
        raise RuntimeError("The example did not restore the active vehicle")
    if status["status"] != "succeeded":
        raise RuntimeError(str(status.get("log", ""))[-4000:])
    batch = studies._read(identity)["batches"][-1]
    results = {}
    for case in batch["cases"]:
        result = case["result"]
        key = result["simulation"]["workflow_id"]
        files = {item["label"]: root / item["path"] for item in result["files"]}
        if key != "racing-line" and result["model"]["engine"] != "BobLib.LiteDirect":
            raise RuntimeError(f"Unexpected engine for {key}")
        if not files["Report"].read_bytes().startswith(b"%PDF"):
            raise RuntimeError(f"Missing report for {key}")
        results[key] = files
    if results["ggv"]["Raw CSV"].read_bytes() != results["lap-qss"]["GGV used"].read_bytes():
        raise RuntimeError("The lap and its archived GGV differ")
    summary = json.loads(results["lap-qss"]["Summary"].read_bytes())
    lap_time = summary["optimized_qss_lap_time_s"]
    if not summary["qss_converged"] or summary["line_mode"] != "linked" or not math.isfinite(lap_time):
        raise RuntimeError("The linked QSS example did not converge")
    return dict(study=identity, duration_s=batch["duration_s"], lap_time_s=lap_time,
                files={key: {k: str(v.relative_to(root)) for k, v in paths.items()} for key, paths in results.items()})


if __name__ == "__main__":
    print(json.dumps(run(app.ROOT), indent=2))
