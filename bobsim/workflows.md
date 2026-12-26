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
Modelica build fails. See [boblib-submodule.md](build/README.md).

## Docker vs. native

The Compose file lives in `app/desktop/docker/`. The `Dockerfile` stays at the
repository root, where the image workflow and lhre build it. `make` selects the Compose
file and keeps the repository root mounted at `/workspace`. For direct Docker
commands, use `docker compose -f app/desktop/docker/compose.yml -p bobsim`.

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
| `lap-*` | QSS lap and Michigan flying lap |
| `envelope-*` | GGV / YMD performance-envelope maps |
| `opt-*` | Sensitivity, response-surface, and DOE workflows |
| `visual-*` | Capture a run as a 3D scene for the app's Replay tab |
| `clean-*` | Remove generated artifacts |

## Standard studies

See [simulation-entrypoints.md](analyses/README.md) for fidelity and use-case context.

```bash
make standard-eval-all      # ramp steer + steady state + transient + four post
```

Builds are keyed on content (`bobsim/build/model_cache.py`): `standard-build` and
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

Output: `bobsim/analyses/mbd/generated_results/` (`*_report_metrics.csv`, `*_report.pdf`).

### Bring your own car and output folder

A team that keeps its car in its own repo runs BobSim on it without copying the
file in or regenerating records inside the BobLib submodule:

```bash
make standard-eval-all BOBSIM_VEHICLE=/path/to/vehicle.yml BOBSIM_OUT=/path/to/out
```

- `BOBSIM_VEHICLE` replaces `vehicle.yml` for every workflow that would have
  read it, through `vehicle_yaml_path()` and `active_vehicle()` in
  `bobsim/vehicle/vehicle_io.py`. Relative paths *inside* the file (`paths.boblib`,
  `paths.tire_templates`) still resolve against this checkout, and
  `paths.boblib` must still name `external/BobLib/BobLib`.
- With `BOBSIM_VEHICLE` set, the Modelica builds first run
  `python -m bobsim.build.modelica_generator <car> --stage <dir>`. That copies BobLib to
  `BuildBobLib/BobLib`, writes the car's records into the copy, and points the
  `.mos` scripts at it through `BOBSIM_BOBLIB`. The submodule stays as pinned.
  The model cache keys these builds on the staged copy's content, so an
  unchanged car restores instead of recompiling, and a car identical to the
  checked-in one shares its cached build.
- If the saved equilibrium belongs to another calibration, the default build
  stops. Staging requires an empty directory or a previous BobSim stage.
  Restaging replaces the folder contents. For a settling start, run
  `python -m bobsim.build.modelica_generator vehicle.yml --stage Build/Settling/BobLib --settle`,
  then `BOBSIM_BOBLIB="$PWD/Build/Settling/BobLib" omc bobsim/analyses/response/mbd/build_vehicle_sim.mos`
  from the repository root. Check suspension motion before the maneuver.
  This leaves the original equilibrium and the vehicle YAML intact.
- `BOBSIM_OUT` takes everything `bobsim/analyses/mbd/` would hold: `BuildBobLib/`,
  `generated_results/`, `results/`. Config paths under `bobsim/analyses/mbd/` move
  with it (`bobsim/studies/config_io.relocate_outputs`).
- The lap, envelope, vehicle review and optimization workflows write to the
  folders in `GENERATED_DIRS` (`bobsim/vehicle/vehicle_io.py`). With `BOBSIM_OUT` set,
  each keeps its repo-relative path under the output folder. For example,
  `bobsim/analyses/lap/results/` becomes `$BOBSIM_OUT/bobsim/analyses/lap/results/`.
  Other paths stay as written.
- These workflows read the standard report metrics (FourPost, steady state,
  transient) from where the reports write them: `generated_results/`, under
  `BOBSIM_OUT` when it is set. If the file is not there, they read the older
  `results/` folder (`report_metrics_path()` in `bobsim/vehicle/vehicle_io.py`). So a
  run under `BOBSIM_OUT` uses the metrics of your car and not the metrics in
  this checkout.
- The response DOE (`opt-standard`, `opt-solve`, `opt-trade`, `opt-refined`,
  `opt-search`) sweeps the car in `BOBSIM_VEHICLE`. It samples and compiles
  that car's record from the staged BobLib copy. It uses `BOBSIM_BOBLIB` when
  set, and otherwise stages the copy itself
  (`bobsim/optimization/response/pipeline/active_inputs.py`). Without
  `BOBSIM_VEHICLE` it ignores `BOBSIM_BOBLIB` and uses the pinned BobLib.
  `opt-solve` and `opt-trade` write their own config under
  `bobsim/optimization/Build/StandardSens/solve/` and `.../trade/`.
- With `BOBSIM_VEHICLE` or `BOBSIM_OUT` set, the sweep config is
  `bobsim/optimization/Build/_doe_config.yaml`, under `BOBSIM_OUT` when it is set.
  Only a run of the checked-in car into this checkout writes the committed
  `bobsim/optimization/response/configs/_doe_config.yaml`.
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
make RUN= lap-eval-qss          # optimized line and QSS speed profile
make RUN= lap-eval-transient    # repeat-checked Michigan flying lap
make RUN= lap-eval LAP_SCENARIO=both
```

With a [compatible build](#matched-lite-studies), `make RUN= lap-eval`
defaults to QSS. The [Michigan driver](analyses/lap/README.md) requires a
local BobDIL native host. Its course comes from the BobDIL marker set.

The standard study targets prepare the installed Setup automatically.
Explicit reduced DOF settings and an empty `FMU=` stop with migration
guidance. [Historical engines and results](results/archives/README.md)
remain available for reproducing earlier studies.

## Envelopes and sensitivities

See [simulation-entrypoints.md](analyses/README.md) for fidelity and use-case context.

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
`bobsim/optimization/Build/StandardSens/{solve,trade}/`. They discard the cache when BobLib,
the vehicle or the simulation tooling changes. So a rerun usually takes seconds.
The first section of [doe-reverse-engineering.md](optimization/README.md)
says which `opt-*` tool answers which question.

Optimization uses ordinary package imports. From the repo root, run modules
such as `python -m bobsim.optimization.response.solve_setup` without a custom `PYTHONPATH`.

## Visualizing a run

BobVis captures a run as a 3D scene; the app's Replay tab draws it. Full
reference: [`../bobsim/visualization/README.md`](visualization/README.md).

```bash
make visual-demo       # synthetic scene, no OpenModelica build needed
make visual-maneuver   # VehicleSim transient, simulated with geometry captured
make visual-rig        # four-post rig, same
make app               # then open the Replay tab
```

Each writes a `<name>_visual.yml` and `.npz` pair into `bobsim/visualization/results/`,
and the Replay tab lists whatever it finds there. Every step goes through
`$(RUN)` like every other BobSim workflow.

A normal evaluation keeps only the scalar signals its metrics need, so it has
columns of KnC numbers and nothing to draw. `make visual-capture` (which
`visual-rig` and `visual-maneuver` wrap) re-runs one evaluation —
`VISUAL_EVAL=four_post|transient|ramp_steer|steady_state` — asking for the
MultiBody frames as well, then writes a matched `.npz` and template into
`bobsim/visualization/results/`. The capture also keeps each tire's forces and records
the run's metrics CSV. The window then shows LLTD under each axle, a Tires tab
of friction circles, and a Metrics tab, and F1 lists the mouse and trackpad
controls. A scene captured before that has no Tires or Metrics tab until it is
re-captured. The templates in `bobsim/visualization/visual_templates/` are stale: they
name `vis*` signals no pinned model emits. See
[`../bobsim/visualization/README.md`](visualization/README.md).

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
written under `app/desktop/dist/BobSim/`.

Package the current local artifact for release:

```bash
make deploy-package DEPLOY_VERSION=2026.06.27
```

Clean, build, package, and optionally upload the current machine's native
release artifact:

```bash
python app/desktop/deploy.py --release --install-deps --version 2026.06.27
python app/desktop/deploy.py --release --install-deps --version 2026.06.27 --upload-release
```

PyInstaller can only build for the operating system it runs on, so Docker can
only make the Linux build. `make deploy-linux` builds the frontend, then builds
and smoke-tests the Linux release in an Ubuntu 22.04 image
(`app/desktop/docker/linux.Dockerfile`). The host needs only Docker, and the
bundle runs on glibc 2.35 or newer. Windows and macOS builds run natively and
need [uv](https://docs.astral.sh/uv/getting-started/installation/); without it,
`--install-deps` stops with that link. The `Release Builds` GitHub Actions
workflow makes all three when a `v*` tag is pushed or when the workflow is run
manually. The release source and build tooling live on
`main`. Generated `.exe`, `.app`, `.zip`, `.tar.gz`, and checksum files are
attached to the GitHub Release and excluded from Git.

The packaged workflow check uses a short BobLib steering maneuver when
the host has verified front and rear KnC and maneuver artifacts for the
default vehicle. `BOBSIM_NATIVE_SMOKE=1` builds missing artifacts on a
configured host. The check stages binaries in its temporary home and verifies
the edited mass, signals, report and replay. Hosts without prepared artifacts
use the portable racing-line check, also selectable with `BOBSIM_NATIVE_SMOKE=0`.

To generate a platform asset from another machine:

```bash
git fetch --tags
git checkout v2026.06.27
uv sync --locked --group deploy
uv run python app/desktop/deploy.py --release --version 2026.06.27 --upload-release
```

Uploading requires the GitHub CLI (`gh`) to be installed and authenticated.

## Driver FMU for BobDIL

`make build-lite` runs the pinned BobLib exporter on a Linux x86-64 host with the OpenModelica and native toolchain described in [BobLib export tools](../external/BobLib/Tools/README.md). The managed build checks the source revision, solver files and FMU before reuse. A changed or damaged managed build is replaced after its replacement passes validation. Custom recipes need a fresh directory. The default is `Build/driving` or `$BOBSIM_OUT/driving`. BobDIL can import the resulting `LiteDirect.fmu` from the Garage.

```sh
make build-lite LITE_LOW_SPEED=1 LITE_OUTPUT_DIR=Build/practice
```

The default calibration comes from BobLib's bellcrank and stabilizer EV with a clutch LSD and outboard brakes. `LITE_CONFIG=recipe.json` supplies nested BobLib record overrides such as `{"pVehicle":{"brakes":{"frontBrakeBias":0.65}}}`. The export reports unsupported parameters. The full study vehicle YAML has more architecture and initialization choices than this exporter supports. The base build is independent of the study YAML. `make build-lite-setup` applies `BOBSIM_VEHICLE` or the default `vehicle.yml`. A custom recipe and an explicit study YAML cannot be combined.

`LITE_LOW_SPEED=1` enables the shorter MF52 transient below 2 m/s. BobSim verifies the build hash, FMI interface, interpolation capability, driving inputs, pose, speed, handwheel angle and torque and four tire loads before reporting the archive.

## Native and DAE artifacts

`make binaries-plan` lists the vehicle configurations and formats.
`make binaries-build` prepares the artifacts locally. The separate
`make binaries-publish-plan` dry run shows the proposed publication.
The [representation benchmark](analyses/README.md#comparing-native-fmu-and-dae-runs)
compares equivalent plant exports on the same inputs.

## Compiled GGV, YMD and lap studies

The native studies run the full BobLib multibody equations on Linux. The
reference vehicle uses the BobLib double wishbone stabilizer record at both
axles, rotor effects, a clutch differential and outboard brakes. Its calibration
comes from the submodule. Neither the active Setup nor changes to vehicle.yml
alter this reference. An explicit BOBSIM_VEHICLE setting stops the command.

```bash
make native-ggv
make native-lap
make native-ymd
```

The first run compiles on the execution host. GGV and the lap share a
three-input DAE export. YMD adds a fourth input for the yaw holding torque.
With OpenModelica, GCC and the Python dependencies installed locally,
`make RUN= native-lap` runs directly on the host. Existing trusted local
packages can be selected with `DAE=/path/to/package`. They must match the
49-state trim layout. A custom lap also needs `NATIVE_WIDTH` in metres.

The quick preview solves four axial directions at 6, 10, 13, 14, 30 and
35 m/s. Straight segments join the computed drive, braking and cornering
limits. This coarse polygon leaves combined-load behavior unresolved.
YMD defaults to a 117-point grid at 15 m/s. The steering coordinate is
handwheel angle in degrees. The yaw moment is opposite the applied holding
torque.

```bash
make native-ymd SPEEDS="10 15 20" WORKERS=3
make native-ggv SPEEDS="6 8 10 15 20 25 30 35 40" DIRECTIONS=8
make native-lap SPEEDS="6 8 10 15 20 25 30 35 40" DIRECTIONS=8 ALLOW_INNER=1
```

### Matched Lite studies

The [Lite driving FMU](architecture.md#lite-driving-interfaces) supplies a
model-specific residual library for GGV and YMD. The QSS lap combines the
resulting radial GGV and a racing line. Both the [app](../app/README.md#lite-studies)
and CLI use the same study engine. The driving build has 49 states and the
comparison uses scalar rotor inertias. The commands below use the saved Setup.

```bash
make build-lite LITE_LOW_SPEED=1 LITE_OUTPUT_DIR=Build/driving
make RUN= envelope-ymd FMU=setup SPEEDS=15
make RUN= envelope-ggv FMU=setup SPEEDS=15 AY_MAX=14.4 AY_POINTS=321
make RUN= lap-eval-qss FMU=setup
```

The first command builds or verifies the base export. This step is optional
because the study targets prepare it on demand. `LITE_BASE` selects a different
directory. The default `FMU=setup` applies the vehicle YAML. A named archive
such as `FMU=Build/driving/LiteDirect.fmu` retains its embedded calibration.
`FMU=setup` maps `vehicle.yml` or `BOBSIM_VEHICLE` onto the compiled parameter
record. The [Practice EV layout](../app/desktop/practice-ev.md#scope) fixes the suspension architecture,
driveline and brake placement. The build checks fixed calibration fields
before packaging a vehicle.

`make build-lite-setup` packages the calibration separately. Changed vehicles
are cached under `vehicles/<hash>/` in the native result directory alongside
`setup.json` and `recipe.json`. An explicit `LITE_OUTPUT_DIR` selects a fresh
destination for this command.

The first run compiles the comparison vehicle from the adjacent
`Build/driving.native/model/source` snapshot. For a relocated FMU,
`FMU_SOURCE` selects that directory. BobSim checks the source hashes
in the archive. GGV and lap share a build. YMD has a separate reference
with a world-vertical holding torque. In Lite the same torque enters the
three angular momentum equations in body coordinates.

The standard envelope and QSS targets use the compiled solvers by default.
The GGV default is 321 lateral samples from −14.4 to 14.4 m/s² at 15 m/s.
`DIRECTIONS=8` selects a radial map instead. The FMU lap uses eight directions
per speed at 6, 10, 13, 14, 15, 30 and 35 m/s. Four diagonal directions
capture combined drive and braking in both turns. Four directions
provide an axial preview. Finer grids can expose additional local extrema
and solver failures. Unresolved rays stop publication. Setup and Study vehicles supply the
nominal outside-tire width with the wheels straight ahead. An explicit
FMU requires `NATIVE_WIDTH` in metres for QSS.

For a paired run, every requested point must agree on clutch mode and the type of limit.
The numerical tolerances are 10⁻⁶ m/s² for acceleration, 0.001 N for
each normal load, 0.001 N·m for yaw moment, 10⁻⁶ for each control in
its native units and 0.0001 s for lap time. These checks measure agreement
between the two models. A successful run records the largest differences
in `parity.json` and publishes the CSV and `summary.json`. A failed
comparison leaves diagnostics and blocks publication.

| Validation | Computation |
| --- | --- |
| `VALIDATION=auto` (default) | Lite alone inside a qualified range. A new range triggers a paired run. |
| `VALIDATION=paired` | Compare each requested operating point against Full MBD. |
| `VALIDATION=qualified` | Require prior evidence for the whole range before solving. |

The [comparison fingerprint](interfaces/equations/cache.py) includes
the Python build and the NumPy and SciPy versions. A change to any of them
requires a fresh paired run. Each run's `source.json` records the versions
used to generate it.

For fixed lateral sweeps and YMD, a paired run covers the interval between
its lowest and highest speed. Fixed lateral sweeps can change sample spacing
inside the checked acceleration range. A radial GGV or lap requires prior
comparison at each requested speed and direction. Intermediate speeds can
change the clutch solution even when both models predict the same lap time.
New radial speeds trigger a paired run that reuses cached limits. For example, 16 directions cover the angles of an eight-direction
map, while 12 directions share only its axes. Axial and combined maps have
separate qualifications. A new grid still solves
the equations at each missing point. The prior comparison supplies evidence
for the model pair, without measuring errors on those new points.

For example, a paired GGV at 10 and 20 m/s with 321 samples per speed can
qualify a 101-sample grid at 16 m/s within the same lateral range.

```bash
make RUN= envelope-ggv FMU=Build/driving/LiteDirect.fmu SPEEDS="10 20" VALIDATION=paired
make RUN= envelope-ggv FMU=Build/driving/LiteDirect.fmu SPEEDS=16 AY_MAX=10 AY_POINTS=101 VALIDATION=qualified
```

`NATIVE_OUT` selects the shared results directory. The comparison record and
its `parity.json` must remain there. A failed comparison retires earlier
qualifications for that solver pair and study. `REFRESH=1` requests fresh Lite
solutions and recomputes the minimum-curvature line. `study_s` measures
the selected study and `wall_s` includes any reference solve, preparation
and validation.

The native lap runner stores minimum-curvature gate offsets separately
from the acceleration map. The track contents, vehicle width, margin,
sampling step and solver versions determine whether it can reuse them.
The saved `cached_line` flag records that decision. Each run solves a new
speed profile. The summary separates map generation or retrieval (`ggv_s`),
line construction (`line_s`) and the fixed-line solve (`qss_s`). Module
loading and file I/O also contribute to the overall time.

Without an FMU, the `native-*`
targets use the spatial-rotor reference. The standard envelope and QSS targets
use YAML workflows when a local driver build is absent.

#### Front suspension range

The supported driver build fits the front actuation geometry over
−0.14 to 0.18 radians of wishbone rotation. At high downforce, the loaded
outside wheel can exceed the upper limit. **Front suspension fit → Refit to
0.20 rad** or `WIDE_FRONT_FIT=1` generates a separate numerical fit from
the same suspension parameters during initialization. The original FMU
and its range remain unchanged. The wider fit has its own comparison record.

```bash
make RUN= lap-eval-qss FMU=setup NATIVE_WIDTH=1.42 DIRECTIONS=16 WIDE_FRONT_FIT=1
```

The range applies to radial GGV and lap studies. Both fits use the same
number of polynomial intervals. A failed solve can use the original
fit to initialize the extended model. All published limits and mode checks
come from the selected model. A finer angular grid can still leave gaps.

#### Replaying the comparison

The local integration test expects a qualified Setup GGV and YMD at 15 m/s
and the eight-direction Michigan lap on the default speed grid. With the
driver build and native results available, the test repeats fresh Lite
solves with DynPy and KinPy imports disabled, then checks the cached CSVs
byte for byte. A separate batch creates linked analyses, runs the jobs
against an isolated vehicle and checks their saved plots, reports and
the exact GGV passed to the lap solver.

```bash
BOBSIM_TEST_LITE_BASE=Build/driving \
BOBSIM_TEST_LITE_RESULTS=bobsim/analyses/envelope/Build/native \
python -m pytest -q tests/test_compiled_integration.py
```

### Fixed lateral acceleration

For the 49-state clutch differential reference, a signed sweep solves the
local drive and braking extrema independently at each prescribed lateral
acceleration. The following grid covers nine speeds with 321 samples per
speed and 0.09 m/s² between adjacent samples.

```bash
make native-ggv SPEEDS="10 12 15 18 20 22 25 28 30" AY_MAX=14.4 AY_POINTS=321
```

`AY_MAX` sets the magnitude in m/s² on both sides of zero. `AY_POINTS` is
the total odd sample count including zero. Each turn direction has its own
continuation history. The initial radial solves supply starting states.
The solver then follows full pedal, stationary longitudinal acceleration
or clutch breakaway. Each root must satisfy the vehicle equations, tire
load and control checks, and remain unchanged through discrete event
iteration. Failed samples stop publication of the table. Completed halves
are cached by source, calibration, speed and grid. `REFRESH=1` recomputes
them. The numerical results in `ggv.csv` and `sections.json` are separate
from the timings in `summary.json`.

The grid endpoints describe the requested range. The car may sustain
higher lateral accelerations. This workflow is limited to GGV studies
because treating a requested range as a cornering limit would bias lap
times. Local extrema on the selected branches carry no global optimality
or transient stability guarantee.

A matching trusted FMI 2.0 Model Exchange export can evaluate the solved
states independently.

```bash
python -m bobsim.interfaces.equations.verify_fmu /path/to/ggv-run /path/to/vehicle.fmu
```

The check requires the same state ordering, control inputs, parameters
and differential as the native export. It compares path accelerations,
four wheel loads, differential mode and the quasi-steady equations after
event iteration. The FMU supplies derivatives at the stored states.
This check does not re-optimize the limits or test transient reachability.

### Radial search

A failed boundary solve leaves the strict map incomplete. The next run
retries missing directions. With `ALLOW_INNER=1`, a ray that reached a
numerical limit may use its last feasible point after the residual and
friction checks pass. The summary lists every such speed and angle under
`feasible_only`. These are estimates for exploration. A missing physical
point still stops the study.

The reference QSS lap uses the 2019 Michigan track, a minimum-curvature line, 1.42 m
reference vehicle width and 0.15 m clearance per side. A boundary CSV can be
selected with `TRACK`. The speed profile uses the compiled calibration's
power limits. The Setup workflow derives width from the current vehicle.
A lap below the speed grid stops with a diagnostic. A lap reaching the
top speed of the grid sets `grid_limited`. A time-history driving simulation
uses the [Lite driver](analyses/lap/README.md).

Each run prints its directory under `bobsim/analyses/envelope/Build/native`.
It contains source hashes, a summary and the GGV, YMD or lap CSV. The summary
separates export preparation from study time, records the package path and
reports the number of reused points or slices. Up to six workers run independent
GGV batches or YMD speeds concurrently by default. `WORKERS` accepts values
from 1 to 8. BobSim limits concurrency to the available CPU and memory budget
and respects `BOBSIM_MAX_WORKERS`.
The lap also saves the actual GGV table and
signed boundary points. BOBSIM_OUT relocates the results and cache together.
Changing track or line inputs reuses solved rays. Changing speeds or angular
resolution reuses the matching subset. YMD reuse requires a complete speed
slice. `REFRESH=1` repeats the numerical solves with the same compiled model.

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

Use `python -m bobsim.build.knc_catalog --build --jobs 2 --output PATH` to choose a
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


### SHARK suspension comparison

`make shark-overlay SHARK=path/to/export` compares unloaded heave, roll
and pinion sweeps from BobLib's native axle rigs. The first run builds
missing rigs. A separate geometric check lives in the test suite.
