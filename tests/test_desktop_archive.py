"""Exercise the release archive, including the PyInstaller runtime."""

import tarfile
import zipfile

import pytest

from common.deploy import deploy


@pytest.mark.parametrize("system, executable", [("Linux", "BobSim"), ("Windows", "BobSim.exe")])
@pytest.mark.parametrize("mode", ["onedir", "onefile"])
def test_extracted_release_contains_the_runtime(tmp_path, monkeypatch, system, executable, mode):
    monkeypatch.setattr(deploy.platform, "system", lambda: system)
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    monkeypatch.setattr(deploy, "DEPLOY_ROOT", tmp_path)
    monkeypatch.setattr(deploy, "DIST_ROOT", tmp_path / "dist/BobSim")
    monkeypatch.setattr(deploy, "_git_value", lambda *args: "test")
    folder = deploy.DIST_ROOT / mode
    if mode == "onedir":
        folder /= "BobSim"
        (folder / "_internal").mkdir(parents=True)
        (folder / "_internal/runtime").write_bytes(b"runtime")
    else:
        folder.mkdir(parents=True)
    (folder / executable).write_bytes(b"launcher")
    archive, _ = deploy.package_release(mode, "test")
    reader = zipfile.ZipFile if system == "Windows" else tarfile.open
    with reader(archive) as handle:
        names = handle.namelist() if isinstance(handle, zipfile.ZipFile) else handle.getnames()
    relative = {name.split("/", 1)[1] for name in names if "/" in name}
    if mode == "onedir":
        assert {"BobSim/" + executable, "BobSim/_internal/runtime"} <= relative
    else:
        assert executable in relative
