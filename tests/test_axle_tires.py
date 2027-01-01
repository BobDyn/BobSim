from __future__ import annotations


import pytest
import yaml

from app.server.tire_eval import _tire_template_for_side
from bobsim.vehicle.vehicle_io import load_yaml, repo_root, tire_template_name, vehicle_yaml_path


@pytest.fixture(scope="module")
def mixed_vehicle(tmp_path_factory):
    root = tmp_path_factory.mktemp("axle-tires")
    data = load_yaml(vehicle_yaml_path())
    source = (repo_root() / "bobsim/vehicle/tires/16x7p5_10_12psi.tir").read_text()
    (root / "front.tir").write_text(source)
    (root / "rear.tir").write_text(source + "\nLMUY = 0.25\nLMUX = 0.25\nFZMIN = 200\nFZMAX = 800\n")
    data["paths"]["tire_templates"] = root.as_posix()
    data["front"]["tire"]["template"] = "front"
    data["rear"]["tire"]["template"] = "rear"
    # An old global value must not silently override either explicit axle fit.
    data["aero"]["tire_template"] = "missing-global"
    path = root / "vehicle.yml"
    path.write_text(yaml.safe_dump(data))
    return load_yaml(path)


def test_explicit_axle_selection_and_legacy_fallback():
    data = {
        "aero": {"tire_template": "legacy"},
        "front": {"tire": {"template": "front"}},
        "rear": {"tire": {"template": "rear"}},
    }
    for axle in ["front", "rear"]:
        assert tire_template_name(data, data[axle]) == axle
        assert _tire_template_for_side(data, axle) == axle
    data["rear"]["tire"].clear()
    assert tire_template_name(data, data["rear"]) == "legacy"
    assert _tire_template_for_side(data, "rear") == "legacy"
    data["aero"].clear()
    with pytest.raises(KeyError, match="Missing tire.template"):
        tire_template_name(data, data["rear"])


def test_axles_use_independent_fits_and_load_domains(mixed_vehicle):
    from bobsim.vehicle.mf52 import axle_tire

    front, rear = (axle_tire(mixed_vehicle, axle) for axle in ("front", "rear"))
    assert (rear.fz_min_n, rear.fz_max_n) == (200., 800.)
    assert front.fz_min_n != rear.fz_min_n
    for a, b in zip(front.forces(650., .1, .02), rear.forces(650., .1, .02)):
        assert abs(a) > abs(b)


@pytest.mark.parametrize("absolute", [True, False])
def test_compiled_calibration_reads_the_configured_tire_folder(tmp_path, absolute):
    """A private fit must win even when it shares its file name with the bundled tire."""
    from bobsim.interfaces.native.calibration import calibration_fields
    from bobsim.vehicle.mf52 import axle_tire

    vehicle = load_yaml(vehicle_yaml_path())
    folder = tmp_path / "private"
    folder.mkdir()
    name = tire_template_name(vehicle, vehicle["front"])
    assert tire_template_name(vehicle, vehicle["rear"]) == name
    bundled = (repo_root() / f"bobsim/vehicle/tires/{name}.tir").read_text()
    (folder / f"{name}.tir").write_text(bundled + "\nPDY1 = -1.9\n")
    (tmp_path / "bobsim/vehicle/tires").mkdir(parents=True)
    (tmp_path / f"bobsim/vehicle/tires/{name}.tir").write_text(bundled)

    def peak_grip(root):
        fields = calibration_fields(vehicle, "maneuver", root)
        return [next(value for key, value in fields.items()
                     if key.startswith(f"pVehicle.chassis.{axle}Axle.tire.force.") and key.endswith(".PDY1"))
                for axle in ("front", "rear")]

    assert peak_grip(repo_root()) == [axle_tire(vehicle, axle).coefficients["PDY1"] for axle in ("front", "rear")]
    vehicle["paths"]["tire_templates"] = str(folder) if absolute else "private"
    assert peak_grip(tmp_path) == [-1.9, -1.9]
