"""Check that each study sets the settling hold that its VehicleSim mode reads.

VehicleSim has one hold parameter for each maneuver mode. All of them are in
the init XML, so the runner accepts an override of any of them. An override of
another mode's hold is accepted and does nothing. The steady-state study set
``steadyHoldDuration`` (the useMode 0 hold) for useMode 3 this way.
"""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BOBLIB = ROOT / "engines" / "boblib" / "BobLib"
VEHICLE_SIM_BASE = BOBLIB / "Experiments" / "Standards" / "BaseClasses" / "PartialVehicleSim.mo"
MANEUVER = BOBLIB / "Drivers" / "Internal" / "Maneuver.mo"
STUDY_CONFIGS = sorted((ROOT / "simulations").rglob("*_config.yml"))


def _require_boblib() -> None:
    if not VEHICLE_SIM_BASE.is_file() or not MANEUVER.is_file():
        pytest.skip("engines/boblib is not checked out (run make init)")


def _mode_numbers() -> dict[str, int]:
    """Map each driver mode constant name to its number."""
    text = MANEUVER.read_text(encoding="utf-8")
    pattern = r"constant\s+Integer\s+(MODE_\w+)\s*=\s*(\d+)\s*;"
    return {name: int(number) for name, number in re.findall(pattern, text)}


def _holds_by_mode() -> dict[str, set[int]]:
    """Map each mode-gated hold parameter to the modes that read it."""
    numbers = _mode_numbers()
    holds: dict[str, set[int]] = {}
    for line in VEHICLE_SIM_BASE.read_text(encoding="utf-8").splitlines():
        modes = re.findall(r"driver\.useMode\s*==\s*driver\.(MODE_\w+)", line)
        for hold in re.findall(r"\+\s*(\w+HoldDuration)\b", line):
            holds.setdefault(hold, set()).update(numbers[mode] for mode in modes)
    return holds


def _init_parameters(path: Path) -> dict:
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    simulation = config.get("simulation") or {}
    return simulation.get("init_parameters") or {}


def test_boblib_gates_each_maneuver_hold_by_mode():
    _require_boblib()
    holds = _holds_by_mode()
    numbers = _mode_numbers()
    # If BobLib renames a hold, the study check below would pass vacuously.
    assert holds.get("steadyHoldDuration") == {numbers["MODE_OPEN_LOOP_RAMP"]}
    assert holds.get("steadyStateHoldDuration") == {numbers["MODE_STEADY_STATE_AY"]}


@pytest.mark.parametrize("path", STUDY_CONFIGS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_study_sets_only_holds_its_mode_reads(path: Path):
    params = _init_parameters(path)
    if "useMode" not in params:
        pytest.skip("the study sets useMode in code, not in its config")
    _require_boblib()
    mode = int(params["useMode"])
    holds = _holds_by_mode()
    unused = sorted(
        name for name in params
        if name in holds and holds[name] and mode not in holds[name]
    )
    assert not unused, (
        f"{path.relative_to(ROOT).as_posix()} sets {unused}, which VehicleSim "
        f"does not read in useMode {mode}"
    )
