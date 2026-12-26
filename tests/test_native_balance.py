"""Measured pre-run spring support, failure gates and immutable saved calibration."""
import copy
import json

import numpy as np
import pytest

from simulations.response.native import balance as native_balance
from simulations.response.native import maneuver as native_response


def test_nonlinear_spring_balance_uses_measured_reactions():
    calls = []
    def reaction(length):
        calls.append(length)
        force = 20000 * (length - .18) + 80000 * (length - .18)**2
        return {'reactions_n': [force, force], 'installed_lengths_m': [.18, .18]}
    length, verified, history = native_balance.solve((500, 500), .2, reaction)
    assert len(calls) > 2
    assert abs(verified['reactions_n'][0] - 500) <= 2.5
    assert history[-1]['effective_free_length_m'] == length


def test_invalid_or_unattainable_support_blocks_run():
    with pytest.raises(ValueError, match='independent corner'):
        native_balance.solve((500, 800), .2, lambda _: pytest.fail('Should reject asymmetric targets'))
    with pytest.raises(ValueError, match='positive measured'):
        native_balance.solve((500, 500), .2, lambda _: {'reactions_n': [0, 0]})
    with pytest.raises(ValueError, match='invalid corner'):
        native_balance.solve((500, 500), .2, lambda _: {'reactions_n': [float('nan'), 0]})
    with pytest.raises(ValueError, match='both corners'):
        native_balance.solve((500, 500), .2, lambda length: {
            'reactions_n': [20000*(length-.18)+100, 20000*(length-.18)-100]})


def test_calibration_preserves_saved_vehicle_and_uses_current_rates(tmp_path, monkeypatch):
    vehicle = {'front': {'actuation': {'shock': {'free_length_m': .2, 'rate': 20000}}},
               'rear': {'actuation': {'shock': {'free_length_m': .3, 'rate': 30000}}}}
    original = copy.deepcopy(vehicle)
    monkeypatch.setattr(native_balance, '_sprung_corner_loads', lambda _: {'front': (600, 600), 'rear': (900, 900)})
    monkeypatch.setattr(native_balance.native_artifacts, 'architecture', lambda _: {})
    monkeypatch.setattr(native_balance.native_artifacts, 'artifact_dir', lambda *args: tmp_path)
    calls = []
    def run(current, kind, *, neutral_setup):
        assert neutral_setup
        side = kind.split('-')[1]
        shock = current[side]['actuation']['shock']
        mount = .18 if side == 'front' else .28
        force = (shock['free_length_m'] - mount)*shock['rate']
        calls.append((side, force))
        file = tmp_path / f'{len(calls)}.csv'
        file.write_text('time,knc.heave,knc.roll,knc.fx,knc.fy,knc.leftFz,knc.rightFz,'
                        f'knc.leftSpringLength,knc.rightSpringLength\n0.5,0,0,0,0,{force},{force},{mount},{mount}\n')
        return {'csv': file.name}
    monkeypatch.setattr(native_balance.native_runs, 'run', run)
    effective, record = native_balance.calibrate(vehicle, tmp_path)
    assert vehicle == original
    assert effective['front']['actuation']['shock']['free_length_m'] == pytest.approx(.21)
    assert effective['rear']['actuation']['shock']['free_length_m'] == pytest.approx(.31)
    assert record['axles']['front']['saved_free_length_m'] == .2
    for side in ('front', 'rear'):
        assert np.max(np.abs(record['axles'][side]['residuals_n'])) < 1e-6
    vehicle['front']['actuation']['shock']['rate'] *= 2
    changed, _ = native_balance.calibrate(vehicle, tmp_path)
    assert changed['front']['actuation']['shock']['free_length_m'] == pytest.approx(.195)
    assert vehicle['front']['actuation']['shock']['free_length_m'] == .2
    json.dumps(record, allow_nan=False)


def test_response_configure_applies_derived_values_without_changing_input(tmp_path, monkeypatch):
    vehicle = {'length': .2}
    observed = []
    def bundle(value):
        observed.append(copy.deepcopy(value))
        return tmp_path, {'executable': 'Native'}, {'springFreeLength': value['length']}
    monkeypatch.setattr(native_response, 'bundle', bundle)
    monkeypatch.setattr(native_balance, 'calibrate', lambda *_: ({'length': .22}, {'verified': True}))
    configured = native_response.configure({}, vehicle)
    assert vehicle == {'length': .2}
    assert observed[-1]['length'] == .22
    assert configured['simulation']['runtime_overrides']['springFreeLength'] == .22
    assert configured['simulation']['neutral_setup']['verified']


def test_native_manifest_retains_balance_evidence(tmp_path):
    from simulations.response.mbd._modelica_runner import ModelicaRunner
    runner = object.__new__(ModelicaRunner)
    runner.simulation = {'neutral_setup': {'axles': {'front': {'effective_free_length_m': .22}}}}
    target = tmp_path / 'manifest.json'
    runner._write_run_manifest(target, {'status': 'succeeded'})
    assert json.loads(target.read_text())['neutral_setup'] == runner.simulation['neutral_setup']


def test_four_post_balances_the_selected_spring_rate_without_editing_vehicle(tmp_path, monkeypatch):
    from simulations.response.native import four_post as native_four_post
    from common.vehicle_io import load_yaml, repo_root
    from simulations.response.mbd.four_post import four_post_eval_sim as evaluation
    vehicle = load_yaml(repo_root() / 'vehicle.yml')
    original = copy.deepcopy(vehicle)
    config = {'report': {'enabled': False}, 'model_overrides': {
        'suspension': {'front': {'spring_rate_n_per_m': 40000, 'spring_free_length_m': .9}}}}
    before = copy.deepcopy(config)
    seen = {}
    def calibrate(v, root):
        seen['vehicle'] = copy.deepcopy(v)
        effective = copy.deepcopy(v)
        effective['front']['actuation']['shock']['free_length_m'] = .22
        return effective, {'verified': True}
    monkeypatch.setattr(native_balance, 'calibrate', calibrate)
    class Evaluation:
        def __init__(self, cfg):
            self.config = cfg
            seen['config'] = cfg
        def run(self, runner):
            runner.runs.append({})
            return {'summary': {}, 'metrics_csv_path': str(tmp_path / 'metrics.csv')}
    monkeypatch.setattr(evaluation, 'FourPostEvalSim', Evaluation)
    monkeypatch.setattr(evaluation, 'write_metrics_csv', lambda *args: None)
    monkeypatch.setattr(native_four_post, 'apply_force_results', lambda *args: None)
    (tmp_path / 'app/user_data/results/four-post').mkdir(parents=True)
    native_four_post.run(vehicle, config, tmp_path)
    assert seen['vehicle']['front']['actuation']['shock']['spring_table']['table'][-1][1] == 40000
    assert seen['config']['model_overrides']['suspension']['front']['spring_free_length_m'] == .22
    assert vehicle == original
    assert config == before
