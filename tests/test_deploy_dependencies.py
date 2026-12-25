"""Local desktop packaging must install the same versions as the release build."""

from __future__ import annotations

import re
import shutil
import tomllib
from pathlib import Path

import pytest

from common.deploy import deploy

ROOT = Path(__file__).resolve().parents[1]
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;\\]+)")


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _locked_versions() -> dict[str, str]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return {_normalize(package["name"]): package["version"] for package in lock["package"] if "version" in package}


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")
def test_deploy_export_pins_every_package_at_its_locked_version(tmp_path):
    exported = deploy._export_locked_deploy_requirements(tmp_path / "deploy.txt")
    pins = {
        _normalize(match.group(1)): match.group(2)
        for line in exported.read_text(encoding="utf-8").splitlines()
        if (match := PIN.match(line))
    }
    locked = _locked_versions()
    assert pins
    assert {name: locked.get(name) for name in pins} == pins

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    direct = {_normalize(re.split(r"[<>=!~;\[ ]", spec, maxsplit=1)[0])
              for spec in pyproject["dependency-groups"]["deploy"]}
    assert direct <= set(pins)


def test_install_deps_installs_the_locked_export(monkeypatch):
    commands: list[list[str]] = []

    def fake_run(cmd: list[str], env: dict[str, str] | None = None) -> None:
        commands.append(cmd)
        if cmd[:2] == ["uv", "export"]:
            Path(cmd[cmd.index("--output-file") + 1]).write_text("pillow==1.0 \\\n    --hash=sha256:00\n")

    monkeypatch.setattr(deploy.shutil, "which", lambda name: "/usr/bin/uv")
    monkeypatch.setattr(deploy, "_run", fake_run)
    deploy._install_deploy_dependencies()

    export, install = commands
    assert export[:3] == ["uv", "export", "--locked"]
    assert ["--only-group", "deploy"] == export[3:5]
    assert install[:3] == ["uv", "pip", "install"]
    assert "--require-hashes" in install
    assert install[install.index("-r") + 1] == export[export.index("--output-file") + 1]
    # No loose specifier reaches the installer.
    assert not any(">=" in part for part in install)


def test_install_deps_without_uv_names_the_install_page(monkeypatch):
    monkeypatch.setattr(deploy.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="docs.astral.sh/uv"):
        deploy._install_deploy_dependencies()
