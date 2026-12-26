"""Run native response studies, racing lines and linked QSS laps."""

from __future__ import annotations

import argparse
import json
import os

os.environ.setdefault("MPLBACKEND", "Agg")


from bobsim.studies import config_io
from bobsim.reporting.lap_report import build_lap_report
from bobsim.vehicle.vehicle_io import load_yaml, repo_root
from bobsim.analyses.lap.lap_time_eval_sim import run_lap_time_evaluation


def run(workflow_id: str) -> None:
    """## Run Python Simulation

    Run the selected workflow using the app's active configuration.

    Parameters
    ----------
    workflow_id : str
        BobLib steering response, racing line or QSS lap workflow ID.
    """
    root = repo_root()
    if workflow_id == "racing-line":
        from bobsim.analyses.racing_line.racing_line_sim import run as generate_line
        config = config_io.resolve("bobsim/analyses/racing_line/racing_line_config.yml", root=root)
        print("Generating racing line from track boundaries and vehicle width.", flush=True)
        line_result = generate_line(load_yaml(config), root)
        print(f"Racing line ready: {line_result['length_m']:.1f} m", flush=True)
        return
    if workflow_id == "mbd-maneuver":
        from bobsim.analyses.maneuver.maneuver import mbd_config
        data = load_yaml(config_io.resolve("bobsim/analyses/maneuver/maneuver_config.yml", root=root))
        from bobsim.analyses.maneuver.maneuver import validate_maneuver
        validate_maneuver(data)
        from bobsim.analyses.response.mbd.transient.transient_eval_sim import TransientEvalSim, TransientEval_SIGNALS
        from bobsim.reporting.report_engine import ReportEngine
        mbd_settings = mbd_config(data, load_yaml(
            root / "bobsim/analyses/response/mbd/transient/transient_eval_config.yml"))
        from bobsim.analyses.maneuver.native import configure
        mbd_settings = configure(mbd_settings)
        simulator = TransientEvalSim(mbd_settings)
        cases, metadata = simulator.build_cases()
        selected = [(case, meta) for case, meta in zip(cases, metadata)
                    if (meta["mode"] == "continuous_sine") == (data["maneuver"] == "sine")]
        for case, meta in selected:
            case["stopTime"] = meta["stopTime"] = data["stop_time_s"]
        raw = simulator.runner.run(signals=TransientEval_SIGNALS, mode="raw",
            cases=[pair[0] for pair in selected], execution=mbd_settings["execution"])
        result_mbd = simulator.summarize(simulator._attach_case_metadata(raw, [pair[1] for pair in selected]))
        ReportEngine(mbd_settings).build(result_mbd)
        return
    if workflow_id == "mbd-step-steer":
        from bobsim.analyses.maneuver.native import run as run_native_response
        config = config_io.resolve("bobsim/analyses/response/mbd/transient/step_steer_config.yml", root=root)
        run_native_response("mbd-step-steer", config_path=config)
        return
    if workflow_id == "lap-qss":
        config = config_io.resolve("bobsim/analyses/lap/lap_time_eval_config.yml", root=root)
        data = load_yaml(config)
        print("BobLib Lite | QSS lap", flush=True)
        if data.get("qss", {}).get("linked_ggv"):
            print("Using linked GGV. Solving the lap speed profile.", flush=True)
        summary = run_lap_time_evaluation(config, scenario="qss")
        print("Rendering lap report.", flush=True)
        output = root / str(data["output"]["directory"]).format(model_dof=summary["model_dof"] or "LiteDirect")
        vehicle = load_yaml(root / data.get("vehicle", "vehicle.yml"))
        build_lap_report(
            workflow_id, output, data, summary, vehicle_name=vehicle.get("vehicle", {}).get("name", "Vehicle")
        )
        print(json.dumps(summary, indent=2))
        if not summary["qss_converged"]:
            raise RuntimeError("QSS lap did not converge. Inspect the summary.")
        return
    raise ValueError(f"Retired or unknown simulation {workflow_id}. Use BobLib response or the LiteDirect driver.")


def main() -> None:
    """## Simulation Entrypoint

    Dispatch the workflow selected by the app's action registry.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "workflow", choices=("mbd-step-steer", "lap-qss", "racing-line", "mbd-maneuver")
    )
    run(parser.parse_args().workflow)


if __name__ == "__main__":
    main()
