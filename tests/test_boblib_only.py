"""Guard the vehicle solver boundary, migration of inputs and calibration sweeps."""

import json
from pathlib import Path

import pytest
import yaml

from bobsim.studies import config_io
from bobsim.vehicle.vehicle_io import repo_root
from bobsim.optimization.envelope._pipeline import sensitivity
from bobsim.analyses.envelope import compiled_case, lite_setup


def test_only_boblib_supplies_vehicle_models():
    root = repo_root()
    for name in ("kinpy", "dynpy"):
        assert not list((root / "external" / name).rglob("*.py"))


def test_lap_has_no_legacy_model_or_power_controls():
    from app.server.registry import BASE_CONFIG_SPECS

    paths = {field.path for field in BASE_CONFIG_SPECS["lap-qss"].fields}
    assert ("event", "drive_power_limit_w") not in paths
    assert ("model_dof",) not in paths


@pytest.mark.parametrize("name", ["lap_time_eval_config.yml", "maneuver_config.yml"])
def test_old_active_inputs_never_become_boblib_commands(tmp_path, name):
    old = tmp_path / config_io.ACTIVE_CONFIG_ROOT / name
    old.parent.mkdir(parents=True)
    old.write_text("model_dof: 6\namplitude_deg: 8\n")
    seed = tmp_path / name
    seed.write_text("amplitude_deg: 30\n")
    assert config_io.resolve(seed, root=tmp_path) == seed
    new = config_io.active_config_path(seed, root=tmp_path)
    new.parent.mkdir(parents=True, exist_ok=True)
    new.write_text("amplitude_deg: 35\n")
    assert config_io.resolve(seed, root=tmp_path) == new
    assert old.read_text() == "model_dof: 6\namplitude_deg: 8\n"


def _config(tmp_path: Path) -> Path:
    path = tmp_path / "config.yml"
    data = yaml.safe_load(sensitivity.ENVELOPE_CONFIG.read_text())
    data["vehicle_template"] = (repo_root() / "vehicle.yml").as_posix()
    data["variables"] = [dict(path="sprung_mass.mass_kg", values=[161.0])]
    path.write_text(yaml.safe_dump(data))
    return path


def test_sweep_rejects_inactive_calibration_before_solving(tmp_path, monkeypatch):
    monkeypatch.setattr(lite_setup, "inputs", lambda data: {"fixed": 12})
    with pytest.raises(ValueError, match="no effect"):
        sensitivity.build_envelope_variants(_config(tmp_path))


@pytest.mark.parametrize("mismatch", [False, True])
def test_sweep_uses_a_single_calibration_per_vehicle(tmp_path, monkeypatch, mismatch):
    calls = []

    def solve(kind, config, vehicle):
        mass = vehicle["sprung_mass"]["mass_kg"]
        calls.append((kind, mass))
        assert config["engine"] == compiled_case.ENGINE
        source = tmp_path / f"{kind}.csv"
        source.write_text("ay_mps2,ax_accel_mps2,ax_brake_mps2\n9,4,-5\n" if kind == "ggv"
                          else "yaw_moment_Nm\n100\n-300\n")
        identity = str(mass)
        return source, {"archive_sha256": kind if mismatch else identity}, identity

    monkeypatch.setattr(compiled_case, "solve_calibration", solve)
    config = _config(tmp_path)
    if mismatch:
        with pytest.raises(ValueError, match="different vehicle calibrations"):
            sensitivity.run_envelope_sensitivities(config, tmp_path)
        return
    rows = sensitivity.run_envelope_sensitivities(config, tmp_path)
    assert [kind for kind, _ in calls] == ["ggv", "ymd", "ggv", "ymd"]
    assert calls[0][1] == calls[1][1] != calls[2][1] == calls[3][1]
    assert rows.iloc[1].yaw_min_nm == -300
    receipt = json.loads((tmp_path / "variant_0001/sources.json").read_text())
    assert receipt["ymd"]["setup"] == receipt["ggv"]["setup"] == "161.0"
