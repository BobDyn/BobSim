"""Meaningful families for recorded result views; independent of layout/rendering."""
from __future__ import annotations

VIEWS: dict[str, dict[str, tuple[str, str, tuple[str, ...]]]] = {
    'four-post': {},
    'transient': {
        'step_response': ('Step response', 'Vehicle response to the recorded steering step.', ('time',)),
        'sine_five_period': ('Frequency response', 'Vehicle response to the recorded sinusoidal input.', ('time',)),
        'freq_response_gain': ('Frequency response', 'Response amplitude per input amplitude versus frequency.',
                               ('frequency',)),
        'freq_response_phase': ('Frequency response', 'Response phase relative to the input versus frequency.',
                                ('frequency',)),
    },
}
for quantity in ('camber', 'toe', 'caster', 'kpi', 'trail', 'scrub'):
    for sweep in ('heave', 'roll'):
        VIEWS['four-post'][f'{quantity}_{sweep}'] = (
            'Kinematics', f'Recorded {quantity} response at each wheel through the {sweep} sweep.', (sweep,))
for name, group, meaning, dimension in [
    ('motion_ratio', 'Motion ratios', 'Spring actuation through the heave sweep.', 'heave'),
    ('stabar_motion_ratio', 'Motion ratios', 'Anti-roll-bar actuation through the roll sweep.', 'roll'),
    ('lltd_roll', 'Load transfer', 'Front load-transfer distribution and elastic roll-stiffness distribution. '
     'Rig and cornering-equilibrium procedures retain their archived definitions.', 'roll'),
    ('jacking_heave', 'Force response', 'Geometric response to imposed braking and traction forces.', 'heave'),
    ('jacking_roll', 'Force response', 'Geometric response to imposed lateral forces through roll.', 'roll'),
    ('fbrc_roll', 'Force response', 'Force-based equivalent roll-center height at loaded contact points.', 'roll'),
    ('geometric_rc_height_roll', 'Kinematics', 'Geometric roll-center height through roll.', 'roll'),
    ('geometric_rc_lateral_roll', 'Kinematics', 'Geometric roll-center lateral position through roll.', 'roll'),
    ('jacking_ratio_roll', 'Force response', 'Jacking response relative to imposed lateral force.', 'roll'),
    ('moment_ratio_roll', 'Force response', 'Moment response relative to imposed lateral force.', 'roll'),
    ('geometric_anti_roll', 'Force response', 'Recorded geometric anti-roll proxy through roll.', 'roll'),
]:
    VIEWS['four-post'][name] = (group, meaning, (dimension,))
for workflow in ('ramp-steer', 'steady-state'):
    VIEWS[workflow] = {
        'raw_steering': ('Cornering response', 'Recorded steering response during the procedure.', ('time',)),
        'raw_vehicle_states': ('Cornering response', 'Recorded vehicle response during the procedure.', ('time',)),
        'raw_steering_effort': ('Steering effort', 'Recorded steering-wheel torque during the procedure.', ('time',)),
        'raw_control_effort': ('Control effort', 'Recorded control effort during the procedure.', ('time',)),
    }
LAP: dict[str, tuple[str, str, tuple[str, ...]]] = {
    'lap_speed': ('Lap performance', 'QSS and transient speed profiles at their recorded path station.',
                  ('path_station',)),
    'recorded_path': ('Track geometry', 'Recorded track coordinates; equal X/Y distance scale.', ('track_x',)),
    'line_curvature': ('Track geometry', 'Path curvature versus recorded station.', ('path_station',)),
    'lateral_tracking': ('Path tracking', 'Lateral tracking error versus recorded station.', ('path_station',)),
    'heading_tracking': ('Path tracking', 'Heading tracking error versus recorded station.', ('path_station',)),
}
for axis, label in (('ax', 'Longitudinal'), ('ay', 'Lateral')):
    for model, frame in (('qss', 'path'), ('transient', 'body')):
        LAP[f'{model}_{axis}_mps2'] = ('Acceleration', f'{label} acceleration in {frame} axes. '
                                     'Comparing different frames requires an explicit conversion.', ('path_station',))
for workflow in ('lap-qss', 'lap-transient', 'racing-line'):
    VIEWS[workflow] = LAP


def describe(workflow: str, name: str) -> tuple[str, str, tuple[str, ...]]:
    """Return view family, physical description and independent coordinates."""
    if workflow == 'ggv':
        if name == 'ggv_envelope':
            return ('Acceleration envelope', 'Combined longitudinal/lateral acceleration boundaries across speed. '
                    'Surface faces interpolate recorded samples; they are not additional solved states.',
                    ('lateral_acceleration', 'speed'))
        if name == 'ggv_capability':
            return ('Acceleration envelope', 'Sampled acceleration, braking and lateral limits versus speed. '
                    'Longitudinal extrema may occur with nonzero lateral acceleration.', ('speed',))
        if name.startswith('ggv_v'):
            return ('Acceleration envelope', 'Combined acceleration/braking boundary at the recorded speed.',
                    ('lateral_acceleration',))
    if workflow == 'ymd' and name.startswith('ymd_v'):
        return ('Yaw balance', 'Yaw moment versus lateral acceleration across steering and sideslip. '
                'Zero yaw moment identifies yaw balance; off-trim points retain the sweep constraints.',
                ('steering', 'sideslip'))
    return VIEWS.get(workflow, {}).get(name, ('Other outputs',
        'Recorded output with the axes and transformations defined by its archived procedure.', ('abscissa',)))
