"""Public result names and interpretation, separate from archived producer IDs."""
from __future__ import annotations

# Exact producer identifiers: no substring-based inference of physical meaning.
# (label, group, priority). Lower priority values are shown first.
METRICS: dict[str, tuple[str, str, int]] = {
    'avg_equilibrium_lltd_front_pct': ('Front load-transfer distribution', 'Load transfer', 0),
    'avg_roll_rate_distribution_front_pct': ('Front elastic roll-stiffness distribution', 'Load transfer', 1),
    'avg_lltd_front_pct': ('Rig front load-transfer distribution', 'Load transfer', 20),
    'avg_anti_dive_pct': ('Front anti-dive', 'Force response', 20),
    'avg_anti_squat_pct': ('Rear anti-squat', 'Force response', 20),
    'elastic_roll_stiffness_front_Nm_per_rad': ('Front elastic roll stiffness', 'Roll stiffness', 2),
    'elastic_roll_stiffness_rear_Nm_per_rad': ('Rear elastic roll stiffness', 'Roll stiffness', 3),
    'understeer_gradient_deg_per_g': ('Understeer gradient', 'Cornering response', 0),
    'roll_gradient_deg_per_g': ('Roll gradient', 'Cornering response', 1),
    'sideslip_gradient_deg_per_g': ('Sideslip gradient', 'Cornering response', 2),
    'handwheel_angle_gradient_deg_per_g': ('Steering-wheel angle gradient', 'Cornering response', 3),
    'peak_handwheel_torque_Nm': ('Peak steering-wheel torque', 'Steering effort', 4),
    'ay_rise_time_s': ('Lateral acceleration rise time', 'Step response', 0),
    'yaw_rise_time_s': ('Yaw velocity rise time', 'Step response', 1),
    'yaw_overshoot_pct': ('Yaw velocity overshoot', 'Step response', 2),
    'roll_overshoot_pct': ('Roll overshoot', 'Step response', 3),
    'ay_gain': ('Lateral acceleration gain', 'Frequency response', 4),
    'yaw_gain': ('Yaw velocity gain', 'Frequency response', 5),
    'ay_phase': ('Lateral acceleration phase', 'Frequency response', 6),
    'yaw_phase': ('Yaw velocity phase', 'Frequency response', 7),
    'ggv_cornering_ref_g': ('Lateral limit at reference speed', 'Acceleration envelope', 0),
    'ggv_accel_ref_g': ('Acceleration limit at reference speed', 'Acceleration envelope', 1),
    'ggv_braking_ref_g': ('Braking magnitude at reference speed', 'Acceleration envelope', 2),
    'reference_speed_mps': ('Reference speed', 'Operating conditions', 3),
    'sampled_ax_accel_mps2': ('Sampled acceleration limit', 'Acceleration envelope', 0),
    'sampled_ax_brake_mps2': ('Sampled braking limit (signed)', 'Acceleration envelope', 1),
    'sampled_ay_min_mps2': ('Minimum sampled lateral acceleration', 'Acceleration envelope', 2),
    'sampled_ay_max_mps2': ('Maximum sampled lateral acceleration', 'Acceleration envelope', 3),
    'sampled_yaw_moment_min': ('Minimum sampled yaw moment', 'Yaw balance', 0),
    'sampled_yaw_moment_max': ('Maximum sampled yaw moment', 'Yaw balance', 1),
    'sampled_lateral_acceleration_min': ('Minimum sampled lateral acceleration', 'Yaw balance', 2),
    'sampled_lateral_acceleration_max': ('Maximum sampled lateral acceleration', 'Yaw balance', 3),
    'max_positive_yaw_moment_nm': ('Maximum positive yaw moment', 'Yaw balance', 0),
    'max_negative_yaw_moment_nm': ('Maximum negative yaw moment', 'Yaw balance', 1),
    'trim_peak_lateral_accel_abs_g': ('Peak zero-yaw-moment lateral acceleration', 'Yaw balance', 2),
    'trim_steer_gradient_deg_per_g': ('Trim steering gradient', 'Yaw balance', 3),
    'optimized_qss_lap_time_s': ('QSS lap-time estimate', 'Lap performance', 0),
    'transient_lap_time_s': ('Transient lap time', 'Lap performance', 1),
    'transient_lap_delta_s': ('Transient minus QSS lap time', 'Lap performance', 2),
    'qss_max_speed_mps': ('QSS maximum speed', 'Lap performance', 3),
    'transient_max_abs_lateral_error_m': ('Maximum lateral tracking error', 'Path tracking', 4),
    'transient_max_abs_heading_error_rad': ('Maximum heading tracking error', 'Path tracking', 5),
    'length_m': ('Line length', 'Track geometry', 0),
    'vehicle_width_m': ('Vehicle width', 'Track geometry', 1),
    'clearance_m': ('Specified clearance', 'Track geometry', 2),
    'gate_count': ('Discretization gates', 'Track geometry', 3),
}
for axle in ('front', 'rear'):
    for component, title in [('spring', 'spring'), ('arb', 'anti-roll-bar')]:
        METRICS[f'{component}_roll_stiffness_{axle}_Nm_per_rad'] = (
            f'{axle.capitalize()} {title} roll stiffness', 'Roll stiffness', 20)
    METRICS[f'avg_motion_ratio_{axle}'] = (f'{axle.capitalize()} spring motion ratio', 'Motion ratios', 20)
    METRICS[f'avg_stabar_motion_ratio_{axle}'] = (
        f'{axle.capitalize()} anti-roll-bar motion ratio', 'Motion ratios', 20)
    METRICS[f'avg_anti_roll_{axle}_pct'] = (f'{axle.capitalize()} geometric anti-roll', 'Force response', 20)
    METRICS[f'avg_fbrc_equivalent_height_{axle}_m'] = (
        f'{axle.capitalize()} force-based equivalent roll-center height', 'Force response', 20)
for name, title in [('camber', 'Camber'), ('toe', 'Toe'), ('caster', 'Caster'), ('kpi', 'KPI'),
                    ('trail', 'Trail'), ('scrub', 'Scrub')]:
    for motion, unit in [('heave', 'm'), ('roll', 'rad')]:
        numerator = 'm' if name in {'trail', 'scrub'} else 'rad'
        METRICS[f'{name}_gain_{motion}_{numerator}_per_{unit}'] = (
            f'Front-left {title.lower()} / {motion} gradient', 'Kinematics', 20)

# Authoritative public meanings and expected units for promoted quantities.
# The original producer description and procedure remain on each observation.
DEFINITIONS = {
    'avg_equilibrium_lltd_front_pct': ('%', 'Mean front share of total lateral tire load transfer '
                                     'along the derived cornering-equilibrium rig curve.'),
    'avg_roll_rate_distribution_front_pct': ('%', 'Mean front elastic roll stiffness divided by '
                                            'front plus rear elastic roll stiffness.'),
    'avg_lltd_front_pct': ('%', 'Mean front share of tire load transfer under the imposed rig roll and force '
                           'settings; not automatically a cornering-equilibrium result.'),
    'avg_anti_dive_pct': ('%', 'Mean front geometric anti-dive under the recorded braking load distribution.'),
    'avg_anti_squat_pct': ('%', 'Mean rear geometric anti-squat under the recorded traction load distribution.'),
    'understeer_gradient_deg_per_g': ('deg/g', 'Reference steer-angle gradient minus Ackermann '
                                    'steer-angle gradient versus lateral acceleration over the recorded fit range.'),
    'roll_gradient_deg_per_g': ('deg/g', 'Roll-angle change per lateral-acceleration change over the fit range.'),
    'sideslip_gradient_deg_per_g': ('deg/g', 'Sideslip-angle change per lateral-acceleration change '
                                  'over the fit range.'),
    'handwheel_angle_gradient_deg_per_g': ('deg/g', 'Steering-wheel angle change per lateral-acceleration change '
                                         'over the fit range; distinct from roadwheel steer angle.'),
    'peak_handwheel_torque_Nm': ('N·m', 'Peak steering-wheel torque reported over the recorded procedure.'),
    'ay_rise_time_s': ('s', 'Lateral acceleration response rise time, using the recorded input onset, '
                          'response threshold and final-value window.'),
    'yaw_rise_time_s': ('s', 'Yaw velocity response rise time, using the recorded input onset, '
                           'response threshold and final-value window.'),
    'yaw_overshoot_pct': ('%', 'Yaw velocity overshoot relative to the producer final-response reference.'),
    'roll_overshoot_pct': ('%', 'Roll overshoot relative to the producer final-response reference.'),
    'ay_gain': ('m/s²/rad', 'Fitted lateral acceleration amplitude divided by steering-wheel angle amplitude.'),
    'yaw_gain': ('1/s', 'Fitted yaw velocity amplitude divided by steering-wheel angle amplitude.'),
    'ay_phase': ('deg', 'Lateral acceleration phase relative to the sinusoidal steering-wheel input.'),
    'yaw_phase': ('deg', 'Yaw velocity phase relative to the sinusoidal steering-wheel input.'),
    'reference_speed_mps': ('m/s', 'Speed at which the envelope producer evaluates reference capabilities.'),
    'ggv_cornering_ref_g': ('g', 'Lateral capability evaluated by the producer at the reference speed; '
                           'may interpolate between solved speed slices.'),
    'ggv_accel_ref_g': ('g', 'Acceleration capability evaluated by the producer at the reference speed; '
                       'may interpolate between solved speed slices.'),
    'ggv_braking_ref_g': ('g', 'Braking magnitude evaluated by the producer at the reference speed; '
                         'may interpolate between solved speed slices.'),
    'sampled_ax_accel_mps2': ('m/s²', 'Maximum feasible sampled longitudinal acceleration at this speed, '
                             'including combined cornering points.'),
    'sampled_ax_brake_mps2': ('m/s²', 'Minimum feasible sampled longitudinal acceleration at this speed, '
                             'including combined cornering points; braking is retained with its signed value.'),
    'sampled_ay_min_mps2': ('m/s²', 'Minimum lateral acceleration among feasible recorded boundary samples.'),
    'sampled_ay_max_mps2': ('m/s²', 'Maximum lateral acceleration among feasible recorded boundary samples.'),
    'sampled_yaw_moment_min': ('N·m', 'Minimum yaw moment among accepted operating points at this speed.'),
    'sampled_yaw_moment_max': ('N·m', 'Maximum yaw moment among accepted operating points at this speed.'),
    'sampled_lateral_acceleration_min': ('m/s²', 'Minimum lateral acceleration among accepted operating points.'),
    'sampled_lateral_acceleration_max': ('m/s²', 'Maximum lateral acceleration among accepted operating points.'),
    'max_positive_yaw_moment_nm': ('N·m', 'Maximum positive yaw moment reported over the constrained sweep.'),
    'max_negative_yaw_moment_nm': ('N·m', 'Most negative yaw moment reported over the constrained sweep.'),
    'trim_peak_lateral_accel_abs_g': ('g', 'Largest absolute lateral acceleration on the zero-yaw-moment trim curve.'),
    'trim_steer_gradient_deg_per_g': ('deg/g', 'Steering-angle gradient along the producer '
                                    'zero-yaw-moment trim curve.'),
    'optimized_qss_lap_time_s': ('s', 'Estimated lap time on the selected line using the recorded acceleration map.'),
    'transient_lap_time_s': ('s', 'Reported transient lap time; interpret together with lap completion '
                           'and tracking error.'),
    'transient_lap_delta_s': ('s', 'Transient lap time minus QSS lap-time estimate for the corresponding reference.'),
    'qss_max_speed_mps': ('m/s', 'Maximum speed along the QSS lap-speed profile.'),
    'transient_max_abs_lateral_error_m': ('m', 'Maximum absolute lateral path-tracking error '
                                        'before completion or run end.'),
    'transient_max_abs_heading_error_rad': ('rad', 'Maximum absolute heading-tracking error '
                                          'before completion or run end.'),
    'length_m': ('m', 'Length of the constructed racing line.'),
    'vehicle_width_m': ('m', 'Vehicle width used to constrain the racing-line corridor.'),
    'clearance_m': ('m', 'Specified clearance used to construct the racing-line corridor; '
                   'not measured minimum clearance.'),
    'gate_count': ('count', 'Number of discretization gates used for racing-line construction.'),
}
for axle in ('front', 'rear'):
    DEFINITIONS[f'avg_anti_roll_{axle}_pct'] = (
        '%', f'Mean {axle} geometric anti-roll response under the recorded rig lateral-force loading.')
    DEFINITIONS[f'avg_fbrc_equivalent_height_{axle}_m'] = (
        'm', f'Mean {axle} force-based equivalent roll-center height over accepted loaded contact points.')
    for component in ('spring', 'arb', 'elastic'):
        DEFINITIONS[f'{component}_roll_stiffness_{axle}_Nm_per_rad'] = (
            'N·m/rad', f'{axle.capitalize()} {component} roll stiffness derived from the recorded rig response.')
    for component in ('', 'stabar_'):
        DEFINITIONS[f'avg_{component}motion_ratio_{axle}'] = (
            'ratio', f'Mean {axle} {"anti-roll-bar" if component else "spring"} motion ratio; '
            'numerator, denominator and averaging range follow the recorded rig procedure.')
for name in ('camber', 'toe', 'caster', 'kpi', 'trail', 'scrub'):
    for motion, denominator in [('heave', 'm'), ('roll', 'rad')]:
        numerator = 'm' if name in {'trail', 'scrub'} else 'rad'
        DEFINITIONS[f'{name}_gain_{motion}_{numerator}_per_{denominator}'] = (
            f'{numerator}/{denominator}', f'Front-left {name} gradient versus rig {motion}, '
            'using the recorded fitting range and producer sign convention.')


def registered(name: str, units: str) -> tuple[str, str] | None:
    """Resolve a public definition only when native units match (no value conversion)."""
    spec = DEFINITIONS.get(name)
    def normalize(value):
        return value.replace('^2', '²').replace('*', '·').replace(' ', '')
    return spec if spec and normalize(units) == normalize(spec[0]) else None


def presentation(name: str, description: str, group: str = '') -> dict:
    """Return display metadata; unknown producer values remain supplementary."""
    if name in METRICS:
        label, family, priority = METRICS[name]
        return dict(label=label, group=family, priority=priority, primary=True)
    return dict(label=name.replace('_', ' ').capitalize(), group=group or 'Additional results',
                priority=100, primary=False)


PROCEDURES = {
    'racing-line': (
        'Racing line', 'Geometric path subject to vehicle width and clearance. '
        'This construction alone does not establish tire-limited speed or lap time.',
        'Surveyed track boundaries and measured vehicle path.',
        ['Track coordinates', 'Vehicle width and clearance', 'Path discretization']),
    'lap-qss': (
        'QSS lap', 'Lap-time estimate from the recorded line and acceleration envelope. '
        'Useful for matched configuration comparisons; absolute time depends on grip and path assumptions.',
        'Distance-aligned speed, longitudinal/lateral acceleration and sector times.',
        ['Track and driven line', 'Envelope calibration and speed range', 'Tires and road conditions',
         'Power and braking limits']),
    'lap-transient': (
        'Transient lap', 'Vehicle response while tracking a QSS reference. Tracking error and completion '
        'must accompany lap time; agreement with the QSS reference is not measured validation.',
        'Distance-aligned speed, acceleration, steering and path error.',
        ['Track and driven line', 'Driver/controller inputs', 'Tires and road conditions', 'Initial state']),
    'four-post': (
        'Suspension rig',
        'Kinematics and load transfer under the recorded rig constraints. '
        'Elastic roll distribution and cornering-equilibrium load transfer are separate quantities.',
        'Rig wheel travel, alignment, spring/bar displacement and contact loads.',
        ['Ride height and wheel travel', 'Applied forces and fixture constraints', 'Spring and tire compliance']),
    'ramp-steer': (
        'Ramp steer', 'Response along the imposed steering ramp; gradients depend on speed and fitting interval.',
        'Steering-wheel angle, yaw velocity, lateral acceleration, sideslip and roll.',
        ['Speed and ramp rate', 'Steering ratio', 'Fit interval', 'Sensor frame and reference point']),
    'steady-state': (
        'Settled cornering', 'Cornering responses subject to the recorded settling and acceptance criteria.',
        'Settled steering angle, lateral acceleration, yaw velocity and roll.',
        ['Speed and lateral acceleration', 'Settling criteria', 'Sensor frame and reference point']),
    'transient': (
        'Transient response', 'Step and sinusoidal responses depend on input amplitude, speed and analysis window.',
        'Time-aligned steering input and acceleration/yaw/roll responses.',
        ['Speed and input amplitude', 'Input onset and sample timing', 'Initial state', 'Analysis window']),
    'ggv': (
        'Acceleration envelope',
        'Combined acceleration and braking capability versus speed. Sampled limits include combined cornering; '
        'they are not automatically straight-line limits. The surface interpolates solved samples.',
        'Speed-binned longitudinal and lateral acceleration under comparable tire and road conditions.',
        ['Vehicle mass and setup', 'Tires, temperature and road grip', 'Acceleration frame and gravity treatment',
         'Speed and combined-slip conditions']),
    'ymd': (
        'Yaw balance',
        'Yaw moment across steering and sideslip at each speed. Zero moment identifies yaw balance; '
        'off-trim points are constrained operating points, not sustained free-vehicle trajectories.',
        'Steady cornering trim and controlled yaw response; moment requires known inertia and moment balance.',
        ['Speed, steering and sideslip', 'Moment reference point and sign', 'Tire loads and grip',
         'Constraints held during the sweep']),
}


def method(workflow: str, model: dict) -> dict:
    """Describe the recorded model without inferring validation from solver success."""
    procedure = {'reduced-ramp-steer': 'ramp-steer', 'reduced-step-steer': 'transient',
                 'mbd-step-steer': 'transient'}.get(workflow, workflow)
    title, meaning, observable, conditions = PROCEDURES.get(procedure, (
        'Recorded study', 'Results apply to the archived vehicle, procedure and operating conditions.',
        'Matching measured channels under the same test procedure.',
        ['Vehicle configuration', 'Test procedure and operating conditions', 'Units, frames and timing']))
    model_text = ' '.join(str(model.get(k, '')) for k in ('engine', 'method', 'fidelity'))
    qss = 'qss' in model_text.lower() or 'quasi' in model_text.lower()
    mixed = qss and 'transient' in model_text.lower()
    return dict(label=title, model=model, basis='Transient + QSS reference' if mixed else 'QSS estimate' if qss else
                'MBD model' if model.get('engine') == 'BobLib' else
                'Reduced model' if model.get('engine') == 'DynPy' else 'Model not recorded',
                interpretation=meaning,
                assumptions=('Equilibrium approximation; transient lag, input history and driver behavior '
                             'are not established by this result.' if qss and not mixed else
                             'Interpretation is limited to the recorded procedure and model calibration.'),
                correlation=dict(status='not_assessed', label='Measured correlation not recorded',
                                 observable=observable, match_conditions=conditions))
