"""Full-speed 14DOF YMD maps with independent, process-local solvers."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
import multiprocessing
import os
from pathlib import Path

from simulations.envelope.speed_grid import automatic_vehicle_speed_grid
from simulations.envelope.ymd.ymd_generation import YMDConfig, YMDSpeedSweepResult, generate_ymd


def _generate_speed(vehicle_path: str, settings: dict):
    from engines.dynpy import Vehicle
    from simulations.envelope.vehicle_yaml import load_vehicle_yaml, project_vehicle_yaml
    from simulations.envelope.ggv.ggv_generation import _actuator_margins

    projection = project_vehicle_yaml(load_vehicle_yaml(Path(vehicle_path)))
    model = Vehicle.from_yaml(vehicle_path).model(14)
    config = YMDConfig(**settings)
    # The yaw-moment solve holds speed. Reject torque/power demands the vehicle
    # cannot sustain, even if a mathematical tire equilibrium exists.
    def feasible(trim):
        return bool((_actuator_margins(projection.ggv, model, trim.state, trim.inputs,
                                       trim.output, config.speed) >= -1e-7).all())
    result = generate_ymd(projection.ymd, config, reduced_model=model, feasibility=feasible)
    diagnostics = result.diagnostics or {}
    counts = ", ".join(f"{name}: {int((values == 1).sum())}" for name, values in diagnostics.items()
                       if name in ("equilibrium_converged", "tire_state_valid", "tire_load_valid", "actuator_valid"))
    print(f"YMD {config.speed:.2f} m/s: {int(result.converged.sum())}/{result.converged.size} accepted; {counts}.",
          flush=True)
    return result


def generate_ymd_from_vehicle(vehicle_path: Path, config: YMDConfig, *, workers: int | None = None,
                              cache_directory: Path | None = None):
    """Solve every automatic speed slice; legacy speed-sweep switches do not apply."""
    import numpy as np
    from simulations.envelope.ymd import cache
    from simulations.envelope.vehicle_yaml import load_vehicle_yaml, project_vehicle_yaml

    if config.model_dof != 14:
        raise ValueError("YMD supports only 14DOF")
    path = vehicle_path.resolve().as_posix()
    projection = project_vehicle_yaml(load_vehicle_yaml(Path(path)))
    speeds = automatic_vehicle_speed_grid(projection.ggv.max_drive_speed)
    # Load-fit excursions remain visible and are tagged by per-point diagnostics.
    # The low-level generator still supports strict filtering for validation work.
    settings = [asdict(replace(config, speed=speed, verbose=False, warn_tire_load_range=False,
                              enforce_tire_load_range=False)) for speed in speeds]
    count = min(workers if workers is not None else 9, len(speeds), os.cpu_count() or 1)
    if count < 1:
        raise ValueError("YMD requires at least one worker")
    print(f"Solving full-speed YMD: {speeds[0]:.2f}–{speeds[-1]:.2f} m/s, {len(speeds)} slices, {count} workers.",
          flush=True)
    fingerprint = cache.input_digest(Path(path)) if cache_directory is not None else None
    paths = [cache.slice_path(cache_directory, fingerprint, value)
             if cache_directory is not None and fingerprint is not None else None for value in settings]
    results = [cache.load(file) if file is not None else None for file in paths]
    missing = [index for index, result in enumerate(results) if result is None]
    print(f"YMD: {len(results) - len(missing)}/{len(results)} speed slices reused.", flush=True)

    def accept(index, result):
        results[index] = result
        destination = paths[index]
        if destination is not None:
            if cache.input_digest(Path(path)) != fingerprint:
                raise ValueError("YMD inputs changed during generation; completed slice was not cached.")
            cache.save(destination, result)
        done = sum(item is not None for item in results)
        print(f"YMD progress: {done}/{len(speeds)} speed slices ready.", flush=True)

    if count == 1:
        for index in missing:
            accept(index, _generate_speed(path, settings[index]))
    elif missing:
        with ProcessPoolExecutor(max_workers=count, mp_context=multiprocessing.get_context("spawn")) as pool:
            pending = {pool.submit(_generate_speed, path, settings[index]): index for index in reversed(missing)}
            for future in as_completed(pending):
                accept(pending[future], future.result())
    if fingerprint is not None and cache.input_digest(Path(path)) != fingerprint:
        for file in paths:
            if file is not None:
                file.unlink(missing_ok=True)
        raise ValueError("Vehicle, tires or solver sources changed during YMD generation; rerun the sweep.")
    assert all(result is not None for result in results)
    return YMDSpeedSweepResult(np.asarray(speeds), results)
