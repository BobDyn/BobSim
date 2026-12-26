from __future__ import annotations

from pathlib import Path

import pytest

from bobsim.analyses.lap import lap_time_eval_sim as lap
from bobsim.results.physics_provenance import GGV_SOURCES, ggv_physics_sha256


@pytest.fixture
def provenance_workspace(tmp_path: Path):
    for name in (*GGV_SOURCES, 'bobsim/interfaces/equations/lite.py', 'bobsim/analyses/lap/core/qss.py'):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('# physics\n')
    return tmp_path


@pytest.mark.parametrize(
    "source", ["bobsim/analyses/envelope/lite_setup.py", "bobsim/interfaces/native/calibration.py"]
)
def test_digest_tracks_calibration_independently_of_replay(provenance_workspace, source):
    root = provenance_workspace
    original = ggv_physics_sha256(root)
    (root / "bobsim/vehicle/wishbone.py").write_text("# replay only\n")
    assert ggv_physics_sha256(root) == original
    (root / source).write_text("# changed calibration\n")
    assert ggv_physics_sha256(root) != original


@pytest.mark.parametrize('contents', [None, '', 'invalid', 'a' * 63])
def test_frozen_provenance_requires_valid_bundled_digest(provenance_workspace, monkeypatch, contents):
    import sys

    from bobsim.results.physics_provenance import GGV_PHYSICS_DIGEST_FILE

    root = provenance_workspace
    bundle = root / 'bundle'
    bundle.mkdir()
    if contents is not None:
        (bundle / GGV_PHYSICS_DIGEST_FILE).write_text(contents)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, '_MEIPASS', str(bundle), raising=False)
    with pytest.raises(FileNotFoundError if contents is None else ValueError):
        ggv_physics_sha256(root)


@pytest.mark.parametrize('mode', ['onefile', 'onedir'])
def test_packaging_embeds_current_physics_digest(provenance_workspace, monkeypatch, mode):
    from app.desktop import deploy
    from bobsim.results.physics_provenance import GGV_PHYSICS_DIGEST_FILE, ggv_physics_sha256

    root = provenance_workspace
    frontend = root / 'app/ui/static/dist'
    frontend.mkdir(parents=True)
    for name in ('study.js', 'study.css'):
        (frontend / name).write_text('fixture')
    monkeypatch.setattr(deploy, 'ROOT', root)
    monkeypatch.setattr(deploy, 'DIST_ROOT', root / 'dist')
    monkeypatch.setattr(deploy, 'WORK_ROOT', root / 'build')
    monkeypatch.setattr(deploy, 'preflight', lambda **kwargs: None)
    monkeypatch.setattr(deploy, '_ensure_build_dependencies', lambda *args: None)
    monkeypatch.setattr(deploy, 'generate_icon_assets', lambda: {})
    monkeypatch.setattr(deploy, '_icon_arg', lambda: root / 'icon.ico')
    commands = []
    monkeypatch.setattr(deploy, '_run', lambda cmd, **kwargs: commands.append(cmd))
    deploy.build_pyinstaller(mode, install_deps=False, skip_conflict_check=True)
    digest_path = root / 'build' / mode / GGV_PHYSICS_DIGEST_FILE
    first = digest_path.read_text().strip()
    assert first == ggv_physics_sha256(root)
    cmd = commands[0]
    assert any(cmd[i:i + 2] == ['--add-data', deploy._data_arg(digest_path, '.')]
               for i in range(len(cmd) - 1))
    (root / 'bobsim/interfaces/equations/lite.py').write_text('# changed physics\n')
    deploy.build_pyinstaller(mode, install_deps=False, skip_conflict_check=True)
    assert digest_path.read_text().strip() == ggv_physics_sha256(root) != first


def test_linked_map_binds_vehicle_grid_power_and_file(tmp_path, monkeypatch):
    from bobsim.analyses.envelope import compiled_case
    from bobsim.interfaces.equations import cache

    path = tmp_path / "ggv.csv"
    path.write_text("qualified")
    source = dict(config=dict(base="auto"), run="ggv-example")
    link = dict(compiled=source, signature="current", power_limit_w=32000, csv_sha256=cache.digest(path))
    args = dict(vehicle_path=tmp_path / "vehicle.yml", power=32000)
    monkeypatch.setattr(compiled_case, "signature", lambda *args: "current")
    checks = []
    monkeypatch.setattr(compiled_case, "verify", lambda *args: checks.append(args))
    monkeypatch.setattr(lap.GGVMap, "from_csv", lambda _: "map")
    assert lap._compiled_map(path, linked=link, **args)[0] == "map"
    assert checks == [(source["config"], args["vehicle_path"], source["run"], link["csv_sha256"])]
    for changed in (dict(signature="stale"), dict(power_limit_w=0), dict(compiled=None), dict(model_dof=3)):
        with pytest.raises(ValueError):
            lap._compiled_map(path, linked={**link, **changed}, **args)
    path.write_text("changed")
    with pytest.raises(ValueError, match="file changed"):
        lap._compiled_map(path, linked=link, **args)
