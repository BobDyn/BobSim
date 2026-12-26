"""Compatibility checks for migrating the default BobSim workspace."""

import json
from pathlib import Path

import pytest
import yaml

from app.server import studies
from bobsim.vehicle.vehicle_io import load_yaml


@pytest.mark.parametrize("saved_root", ["engines/boblib/BobLib", "engines/boblib", "external/BobLib"])
def test_old_study_uses_current_bundled_inputs_without_rewriting_archive(tmp_path, monkeypatch, saved_root):
    vehicle = {"paths": {"boblib": saved_root, "tire_templates": "common/tire_templates"}}
    car = {"id": "1", "name": "Baseline", "vehicle": vehicle, "baseline": vehicle}
    analysis = {"id": "1", "name": "Michigan",
                "config_text": "track:\n  boundary_csv: simulations/lap/tracks/endurance_michigan_2019.csv\n"}
    batch = {"vehicles": [car], "analyses": [analysis]}
    source = json.dumps({**batch, "batches": [batch]})
    path = tmp_path / "saved.json"
    path.write_text(source)
    monkeypatch.setattr(studies, "_path", lambda _: path)
    current = studies._read("saved")
    assert current["batches"] == [batch]
    assert path.read_text() == source
    for key in ("baseline", "vehicle"):
        paths = current["vehicles"][0][key]["paths"]
        assert paths["boblib"] == "external/BobLib/BobLib"
        assert paths["tire_templates"] == "bobsim/vehicle/tires"
    config = yaml.safe_load(current["analyses"][0]["config_text"])
    assert config["track"]["boundary_csv"] == "bobsim/tracks/endurance_michigan_2019.csv"


def test_custom_and_external_input_paths_survive(tmp_path: Path):
    data = {"paths": {"boblib": "/other/engines/boblib/BobLib", "tire_templates": "custom/tires"},
            "track": {"boundary_csv": "simulations/lap/tracks/club.csv"}}
    path = tmp_path / "vehicle.yml"
    path.write_text(yaml.safe_dump(data))
    assert load_yaml(path) == data
