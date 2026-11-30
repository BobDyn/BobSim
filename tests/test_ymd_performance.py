"""YMD reuse and cheaper evaluation preserve physical results and diagnostics."""
from dataclasses import asdict
from types import SimpleNamespace

import numpy as np
import pytest

from common.vehicle_io import repo_root
from engines.dynpy import Vehicle
from engines.dynpy.models import ModelInputs
from engines.dynpy import qss
from simulations.envelope.ymd import cache, parallel
from simulations.envelope.ymd.ymd_generation import YMDConfig, YMDResult, config_to_ymd_config


def result():
    return YMDResult(5., np.array([-1., 0., 1.]), np.array([-1., 0., 1.]),
                     np.ones((3, 3)), np.ones((3, 3)), np.eye(3, dtype=bool),
                     {'tire_load_valid': np.zeros((3, 3))})


@pytest.mark.parametrize('resolution,points', [('quick', 21), ('standard', 31), ('fine', 61), ('custom', 7)])
def test_sampling_presets_preserve_angle_range(resolution, points):
    config = config_to_ymd_config({'generation': {'resolution': resolution, 'beta_points': 7,
        'hwa_points': 7, 'beta_min_deg': -8, 'beta_max_deg': 8}})
    assert config.model_dof == 14
    assert config.beta_points == config.hwa_points == points
    assert (config.beta_min_deg, config.beta_max_deg) == (-8, 8)


def test_cache_roundtrip_keeps_rejected_points_and_load_flags(tmp_path):
    path = tmp_path / 'slice.npz'
    original = result()
    cache.save(path, original)
    loaded = cache.load(path)
    np.testing.assert_array_equal(loaded.converged, original.converged)
    np.testing.assert_array_equal(loaded.diagnostics['tire_load_valid'], original.diagnostics['tire_load_valid'])
    path.write_bytes(b'partial')
    assert cache.load(path) is None


def test_slice_key_changes_for_numerics_not_logging(tmp_path):
    settings = asdict(YMDConfig())
    path = cache.slice_path(tmp_path, 'vehicle', settings)
    assert path == cache.slice_path(tmp_path, 'vehicle', {**settings, 'verbose': False})
    assert path != cache.slice_path(tmp_path, 'changed-vehicle', settings)
    for key, value in [('speed', 20), ('beta_points', 31), ('tol_ay', 1e-8), ('yaw_rate', .1)]:
        assert path != cache.slice_path(tmp_path, 'vehicle', {**settings, key: value})


def test_vehicle_snapshot_paths_do_not_defeat_cache(tmp_path):
    source = repo_root() / 'vehicle.yml'
    first = tmp_path / 'one.yml'
    second = tmp_path / 'two.yml'
    first.write_bytes(source.read_bytes())
    second.write_bytes(source.read_bytes())
    assert cache.input_digest(first) == cache.input_digest(second)
    second.write_text(second.read_text() + '\n# changed inputs\n')
    assert cache.input_digest(first) != cache.input_digest(second)


def test_warm_sweep_reuses_all_speeds_without_workers(tmp_path, monkeypatch):
    from simulations.envelope import vehicle_yaml
    monkeypatch.setattr(vehicle_yaml, 'load_vehicle_yaml', lambda path: {})
    monkeypatch.setattr(vehicle_yaml, 'project_vehicle_yaml', lambda data: SimpleNamespace(
        ggv=SimpleNamespace(max_drive_speed=45.)))
    monkeypatch.setattr(cache, 'input_digest', lambda path: 'same-inputs')
    calls = []
    def solve(path, settings):
        calls.append(settings['speed'])
        item = result()
        item.speed = settings['speed']
        return item
    monkeypatch.setattr(parallel, '_generate_speed', solve)
    first = parallel.generate_ymd_from_vehicle(tmp_path/'vehicle.yml', YMDConfig(), workers=1,
                                               cache_directory=tmp_path/'cache')
    second = parallel.generate_ymd_from_vehicle(tmp_path/'vehicle.yml', YMDConfig(), workers=1,
                                                cache_directory=tmp_path/'cache')
    assert len(calls) == 9
    assert [item.speed for item in first.results] == [item.speed for item in second.results]
    for a, b in zip(first.results, second.results):
        np.testing.assert_array_equal(a.converged, b.converged)


def test_14dof_skipped_load_iteration_is_identical():
    model = Vehicle.from_yaml(repo_root()/'vehicle.yml').model(14)
    for roll, steer in ((0., 0.), (.07, .09), (-.04, -.05)):
        state = model.initial_state(20.)
        state[3] = roll
        state[6:10] = [-.001, .001, -.002, .002]
        controls = ModelInputs(steering_rad=steer)
        model._force_path_iterations = 1
        before = model.evaluate(state, controls)
        model._force_path_iterations = 0
        after = model.evaluate(state, controls)
        for field in ('derivative', 'body_moment_nm', 'normal_loads_n', 'generalized_acceleration'):
            np.testing.assert_array_equal(getattr(before, field), getattr(after, field))


def test_neutral_retry_reused_only_at_same_operating_condition(monkeypatch):
    neutrals = []
    def solve(model, **kwargs):
        neutral = kwargs['beta_rad'] == kwargs['steering_rad'] == 0
        if neutral:
            neutrals.append(kwargs['yaw_rate_radps'])
        return qss.QSSResult(neutral, '', 1., np.zeros(28), ModelInputs(), SimpleNamespace(),
                             {}, kwargs['speed_mps'], kwargs['yaw_rate_radps'],
                             equilibrium_converged=True, tire_state_valid=neutral)
    monkeypatch.setattr(qss, '_solve_moment_state_once', solve)
    model = SimpleNamespace()
    storage = {}
    for beta, yaw in ((.1, 0.), (.2, 0.), (.1, .3)):
        qss.solve_moment_state(model, speed_mps=20., beta_rad=beta, steering_rad=.1,
                               yaw_rate_radps=yaw, neutral_cache=storage)
    assert neutrals == [0., .3]


def test_ymd_setup_disclosure():
    import shutil
    import subprocess
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js is needed for the setup interaction check')
    subprocess.run([node, 'tests/app_ymd_setup.cjs'], cwd=repo_root(), check=True)
