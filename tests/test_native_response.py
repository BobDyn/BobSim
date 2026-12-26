"""Native response readiness, dispatch, and strict runtime calibration."""
from pathlib import Path
import pytest

from app.server import registry
from bobsim.analyses.maneuver import native as native_response
from bobsim.analyses.response.mbd._modelica_runner import ModelicaRunner


def test_all_failed_transients_preserve_solver_failure_details():
    from bobsim.analyses.response.mbd.transient.transient_eval_sim import TransientEvalSim
    simulation = object.__new__(TransientEvalSim)
    failure = {'_status': 'failed', '_case_label': '15 m/s ramp',
               '_error': 'Simulation exceeded wall-clock timeout of 180.0 s. See /runs/abc/run.log'}
    with pytest.raises(RuntimeError) as caught:
        simulation.summarize([failure])
    assert '15 m/s ramp' in str(caught.value)
    assert failure['_error'] in str(caught.value)


def test_all_response_workflows_are_run_only():
    workflows = registry.build_workflows()
    actions = registry.build_action_specs(Path('.'), 'python', '-m')
    for workflow in workflows:
        if any(action in native_response.ACTIONS for action in workflow.actions):
            assert len(workflow.actions) == 1
            assert not actions[workflow.actions[0]].requires_external_toolchain


def test_configure_preserves_report_and_maps_native_driver(monkeypatch, tmp_path):
    from bobsim.interfaces.native import balance as native_balance
    monkeypatch.setattr(native_balance, 'calibrate', lambda vehicle, root: (vehicle, {'verified': True}))
    monkeypatch.setattr(native_response, 'bundle', lambda vehicle:
                        (tmp_path, {'executable': 'Native', 'nonlinear_solver': 'kinsol'}, {'mass': '300'}))
    original = {'simulation': {'extra_args': ['-nls=old', '-jacobian=internalNumerical']},
                'plots': {'quad': {'enabled': True}}}
    result = native_response.configure(original, {})
    assert result['simulation']['geometry_prefix'] == 'chassis.'
    assert result['plots'] == original['plots']
    assert 'runtime_overrides' not in original['simulation']
    assert result['simulation']['override_aliases']['useMode'] == 'driver.useMode'
    assert result['simulation']['override_aliases']['targetVel'] == 'initialVel'
    assert result['simulation']['extra_args'][-1] == '-nls=hybrid'
    assert result['simulation']['extra_args'] == ['-jacobian=internalNumerical', '-nls=hybrid']
    assert result['simulation']['case_timeout_s'] == 180


def test_missing_or_stale_binary_blocks_run(monkeypatch):
    def missing(vehicle):
        raise FileNotFoundError()
    monkeypatch.setattr(native_response, 'bundle', missing)
    assert 'Architecture' in native_response.unavailable_reason({})
    with pytest.raises(FileNotFoundError):
        native_response.configure({}, {})


def test_native_overrides_cannot_be_silently_dropped(tmp_path):
    (tmp_path / 'Native').touch()
    (tmp_path / 'Native_init.xml').write_text('''<fmiModelDescription><ModelVariables>
      <ScalarVariable name="driver.stepDuration" causality="parameter" isValueChangeable="true">
        <Real start="1"/></ScalarVariable>
      <ScalarVariable name="mass" causality="parameter" isValueChangeable="true"><Real start="200"/></ScalarVariable>
      <ScalarVariable name="frozen" causality="parameter" isValueChangeable="false"><Real start="1"/></ScalarVariable>
    </ModelVariables></fmiModelDescription>''')
    runner = ModelicaRunner(tmp_path, 'Native', {'strict_overrides': True,
        'runtime_overrides': {'mass': '300'},
        'override_aliases': {'stepDuration': 'driver.stepDuration', 'frRampSteerDuration': 'driver.stepDuration'}})
    output = tmp_path / 'overrides.txt'
    (plan,) = runner.plan_cases([{'stepDuration': .1, 'frRampSteerDuration': .1, 'stopTime': 2}])
    runner._write_override_file(output, plan)
    assert output.read_text().count('driver.stepDuration=') == 1
    assert 'mass=300' in output.read_text()
    with pytest.raises(ValueError, match='unknown_name'):
        runner.plan_cases([{'missing': 5}])
    with pytest.raises(ValueError, match='not_changeable'):
        runner.plan_cases([{'frozen': 2}])


def test_ramp_steer_cannot_inherit_closed_loop_mode():
    from bobsim.analyses.response.mbd.ramp_steer.ramp_steer_eval_sim import RampSteerEvalSim
    simulation = object.__new__(RampSteerEvalSim)
    simulation.config = {'sweep': {'testVels': [12.5, 15]},
                         'simulation': {'init_parameters': {'useMode': 3}}}
    simulation.start_time, simulation.stop_time = 0, 45
    cases = simulation.build_cases()
    assert [c['targetVel'] for c in cases] == [12.5, 15]
    assert all(c['useMode'] == 0 for c in cases)


@pytest.mark.parametrize('workflow', ['ramp-steer', 'steady-state', 'transient', 'mbd-step-steer'])
@pytest.mark.parametrize('failed', [0, 7])
@pytest.mark.parametrize('report_enabled', [False, True])
def test_study_completion_requires_all_cases(monkeypatch, tmp_path, workflow, failed, report_enabled):
    from bobsim.reporting.report_engine import ReportEngine
    from bobsim.analyses.response.mbd.ramp_steer.ramp_steer_eval_sim import RampSteerEvalSim
    from bobsim.analyses.response.mbd.steady_state.steady_state_eval_sim import SteadyStateEvalSim
    from bobsim.analyses.response.mbd.transient.transient_eval_sim import TransientEvalSim
    config = {'report': {'enabled': report_enabled}}
    result = {'summary': {'n_cases': 8, 'n_failed_cases': failed}}
    if workflow in ('ramp-steer', 'steady-state'):
        result.update(n_cases=8, n_failed_cases=failed)
    monkeypatch.setattr(native_response, 'load_yaml', lambda path: config)
    monkeypatch.setattr(native_response, 'configure', lambda config: config)
    for cls in (RampSteerEvalSim, SteadyStateEvalSim, TransientEvalSim):
        monkeypatch.setattr(cls, '__init__', lambda self, config: None)
        monkeypatch.setattr(cls, 'run', lambda self: result)
    reports = []
    monkeypatch.setattr(ReportEngine, '__init__', lambda self, config: None)
    monkeypatch.setattr(ReportEngine, 'build', lambda self, data: reports.append(data))
    if failed:
        with pytest.raises(RuntimeError, match='7 of 8 simulation cases failed'):
            native_response.run(workflow, tmp_path / 'config.yml')
    else:
        native_response.run(workflow, tmp_path / 'config.yml')
    assert reports == ([result] if report_enabled else [])


@pytest.mark.parametrize('owner', ['driver', 'vcu'])
def test_legacy_workflow_maps_to_the_binary_driver(tmp_path, owner):
    (tmp_path / 'Native').touch()
    duration = 'stepDuration' if owner == 'driver' else 'frRampSteerDuration'
    (tmp_path / 'Native_init.xml').write_text(f'''<root>
      <ScalarVariable isValueChangeable="true" name="{owner}.useMode"><Integer start="0"/></ScalarVariable>
      <ScalarVariable isValueChangeable="true" name="{owner}.{duration}"><Real start="1"/></ScalarVariable>
    </root>''')
    runner = ModelicaRunner(tmp_path, 'Native', {})
    override = tmp_path / 'overrides.txt'
    runner._write_override_file(override, runner.plan_cases([{'useMode': 2, 'frRampSteerDuration': .02}])[0])
    assert override.read_text().splitlines() == [f'{owner}.useMode=2', f'{owner}.{duration}=0.02']


def test_all_default_case_does_not_pass_empty_override_file(tmp_path):
    (tmp_path / 'Native').touch()
    (tmp_path / 'Native_init.xml').write_text('''<root>
      <ScalarVariable isValueChangeable="true" name="initialVel"><Real start="15"/></ScalarVariable>
    </root>''')
    runner = ModelicaRunner(tmp_path, 'Native', {})
    override = tmp_path / 'overrides.txt'
    runner._write_override_file(override, runner.plan_cases([{'targetVel': 15}])[0])
    command = runner._build_command(override, tmp_path / 'result.csv')
    assert override.read_text() == ''
    assert not any(arg.startswith('-overrideFile=') for arg in command)
    runner._write_override_file(override, runner.plan_cases([{'targetVel': 20}])[0])
    command = runner._build_command(override, tmp_path / 'result.csv')
    assert f'-overrideFile={override}' in command


def test_configure_preserves_explicit_nonlinear_solver(monkeypatch, tmp_path):
    """An explicitly chosen solver must not acquire automatic sparse routing."""
    from bobsim.interfaces.native import balance as native_balance
    monkeypatch.setattr(native_balance, 'calibrate', lambda vehicle, root: (vehicle, {}))
    monkeypatch.setattr(native_response, 'bundle', lambda vehicle:
                        (tmp_path, {'executable': 'Native'}, {}))
    result = native_response.configure({'simulation': {'nonlinear_solver': 'homotopy'}}, {})
    assert result['simulation']['extra_args'] == ['-nls=homotopy']


def test_configure_preserves_explicit_sparse_routing(monkeypatch, tmp_path):
    from bobsim.interfaces.native import balance as native_balance
    monkeypatch.setattr(native_balance, 'calibrate', lambda vehicle, root: (vehicle, {}))
    monkeypatch.setattr(native_response, 'bundle', lambda vehicle:
                        (tmp_path, {'executable': 'Native'}, {}))
    config = {'simulation': {'extra_args': ['-nlssMinSize=100', '-nlssMaxDensity=0.2']}}
    result = native_response.configure(config, {})
    assert result['simulation']['extra_args'] == [
        '-nlssMinSize=100', '-nlssMaxDensity=0.2', '-nls=hybrid']
