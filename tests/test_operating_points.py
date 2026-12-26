"""Native operating-point admission, archive and one-frame scene contracts."""
import json

import numpy as np
import pytest
import yaml

from app.server import operating_points as op
from app.server.visual import scene_payload
from bobsim.visualization.sim_data import SimData, VisualConfigError


@pytest.mark.parametrize('identity', ['../secret', '/tmp/model', 'a' * 31, 'x' * 32])
def test_identifiers_cannot_select_arbitrary_paths(identity):
    with pytest.raises(ValueError):
        op.status(identity)


@pytest.mark.parametrize('speeds,workers', [([], 2), ([0], 2), ([float('nan')], 2),
                                          ([15, 15], 2), ([15, 15.000001], 2), ([15], 8), ([15], True)])
def test_invalid_work_rejected_before_loading_code(speeds, workers):
    with pytest.raises(ValueError):
        op.start('a' * 32, speeds, workers)


def test_interrupted_archive_retains_only_accepted_snapshots(tmp_path, monkeypatch):
    monkeypatch.setattr(op, 'root', lambda: tmp_path)
    identity = 'a' * 32
    directory = tmp_path / identity
    (directory / 'v15').mkdir(parents=True)
    (directory / 'run.json').write_text(json.dumps(dict(id=identity, status='running', speeds=[15], cells={})))
    (directory / 'v15/b1_d10.json').write_text(json.dumps(dict(row=dict(
        beta_deg=1, steering_deg=10, speed=15, accepted=True))))
    result = op.status(identity)
    assert result['status'] == 'interrupted'
    assert result['cells']['15/1/10']['percent'] == 100
    with pytest.raises(ValueError, match='outside'):
        op.point(identity, 20, 1, 10)


def test_single_frame_is_explicitly_static(tmp_path):
    data = tmp_path / 'point.npz'
    np.savez(data, time=[0.0], x=[1.0], y=[2.0], z=[3.0])
    config = tmp_path / 'point.yml'
    config.write_text(yaml.safe_dump(dict(geometry=dict(points=dict(origin=['x', 'y', 'z'])))))
    with pytest.raises(VisualConfigError, match='at least 2'):
        SimData(config, data)
    cfg = yaml.safe_load(config.read_text())
    cfg['render'] = dict(static=True)
    config.write_text(yaml.safe_dump(cfg))
    scene = scene_payload(config, data)
    assert scene.header['frames'] == 1
    assert scene.header['duration'] == 0
    layout = scene.header['layout']['positions']
    values = np.frombuffer(scene.buffer, dtype=np.float32)
    np.testing.assert_equal(values[layout['offset']:layout['offset'] + 3], [1, 2, 3])


def test_cancellation_reaps_native_process(tmp_path):
    import threading
    from bobsim.interfaces.equations.ymd import generate
    boblib = tmp_path / 'boblib'
    (boblib / 'Tests').mkdir(parents=True)
    (boblib / 'Tests/native_ymd.py').write_text(
        'import json,time\nprint(json.dumps(dict(beta_deg=0,steering_deg=0,event="progress")),flush=True)\n'
        'time.sleep(60)\n')
    cancel = threading.Event()
    events = []
    def update(speed, event):
        events.append(event)
        cancel.set()
    source = dict(boblib=boblib.as_posix(), package=tmp_path.as_posix(), capture=dict(signals=[]))
    result = generate(source, tmp_path, [15], 1, cancel, update)
    assert events
    assert result[0]['status'] == 'cancelled'
    assert result[0]['exit_code'] != 0
    assert result[0]['wall_s'] < 5


def test_plot_coordinates_recovered_only_for_accepted_points(tmp_path, monkeypatch):
    monkeypatch.setattr(op, 'root', lambda: tmp_path)
    identity = 'b' * 32
    directory = tmp_path / identity
    (directory / 'v15').mkdir(parents=True)
    cells = {'15/0/0': dict(accepted=True, speed=15, beta_deg=0, steering_deg=0),
             '15/0/5': dict(accepted=False, speed=15, beta_deg=0, steering_deg=5)}
    (directory / 'run.json').write_text(json.dumps(dict(id=identity, status='complete', speeds=[15], cells=cells)))
    rows = [dict(beta_deg=0, steering_deg=d, accepted=True, ay=1.5, yaw_moment_Nm=120) for d in (0, 5)]
    (directory / 'v15/report.json').write_text(json.dumps(dict(cases=rows)))
    result = op.status(identity)
    assert result['cells']['15/0/0']['ay'] == 1.5
    assert 'ay' not in result['cells']['15/0/5']


def test_native_runner_prefers_tools_and_supports_older_checkouts(tmp_path):
    from bobsim.interfaces.equations.ymd import runner_path

    with pytest.raises(ValueError, match="native YMD runner"):
        runner_path(tmp_path)
    for relative in ("Tests/native_ymd.py", "Tools/native/native_ymd.py"):
        path = tmp_path / relative
        path.parent.mkdir(parents=True)
        path.touch()
        assert runner_path(tmp_path) == path
