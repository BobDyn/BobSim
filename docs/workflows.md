# Workflows

`make help` is the authoritative target list. This doc covers the parts that
aren't obvious from the target names.

## First run on a fresh clone

```bash
make init          # git submodule update --init --recursive  ← do not skip
make docker-build  # OpenModelica + the packages in uv.lock
make app           # in Docker, http://127.0.0.1:8765
```

`make init` is not optional. Without it BobLib is empty or stale and every
Modelica build fails. See [boblib-submodule.md](boblib-submodule.md).

## Docker vs. native

The Compose file lives in `common/deploy/docker/`. The `Dockerfile` stays at the
repository root, where the image workflow and lhre build it. `make` selects the Compose
file and keeps the repository root mounted at `/workspace`. For direct Docker
commands, use `docker compose -f common/deploy/docker/compose.yml -p bobsim`.

Makefile auto-detects context: inside container (`/.dockerenv` exists) targets run directly; outside they wrap in `docker compose run --rm` (the `RUN` variable).

| Target | Runs on | Needs on host | Needs in container |
| --- | --- | --- | --- |
| `make app` | Container (`app` service) or host with `RUN=` | — | Auto-built |
| `make deploy-*` | Host (not in `RUN`) | `uv sync --group deploy` (Windows, macOS) | — |
| `make deploy-linux` | Its own Linux build image | Docker | Auto-built |
| `make visual-*` | Container (in `RUN`) | — | Auto-built |
| `make lint`, `make test`, `make typecheck` | Container (in `RUN`) | — | Auto-built |
| `make standard-*`, `make envelope-*`, `make opt-*` | Container or host | `omc` on `PATH` (OpenModelica) | Auto-built |

### Python dependencies

`pyproject.toml` lists the packages and `uv.lock` pins every one of them,
transitive packages included, for Linux, Windows and macOS. The image, CI and
the release builds all install from the lock with `uv sync --locked`, so they
get the same versions. `uv sync` also gets the Python version in
`.python-version` (3.11).

- Native setup: `uv sync` (add `--group deploy` for the desktop bundle).
- Add or bump a package: `uv add <package>==<version>` or edit
  `pyproject.toml` and run `uv lock`. Commit both files. `--locked` fails CI
  and the image build when the lock is stale.
- Bump packages within their pins: `uv lock --upgrade`.

**Shortcut for native testing:** `make shell` opens a container shell for any workflow.

`make app` uses the `app` service, not `bobsim`, because `bobsim` has no
network and so cannot publish a port. The container listens on 8765 and
publishes it on `127.0.0.1:$(APP_PORT)` (default 8765). The app in the container
uses the image's `omc` and keeps its toolchain choice in
`app/user_data/config/app/openmodelica.docker.json`, so it never overwrites
the host app's `openmodelica.json`. `make app RUN=` runs the app on the host.

## Target vocabulary

| Prefix | Meaning |
| --- | --- |
| `docker-*` | Build/rebuild the dev image |
| `shell-*` | Interactive shell in a workflow context |
| `standard-*` | Build and run standard vehicle evaluations |
| `lap-*` | QSS and transient reduced-order lap simulations |
| `envelope-*` | GGV / YMD performance-envelope maps |
| `opt-*` | Sensitivity, response-surface, and DOE workflows |
| `visual-*` | Capture a run as a 3D scene for the app's Replay tab |
| `clean-*` | Remove generated artifacts |

## Standard studies

See [simulation-entrypoints.md](simulation-entrypoints.md) for fidelity and use-case context.

```bash
make standard-eval-all      # ramp steer + steady state + transient + four post
```

Builds are keyed on content (`common/model_cache.py`): `standard-build` and
`standard-build-four-post` recompile when any file under BobLib, the `.mos`
build script, the C flags, the omc version, the C compiler omc calls or the
operating system changes (and, for the default host-tuned flags, the CPU), and
do nothing when only mtimes moved. Parameters OpenModelica folds into the
binary (static toe, for one) come from BobLib records, which are in the key;
a runtime override of one is refused rather than run on the old value. The Modelica Standard Library and
VehicleInterfaces are pinned to exact versions in the `.mos` scripts, so they
are covered by the script. Each build is kept in `.cache/bobsim/models` (the five newest
per simulator), so switching back to a branch, or a fresh clone at a commit
built before, restores the executable in about a second instead of
recompiling. A build missing its executable or `_init.xml` is never taken as
current, and a cache entry missing either is rebuilt. If a source file changes
while omc is building (an edit, a regenerated record), the build fails and
nothing is cached, since the binary matches neither state; run it again. Set `BOBSIM_MODEL_CACHE` to move the cache, for example to a CI
cache path. `BOBSIM_CFLAGS_PROFILE=portable` builds with `-O3` and no
`-march=native`, so one build works on any machine of the same architecture.

Individual studies:

```bash
make standard-eval-ramp-steer
make standard-eval-steady-state
make standard-eval-transient
make standard-eval-four-post   # uses the separate FourPostSim executable
```

Output: `simulations/mbd/generated_results/` (`*_report_metrics.csv`, `*_report.pdf`).

### Bring your own car and output folder

A team that keeps its car in its own repo runs BobSim on it without copying the
file in or regenerating records inside the BobLib submodule:

```bash
make standard-eval-all BOBSIM_VEHICLE=/path/to/vehicle.yml BOBSIM_OUT=/path/to/out
```

- `BOBSIM_VEHICLE` replaces `vehicle.yml` for every workflow that would have
  read it, through `vehicle_yaml_path()` and `active_vehicle()` in
  `common/vehicle_io.py`. Relative paths *inside* the file (`paths.boblib`,
  `paths.tire_templates`) still resolve against this checkout, and
  `paths.boblib` must still name `engines/boblib/BobLib`.
- With `BOBSIM_VEHICLE` set, the Modelica builds first run
  `python -m common.modelica_generator <car> --stage <dir>`. That copies BobLib to
  `BuildBobLib/BobLib`, writes the car's records into the copy, and points the
  `.mos` scripts at it through `BOBSIM_BOBLIB`. The submodule stays as pinned.
  The model cache keys these builds on the staged copy's content, so an
  unchanged car restores instead of recompiling, and a car identical to the
  checked-in one shares its cached build.
- `BOBSIM_OUT` takes everything `simulations/mbd/` would hold: `BuildBobLib/`,
  `generated_results/`, `results/`. Config paths under `simulations/mbd/` move
  with it (`common/config_io.relocate_outputs`).
- The lap, envelope, vehicle review and optimization workflows write to the
  folders in `GENERATED_DIRS` (`common/vehicle_io.py`). With `BOBSIM_OUT` set,
  each keeps its repo-relative path under the output folder. For example,
  `simulations/lap/results/` becomes `$BOBSIM_OUT/simulations/lap/results/`.
  Other paths stay as written.
- These workflows read the standard report metrics (FourPost, steady state,
  transient) from where the reports write them: `generated_results/`, under
  `BOBSIM_OUT` when it is set. If the file is not there, they read the older
  `results/` folder (`report_metrics_path()` in `common/vehicle_io.py`). So a
  run under `BOBSIM_OUT` uses the metrics of your car and not the metrics in
  this checkout.
- The response DOE (`opt-standard`, `opt-solve`, `opt-trade`, `opt-refined`,
  `opt-search`) sweeps the car in `BOBSIM_VEHICLE`. It samples and compiles
  that car's record from the staged BobLib copy. It uses `BOBSIM_BOBLIB` when
  set, and otherwise stages the copy itself
  (`optimization/response/pipeline/active_inputs.py`). Without
  `BOBSIM_VEHICLE` it ignores `BOBSIM_BOBLIB` and uses the pinned BobLib.
  `opt-solve` and `opt-trade` write their own config under
  `optimization/Build/StandardSens/solve/` and `.../trade/`.
- With `BOBSIM_VEHICLE` or `BOBSIM_OUT` set, the sweep config is
  `optimization/Build/_doe_config.yaml`, under `BOBSIM_OUT` when it is set.
  Only a run of the checked-in car into this checkout writes the committed
  `optimization/response/configs/_doe_config.yaml`.
- `envelope-ymd` keeps its slice cache under `BOBSIM_OUT` when it is set, not
  in `app/user_data/cache/ymd/`.
- The optimization modules read `BOBSIM_VEHICLE` and `BOBSIM_OUT` when they
  load. `make` sets them before Python starts. If you import them in your own
  process, set them first.
- `shark-overlay`, `knc-catalog` and the `visual-*` targets do not take your car
  or output folder yet. `shark-overlay` swaps `vehicle.yml` in place and builds
  in this checkout.
- The `clean-*` targets clean only this checkout. You own the output folder.
- Unset or empty, both keep the in-repo behaviour. Under Docker
  (`RUN` not empty) only this checkout is mounted, so name paths inside it.

## Lap-time simulation

```bash
make lap-eval-qss        # optimize line and QSS speed profile
make lap-eval-transient  # repeat optimization, then integrate the transient model
make lap-eval            # write both result sets in one run
make lap-eval-all-dof    # repeat with model-specific maps for all four fidelities
make lap-validation-visuals  # disposable figures under temp/lap_time_validation/
```

The config selects one shared `model_dof` (3, 6, 10, or 14) for GGV generation
and transient integration. Output lands in
`simulations/lap/results/`. See
[lap-time-simulation.md](lap-time-simulation.md) for the track schema,
optimization objective, and validation interpretation.

Compare precomputed suspension-kinematics grid sizes with an in-loop nonlinear
constraint solve:

```bash
make reduced-kinematics-benchmark
```

The benchmark writes `temp/kinematics_benchmark/summary.json`. Short reduced
transients can use the nonlinear backend directly with
`make reduced-eval REDUCED_KINEMATICS=nonlinear`; production envelopes and laps
should normally retain the lookup backend.

## Envelopes and sensitivities

See [simulation-entrypoints.md](simulation-entrypoints.md) for fidelity and use-case context.

```bash
make envelope-ggv / envelope-ymd / envelope-all
make opt-standard   # StandardSens pre-screen sensitivities
make opt-envelope   # EnvelopeSens sensitivities
make opt-refined    # StandardSens refined response surfaces
make opt-search METRICS="Metric=value ..."   # reverse lookup, see the DOE doc
make opt-solve      # solve for the setup that hits configs/solve_config.yaml's targets
make opt-trade      # compare the vehicles named in configs/trade_study.yaml
```

`opt-solve` and `opt-trade` cache compiled vehicles and results under
`optimization/Build/StandardSens/{solve,trade}/`. They discard the cache when BobLib,
the vehicle or the simulation tooling changes. So a rerun usually takes seconds.
The first section of [doe-reverse-engineering.md](doe-reverse-engineering.md)
says which `opt-*` tool answers which question.

Optimization uses ordinary package imports. From the repo root, run modules
such as `python -m optimization.response.solve_setup` without a custom `PYTHONPATH`.

## Visualizing a run

BobVis captures a run as a 3D scene; the app's Replay tab draws it. Full
reference: [`../visualization/README.md`](../visualization/README.md).

```bash
make visual-demo       # synthetic scene, no OpenModelica build needed
make visual-maneuver   # VehicleSim transient, simulated with geometry captured
make visual-rig        # four-post rig, same
make app               # then open the Replay tab
```

Each writes a `<name>_visual.yml` and `.npz` pair into `visualization/results/`,
and the Replay tab lists whatever it finds there. Every step goes through
`$(RUN)` like every other BobSim workflow.

A normal evaluation keeps only the scalar signals its metrics need, so it has
columns of KnC numbers and nothing to draw. `make visual-capture` (which
`visual-rig` and `visual-maneuver` wrap) re-runs one evaluation —
`VISUAL_EVAL=four_post|transient|ramp_steer|steady_state` — asking for the
MultiBody frames as well, then writes a matched `.npz` and template into
`visualization/results/`. The capture also keeps each tire's forces and records
the run's metrics CSV. The window then shows LLTD under each axle, a Tires tab
of friction circles, and a Metrics tab, and F1 lists the mouse and trackpad
controls. A scene captured before that has no Tires or Metrics tab until it is
re-captured. The templates in `visualization/visual_templates/` are stale: they
name `vis*` signals no pinned model emits. See
[`../visualization/README.md`](../visualization/README.md).

## Testing

```bash
make ci      # lint + typecheck + test — the fast gate, matches GitHub Actions
```

The regression story has three tiers, and mixing them up is the common mistake:

| Target | Reruns simulations? | Use it for |
| --- | --- | --- |
| `make test` | No | Default fast gate. Checks current artifacts + physical invariants. |
| `make regression-invariants` | No | Artifact-only sanity check. **Not** proof a model change is safe. |
| `make regression-baseline` | **Yes** | The real check. Rebuilds, reruns all four studies, compares against `tests/regression_baselines/default_vehicle_standard.yml`. |

Full baselines are excluded from GitHub CI because they exceed hosted runner
limits. Run `make regression-baseline` locally before trusting a physics change.

Only update a baseline when behavior changed *intentionally* and you have
reviewed the regenerated reports — see [`CONTRIBUTING.md`](../CONTRIBUTING.md).

For a fast check of the DOE pipeline with no OpenModelica toolchain:

```bash
make opt-doe-smoke
```

CI runs lint, type checking, and tests natively. The container job checks
OpenModelica and runs the DOE smoke tests.

## Cleaning

`make clean` removes everything BobSim generates: caches, builds, the compiled
model cache, results, OptSim populations and the frontend build. It keeps
`.venv`, editor settings and the app data in `app/user_data/` (saved vehicles,
simulation presets, settings, workspaces and saved results), except its cache.
The next build compiles the models again, which takes minutes.

A Docker run on Linux can leave root-owned files. If the host cannot delete
them, `make clean` runs again in the container.

## Desktop packaging

Build the BobSim desktop deploy artifact:

```bash
make deploy
```

Deploy builds the desktop wrapper with the Python backend bundled. It does not
package simulation executables, reports, or app caches. The app generates those
on the user's machine. Deploy outputs are
written under `common/deploy/dist/BobSim/`.

Package the current local artifact for release:

```bash
make deploy-package DEPLOY_VERSION=2026.06.27
```

Clean, build, package, and optionally upload the current machine's native
release artifact:

```bash
python common/deploy/deploy.py --release --install-deps --version 2026.06.27
python common/deploy/deploy.py --release --install-deps --version 2026.06.27 --upload-release
```

PyInstaller can only build for the operating system it runs on, so Docker can
only make the Linux build. `make deploy-linux` builds the frontend, then builds
and smoke-tests the Linux release in an Ubuntu 22.04 image
(`common/deploy/docker/linux.Dockerfile`). The host needs only Docker, and the
bundle runs on glibc 2.35 or newer. Windows and macOS builds run natively and
need [uv](https://docs.astral.sh/uv/getting-started/installation/); without it,
`--install-deps` stops with that link. The `Release Builds` GitHub Actions
workflow makes all three when a `v*` tag is pushed or when the workflow is run
manually. The release source and build tooling live on
`main`. Generated `.exe`, `.app`, `.zip`, `.tar.gz`, and checksum files are
attached to the GitHub Release and excluded from Git.

To generate a platform asset from another machine:

```bash
git fetch --tags
git checkout v2026.06.27
uv sync --locked --group deploy
uv run python common/deploy/deploy.py --release --version 2026.06.27 --upload-release
```

Uploading requires the GitHub CLI (`gh`) to be installed and authenticated.

## Driver FMU for BobDIL

`make build-lite` runs the pinned BobLib exporter on a Linux x86-64 host with the OpenModelica and native toolchain described in [BobLib export tools](../engines/boblib/Tools/README.md). Each build needs a fresh directory. The default is `Build/driving` or `$BOBSIM_OUT/driving`. BobDIL can import the resulting `LiteDirect.fmu` from the Garage.

```sh
make build-lite LITE_LOW_SPEED=1 LITE_OUTPUT_DIR=Build/practice
```

The default calibration comes from BobLib's bellcrank and stabilizer EV with a clutch LSD and outboard brakes. `LITE_CONFIG=recipe.json` supplies nested BobLib record overrides such as `{"pVehicle":{"brakes":{"frontBrakeBias":0.65}}}`. The export reports unsupported parameters. The full study vehicle YAML has more architecture and initialization choices than this exporter supports. An explicit `BOBSIM_VEHICLE` stops this target to avoid silently applying a different vehicle.

`LITE_LOW_SPEED=1` enables the shorter MF52 transient below 2 m/s. BobSim verifies the build hash, FMI interface, interpolation capability, driving inputs, pose, speed, handwheel angle and torque and four tire loads before reporting the archive.

## Native and DAE artifacts

`make binaries-plan` lists the vehicle configurations and formats.
`make binaries-build` prepares the artifacts locally. The separate
`make binaries-publish-plan` dry run shows the proposed publication.
The [representation benchmark](simulation-entrypoints.md#comparing-native-fmu-and-dae-runs)
compares equivalent plant exports on the same inputs.

## Precompiled geometry catalog

```bash
make knc-catalog-plan RUN= PYTHON=.venv/bin/python
make knc-catalog RUN= PYTHON=.venv/bin/python KNC_JOBS=2
```

The catalog uses the checked-out BobLib sources and builds **15** unique KnC
artifacts: six steerable front rigs (three suspension types × two brake paths)
and nine locked rear rigs (three types × three brake paths). Rear traction
reuses the rear differential-input artifact. Opposite-axle choices, differential
type, and rotor mechanics do not multiply the quasi-static catalog. Maneuver
artifacts retain their complete vehicle-architecture identities.

Successful builds are installed directly into `app/user_data/cache/native` for
the app to reuse. Each build must initialize and pass the runtime-parameter
contract and complete the full default sweep. Fresh-process probes then move an upper hardpoint and halve the heave
amplitude, checking the solved frame and motion rather than only parameter names. The manifest records the source fingerprint, generated wrapper,
platform, compiler, editable parameters, and runtime-file hashes. Failed builds
are reported individually; rerunning skips valid compiled artifacts.

`app/user_data/cache/knc_catalog/index.json` reports completion, per-artifact
bytes, total bytes, and compressed bytes. Its `.tar.gz` bundles contain the
hashed artifact directory and can be extracted under another matching host's
`cache/native` directory. They require compatible OpenModelica shared runtime
libraries; these archives are not standalone cross-platform installers. Logs,
archives, and the index are generated data and stay out of Git.

Use `python -m common.knc_catalog --build --jobs 2 --output PATH` to choose a
packaging destination. `--jobs` bounds concurrent compiler processes; two is the
default to limit compiler memory use.

Calibration is set before initialization, not compiled into a separate artifact
for each setup. Hardpoints, wheel geometry/alignment, actuation tables, tire
vertical compliance, steering calibration, and protocol parameters follow the
binary's validated setter contract. Derived values and structural choices are
not independent setters. Spring/damper tables retain the existing 64-point
capacity; increasing capacity or changing suspension/brake topology requires a
new build. Quasi-static rigs intentionally omit dynamic inertia/damping effects.

### Physical-time measurements

The steady-state and transient step studies accept a positive
`simulation.measurement_window_s` in seconds. A steady-state window of 0.5 s
or a step-response window of 0.1 s integrates each piecewise-linear channel
over that duration. The final sample defines the end of the window. A
duplicate event time uses the last sample. Incomplete windows fail the case.

The steady-state run manifest includes the window, channel extrema, standard
deviation, slope, parameter values and input digests. The final discrete
acceptance flag and Modelica termination event determine eligibility. The
step-channel metrics include the window duration, response spread and drift.
Omitting the setting preserves the calibrated final-value and 20-sample
protocols used by the existing regression reports.

### Steady-state continuation

With a sequence-capable VehicleSim, `simulation.steady_state_strategy: continuation`
runs one process per speed. A zero lateral-acceleration hold precedes up to 63
requested targets in sweep order. Each transition retains the vehicle and
controller states. The target order can affect the measured result. The
default strategy, `independent`, starts each point separately.

Each point needs an ordered acceptance event and a complete settled window
immediately before the event. The window defaults to 0.5 s and the output
interval is at most 2 ms. The hold must cover that window. The sequence
inherits the case wall timeout unless `simulation.sequence_timeout_s` is set.
A normal vehicle limit preserves previously accepted rows and marks the
remaining requests incomplete. The raw run directory includes
`sequence_points.json` with event times and per-channel measurements.
