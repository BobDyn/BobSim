"""Historical settings remain readable but cannot select a vehicle solver."""

from simulations.envelope.ggv import ggv_generation as ggv


def test_workflow_ignores_saved_numerical_controls():
    automatic = ggv.config_to_ggv_config({'generation': {'model_dof': 14}})
    legacy = ggv.config_to_ggv_config({'generation': {
        'model_dof': 14, 'speeds_mps': [2.], 'ay_max_g': .01, 'ay_points': 2,
        'ax_search_min_g': -.01, 'ax_search_max_g': .01, 'ax_search_points': 2,
        'max_abs_beta_rad': .01, 'max_abs_steering_rad': .01,
        'ax_binary_iterations': 1, 'enforce_tire_load_range': False,
        'trim_multistart': False, 'include_left_right': False,
    }})
    assert legacy == automatic
    assert automatic.ay_points == 161
    assert automatic.trim_multistart
