"""DOE plumbing checks for the StandardSens sweep.

These cover the pure-Python half of the pipeline — config generation, sampling
the baseline BobLib record, and writing variant Modelica — so a broken DOE is
caught without an OpenModelica toolchain. The compile/simulate stages are not
exercised here.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import yaml

if TYPE_CHECKING:
    # mypy reads `pd` from importorskip as a value, so annotations name the module.
    import pandas


ROOT = Path(__file__).resolve().parents[1]
OPTSIM_DIR = ROOT / "bobsim/optimization"
ARCHITECTURE_CONFIG = OPTSIM_DIR / "response/configs/vehicle_architecture.yaml"


pytest.importorskip("scipy", reason="DOE sampling requires scipy")
pd = pytest.importorskip("pandas", reason="the reverse-lookup guards operate on DataFrames")
np = pytest.importorskip("numpy", reason="normalization ranges are numpy arrays")

from bobsim.optimization.response.pipeline import generate_configs, generator, search  # noqa: E402


def _resolved(cfg: dict, config_dir: Path) -> dict:
    """The config with its file references made absolute.

    `build_doe_config` writes the record relative to the config's own folder and
    the template and architecture relative to that folder's parent, so two
    configs in different folders compare equal only once both are resolved.
    """
    cfg = dict(cfg, architecture=dict(cfg["architecture"]))
    cfg["baseline_mo"] = (config_dir / cfg["baseline_mo"]).resolve().as_posix()
    for key in ("template", "source"):
        cfg["architecture"][key] = (
            (config_dir.parent / cfg["architecture"][key]).resolve().as_posix()
        )
    return cfg


def _localize(doe_config_path: Path) -> Path:
    """Rewrite the config's relative paths as absolute ones.

    Tests write outside the repo to avoid dirtying the checked-in config. The
    references are written relative to that tmp folder, so make them absolute
    for helpers that read them from somewhere else.
    """
    cfg = yaml.safe_load(doe_config_path.read_text())
    doe_config_path.write_text(
        yaml.safe_dump(_resolved(cfg, doe_config_path.parent), sort_keys=False)
    )
    return doe_config_path


def _boblib_record_available(doe_config_path: Path) -> bool:
    cfg = yaml.safe_load(doe_config_path.read_text())
    return Path(cfg["baseline_mo"]).is_file()


@pytest.fixture
def doe_config(tmp_path: Path) -> Path:
    """A freshly generated DOE config written outside the repo tree."""
    out = tmp_path / "_doe_config.yaml"
    generate_configs.refresh_doe_config(
        architecture_config_path=ARCHITECTURE_CONFIG,
        compiler_config_path=generate_configs.COMPILER_CONFIG,
        doe_config_path=out,
    )
    return out


def test_generated_config_uses_posix_separators(doe_config: Path) -> None:
    """Backslashes here are a single opaque filename inside the Linux container."""
    text = doe_config.read_text()
    assert "\\" not in text, "DOE config must not contain native Windows separators"

    cfg = yaml.safe_load(text)
    assert "/" in cfg["baseline_mo"]
    assert "/" in cfg["architecture"]["template"]


def test_checked_in_config_writes_its_paths_relative_to_its_folder() -> None:
    """The committed config names its inputs as the generator would write them.

    The drift check compares resolved paths, so it accepts any spelling that
    points at the same file. This check pins the spelling: POSIX paths relative
    to the config's folder (the record) and to its parent (the template and
    source). An absolute path would work on one machine only.
    """
    committed_dir = generate_configs.DOE_CONFIG.parent
    cfg = yaml.safe_load(generate_configs.DOE_CONFIG.read_text())
    resolved = _resolved(cfg, committed_dir)

    assert cfg["baseline_mo"] == generate_configs._relpath_posix(
        Path(resolved["baseline_mo"]), committed_dir
    )
    for key in ("template", "source"):
        assert cfg["architecture"][key] == generate_configs._relpath_posix(
            Path(resolved["architecture"][key]), committed_dir.parent
        )


def test_checked_in_config_matches_regeneration(doe_config: Path) -> None:
    """The committed _doe_config.yaml should not drift from its source.

    Compares the committed blob rather than the working copy, as a local run
    with DOE_SAMPLES/DOE_METHOD/DOE_SCOPE legitimately rewrites the file on
    disk. The blob is the reference precisely so that dirt does not fail this.

    The one exception: when generation has gained output the committed blob does
    not have yet, the blob is merely behind. That is distinguishable — the
    working copy will match regeneration — and it is a commit away from fixed,
    so it skips with that instruction instead of failing.
    """
    import subprocess

    regenerated = _resolved(yaml.safe_load(doe_config.read_text()), doe_config.parent)
    committed_dir = generate_configs.DOE_CONFIG.parent

    rel = generate_configs.DOE_CONFIG.relative_to(ROOT).as_posix()
    try:
        blob = subprocess.run(
            ["git", "show", f"HEAD:{rel}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is unavailable or the config is not committed")

    committed = _resolved(yaml.safe_load(blob), committed_dir)
    if committed == regenerated:
        return

    on_disk = _resolved(yaml.safe_load(generate_configs.DOE_CONFIG.read_text()), committed_dir)
    if on_disk == regenerated:
        pytest.skip(
            f"{rel} was regenerated but not committed. Commit it so that this "
            "check can compare against HEAD again."
        )

    assert committed == regenerated, (
        "_doe_config.yaml is stale or was hand-edited; it is generated from "
        "configs/vehicle_architecture.yaml. Regenerate it with "
        "'python -m bobsim.optimization.response.pipeline.generate_configs' and commit the result."
    )


def test_sample_count_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BOBSIM_DOE_METHOD", "lhs")
    monkeypatch.setenv("BOBSIM_DOE_SAMPLES", "3")
    out = tmp_path / "_doe_config.yaml"
    generate_configs.refresh_doe_config(
        architecture_config_path=ARCHITECTURE_CONFIG,
        compiler_config_path=generate_configs.COMPILER_CONFIG,
        doe_config_path=out,
    )
    cfg = yaml.safe_load(out.read_text())
    assert cfg["sampling"]["method"] == "lhs"
    assert cfg["samples"] == 3

    monkeypatch.setenv("BOBSIM_DOE_SAMPLES", "not-a-number")
    with pytest.raises(ValueError, match="BOBSIM_DOE_SAMPLES"):
        generate_configs.refresh_doe_config(
            architecture_config_path=ARCHITECTURE_CONFIG,
            compiler_config_path=generate_configs.COMPILER_CONFIG,
            doe_config_path=out,
        )


def _variable_paths(architecture_config_path: Path = ARCHITECTURE_CONFIG) -> dict[str, list[str]]:
    """Group the architecture YAML's sweep variables by their declared scope."""
    raw = yaml.safe_load(architecture_config_path.read_text())["sweep"]["variables"]
    grouped: dict[str, list[str]] = {}
    for spec in raw:
        grouped.setdefault(str(spec.get("scope", "untagged")), []).append(spec["path"])
    return grouped


def _expected_paths(scope: str) -> list[str]:
    """The paths a given scope should select, in architecture-YAML order.

    Filtering preserves file order, and untagged variables are interleaved
    among the tagged ones, so grouping by scope would not reproduce it.
    """
    raw = yaml.safe_load(ARCHITECTURE_CONFIG.read_text())["sweep"]["variables"]
    return [
        spec["path"]
        for spec in raw
        if scope == "all" or spec.get("scope") in (None, "all", scope)
    ]


def _generate(tmp_path: Path, **kwargs: object) -> dict:
    out = tmp_path / "_doe_config.yaml"
    generate_configs.refresh_doe_config(
        architecture_config_path=ARCHITECTURE_CONFIG,
        compiler_config_path=generate_configs.COMPILER_CONFIG,
        doe_config_path=out,
        **kwargs,  # type: ignore[arg-type]
    )
    return yaml.safe_load(out.read_text())


def test_scope_defaults_to_all(tmp_path: Path) -> None:
    """Unscoped invocations must keep sweeping every variable."""
    raw = yaml.safe_load(ARCHITECTURE_CONFIG.read_text())["sweep"]["variables"]
    every = [spec["path"] for spec in raw]

    default = _generate(tmp_path)
    assert [v["path"] for v in default["variables"]] == every
    assert _generate(tmp_path, scope="all") == default
    assert generate_configs.DEFAULT_SWEEP_SCOPE == "all"


def test_scope_filters_variables(tmp_path: Path) -> None:
    """Each scope selects exactly the variables tagged for it in the YAML."""
    untagged = _variable_paths().get("untagged", [])

    setup = _generate(tmp_path, scope="setup")
    architecture = _generate(tmp_path, scope="architecture")

    assert [v["path"] for v in setup["variables"]] == _expected_paths("setup")
    assert [v["path"] for v in architecture["variables"]] == _expected_paths(
        "architecture"
    )
    # Neither half may be the whole sweep.
    total = len(_generate(tmp_path)["variables"])
    assert len(setup["variables"]) < total
    assert len(architecture["variables"]) < total
    assert len(setup["variables"]) + len(architecture["variables"]) == (
        total + len(untagged)
    )

    # `scope` is a generation-time filter, not part of the generated config.
    assert all("scope" not in variable for variable in setup["variables"])


def test_scope_env_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BOBSIM_DOE_SCOPE", "setup")
    assert [v["path"] for v in _generate(tmp_path)["variables"]] == _expected_paths(
        "setup"
    )


def test_invalid_scope_names_the_legal_values(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("BOBSIM_DOE_SCOPE", "chassis")
    with pytest.raises(ValueError, match="BOBSIM_DOE_SCOPE") as excinfo:
        _generate(tmp_path)
    for legal in generate_configs.SWEEP_SCOPES:
        assert legal in str(excinfo.value)

    monkeypatch.delenv("BOBSIM_DOE_SCOPE")
    with pytest.raises(ValueError, match="sweep scope"):
        _generate(tmp_path, scope="Setup-only")


def test_untagged_variable_survives_every_scope() -> None:
    """A variable with no `scope:` belongs to all of them, never dropped."""
    untagged = {"path": "front.wheel.toe_deg", "range": [0, 1], "block": "pFr"}
    for scope in generate_configs.SWEEP_SCOPES:
        assert generate_configs._variable_in_scope(untagged, scope) is True

    tagged = dict(untagged, scope="setup")
    assert generate_configs._variable_in_scope(tagged, "setup") is True
    assert generate_configs._variable_in_scope(tagged, "all") is True
    assert generate_configs._variable_in_scope(tagged, "architecture") is False


def _architecture_copy(
    tmp_path: Path, mutate: Callable[[list[dict]], None]
) -> Path:
    """A writable copy of the architecture YAML with its template absolutized."""
    cfg = yaml.safe_load(ARCHITECTURE_CONFIG.read_text())
    # The copy lives outside configs/, so the relative template ref must resolve.
    cfg["vehicle_template"] = str(
        (ARCHITECTURE_CONFIG.parent / cfg["vehicle_template"]).resolve()
    )
    mutate(cfg["sweep"]["variables"])
    out = tmp_path / "vehicle_architecture.yaml"
    out.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return out


def test_misspelled_variable_scope_fails_the_default_sweep(tmp_path: Path) -> None:
    """A typo'd tag must not lie dormant until someone runs a scoped sweep."""

    def mistag(variables: list[dict]) -> None:
        variables[0]["scope"] = "setpu"

    architecture = _architecture_copy(tmp_path, mistag)
    with pytest.raises(ValueError, match="setpu") as excinfo:
        generate_configs.refresh_doe_config(
            architecture_config_path=architecture,
            compiler_config_path=generate_configs.COMPILER_CONFIG,
            doe_config_path=tmp_path / "_doe_config.yaml",
        )
    assert "sweep variable" in str(excinfo.value)


def test_scoped_generation_keeps_untagged_variables(tmp_path: Path) -> None:
    """Strip a tag in a copy of the YAML; the variable must still be swept."""
    untagged: list[str] = []

    def untag(variables: list[dict]) -> None:
        victim = next(v for v in variables if v.get("scope") == "architecture")
        victim.pop("scope")
        untagged.append(victim["path"])

    architecture = _architecture_copy(tmp_path, untag)

    out = tmp_path / "_doe_config.yaml"
    generate_configs.refresh_doe_config(
        architecture_config_path=architecture,
        compiler_config_path=generate_configs.COMPILER_CONFIG,
        doe_config_path=out,
        scope="setup",
    )
    paths = [v["path"] for v in yaml.safe_load(out.read_text())["variables"]]
    assert untagged[0] in paths, "an untagged variable must not be dropped"


def test_reviewed_partition_sizes() -> None:
    """Pin the partition the vehicle-dynamics review signed off on.

    Retagging a variable is meant to be a one-line YAML edit, but it changes
    what every scoped sweep covers, so it should not pass unnoticed.
    """
    grouped = _variable_paths()
    assert len(grouped["setup"]) == 10
    assert len(grouped["architecture"]) == 9
    assert sorted(grouped["untagged"]) == [
        "aero.load_scale",
        "driver_mass.cg_m.x",
        "driver_mass.cg_m.z",
        "driver_mass.mass_kg",
    ]
    assert sum(len(paths) for paths in grouped.values()) == 23


def test_generated_config_records_the_scope(tmp_path: Path) -> None:
    """The resolved scope must round-trip into the generated config."""
    assert _generate(tmp_path)["scope"] == "all"
    assert _generate(tmp_path, scope="all")["scope"] == "all"
    assert _generate(tmp_path, scope="setup")["scope"] == "setup"
    assert _generate(tmp_path, scope="architecture")["scope"] == "architecture"

    # Use a fresh config. An override run can leave a scoped config on disk.
    _generate(tmp_path, scope="setup")
    assert search.load_sweep_scope(tmp_path / "_doe_config.yaml") == "setup"
    _generate(tmp_path)
    assert search.load_sweep_scope(tmp_path / "_doe_config.yaml") == "all"


def test_load_sweep_scope_tolerates_a_pre_scope_config(tmp_path: Path) -> None:
    """None means 'the config cannot say', not 'the sweep was unrestricted'."""
    assert search.load_sweep_scope(tmp_path / "absent.yaml") is None

    legacy = tmp_path / "_doe_config.yaml"
    legacy.write_text("variables:\n- path: front.wheel.toe_deg\n")
    assert search.load_sweep_scope(legacy) is None


def _scoped_config(tmp_path: Path, scope: str | None, paths: list[str]) -> Path:
    cfg: dict = {"variables": [{"path": path} for path in paths]}
    if scope is not None:
        cfg["scope"] = scope
    tmp_path.mkdir(parents=True, exist_ok=True)
    out = tmp_path / "_doe_config.yaml"
    out.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return out


def _results(paths: list[str], rows: int = 4) -> pandas.DataFrame:
    data: dict[str, list] = {"variant": [f"variant_{i:04d}" for i in range(rows)]}
    for offset, path in enumerate(paths):
        data[path] = [float(i + offset) for i in range(rows)]
    return pd.DataFrame(data)


def test_search_warns_when_the_population_scope_is_narrow(tmp_path: Path) -> None:
    """A setup-only population must not answer as if it swept everything."""
    setup_paths = ["front.wheel.toe_deg", "rear.wheel.toe_deg"]

    scoped = _scoped_config(tmp_path, "setup", setup_paths)
    assert search._warn_if_results_scope_is_narrow(
        _results(setup_paths), setup_paths, scoped
    ) == "setup"

    # scope: all over a table that covers every named parameter is the happy path.
    full = _scoped_config(tmp_path / "full", "all", setup_paths)
    assert search._warn_if_results_scope_is_narrow(
        _results(setup_paths), setup_paths, full
    ) is None


def test_search_warns_when_the_table_is_narrower_than_the_config(tmp_path: Path) -> None:
    """Restoring _doe_config.yaml from git after a scoped run looks like this.

    The config claims 23 parameters; the population only ever varied the
    scoped subset, and nothing in the table says so.
    """
    swept = ["front.wheel.toe_deg", "rear.wheel.toe_deg"]
    claimed = swept + ["sprung_mass.mass_kg", "body.torsional_stiff_n_m_per_rad"]

    restored = _scoped_config(tmp_path, "all", claimed)
    assert search._warn_if_results_scope_is_narrow(
        _results(swept), claimed, restored
    ) == search.SCOPE_UNKNOWN

    # A config that predates the scope key gets the same treatment.
    legacy = _scoped_config(tmp_path / "legacy", None, claimed)
    assert search._warn_if_results_scope_is_narrow(
        _results(swept), claimed, legacy
    ) == search.SCOPE_UNKNOWN

    # A single-row table is flagged too. Column presence does not depend on row count.
    assert search._warn_if_results_scope_is_narrow(
        _results(swept, rows=1), claimed, restored
    ) == search.SCOPE_UNKNOWN


def test_scope_warning_is_the_only_one_and_names_the_missing_params(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One condition, one warning, carrying both halves of what it replaced.

    A narrower-than-config table used to print twice: a scope explanation here
    and a separate list of unreportable parameters further down in search().
    A reviewer reads the pair as a bug, so they are one warning now — which
    still has to name the specific parameters.
    """
    swept = ["front.wheel.toe_deg", "rear.wheel.toe_deg"]
    absent = ["sprung_mass.mass_kg", "body.torsional_stiff_n_m_per_rad"]
    claimed = swept + absent

    search._warn_if_results_scope_is_narrow(
        _results(swept), claimed, _scoped_config(tmp_path, "all", claimed)
    )
    err = capsys.readouterr().err

    assert err.count("WARNING:") == 1, f"expected exactly one warning, got:\n{err}"
    assert "covers 2 of the 4 parameters" in err
    for param in absent:
        assert param in err, f"{param} must still be named"
    assert "make clean" in err, "the remedy must survive the merge"


def test_scoped_population_warning_also_names_missing_params(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The scope-declared branch carries the parameter list too, still once."""
    swept = ["front.wheel.toe_deg"]
    claimed = swept + ["sprung_mass.mass_kg"]

    search._warn_if_results_scope_is_narrow(
        _results(swept), claimed, _scoped_config(tmp_path, "setup", claimed)
    )
    err = capsys.readouterr().err

    assert err.count("WARNING:") == 1, f"expected exactly one warning, got:\n{err}"
    assert "setup-only population" in err
    assert "sprung_mass.mass_kg" in err
    assert "make clean" in err


def test_search_input_params_match_doe_variables(doe_config: Path) -> None:
    """The reverse lookup must report every parameter the sweep varies."""
    cfg = yaml.safe_load(doe_config.read_text())
    expected = [variable["path"] for variable in cfg["variables"]]
    assert search.load_input_params(doe_config) == expected
    assert len(expected) > 7, "expected the full sweep, not the legacy hardcoded subset"


def test_search_input_params_fall_back_when_config_missing(tmp_path: Path) -> None:
    assert search.load_input_params(tmp_path / "absent.yaml") == search.FALLBACK_INPUT_PARAMS


def _population(values: list[float]) -> pandas.DataFrame:
    return pd.DataFrame({"variant": [f"variant_{i:04d}" for i in range(len(values))],
                         "metric": values})


def test_search_warns_when_target_is_outside_the_population() -> None:
    """An unreachable target must not be reported as if it were met.

    Guards the real case that prompted this: understeer gradient sampled over
    [0.278, 0.331] answering a target of 0.05 with a bare distance of 4.35.
    """
    df = _population([0.278154, 0.295, 0.310, 0.330610])
    ranges = np.array([df["metric"].max() - df["metric"].min()])

    outside = search._warn_targets_outside_population({"metric": 0.05}, df, ranges)
    assert outside == ["metric"]

    within = search._warn_targets_outside_population({"metric": 0.30}, df, ranges)
    assert within == [], "a reachable target must not warn"


def test_search_warns_on_smoke_sized_population() -> None:
    """Four variants across 23 parameters is not a design population."""
    assert search._warn_population_too_small(_population([1.0, 2.0, 3.0, 4.0]),
                                            ["a"] * 23) is True
    big = _population([float(i) for i in range(search.MIN_USEFUL_POPULATION)])
    assert search._warn_population_too_small(big, ["a"] * 23) is False


def test_search_warns_when_results_predate_their_inputs(tmp_path: Path) -> None:
    """A config edit that keeps parameter names still invalidates the table."""
    configs = tmp_path / "configs"
    configs.mkdir()
    doe_config = configs / "_doe_config.yaml"
    results = tmp_path / "standard_sensitivity_results.csv"

    results.write_text("variant,metric\nvariant_0000,1.0\n")
    doe_config.write_text("variables: []\n")
    import os
    old = results.stat().st_mtime - 3600
    os.utime(results, (old, old))

    assert search._warn_if_results_are_stale(results, doe_config) is True

    fresh = doe_config.stat().st_mtime + 3600
    os.utime(results, (fresh, fresh))
    assert search._warn_if_results_are_stale(results, doe_config) is False


def test_four_post_metrics_resolve_to_generated_results() -> None:
    """FourPostEval writes to generated_results/; the DOE must look there."""
    primary = generator.FOUR_POST_METRICS_CANDIDATES[0]
    assert primary.parts[-5:-1] == ("bobsim", "analyses", "mbd", "generated_results")

    report_cfg = yaml.safe_load(
        (ROOT / "bobsim/analyses/four_post/four_post_eval_config.yml").read_text()
    )["report"]
    assert Path(report_cfg["metrics_csv_path"]) == primary.relative_to(ROOT)


def test_missing_four_post_metrics_names_the_fix(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError) as excinfo:
        generator._load_metrics_csv(tmp_path / "absent.csv")
    assert "standard-eval-four-post" in str(excinfo.value)


@pytest.mark.parametrize("samples", [3])
def test_small_doe_generates_variants(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, samples: int
) -> None:
    """End-to-end plumbing: config -> sample the record -> write variant .mo."""
    monkeypatch.setenv("BOBSIM_DOE_METHOD", "lhs")
    monkeypatch.setenv("BOBSIM_DOE_SAMPLES", str(samples))

    doe_config_path = tmp_path / "_doe_config.yaml"
    generate_configs.refresh_doe_config(
        architecture_config_path=ARCHITECTURE_CONFIG,
        compiler_config_path=generate_configs.COMPILER_CONFIG,
        doe_config_path=doe_config_path,
    )

    _localize(doe_config_path)
    if not _boblib_record_available(doe_config_path):
        pytest.skip("BobLib submodule is not checked out; run 'make init'")

    from bobsim.optimization.response.pipeline.sampler import sample

    variants = sample(doe_config_path)
    assert len(variants) == samples + 1, "LHS returns the baseline plus N samples"

    # Stub the FourPostEval motion ratios so this test does not simulate.
    metrics_csv = tmp_path / "four_post_eval_report_metrics.csv"
    metrics_csv.write_text(
        "metric,value,status\n"
        "static_motion_ratio_front,0.62,ok\n"
        "static_motion_ratio_rear,0.71,ok\n"
    )
    monkeypatch.setattr(
        generator, "FOUR_POST_METRICS_CANDIDATES", (metrics_csv,), raising=True
    )

    population = tmp_path / "population"
    generator.generate_variants(doe_config_path, variants, population)

    written = sorted(population.rglob("*.mo"))
    assert len(written) == len(variants)

    for path in written:
        text = path.read_text()
        assert text.lstrip().startswith("within "), f"{path} is not a Modelica record"
        assert "springFreeLength" in text
        # A failed substitution leaves the placeholder or an empty binding.
        assert "{" + "}" not in text

    # The sweep must actually perturb the record away from baseline.
    baseline_text = written[0].read_text()
    assert any(path.read_text() != baseline_text for path in written[1:])


def test_build_template_renders(tmp_path: Path) -> None:
    """The .mos template is filled with str.format.

    Literal Modelica braces such as the MSL version list `{"4.1.0"}` must be
    escaped as `{{...}}` or format() reads them as replacement fields.
    """
    from bobsim.optimization.response.pipeline import compiler

    rendered = compiler.generate_mos(
        variant_mo=tmp_path / "variant.mo",
        build_dir=tmp_path / "build",
        boblib_path=tmp_path / "BobLib" / "package.mo",
        standard_cfg={"model": "BobLib.Experiments.Standards.VehicleSim"},
        build_options={
            "start_time": 0,
            "stop_time": 1,
            "intervals": 0,
            "tolerance": 1e-6,
            "solver": "dassl",
        },
    )

    # Escaped braces must survive as real Modelica array literals.
    assert 'loadModel(Modelica, {"4.1.0"});' in rendered
    assert 'loadModel(VehicleInterfaces, {"2.0.2"});' in rendered
    assert "BobLib.Experiments.Standards.VehicleSim" in rendered
    assert "{" + "boblib_path" + "}" not in rendered


def test_optsim_entrypoints_import() -> None:
    """Catch import-time breakage in the runners the make targets invoke."""
    import importlib

    for module in (
        "bobsim.optimization.response.pre_screen_sensitivities",
        "bobsim.optimization.response.refined_response_surfaces",
        "bobsim.optimization.response.pipeline.aggregator",
        "bobsim.optimization.response.pipeline.search",
        "bobsim.optimization.response.solve_setup",
    ):
        importlib.import_module(module)




def test_soft_compile_failure_cannot_reuse_old_variant(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from bobsim.optimization.response.pipeline import compiler
    (tmp_path / 'variant.mo').write_text('record Variant end Variant;')
    build = tmp_path / 'build/SteadyStateEval'
    build.mkdir(parents=True)
    (build / 'VehicleSim').write_text('old executable')
    (build / 'VehicleSim_init.xml').write_text('old init')
    monkeypatch.setattr(compiler, '_build_model_options', lambda *args: {})
    monkeypatch.setattr(compiler, 'generate_mos', lambda *args, **kwargs: '// simulated compiler')
    monkeypatch.setattr(compiler.subprocess, 'run',
                        lambda *args, **kwargs: SimpleNamespace(
                            returncode=0, stdout='Error: translation failed', stderr=''))
    assert not compiler.compile_variant(tmp_path, 'SteadyStateEval', {'model': 'VehicleSim'}, tmp_path / 'package.mo')
    assert not (build / 'VehicleSim').exists()


def test_restore_sweep_rebuilds_targets_for_current_record(doe_config: Path, tmp_path: Path):
    """Older damper sweeps wrote only two cells, even on a measured curve."""
    from bobsim.optimization.response.pipeline.sampler import read_baseline

    current = yaml.safe_load(doe_config.read_text())
    specs = {v["path"]: v for v in current["variables"]}
    paths = ["rear.wheel.toe_deg", "front.actuation.damper_rate_n_s_per_m", "front.wheel.toe_deg"]
    old = dict(current, seed=91, variables=[
        dict(path=paths[0], range=[-0.1, 0.1], block="pRrPartialWheel", param="staticAlpha"),
        dict(path=paths[1], range=[680, 1020], intervals=3, targets=[
            dict(block="pFrAxleDW", param="damperTable", index=[i, 1]) for i in (0, 2)
        ]),
        dict(path=paths[2], range=[-0.2, 0.2], block="pFrPartialWheel", param="staticAlpha"),
    ])
    old_path = tmp_path / "saved.yml"
    old_path.write_text(yaml.safe_dump(old))
    output = tmp_path / "migrated" / "sweep.yml"
    cfg = generate_configs.refresh_doe_config(doe_config_path=output, restore=old_path)
    assert yaml.safe_load(old_path.read_text()) == old
    assert cfg["seed"] == 91
    assert [v["path"] for v in cfg["variables"]] == paths
    rear, damper, front = cfg["variables"]
    assert rear["block"] != front["block"]
    assert damper["targets"] == specs[paths[1]]["targets"]
    assert len(damper["targets"]) > 2
    assert damper["range"] == [680, 1020] and damper["intervals"] == 3
    record = (output.parent / cfg["baseline_mo"]).resolve()
    assert (output.parents[1] / cfg["architecture"]["template"]).is_file()
    assert set(read_baseline(record, cfg["variables"])) == set(paths)
    text = record.read_text()
    assert generator.substitute_variable(text, damper, 850) == generator.substitute_variable(text, specs[paths[1]], 850)


@pytest.mark.parametrize("problem", ["record", "path", "repeated", "range", "same_file"])
def test_invalid_restore_leaves_files_alone(doe_config: Path, tmp_path: Path, problem: str):
    saved = yaml.safe_load(doe_config.read_text())
    if problem == "record":
        saved["architecture"]["record"] = "OtherRecord"
    if problem == "path":
        saved["variables"][0]["path"] = "missing"
    if problem == "repeated":
        saved["variables"].append(saved["variables"][0])
    if problem == "range":
        saved["variables"][0]["range"] = [float("nan"), 1]
    source = tmp_path / "saved.yml"
    source.write_text(yaml.safe_dump(saved))
    out = source if problem == "same_file" else doe_config
    before = out.read_bytes()
    with pytest.raises(ValueError):
        generate_configs.refresh_doe_config(doe_config_path=out, restore=source)
    assert out.read_bytes() == before
