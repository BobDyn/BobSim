"""Optional end-to-end checks against a local, previously compared LiteDirect Setup."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.skipif(not os.getenv("BOBSIM_TEST_LITE_BASE"), reason="requires a trusted local driver build")
@pytest.mark.parametrize("kind,options", [
    ("ggv", ["--speeds", "15", "--ay-max", "10", "--ay-points", "31"]),
    ("ymd", ["--speeds", "15"]),
    ("lap", ["--speeds", "5", "6", "10", "13", "14", "15", "30", "35", "--directions", "8"]),
])
def test_qualified_setup_without_legacy_engines(tmp_path, kind, options):
    """Check the actual solver subprocesses, publication and deterministic reuse."""
    directory = Path(os.environ["BOBSIM_TEST_LITE_RESULTS"]).resolve()
    guard = tmp_path / "sitecustomize.py"
    guard.write_text("import sys\nsys.modules['engines.dynpy'] = sys.modules['engines.kinpy'] = None\n")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(tmp_path), os.getenv("PYTHONPATH", "")]))
    command = [sys.executable, "-m", "app.server.lite_setup", "--base", env["BOBSIM_TEST_LITE_BASE"],
               "--cache", str(directory), "--study", kind, "--out", str(directory),
               "--validation", "qualified", "--workers", "2", *options]

    def solve(extra):
        output = subprocess.run(command + extra, cwd=Path(__file__).resolve().parents[1], env=env,
                                capture_output=True, text=True, timeout=600)
        assert output.returncode == 0, (output.stderr + output.stdout)[-1800:]
        paths = [Path(line[8:]) for line in output.stdout.splitlines() if line.startswith("Output: ")]
        assert len(paths) == 1
        result = json.loads((paths[0] / "summary.json").read_bytes())
        assert result["validation"] == "qualified"
        assert result["model"] == "BobLib.LiteDirect"
        assert result["qualification"]["run"].startswith(kind + "-")
        assert result["study_s"] > 0
        return (paths[0] / (kind + ".csv")).read_bytes()

    assert solve(["--refresh"]) == solve([])


@pytest.mark.skipif(not os.getenv("BOBSIM_TEST_LITE_BASE"), reason="requires a trusted local driver build")
def test_linked_study_without_legacy_engines(tmp_path):
    """Exercise a real library batch without writing the development checkout's inputs."""
    import shutil
    from app.server.runtime import APP_SEED_RUNTIME_PATHS

    source = Path(__file__).resolve().parents[1]
    for name in APP_SEED_RUNTIME_PATHS:
        original = source / name
        if name.startswith("external/") or not original.exists():
            continue
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if original.is_dir():
            shutil.copytree(original, target)
        else:
            shutil.copyfile(original, target)
    (tmp_path / "external").mkdir()
    (tmp_path / "external/BobLib").symlink_to(source / "external/BobLib", target_is_directory=True)
    (tmp_path / "sitecustomize.py").write_text(
        "import sys\nsys.modules['engines.dynpy'] = sys.modules['engines.kinpy'] = None\n")
    env = dict(os.environ, BOBSIM_RUN_ROOT=str(tmp_path), BOBSIM_LITE_BUILDS=os.environ["BOBSIM_TEST_LITE_BASE"],
               BOBSIM_LITE_RESULTS=os.environ["BOBSIM_TEST_LITE_RESULTS"],
               PYTHONPATH=os.pathsep.join([str(tmp_path), str(source), os.getenv("PYTHONPATH", "")]))
    result = subprocess.run([sys.executable, str(Path(__file__).resolve())], cwd=tmp_path,
                            env=env, capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, (result.stdout + result.stderr)[-4000:]
    print(result.stdout)


def _linked_batch():
    import time
    from app.server import app, studies

    root = Path.cwd()
    assert root == Path(os.environ["BOBSIM_RUN_ROOT"]) and root != app.PACKAGE_ROOT
    app.ROOT = root
    app._sync_data_services_runtime()
    app._sync_actions_runtime()
    original = (root / "vehicle.yml").read_bytes()
    identity = studies.request({"action": "create", "name": "Compiled lap"})["id"]
    for workflow in ("lap-qss", "ymd"):
        studies.data.simulation_workspace("create", {"study_id": identity, "workflow_id": workflow})
    study = studies._read(identity)
    for item in study["analyses"]:
        if item["workflow_id"] != "racing-line":
            assert item["model"]["engine"] == "BobLib.LiteDirect", item["model"]
    job = studies.start(identity)
    while True:
        status = studies.actions.JOBS.get(job["id"])
        if status["status"] not in {"queued", "running"}:
            break
        time.sleep(0.1)
    batch = studies._read(identity)["batches"][-1]
    assert (root / "vehicle.yml").read_bytes() == original
    assert status["status"] == "succeeded", [c.get("error", "")[-950:] for c in batch["cases"]]
    files = {}
    for case in batch["cases"]:
        run = case["result"]
        workflow = run["simulation"]["workflow_id"]
        files[workflow] = {f["label"]: root / f["path"] for f in run["files"]}
        if workflow != "racing-line":
            assert run["model"]["engine"] == "BobLib.LiteDirect"
            assert files[workflow]["Report"].read_bytes().startswith(b"%PDF")
    from bobsim.analyses.envelope.vehicle_review.vehicle_review_sim import _summarize_ggv, _summarize_ymd
    review = _summarize_ymd(files["ymd"]["Raw CSV"], {})
    assert review["speed_center_mps"] == 15 and review["max_abs_mz_nm"] > 0
    assert _summarize_ggv(files["ggv"]["Raw CSV"], ())["speed_min_mps"] == 5
    assert files["ggv"]["Raw CSV"].read_bytes() == files["lap-qss"]["GGV used"].read_bytes()
    summary = json.loads(files["lap-qss"]["Summary"].read_bytes())
    assert summary["qss_converged"] and summary["line_mode"] == "linked"
    assert summary["engine"] == "BobLib.LiteDirect" and summary["model_dof"] is None
    from app.server import report_editor
    from bobsim.studies import study_results
    for case in batch["cases"]:
        run = case["result"]
        if run["simulation"]["workflow_id"] in ("ggv", "ymd"):
            plots, series, _ = report_editor._read_inputs(studies.data, run, None)
            assert plots["plots"] and series["series"]
            assert study_results.collect(run, studies.data._safe_repo_path)["views"]
    print(summary["optimized_qss_lap_time_s"], batch["duration_s"])
    from app.server.ymd_view import speed_slices
    assert speed_slices(files["ymd"]["Raw CSV"])["slices"][0]["speed"] == 15


if __name__ == "__main__":
    _linked_batch()
