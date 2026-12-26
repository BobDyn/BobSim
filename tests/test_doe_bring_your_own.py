"""The response DOE (opt-standard, opt-solve, opt-trade) sweeps the car it is given.

With BOBSIM_VEHICLE set, the sweep must sample, write and compile that car's
record from the staged BobLib copy, and its config must live outside the
checkout. Without the env, everything stays as committed.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from bobsim.vehicle.vehicle_io import OUTPUT_ENV, VEHICLE_ENV, load_yaml, repo_root, repo_vehicle_yaml_path

pytest.importorskip("scipy", reason="DOE sampling requires scipy")

from bobsim.build.modelica_generator import stage_modelica_stack  # noqa: E402
from bobsim.optimization.response.pipeline import (  # noqa: E402
    _pipeline_hash,
    active_inputs,
    build_pipeline,
    compiler,
    generate_configs,
    generator,
)
from bobsim.optimization.response.pipeline.orchestration import ARCHITECTURE_CONFIG, COMPILER_CONFIG  # noqa: E402
from bobsim.optimization.response.pipeline.sampler import sample  # noqa: E402

PINNED = repo_root() / "external/BobLib/BobLib"
CHECKED_IN_RECORD = "EVBatInvMotDiff_DWBCStabar_DWBCStabarRecord"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (VEHICLE_ENV, OUTPUT_ENV, active_inputs.BOBLIB_ENV):
        monkeypatch.delenv(name, raising=False)
    active_inputs._STAGED.clear()


@pytest.fixture
def outside_car(tmp_path: Path) -> Path:
    if not (PINNED / "package.mo").is_file():
        pytest.skip("BobLib submodule is not initialized")
    data = load_yaml(repo_vehicle_yaml_path())
    data["vehicle"]["name"] = "OutsideCar"
    # The checked-in calibrated pose belongs to the checked-in record name.
    data["modelica_initialization"] = "legacy"
    car = tmp_path / "car" / "vehicle.yml"
    car.parent.mkdir()
    car.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return car


@pytest.fixture
def staged(outside_car: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The outside car staged the way make stages it, and named in BOBSIM_BOBLIB."""
    stage = stage_modelica_stack(outside_car, tmp_path / "out/BuildBobLib/BobLib", root=repo_root()).package
    monkeypatch.setenv(VEHICLE_ENV, str(outside_car))
    monkeypatch.setenv(active_inputs.BOBLIB_ENV, str(stage))
    return stage


def _refresh(path: Path) -> dict:
    return generate_configs.refresh_doe_config(
        architecture_config_path=ARCHITECTURE_CONFIG,
        compiler_config_path=COMPILER_CONFIG,
        doe_config_path=path,
    )


# --- Where the sweep config lives ---------------------------------------------


def test_checked_in_car_keeps_the_committed_sweep_config() -> None:
    assert active_inputs.active_doe_config() == generate_configs.DOE_CONFIG


def test_output_folder_moves_the_sweep_config_out_of_the_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(OUTPUT_ENV, str(tmp_path / "out"))
    assert active_inputs.active_doe_config() == (tmp_path / "out/bobsim/optimization/Build/_doe_config.yaml").resolve()


def test_outside_car_never_rewrites_the_committed_sweep_config(
    outside_car: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(VEHICLE_ENV, str(outside_car))
    path = active_inputs.active_doe_config()
    assert path == repo_root() / "bobsim/optimization/Build/_doe_config.yaml"
    assert path != generate_configs.DOE_CONFIG


# --- Which car and BobLib the sweep uses --------------------------------------


def test_checked_in_car_builds_against_the_pinned_boblib() -> None:
    assert active_inputs.active_boblib_root(PINNED) == PINNED


def test_staged_boblib_without_an_outside_car_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The checked-in car's sweep config is committed and must name the pinned record.
    monkeypatch.setenv(active_inputs.BOBLIB_ENV, str(tmp_path / "stray/BobLib"))
    assert active_inputs.active_boblib_root(PINNED) == PINNED


def test_sweep_samples_and_writes_the_outside_car(
    staged: Path, outside_car: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Stub the FourPostEval motion ratios so this test does not simulate.
    metrics = tmp_path / "four_post_eval_report_metrics.csv"
    metrics.write_text("metric,value,status\nstatic_motion_ratio_front,0.62,ok\nstatic_motion_ratio_rear,0.71,ok\n")
    monkeypatch.setattr(generator, "FOUR_POST_METRICS_CANDIDATES", (metrics,))
    config = tmp_path / "out/bobsim/optimization/Build/_doe_config.yaml"
    cfg = _refresh(config)

    assert cfg["architecture"]["vehicle"] == "OutsideCar"
    assert cfg["architecture"]["record"] == "OutsideCarRecord"
    assert (config.parent / cfg["baseline_mo"]).resolve() == staged / "Records/VehicleDefn/OutsideCarRecord.mo"
    assert (config.parent.parent / cfg["architecture"]["template"]).resolve() == outside_car.resolve()

    variants = sample(config)
    written = generator.generate_variants(config, variants[:2], tmp_path / "population")
    text = written[0].read_text(encoding="utf-8")
    assert "OutsideCarRecord" in text
    assert CHECKED_IN_RECORD not in text


def test_outside_car_is_staged_when_make_did_not_stage_it(
    outside_car: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    monkeypatch.setenv(VEHICLE_ENV, str(outside_car))
    monkeypatch.setenv(OUTPUT_ENV, str(out))

    root = active_inputs.active_boblib_root(PINNED)

    assert root == (out / "BuildBobLib/BobLib").resolve()
    assert (root / "Records/VehicleDefn/OutsideCarRecord.mo").is_file()
    assert "OutsideCar" in (root / "Experiments/Standards/VehicleSim.mo").read_text(encoding="utf-8")


def _stage_outside(outside_car: Path, out: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(VEHICLE_ENV, str(outside_car))
    monkeypatch.setenv(OUTPUT_ENV, str(out))
    return active_inputs.active_boblib_root(PINNED)


def _front_stiffness(outside_car: Path, value: float) -> None:
    data = load_yaml(outside_car)
    data["front"]["tire"]["vertical_stiffness_n_per_m"] = value
    outside_car.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_a_repeated_study_stages_the_car_again_after_its_yaml_changes(
    outside_car: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One Python process, as when a study runs twice: the second call must see the edit.
    out = tmp_path / "out"
    _front_stiffness(outside_car, 110001.0)
    record = _stage_outside(outside_car, out, monkeypatch) / "Records/VehicleDefn/OutsideCarRecord.mo"
    assert "110001" in record.read_text(encoding="utf-8")

    _front_stiffness(outside_car, 120002.0)
    _stage_outside(outside_car, out, monkeypatch)

    text = record.read_text(encoding="utf-8")
    assert "120002" in text
    assert "110001" not in text


def test_a_repeated_study_restores_a_staged_record_that_was_changed(
    outside_car: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    record = _stage_outside(outside_car, out, monkeypatch) / "Records/VehicleDefn/OutsideCarRecord.mo"
    good = record.read_text(encoding="utf-8")
    record.write_text("within BobLib;\n", encoding="utf-8")

    _stage_outside(outside_car, out, monkeypatch)

    assert record.read_text(encoding="utf-8") == good


def test_a_repeated_study_with_no_change_stages_only_once(
    outside_car: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    _stage_outside(outside_car, out, monkeypatch)
    import bobsim.build.modelica_generator as generator_module

    calls: list[tuple] = []
    real = generator_module.stage_modelica_stack

    def counted(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(generator_module, "stage_modelica_stack", counted)

    _stage_outside(outside_car, out, monkeypatch)

    assert calls == []


def test_compiler_builds_the_variants_against_the_staged_boblib(
    staged: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Path] = {}

    def stop(population_dir, doe_config, compiler_config, boblib_path, *args):
        seen["boblib"] = boblib_path
        raise RuntimeError("stop before omc")

    monkeypatch.setattr(compiler, "check_pipeline_hash", stop)
    with pytest.raises(RuntimeError, match="stop before omc"):
        compiler.compile_all(tmp_path / "population", COMPILER_CONFIG)
    assert seen["boblib"] == staged / "package.mo"


def test_build_pipeline_builds_the_variants_against_the_staged_boblib(
    staged: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # opt-standard and opt-refined compile through build_all, not compile_all.
    seen: dict[str, Path] = {}

    def stop(population_dir, doe_config, compiler_config, boblib_path, *args):
        seen["boblib"] = boblib_path
        raise RuntimeError("stop before omc")

    monkeypatch.setattr(build_pipeline, "check_pipeline_hash", stop)
    with pytest.raises(RuntimeError, match="stop before omc"):
        build_pipeline.build_all(tmp_path / "population", COMPILER_CONFIG)
    assert seen["boblib"] == staged / "package.mo"


def test_staged_boblib_hash_follows_its_files_not_the_checkout_commit(
    staged: Path, tmp_path: Path
) -> None:
    # The output folder may sit inside a git checkout (lhre puts it under its
    # own repo). git rev-parse in the staged copy would then answer with that
    # repo's commit, so every unrelated commit would mark the sweep stale.
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(tmp_path)]
    try:
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "outer"], check=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is unavailable")
    package = staged / "package.mo"
    assert _pipeline_hash._boblib_sha(package) == _pipeline_hash._hash_file(package)


def test_variant_store_sweeps_the_outside_car(staged: Path, tmp_path: Path) -> None:
    from bobsim.optimization.response.pipeline.variants import VariantStore

    store = VariantStore(tmp_path / "store")

    assert store.doe_config["architecture"]["vehicle"] == "OutsideCar"
    assert Path(store.doe_config["baseline_mo"]) == staged / "Records/VehicleDefn/OutsideCarRecord.mo"
    assert store._boblib_path == staged / "package.mo"


def test_variant_store_resolves_the_checked_in_car_from_its_own_folder(tmp_path: Path) -> None:
    from bobsim.optimization.response.pipeline.variants import VariantStore

    if not (PINNED / "package.mo").is_file():
        pytest.skip("BobLib submodule is not initialized")
    store = VariantStore(tmp_path / "store")

    assert Path(store.doe_config["baseline_mo"]) == PINNED / "Records/VehicleDefn" / f"{CHECKED_IN_RECORD}.mo"
    assert Path(store.doe_config["architecture"]["template"]) == repo_vehicle_yaml_path().resolve()



# --- The refined sweep config ------------------------------------------------


def test_refined_config_keeps_every_file_reference_working(tmp_path: Path) -> None:
    from bobsim.optimization.response.pipeline.refined_response_surface import rebase_refined_paths

    base = tmp_path / "configs/_doe_config.yaml"
    refined = tmp_path / "Build/refined/deeper/_doe_config.yaml"
    config: dict[str, Any] = {
        "baseline_mo": "../records/Car.mo",
        "architecture": {"template": "car/vehicle.yml", "source": "car/vehicle.yml"},
    }
    rebase_refined_paths(config, source_config_path=base, target_config_path=refined)

    assert (refined.parent / config["baseline_mo"]).resolve() == (tmp_path / "records/Car.mo").resolve()
    for key in ("template", "source"):
        assert (refined.parent.parent / config["architecture"][key]).resolve() == (
            tmp_path / "car/vehicle.yml"
        ).resolve()


def test_refined_config_reads_back_from_its_default_folder(tmp_path: Path) -> None:
    # The generator reads the template from the parent of the config's folder.
    # The refined config sits deeper than the sweep config, so without the
    # rebase opt-refined looked for bobsim/optimization/vehicle.yml and failed.
    from bobsim.optimization.response.pipeline.refined_response_surface import (
        DEFAULT_REFINED_CONFIG,
        rebase_refined_paths,
    )

    if not (PINNED / "package.mo").is_file():
        pytest.skip("BobLib submodule is not initialized")
    base = generate_configs.DOE_CONFIG
    config = yaml.safe_load(base.read_text())
    rebase_refined_paths(config, source_config_path=base, target_config_path=DEFAULT_REFINED_CONFIG)

    record = (DEFAULT_REFINED_CONFIG.parent / config["baseline_mo"]).resolve()
    template = (DEFAULT_REFINED_CONFIG.parents[1] / config["architecture"]["template"]).resolve()
    assert record.is_file()
    assert template == repo_vehicle_yaml_path().resolve()


def test_staged_boblib_must_not_be_the_pinned_one(
    outside_car: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(VEHICLE_ENV, str(outside_car))
    monkeypatch.setenv(active_inputs.BOBLIB_ENV, str(PINNED))
    with pytest.raises(ValueError, match="pinned BobLib"):
        active_inputs.active_boblib_root(PINNED)


def test_vet_runtime_reads_the_committed_config_from_any_folder() -> None:
    # The old default was relative, so it worked only from the repo root.
    from bobsim.optimization.response.pipeline import vet_runtime

    assert vet_runtime.DEFAULT_DOE_CONFIG == active_inputs.COMMITTED_DOE_CONFIG
    assert vet_runtime.DEFAULT_DOE_CONFIG.is_absolute()
