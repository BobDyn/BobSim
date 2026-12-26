"""Synthetic adjuster sweeps with a known affine force law."""

import pytest

from bobsim.vehicle.damper_curves import resolve_damper_curve
from bobsim.vehicle.dampers.fit_table import fit_table


def measurements(settings=((0, 0), (10, 0), (0, 2))):
    rows = ["low_speed,high_speed,velocity_mps,force_n"]
    for low, high in settings:
        rate = 500 + low * 20 + high * 50
        for v in (-0.2, -0.1, 0, 0.1, 0.2):
            rows.append(f"{low},{high},{v},{v * rate}")
    return ("\n".join(rows) + "\n").encode()


def test_independent_adjusters_reach_the_standard_table():
    resolved = resolve_damper_curve(fit_table(measurements(), (2, 1), (5, 0)))
    assert resolved.force(0.1) == pytest.approx(59)
    assert resolved.force(-0.2) == pytest.approx(-120)
    assert "sha256=" in resolved.provenance["source"]


@pytest.mark.parametrize("settings, point, force", [
    ([(10, 2)], (10, 2), 80),
    ([(0, 2), (10, 2)], (5, 2), 70),
    ([(10, 0), (10, 2)], (10, 1), 75),
])
def test_single_curve_and_one_axis(settings, point, force):
    table = fit_table(measurements(settings), point, point)
    assert resolve_damper_curve(table).force(.1) == pytest.approx(force)


@pytest.mark.parametrize("data, setting", [
    (measurements(), (9, 2)),
    (measurements([(0, 1), (2, 1)]), (1, 2)),
    (measurements([(0, 1), (1, 2), (2, 3)]), (1, 1)),
    (measurements() + b"0,0,0,0\n", (0, 0)),
    (measurements() + b"0,0,0.3,100\n", (0, 0)),
    (measurements().replace(b"0.1,50.0", b"0.1,-50.0"), (0, 0)),
    (measurements(), (float("nan"), 1)),
])
def test_invalid_sweeps_are_rejected(data, setting):
    with pytest.raises(ValueError):
        fit_table(data, setting, (0, 0))
