"""Opt-in comparison of paired native/DAE artifacts on the current toolchain."""
import json
import os
import re
import subprocess
import sys

import pytest

from bobsim.build import dae_artifacts as dae, model_bundles, native_artifacts as native


@pytest.mark.skipif(os.environ.get('BOBSIM_DAE_INTEGRATION') != '1', reason='Requires native and DAE compilation')
def test_paired_vehicle_initial_outputs_and_cache_reuse(tmp_path):
    selection = native.architecture({'architecture': {'front': 'bellcrank_stabar', 'rear': 'bellcrank_stabar'}})
    paths = model_bundles.prepare(selection, 'maneuver')
    executable = native.checked_manifest(paths['native'])
    exported = dae.checked_manifest(paths['dae'])
    assert executable['identity'] == exported['identity']['model_identity']
    names = ['pVehicle.chassis.frame.mass.m', 'pVehicle.chassis.frame.driverMass.m',
             'pVehicle.chassis.frontAxle.geometry.upperFore_i[3]',
             'pVehicle.chassis.rearAxle.geometry.upperFore_i[3]', 'chassis.vehicleSpeed',
             'chassis.frAxleDW.leftNormalLoad', 'chassis.frAxleDW.rightNormalLoad',
             'chassis.rrAxleDW.leftNormalLoad', 'chassis.rrAxleDW.rightNormalLoad']
    command = [str(paths['native'] / executable['executable']), '-stopTime=0',
               f'-f={paths["native"] / (executable["executable"] + "_init.xml")}',
               f'-inputPath={paths["native"]}', f'-r={tmp_path / "initial.csv"}',
               '-nls=' + executable['nonlinear_solver'], '-output=' + ','.join(names)]
    run = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr
    reference = {}
    for name in names:
        values = re.findall(re.escape(name) + r'\s*=\s*([-+\d.eE]+)', run.stdout)
        assert values, run.stdout
        reference[name] = float(values[-1])
    script = '''
import importlib.util,json,pathlib,sys
p=pathlib.Path(sys.argv[1])
spec=importlib.util.spec_from_file_location('runtime',p/'_runtime.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
s=m.System(p)
a=s.solve_consistent()
s.residual(0.,a['x'],a['xdot'],a['z'])
pathlib.Path(sys.argv[3]).write_text(json.dumps(s.read(json.loads(sys.argv[2]))))
'''
    result = tmp_path / 'dae-values.json'
    subprocess.run([sys.executable, '-c', script, str(paths['dae'] / 'system'), json.dumps(names), str(result)],
                   env={**os.environ, 'OPENBLAS_NUM_THREADS': '1'}, check=True, timeout=120,
                   capture_output=True, text=True)
    values = json.loads(result.read_text())
    for name in names:
        assert values[name] == pytest.approx(reference[name], rel=1e-6, abs=1e-7), name
    modified = {key: (directory / 'manifest.json').stat().st_mtime_ns for key, directory in paths.items()}
    assert model_bundles.prepare(selection, 'maneuver') == paths
    assert modified == {key: (directory / 'manifest.json').stat().st_mtime_ns for key, directory in paths.items()}
