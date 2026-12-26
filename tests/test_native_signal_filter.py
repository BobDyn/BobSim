"""Native studies retain their analysis and replay data without whole-model CSVs."""
import re

from bobsim.analyses.response.mbd._modelica_runner import ModelicaRunner
from bobsim.visualization.from_results import frame_paths


def _filter(tmp_path, simulation, signals):
    (tmp_path / "Native").touch()
    (tmp_path / "Native_init.xml").write_text("<init />")
    runner = ModelicaRunner(tmp_path, "Native", simulation)
    command = runner._build_command(tmp_path / "overrides.txt", tmp_path / "result.csv", signals=signals)
    return re.compile(next(arg.split("=", 1)[1] for arg in command if arg.startswith("-variableFilter=")))


def test_default_capture_keeps_required_signals_and_replay(tmp_path):
    pattern = _filter(tmp_path, {"geometry_prefix": "chassis."}, ["accY", "wheel.force[1]"])
    for name in ("time", "terminationStatus", "accY", "wheel.force[1]"):
        assert pattern.fullmatch(name)
    frame = next(iter(frame_paths("chassis.").values()))
    assert pattern.fullmatch(frame + ".r_0[1]")
    assert not pattern.fullmatch("wheelXforce1")
    assert not pattern.fullmatch("pVehicle.chassis.frontAxle.actuation.springTable[64,2]")
    assert not pattern.fullmatch("unrequested.internal.acceleration")


def test_explicit_filter_adds_diagnostics_without_dropping_analysis(tmp_path):
    simulation = {"variable_filter": r"diagnostic\.value"}
    pattern = _filter(tmp_path, simulation, ["accY"])
    assert pattern.fullmatch("diagnostic.value")
    assert pattern.fullmatch("accY")
    assert simulation == {"variable_filter": r"diagnostic\.value"}


def test_whole_model_capture_remains_an_explicit_option(tmp_path):
    pattern = _filter(tmp_path, {"variable_filter": ".*"}, ["accY"])
    assert pattern.fullmatch("unrequested.internal.acceleration")
