"""Quasistatic cornering balance derived from gravity-free MBD axle rig probes.

The rig supplies elastic reaction moments E(phi) and lateral-force response
heights H(phi). At nominal ride height, sprung roll balance determines ay:

    E_f + E_r = m_s * ay * (h*cos(phi) - sum(lambda_i*H_i))
                + m_s*g*h*sin(phi)

Axle transfer is (E_i + lambda_i*m_s*ay*H_i + U_i*ay)/track_i, where U_i is the
mass-height sum of the axle's moving components. These are lumped at their
neutral CGs. This is a local force-linear, fixed-ride-height reduction of the MBD
rig; it does not solve tire saturation, heave/jacking, or the full vehicle DAE.
"""
from __future__ import annotations

import numpy as np


def cornering_equilibrium(
    roll, elastic_moments, response_heights, tracks, sprung_mass, sprung_cg,
    front_share, axle_masses, axle_mass_heights, *, gravity=9.80665, min_contact=1.0,
) -> dict[str, np.ndarray]:
    """Solve lateral acceleration and transfer at each imposed roll coordinate.

    Parameters
    ----------
    roll : array_like, shape (n,)
        Increasing roll angles in radians; positive roll loads the right wheels.
    elastic_moments, response_heights : array_like, shape (2, n)
        Neutral-baseline right-minus-left load times half track (N m), and
        pulse-minus-unloaded moment divided by lateral probe force (m).
    tracks : array_like, shape (2,)
        Neutral front/rear track widths (m).
    sprung_mass : float
        Chassis and driver mass (kg).
    sprung_cg : array_like, shape (3,)
        Sprung CG in the neutral vehicle frame (m).
    front_share : float
        Front share of sprung lateral force, from zero steady yaw moment.
    axle_masses, axle_mass_heights : array_like, shape (2,)
        Moving axle mass totals (kg) and sums of mass times neutral CG height (kg m).
    gravity : float, optional
        Gravitational acceleration (m/s²).
    min_contact : float, optional
        Minimum estimated load at every corner (N).

    Returns
    -------
    dict
        LLTD, corresponding ay, axle transfer, moment residual, and validity.
        The neutral LLTD is estimated from neighboring elastic-response slopes. Singular, unstable,
        nonfinite, or unloaded equilibria remain NaN, without interpolation.
    """
    phi = np.asarray(roll, dtype=float)
    elastic, heights = np.asarray(elastic_moments, dtype=float), np.asarray(response_heights, dtype=float)
    track = np.asarray(tracks, dtype=float)
    cg = np.asarray(sprung_cg, dtype=float)
    mass = np.asarray(axle_masses, dtype=float)
    mass_height = np.asarray(axle_mass_heights, dtype=float)
    if phi.ndim != 1 or elastic.shape != (2, len(phi)) or heights.shape != elastic.shape:
        raise ValueError('Equilibrium requires two axle responses on one roll grid')
    if (track.shape != (2,) or mass.shape != (2,) or mass_height.shape != (2,) or cg.shape != (3,)
            or not np.isfinite(np.r_[track, mass, mass_height, cg, sprung_mass, front_share]).all()
            or np.any(track <= 0) or np.any(mass < 0) or np.any(mass_height < 0)
            or sprung_mass <= 0 or cg[2] <= 0 or not 0 < front_share < 1
            or (len(phi) > 1 and np.any(np.diff(phi) <= 0))):
        raise ValueError('Cornering equilibrium requires physical masses, tracks, CG, and increasing roll')
    shares = np.array([front_share, 1 - front_share])
    height = cg[2] * np.cos(phi) + cg[1] * np.sin(phi)
    gravity_moment = sprung_mass * gravity * (cg[2] * np.sin(phi) + cg[1] * (1 - np.cos(phi)))
    arm = height - shares @ heights
    valid = np.isfinite(phi) & np.isfinite(elastic).all(axis=0) & np.isfinite(heights).all(axis=0) & (arm > 1e-6)
    ay = np.divide(elastic.sum(axis=0) - gravity_moment, sprung_mass * arm,
                   out=np.full_like(phi, np.nan), where=valid)
    # Exclude branches whose acceleration opposes the requested body lean.
    valid &= (abs(phi) < 1e-10) | (ay * phi > 0)
    transfer = (elastic + (shares[:, None] * sprung_mass * heights + mass_height[:, None]) * ay) / track[:, None]
    static = .5 * gravity * (sprung_mass * shares + mass)
    valid &= np.all(static[:, None] - abs(transfer) >= min_contact, axis=0)
    total = transfer.sum(axis=0)
    fraction = np.divide(transfer[0], total, out=np.full_like(phi, np.nan), where=valid & (abs(total) > 1e-6))
    # The neutral 0/0 has a physical tangent limit; never borrow across a failed point.
    for i in np.flatnonzero(valid & (abs(phi) < 1e-10) & (abs(total) <= 1e-6)):
        if not 0 < i < len(phi) - 1 or not valid[i-1:i+2].all():
            continue
        stiffness = (elastic[:, i+1] - elastic[:, i-1]) / (phi[i+1] - phi[i-1])
        ay_slope = (sum(stiffness) - sprung_mass * gravity * cg[2]) / (sprung_mass * arm[i])
        slope = (stiffness + (shares * sprung_mass * heights[:, i] + mass_height) * ay_slope) / track
        if ay_slope > 0 and abs(sum(slope)) > 1e-6:
            fraction[i] = slope[0] / sum(slope)
    residual = track @ transfer - ((sprung_mass * height + sum(mass_height)) * ay + gravity_moment)
    valid &= np.isfinite(fraction)
    return {'lltd_cornering_equilibrium_vs_roll': np.where(valid, fraction, np.nan),
            'lltd_equilibrium_ay_mps2': np.where(valid, ay, np.nan),
            'lltd_equilibrium_front_transfer_n': np.where(valid, transfer[0], np.nan),
            'lltd_equilibrium_rear_transfer_n': np.where(valid, transfer[1], np.nan),
            'lltd_equilibrium_moment_residual_nm': np.where(valid, residual, np.nan)}


def axle_mass_properties(side: dict) -> tuple[float, float]:
    """Lump mirrored moving axle bodies at their neutral mass-record CG heights."""
    components = side.get('masses', {})
    total, first_moment = 0.0, 0.0
    for name in ('unsprung', 'upper_control_arm', 'lower_control_arm', 'tie_rod'):
        component = components.get(name, {})
        mass = float(component.get('mass_kg', 0))
        # Missing CGs are unsupported, rather than silently inventing a height.
        cg = component.get('cg_m')
        height = float(cg[2]) if isinstance(cg, (list, tuple)) and len(cg) == 3 else float('nan')
        if mass == 0:
            continue
        total += 2 * mass
        first_moment += 2 * mass * height
    return total, first_moment
