"""Metric terminology references; a reference is not a claim of standards conformance.

References
----------
SAE J670 JAN2008, Vehicle Dynamics Terminology. Section references below were
checked against the user-supplied 2008 edition. The standard is not bundled.
"""
from __future__ import annotations

STANDARD = 'SAE J670 JAN2008'

# Existing producer identifiers remain stable. These references guide a separate
# audit of each calculation's frame, input, operating conditions and fit method.
REFERENCES = {
    'ay': ('4.2.1.2.3', 'Lateral acceleration'),
    'yaw_moment_Nm': ('4.3.2.4', 'Yaw moment'),
    'understeer_gradient_rad_per_mps2': ('11.3.3.1', 'Understeer / oversteer gradient'),
    'roll_gradient_rad_per_mps2': ('11.3.2.5', 'Roll angle gradient'),
    'sideslip_gradient_rad_per_mps2': ('11.3.2.7', 'Sideslip angle gradient'),
    'handwheel_angle_gradient_rad_per_mps2': ('11.3.2.1', 'Steering-wheel angle gradient'),
    'ay_rise_time_s': ('11.4.1.1', 'Lateral acceleration rise time'),
    'sideslip_rise_time_s': ('11.4.1.2', 'Sideslip angle rise time'),
    'yaw_rise_time_s': ('11.4.1.3', 'Yaw velocity rise time'),
    'yaw_peak_response_time_s': ('11.4.1.4', 'Yaw velocity peak response time'),
    'yaw_overshoot_rad_per_s': ('11.4.2.1', 'Yaw velocity overshoot'),
    'roll_overshoot_rad': ('11.4.2.2', 'Roll angle overshoot'),
    'avg_roll_rate_distribution_front_pct': ('5.8.6', 'Roll stiffness distribution'),
    'avg_equilibrium_lltd_front_pct': ('11.1.3', 'Tire lateral load transfer distribution'),
    'avg_lltd_front_pct': ('11.1.3', 'Tire lateral load transfer distribution'),
}

# Explicit producer-specific definitions for fields whose CSV lacks metadata.
FOUR_POST = {
    'avg_equilibrium_lltd_front_pct': ('%', 'Front fraction of total lateral load transfer, averaged over '
                                     'the derived cornering-equilibrium curve of the force-linear rig'),
    'avg_lltd_front_pct': ('%', 'Front fraction of total contact-load transfer '
                          'averaged over the recorded rig roll sweep'),
    'avg_lltd_front_frac': ('fraction', 'Front fraction of total contact-load transfer '
                           'averaged over the rig roll sweep'),
    'avg_roll_rate_distribution_front_pct': ('%', 'Front fraction of front-plus-rear elastic roll stiffness, '
                                           'averaged over the rig roll sweep'),
    'avg_antiroll_geometry_lltd_delta_pct': ('percentage points', 'Mean rig contact-load-transfer distribution '
                                          'minus elastic roll-stiffness distribution'),
    'minimum_roll_pulse_contact_fz_n': ('N', 'Minimum recorded tire normal load during the rig roll pulse'),
    'roll_contact_valid_points': ('count', 'Roll-pulse samples passing the rig contact-load checks'),
    'roll_contact_rejected_points': ('count', 'Roll-pulse samples failing the rig contact-load checks'),
}


def supplement(workflow: str, name: str) -> dict:
    """Return documented native metadata without borrowing display-unit scales."""
    if workflow in {'ramp-steer', 'steady-state'}:
        if name == 'roadwheel_angle_gradient_velocity_slope_deg_per_g_per_mps':
            return dict(units='(deg/g)/(m/s)', group='trends',
                        description='Linear trend of roadwheel-angle/lateral-acceleration gradient versus velocity')
        if name.endswith(('_rad_per_mps2', '_deg_per_g')):
            variable = name.removesuffix('_rad_per_mps2').removesuffix('_deg_per_g')
            description = variable.replace('_', ' ') + ' versus lateral acceleration, using the producer analysis range'
            if 'steer_sensitivity' in variable:
                description += '; legacy identifier denotes angle/acceleration, not acceleration/angle gain'
            return dict(description=description, group='gradients')
        if name.endswith('_fit_nrmse'):
            return dict(units='normalized error', description='Normalized RMS residual of the producer '
                        + name.removesuffix('_fit_nrmse') + ' fit', group='quality')
    if workflow != 'four-post':
        return {}
    if name in FOUR_POST:
        unit, description = FOUR_POST[name]
        return dict(units=unit, description=description, group='load_transfer')
    if name.endswith('_Nm_per_rad') and '_roll_stiffness_' in name:
        return dict(units='N·m/rad', group='roll_stiffness',
                    description='Rig-derived ' + name.removesuffix('_Nm_per_rad').replace('_', ' '))
    if name.startswith(('avg_motion_ratio_', 'avg_stabar_motion_ratio_', 'static_motion_ratio_')):
        return dict(units='ratio', group='motion_ratios',
                    description='Mean recorded ' + name.removeprefix('avg_').replace('_', ' '))
    if '_gain_heave_' in name or '_gain_roll_' in name:
        return dict(group='kinematics', reference_point='front-left wheel',
                    description='Front-left ' + name.split('_gain_')[0] + ' fitted versus rig '
                    + ('heave' if '_heave_' in name else 'roll') + '; producer-native signs and fit range')
    if name.startswith('static_balance_'):
        units = ('boolean' if name.endswith('_pass') else 'count' if name.endswith('_iterations') else
                 '%' if name.endswith('_pct') else 'N')
        return dict(units=units, group='quality', description=name.replace('_', ' ').capitalize())
    if name.endswith('_share_pct'):
        return dict(units='%', group='procedure', description='Applied rig ' + name.replace('_', ' '))
    if name.startswith(('avg_anti_', 'avg_longitudinal_jacking_', 'avg_lateral_jacking_', 'avg_fbrc_')):
        units = '%' if name.endswith('_pct') else 'm' if name.endswith('_m') else 'ratio'
        return dict(units=units, group='geometry', description='Rig-sweep mean of '
                    + name.removeprefix('avg_').replace('_', ' ') + '; force-based rig definition')
    return {}


def terminology(name: str) -> dict | None:
    """Attach the related term while keeping calculation verification explicit."""
    match = REFERENCES.get(name)
    if not match:
        if 'overshoot_pct' in name:
            match = ('9.2.10', 'Percent overshoot')
        elif 'bandwidth' in name:
            match = ('9.2.11', 'Bandwidth')
        elif 'settling_time' in name:
            match = ('9.2.8', 'Settling time')
        elif 'sampled_ay_' in name or name == 'ggv_max_cornering_g':
            match = ('11.5.1.1', 'Maximum lateral acceleration')
    if not match:
        return None
    return dict(standard=STANDARD, section=match[0], term=match[1], alignment='reference_only')


def calculation(workflow: str, name: str) -> dict:
    """Describe audited producer mechanics without asserting physical validation."""
    if workflow == 'transient' and name in {
        'ay_rise_time_s', 'yaw_rise_time_s', 'sideslip_rise_time_s', 'roll_rise_time_s', 'rise_time_s',
    }:
        return dict(input='steering-wheel angle', input_threshold_fraction=0.5,
                    response_threshold_fraction=0.9, final_window_samples=20,
                    initial_state_assumption='zero', crossing='first threshold crossing',
                    implementation='TransientEvalSim._step_channel_metrics')
    return {}
