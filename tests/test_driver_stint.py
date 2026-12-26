"""A synthetic circular course exercises the full approach and two timed laps."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from bobsim.analyses.driver.geometry import loop
from bobsim.analyses.driver.stint import summarize
from bobsim.analyses.driver.study import saved_settings, digest


def circle(path: Path, *, contact: bool = False):
    angles = np.arange(120) * (2 * np.pi / 120)
    guide = 10 * np.column_stack((np.cos(angles), np.sin(angles)))
    curve = loop(guide)
    course = SimpleNamespace(
        timing=np.array([[8.0, 0.0], [12.0, 0.0]]),
        guide=guide,
        curve=curve,
        length=curve.x[-1],
        cones=np.array([[0.0, 8.0], [0.0, 12.0]]),
        side=np.array([1, -1]),
        pointers=np.array([False, False]),
    )
    angle = np.interp(np.arange(303), [0, 2, 182, 302], [-0.08, 0, 2 * np.pi, 4 * np.pi])
    raw = np.zeros((303, 90))
    raw[:, 0:2] = 10 * np.column_stack((np.cos(angle), np.sin(angle)))
    if contact:
        raw[47, 1] -= 1.2
        raw[44:51, 1] = np.interp(np.arange(44, 51), [44, 47, 50], [raw[44, 1], raw[47, 1], raw[50, 1]])
    raw[:, 3:5] = np.column_stack((-np.sin(angle), np.cos(angle)))
    raw[:, 8] = 1
    raw[:, 32:35] = [-0.7747, 0, 0.3]
    raw[:, 18:30] = np.tile(raw[:, 3:6], 4)
    raw[:, -12:] = np.tile(raw[:, 0:3], 4)
    trace = dict(
        raw=raw,
        commands=np.zeros((302, 3)),
        cross=np.array([2, 182, 302]) / 120,
        output_names=np.array([f"channel{i}" for i in range(90)]),
        origin=np.zeros(2),
        anchor=np.zeros(2),
        R=np.eye(2),
    )
    np.savez(path, allow_pickle=False, **trace)
    return course, trace


def test_continuous_stint_and_repeat(tmp_path: Path) -> None:
    path, repeat = tmp_path / "lap.npz", tmp_path / "repeat.npz"
    course, trace = circle(path)
    first = dict(raw=trace["raw"][:183], commands=trace["commands"][:182], cross=trace["cross"][:2])
    np.savez(repeat, **first)
    result = summarize(course, path, tmp_path, repeat_path=repeat)
    assert result["clean"] and result["repeat_verified"]
    assert result["lap"] == 2 and result["lap_s"] == pytest.approx(1.0)
    assert len((tmp_path / "telemetry.csv").read_text().splitlines()) == result["frames"] + 1
    assert len((tmp_path / "commands.csv").read_text().splitlines()) == 303
    assert summarize(course, path, tmp_path, lap=1)["lap_s"] == pytest.approx(1.5)
    first["raw"][5, 0] += 0.01
    np.savez(repeat, **first)
    with pytest.raises(ValueError, match="Repeat mismatch in raw"):
        summarize(course, path, tmp_path, repeat_path=repeat)


def test_other_lap_contact_invalidates_stint(tmp_path: Path) -> None:
    path = tmp_path / "lap.npz"
    course, _ = circle(path, contact=True)
    result = summarize(course, path, tmp_path)
    assert result["lap"] == 2 and result["laps"][1]["clean"]
    assert not result["clean"] and not result["laps"][0]["clean"]


def test_bad_selection_and_timing(tmp_path: Path) -> None:
    path = tmp_path / "lap.npz"
    course, trace = circle(path)
    with pytest.raises(ValueError, match="outside"):
        summarize(course, path, tmp_path, lap=3)
    trace["cross"][2] = trace["cross"][1]
    np.savez(path, allow_pickle=False, **trace)
    with pytest.raises(ValueError, match="increasing"):
        summarize(course, path, tmp_path)


def test_saved_controller_and_local_profile(tmp_path: Path) -> None:
    path, line, profile = tmp_path / "driver.json", tmp_path / "curve.npz", tmp_path / "limit.npy"
    path.write_text(json.dumps(dict(line="curve", initial=7.0, rate=1.0, profile="limit", laps=4)))
    with pytest.raises(ValueError, match="profile"):
        saved_settings(path, line, None, 1050)
    np.save(profile, [[0, 1], [20, 15]])
    initial, settings, meta = saved_settings(path, line, profile, 1050)
    assert initial == 7.0 and "laps" not in settings
    assert settings["rate"] == 1.0 and meta["steering_deg_s"] == pytest.approx(180 / np.pi)
    assert meta["profile_sha256"] == digest(profile)
    np.save(profile, [[1, 0], [20, 15]])
    with pytest.raises(ValueError, match="increasing"):
        saved_settings(path, line, profile, 1050)
    path.write_text('{"destination": 1}')
    with pytest.raises(ValueError, match="Unknown controller setting"):
        saved_settings(path, line, None, 1050)
