"""Physical limits and equilibrium checks for the MBD-derived LLTD curve."""
import numpy as np
import pytest

from simulations.response.mbd.four_post.load_transfer import cornering_equilibrium


def solve(*, heights=(0, 0), mass=(0, 0), mh=(0, 0), stiffness=(12000, 18000), track=(1.2, 1.4)):
    phi = np.array([-.01, -.005, 0, .005, .01])
    response = np.broadcast_to(np.array(heights)[:, None], (2, len(phi))).copy()
    return cornering_equilibrium(phi, np.array(stiffness)[:, None] * phi, response,
                                 track, 250, [0, 0, .3], .45, mass, mh)


def test_no_geometric_or_unsprung_transfer_reduces_to_nominal_with_unequal_tracks():
    result = solve()
    expected = (12000 / 1.2) / (12000 / 1.2 + 18000 / 1.4)
    np.testing.assert_allclose(result['lltd_cornering_equilibrium_vs_roll'], expected)
    assert np.isfinite(result['lltd_cornering_equilibrium_vs_roll'][2])
    assert result['lltd_equilibrium_ay_mps2'][2] == 0
    np.testing.assert_allclose(result['lltd_equilibrium_moment_residual_nm'], 0, atol=1e-12)


def test_geometry_changes_distribution_and_preserves_signed_moment_balance():
    result = solve(heights=(.08, -.02), mass=(12, 16), mh=(2.4, 3.2))
    phi = .005
    ay = (30000 * phi - 250 * 9.80665 * .3 * np.sin(phi)) / (250 * (.3 * np.cos(phi) - (.45*.08-.55*.02)))
    front = (12000*phi + .45*250*ay*.08 + 2.4*ay) / 1.2
    rear = (18000*phi - .55*250*ay*.02 + 3.2*ay) / 1.4
    assert result['lltd_equilibrium_ay_mps2'][3] == pytest.approx(ay)
    assert result['lltd_cornering_equilibrium_vs_roll'][3] == pytest.approx(front / (front+rear))
    np.testing.assert_allclose(result['lltd_equilibrium_moment_residual_nm'], 0, atol=1e-12)
    np.testing.assert_allclose(result['lltd_cornering_equilibrium_vs_roll'],
                               result['lltd_cornering_equilibrium_vs_roll'][::-1])
    assert np.max(np.abs(np.diff(result['lltd_cornering_equilibrium_vs_roll']))) < .001


def test_unsprung_mass_changes_total_transfer_distribution():
    baseline = solve(mass=(10, 10), mh=(2, 2))
    heavier = solve(mass=(20, 10), mh=(4, 2))
    assert np.all(heavier['lltd_cornering_equilibrium_vs_roll'] > baseline['lltd_cornering_equilibrium_vs_roll'])


def test_unstable_singular_or_unloaded_equilibria_stay_missing():
    assert np.isnan(solve(stiffness=(10, 10))['lltd_cornering_equilibrium_vs_roll']).all()
    assert np.isnan(solve(heights=(.4, .4))['lltd_cornering_equilibrium_vs_roll']).all()
    result = solve(stiffness=(1e7, 1e7))
    assert np.isnan(result['lltd_cornering_equilibrium_vs_roll']).all()
    with pytest.raises(ValueError, match='physical'):
        solve(track=(0, 1.4))
