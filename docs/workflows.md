# Workflows

`make help` is the authoritative target list. This doc covers the parts that
aren't obvious from the target names.

## First run on a fresh clone

```bash
make init          # git submodule update --init --recursive  ← do not skip
make docker-build  # OpenModelica + requirements.txt
make app           # in Docker, http://127.0.0.1:8765
```

`make init` is not optional. Without it BobLib is empty or stale and every
Modelica build fails. See [boblib-submodule.md](boblib-submodule.md).

## Docker vs. native

Container definitions live in `common/deploy/docker/`; `make` selects the Compose
file and keeps the repository root mounted at `/workspace`. For direct Docker
commands, use `docker compose -f common/deploy/docker/compose.yml -p bobsim`.

Makefile auto-detects context: inside container (`/.dockerenv` exists) targets run directly; outside they wrap in `docker compose run --rm` (the `RUN` variable).

| Target | Runs on | Needs on host | Needs in container |
| --- | --- | --- | --- |
| `make app` | Container (`app` service) or host with `RUN=` | — | Auto-built |
| `make deploy-*` | Host (not in `RUN`) | `requirements.txt` installed | — |
| `make visual-*` | Container (in `RUN`) | — | Auto-built |
| `make lint`, `make test`, `make typecheck` | Container (in `RUN`) | — | Auto-built |
| `make standard-*`, `make envelope-*`, `make opt-*` | Container or host | `omc` on `PATH` (OpenModelica) | Auto-built |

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

Builds are incremental: `standard-build` and `standard-build-four-post` are
file targets that only recompile when the corresponding `.mo` model, the `.mos`
build script, or `BobLib/package.mo` changes. If a build seems stale after
editing something else in BobLib, that dependency list is why — touch the model
or run `make clean-standard`.

Individual studies:

```bash
make standard-eval-ramp-steer
make standard-eval-steady-state
make standard-eval-transient
make standard-eval-four-post   # uses the separate FourPostSim executable
```

Output: `simulations/mbd/generated_results/` (`*_report_metrics.csv`, `*_report.pdf`).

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

`make clean` only removes Python/tool caches. Generated workflow artifacts need
the specific targets (`clean-app`, `clean-standard`, `clean-envelope`,
`clean-opt`, `clean-visual`) or `clean-all`.

`clean-owned` exists because Docker-run workflows can leave root-owned files on
Linux hosts; it re-enters a no-network container to delete them. It no-ops if
the image isn't built.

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

PyInstaller deploy artifacts are built per operating system. A local Linux build
creates the Linux executable. Windows and macOS release assets are generated by
the `Release Builds` GitHub Actions workflow when a `v*` tag is pushed or when
the workflow is run manually. The release source and build tooling live on
`main`. Generated `.exe`, `.app`, `.zip`, `.tar.gz`, and checksum files are
attached to the GitHub Release and excluded from Git.

To generate a platform asset from another machine:

```bash
git fetch --tags
git checkout v2026.06.27
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -r common/deploy/requirements.txt
python common/deploy/deploy.py --release --version 2026.06.27 --upload-release
```

Uploading requires the GitHub CLI (`gh`) to be installed and authenticated.


## Native maneuver result capture

Native response studies capture requested analysis signals, termination status,
and replay geometry by default. This avoids writing tens of thousands of protected
model variables at every solver step. `simulation.variable_filter` adds diagnostic
signals to that required set; use `".*"` explicitly for whole-model diagnostics.
Output filtering does not change the equations, integration tolerances, or solver
step selection.

Native response jobs fail when any requested case fails, even if the successful
cases produced a partial report. Partial reports remain available for diagnosis;
they do not qualify the study as complete or allow a dependent study to proceed.
Steady-state points also require the Modelica termination event confirming the
completed settling hold. A successful process exit or a true condition in the
last sampled row is insufficient. The runner retains the termination message and
time separately because suppressed event output can leave the final CSV sample
just before the acceptance event.
The runner resolves maneuver parameters against the executable's initialization
XML, supporting both current `driver.*` and legacy `vcu.*` names. Cases using only
default values omit the override-file flag because OpenModelica rejects an empty
override file.

Native maneuver runs default to the hybrid nonlinear solver without forced sparse
routing. Explicit nonlinear-solver and routing flags are preserved. The experimental
BobLib solver-cache wrapper remains opt-in and is not enabled by normal app runs.

BobLib's constant-friction differential clutch removes the one-row external
friction table and scales the algebraic acceleration coordinate to improve
nonlinear solve conditioning. It retains the standard torque and velocity events,
including smooth-load breakaway, distinct static and sliding limits, and adds
neither creep nor a velocity reset.
Rebuild source-matched native artifacts after updating BobLib; old binaries do not
contain the correction.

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

## Complete native binary catalog and S3 publication

`make binaries-plan` lists every structural combination: 864 maneuver and 30
axle KnC models per host platform. The default requested formats are `native dae`:
an executable and an index-reduced native DAE package for each model. Use
`BINARY_FORMATS=native` for an executable-only catalog. Maneuvers always include rotor effects.
Each axle includes upper/lower rod attachment;
rear traction shares the rear differential-input KnC binary. Calibration remains
subject to the native runtime parameter contract; enumerating architectures does
not prove that every possible calibration is runtime-editable or physically valid.

Run on a host with OpenModelica, the required Modelica libraries, Python dependencies,
and AWS CLI configured (the upload defaults to the `rhorvath02` profile;
override with `BINARY_PROFILE`):

```sh
make binaries-release PYTHON=.venv/bin/python BINARY_JOBS=2
```

This builds/reuses cached artifacts, packages their files, and uploads to
`bobdyn-binaries-prod` under `native/v1`. Override `BINARY_BUCKET`, `BINARY_PREFIX`,
and `BINARY_OUTPUT` as needed. Build concurrency is bounded; expect a substantial
build and storage requirement. Failed entries leave logs and an incomplete index;
rerunning reuses successful native builds. Nothing is deleted from S3.

Separate stages are `binaries-build`, `binaries-publish-plan` (local validation and
upload preview), and `binaries-publish`. Publishing requires a complete, current,
checksum-valid catalog containing every requested format. A schema-v1 catalog
must be regenerated; its executable cache can still be reused when current.
Archives use content hashes in their object keys; an
immutable catalog is uploaded last and its CloudFront URL is printed. Grant the
publishing identity PutObject access to the chosen prefix; keep the bucket private
and serve downloads through the existing CloudFront OAC. AWS credentials are never
stored in catalog files.

The index reports exact raw/compressed totals and per-entry validation results.
KnC runs calibration/protocol checks; maneuvers currently pass native initialization,
not an exhaustive transient/physics validation. A complete build is not a physics
certification. Builds target only the host OS/architecture and require compatible
OpenModelica shared libraries; this does not create portable Windows/macOS bundles
or bundle those dependencies. Catalogs are hashed but not cryptographically signed.
Automatic BobSim download/install and release-channel discovery are separate work.

The schema-v2 catalog groups format-specific archives under one model identity.
`common/model_bundles.py` owns format orchestration; `common/native_artifacts.py`
owns executable compilation; `common/dae_artifacts.py` owns DAE caching and
acceptance. Both formats use the exact same generated Modelica wrapper. The DAE
identity additionally covers compiler/runtime ABI, bridge/API source hashes and
optimization settings. DAE files live under `cache/dae/<hash>/system`; archives
include generated residual C, headers, variable/sparsity metadata, the Modelica
wrapper, shared library, and Python API. Object files are omitted.

The DAE package exposes `F(t,x,xdot,z,u)` after OpenModelica index reduction,
not the unreduced symbolic model. Preparation checks relocation, initialization,
fixed-mode consistency and finite sparse Jacobians in a fresh process. It does
not certify steady-state behavior or every calibration/architecture. DAE support
currently requires Linux and compatible installed OpenModelica shared libraries.
An exported maneuver driver has no independent YMD control inputs; integrating
the dedicated YMD formulation into per-vehicle studies remains separate work.

Individual builds can request formats explicitly:

```sh
python -m common.native_artifacts --selection '<architecture JSON>' --kind maneuver --formats native dae
```

The format map is intended to include `fmu` next. FMU export already exists in
BobLib's standalone tooling, but pairing it with these exact experiment wrappers
and calibration contracts is not implemented. Requesting it here fails explicitly.
This catalog identifies structural models; it does not automatically create a
DAE export for every saved app vehicle or prove executable runtime overrides also
work in the DAE. Those require a validated configuration binding in the study runner.

## Comparing model representations

### Native run archive contract

The shared maneuver runner writes `manifest.json` with `schema_version: 1`
before preparing a case. Its terminal `status` is `succeeded`, `failed`, or
`cancelled`; timeout and preparation failures also leave a terminal record and
retain available diagnostics. `wall_seconds` measures preparation, execution
and result extraction together. Compilation is outside this interval.

Every launched case retains the exact command, explicitly requested numerical
options, allowed numerical environment settings, executable hash, discoverable
OpenModelica library hashes and explicit preload-library hashes. Missing options
mean runtime defaults; they must not be presented as a known solver policy.
These hashes identify observed files, not a complete portable dependency bundle.
`failure` carries a code, phase, exception type and message. Recoverable IDA
small-step retries are distinct from fatal CVODE assertions.

Execution status and study acceptance remain separate: `succeeded` does not
certify equilibrium, a complete operating envelope, physical validity, or
agreement with another representation. Study metrics and acceptance gates own
those decisions. Preserve rejected runs for diagnosis instead of presenting their
partial trajectories as completed study results.

The direct-DAE/CVODE maneuver investigations use explicit experimental adapters
from BobLib's `Tools/native/runtime_corrections.py`. Their build manifests and
run-level preload hashes distinguish them from the installed runtime. See
[`engines/boblib/Tools/README.md`](../engines/boblib/Tools/README.md#experimental-native-solver-corrections)
for the source guards and current limitations. These candidates do not change the
app's default runtime or establish the earlier standalone benchmark's results.

### Representation benchmark

Build one source-matched standalone plant in all three representations:

```sh
.venv/bin/python -m simulations.benchmarks.representations build --output temp/representation_profile
.venv/bin/python -m simulations.benchmarks.representations profile --output temp/representation_profile --nonlinear-solver hybrid
```

The benchmark uses the shipped stabilizer/bellcrank vehicle, clutch LSD, outboard
brakes and enabled rotor mechanics. It does not read or change the active app
vehicle. Physics source hashes, exact wrapper, platform and compiler are locked
in `identity.json`; changed sources require a new directory. Official BobLib
exporters own compilation and calibration validation. Two compilation jobs are
used; profile workers run serially with one BLAS thread, pinned to the same
logical CPU. Runtime-library and artifact-byte hashes are also locked before
measurement and rechecked afterward.

Default cases start at 15 m/s and run for two seconds at a 2 ms output interval
and 1e-6 requested relative tolerance. Coast, constant 0.2 rad steering-wheel
command and constant 0.1 accelerator command separate baseline, lateral and drive
loads. The command remains constant for the entire case, avoiding the otherwise
different input interpolation of native CSV and FMI CS. These are short open-loop
transients, not complete maneuver studies or evidence of steady state.

Repeated timings compare native DASSL and FMU CS using its bundled CVODE.
Select the nonlinear solver explicitly: the app uses `hybrid`. Omitting
`--nonlinear-solver` measures the installed runtime's implicit default instead.
In the measured OpenModelica 1.27.0-cmake installation, the ordinary executable
defaults to `mixed` (homotopy followed by hybrid fallback), while the FMU's minimal
runtime defaults to `homotopy`. These policies change algebraic solve cost even
when outputs agree; record them separately from the integrator and export format.
Use `--native-solver cvode --nonlinear-solver homotopy` to compare native execution
with the FMU's integrator family and nonlinear-solver selection. This reuses the
same executable; it does not rebuild or change the model. `--tolerance 1e-7`
tightens the requested integration tolerance for both representations while
keeping the output-agreement gates unchanged. The report names the selected
native integrator as its reference.
The generated DAE executable is probed once per case with IDA. On the measured
OpenModelica installation it fails its initial linear solve, so those observations
remain failed capability checks, not simulation timings. A single native IDA capability probe is also retained: the
ordinary export has no dynamic Jacobian sparsity, and the installed OpenModelica
1.27.0-cmake runtime rejects its default sparse route and crashes in the dense fallback.
It is not included in repeated timing comparisons. The DAE export supplies
residual sparsity and is probed with IDA/KLU and colored numerical Jacobians; native DASSL
and FMU CVODE use dense internal numerical integration Jacobians. The API-level DAE residual/Jacobian/linear-solve and
FMU ME derivative timings are separate microbenchmarks: they do different work
and cannot stand in for complete simulation times. The Python DAE bridge is not
used to integrate the transient. DAE and native/FMU compilation policies also
differ; recorded metadata is authoritative. This first comparison describes the
existing pipelines, not an isolated measurement of container-format overhead.

`--repeats 3 --duration 2 --timeout 90` controls the bounded profile. Each run uses
a fresh process; filesystem caches are warm. The order is deterministically
shuffled. Further repeats of a failed case/runtime are skipped and recorded as
skipped. An interrupted queue can be resumed without rerunning completed work:
`python -m simulations.benchmarks.representations resume --output BUILD_DIR --request MEASUREMENTS_DIR`.
Resume requires unchanged model artifacts and runtime-measurement code. `protocol.json` captures inputs and environment; each worker retains
its command, logs, trajectory and phase timings. `summary.json` contains the full
measurements and agreement errors; `report.md` is the compact timing table.
Compilation time is reported separately in the artifact metadata. FMU metadata
parsing/extraction, instantiation, initialization, stepping and output reads are
measured separately. Native `LOG_STATS` / `LOG_STATS_V` logs retain solver work.

Comparison includes initialization through the endpoint on the common output
grid, with the last row retained at duplicate event times. Missing endpoints,
nonfinite values and differences beyond the declared per-signal comparison
limits fail agreement. The limits are numerical comparison gates taken from the
standalone verifier, not vehicle measurement uncertainty or solver error bounds.
A failed or nonmatching run never qualifies as an equivalent-result speedup.

### Reference profile, 2026-11-29

The default two-second fixture on the local OpenModelica 1.27.0-cmake host gave
these median fresh-worker times, with three completed repeats per reported value:

| Case | Native DASSL, explicit hybrid | Native DASSL, implicit mixed | FMU CS, CVODE |
| --- | ---: | ---: | ---: |
| Coast | 18.86 s | 8.09 s | 11.09 s |
| Drive | 45.22 s | 19.01 s | 11.79 s |
| Steering | 90 s timeout | 180 s extended timeout | 17.60 s |

Coast and drive trajectories pass the comparison gates across policies. One
additional native DASSL/KINSOL steering diagnostic completed in 71.99 s of
executable wall time and agrees with all three latest FMU steering trajectories.
That single diagnostic establishes an additional numerical comparison, not
repeatable KINSOL performance. The fixture uses the standalone reference plant,
not the app's current calibration or a complete study; these numbers are not
app maneuver runtimes. Export format, integrator, nonlinear solver and compiler
policy are all recorded because they are distinct experimental factors.

For hybrid, nonlinear block 20836 (37 tearing variables representing 1,430
equations) accounts for about 95% of logged native runtime; its Jacobian work
alone accounts for about 78%. The implicit mixed policy reduces that work with
the same executable and matching trajectories. FMU output sampling costs only
about 0.03 s; nearly all its run time is inside compiled `doStep`, whose internal
costs were not separated by this profile. Native event-handling timers include
zero-crossing equation work even in cases with no actual events.

The DAE API has 49 states, 2,569 algebraics and 31,539 Jacobian nonzeros. At its
consistent initial point, a residual takes 0.17 ms, the colored Jacobian 21.55 ms,
sparse factorization 3.44 ms and a solve using that factorization 0.15 ms. Initial
outputs agree with the native plant. Its generated IDA executable still fails
initial linear setup, so there is no accepted full-transient DAE timing.
Establish that integration path and steering robustness before changing
production defaults; then target repeated Jacobian construction and reuse.

The subsequent native-integrator comparison found a better candidate for this
reference fixture: **CVODE with the mixed nonlinear solver and requested
tolerance 1e-7**. It uses the same executable and model equations. Reproduce it
with `--native-solver cvode --nonlinear-solver mixed --tolerance 1e-7`.
Three fresh native runs per case passed all 27 pairwise comparisons against
three FMU reference runs per case at the same tighter tolerance. The reference
FMU batch preceded the native batch on the same pinned CPU; they were not
interleaved. Median worker times were:

| Case | Native CVODE, mixed | FMU CS, CVODE |
| --- | ---: | ---: |
| Coast | 14.05 s | 14.40 s |
| Drive | 18.46 s | 15.09 s |
| Steering | 19.31 s | 22.01 s |

These remain two-second reference-plant transients, not full app study timings.
The maneuver configuration already supports the corresponding settings:

```yaml
simulation:
  solver: cvode
  nonlinear_solver: mixed
  tolerance: 1.0e-7
```

This is a candidate for maneuver-suite validation, not a changed app default.
Pure `homotopy` is not an interchangeable shortcut: with CVODE at 1e-7 it
completes steering but produces coast/drive lateral-acceleration spikes that
fail the unchanged output-agreement gates. DASSL with pure homotopy also times
out on steering. Retain the full mixed policy when reproducing the candidate.
The remaining dominant cost is still the coupled block's Jacobian evaluations;
these configuration results do not establish that Jacobian reuse is safe across
changing states, inputs or friction modes.

### Maneuver runtime investigation, 2026-11-29/30

The saved app vehicle was also tested through initialization, steering and the
normal maneuver endpoint. This is a different fixture from the standalone plant
above: stabilizers on both axles, clutch LSD, outboard brakes, rotor mechanics,
15 m/s, 20 Nm preload and the unchanged 0.85 sliding/static friction ratio.
The direct DAE contains 50 differential and 2,632 algebraic unknowns after the
differential formulation correction. Its generated residual code uses O2/LTO
without fast-math; both routes use a requested 2 ms output interval.

Single-run wall times on the Ryzen 9 7940HS, one numerical thread per process:

| Maneuver | Experimental direct DAE / IDA | Experimental native CVODE / mixed | Simulation endpoint |
| --- | ---: | ---: | --- |
| Step | 17.76 s | 36.18 s | Steady-state termination, approximately 1.582 s |
| Ramp | 54.98 s | 133.45 s | Lateral-gain termination, 9.05 s |
| Four-cycle sine, 1 Hz | 103.89 s | 159.31 s | Requested stop, 5.001 s |

These include runner preparation and extraction, exclude compilation, and use
the experimental adapters described above with tolerance 1e-7. DAE and native
used logical CPUs 14 and 15; some diagnostics overlapped other work, so the table
is not a controlled speedup ratio or repeatability estimate. Native compilation
took 125.08 s; the direct-DAE build took 106.07 s before subsequent O2/LTO rebuilds.

Step and sine pass the existing seven shared scalar trajectory gates between
these runtimes. Ramp at native CVODE tolerance 1e-7 has a 0.01296 m/s² startup
lateral-acceleration discrepancy, exceeding the unchanged 0.01 m/s² gate.
A full CVODE ramp reference at 1e-9 took 199.93 s and agrees with direct DAE at
1e-7 on all seven gates; its maximum lateral-acceleration difference is
0.00043 m/s². Comparisons include startup and the complete common sampled horizon,
with termination times checked separately. This is numerical agreement, not
validation against a measured vehicle or every internal state.

The investigation isolated these failures:

- Numerical perturbations near 1e-15 lost Jacobian entries through cancellation
  against a 150,000 W power term. The original initial sparse matrix had structural
  rank 2,677/2,681; an independently differenced matrix had full rank and no
  dependencies outside the compiler's sparsity pattern.
- Selecting a drive/coast coefficient under `noEvent` jumped an algebraic unknown
  at zero torque. BobLib now uses continuous drive/coast torque magnitudes with
  the identical capacity law, preload and friction ratio.
- The installed IDA algebraic-error flag has reversed behavior, known sample
  events need integration stop boundaries, and size-dependent consistency limits
  can spend excessive time before reaching the existing recovery path.
- The installed CVODE tiny-step assertion and stops at every output point differ
  from the candidate's event-bounded interpolation behavior.

Jacobian evaluation remains the dominant direct-DAE cost: 10.26, 35.17 and
70.29 seconds for step, ramp and sine respectively, approximately 67–70% of
logged totals. Counts are 527, 1,823 and 3,259 Jacobian evaluations. This timer
overlaps other runtime phases; do not add it to solver or event-handling time.

Qualification remains limited. At 1e-8, IDA fails consistency recovery during
clutch transitions. A captured 2,682-variable consistency matrix has full rank,
but a row/column-scaled condition estimate of roughly 5e10. Its linearized system
can be solved to 2e-19 residual; that does not establish nonlinear convergence.
Larger perturbations, more stepping iterations, a longer consistency horizon
and an experimental consistency-specific Jacobian did not qualify tighter runs.
The native scaling diagnostic also failed. No candidate is promoted to the app
default or advertised as a generally supported tolerance range.

Validation: 53 focused runner/adapter tests and 18 differential tests passed
(one expensive vehicle-architecture test excluded). The required full baseline
refresh completed with 14 passes and 7 failures: seven steady-cornering cases
timed out at 420 s, transient lateral-acceleration fit error was 0.05145 against
0.05, input provenance differed, and four study metric groups drifted. The
baseline was not rewritten. Local commands, logs, matrices, identities and the
machine-readable comparison summary are retained under
`temp/dae_mode_continuous_capacity/`; generated artifacts are not committed.

#### Tight-tolerance event failure: coordinate conditioning

A subsequent fixed-event investigation isolates the ramp failure at
3.0067669835660418 s, tolerance 1e-8. Instrumentation of the installed SUNDIALS
5.4.0 consistency algorithm shows that residuals reach approximately 1e-11,
but its weighted Newton-correction norm remains above the 0.0033 acceptance
threshold. These residual maxima mix equation units; they are not an independent
acceptance test. An independent central-difference Jacobian and sparse Newton
solve reproduce the failure when assessed with the same correction criterion.
The earlier claim that an independent Newton correction recovered the point
established small residuals only, not convergence under IDA's criterion.

The largest weighted corrections involve rear bellcrank and stabilizer-bar
accelerations. Roundoff-sized residuals in frame rotations and pushrod geometry
are amplified by the coupled constraint system. At this point, rear pushrod
world longitudinal coordinates are approximately 43 m. Changing one such
coordinate by one representable increment (7.1e-15 m) changes the independent
correction norm from 0.003917 to 0.003049, crossing the unchanged threshold.

A controlled coordinate translation subtracts 43 m from the chassis longitudinal
position and all 16 algebraic world longitudinal positions, preserving relative
geometry and motion on this flat-road fixture. The independently estimated,
row/column-equilibrated matrix condition number falls from 5.67e9 to 1.67e8.
The independent solver passes the unchanged criterion after one correction;
24 subsequent diagnostic iterations remain below it, versus zero of 24 at the
original coordinates. These are iterations at one point, not repeated runs.

The native A/B test uses the same binary, adapter, 1e-8 tolerance, 3.02 s requested
horizon, CPU and thread limits. At the captured event, the control exhausts
400 Newton iterations and fails. Translating coordinates only during the native
consistency calculation succeeds in one iteration (norm 0.000692), after which
world coordinates are restored. Integration advances to 3.01926060432069 s,
where another, unmodified clutch event fails. This isolates coordinate-sensitive
floating-point conditioning for the captured failure; it does not qualify a
complete maneuver or establish a general-purpose origin-rebasing algorithm.

The implementation follow-up below applies direct relative-position constraint
evaluation. The diagnostic does not change the clutch law, physical calibration,
tolerances or application defaults.
All instrumentation remains under `temp/dae_event_recovery/trace/`; `summary.json`
records results and source/binary hashes, and the scripts retain the native and
independent reproductions. This follow-up changes documentation and diagnostic
artifacts only; it does not replace the full baseline results reported above.

#### Relative-position joint implementation

BobLib's internal `UniversalSpherical` now subtracts endpoint world positions
before resolving the displacement into a local frame. `Components.Rod` uses
that implementation. The stabilizer droplinks select the same direct-subtraction
branch in MSL 4.1 `SphericalSpherical`, using `kinematicConstraint=false` while
retaining the default `constraintResidue = rRod_0*rRod_0 - rodLength*rodLength`
and its equation `constraintResidue=0`. Despite the upstream flag description,
this does not remove the rigid length constraint. No upstream library is edited.

On the same maneuver wrapper, the compiled DAE shrinks from 2,682 to 2,023
residual equations (1,973 algebraic variables). The 50 differential state names
and their ordering remain unchanged. The compiled Python residual export also
rebuilds and loads; its initial fixed-mode consistency solve takes three
corrections to reach a maximum residual of 1.6e-12. That residual is not an
event-validity or steady-state acceptance test.

Focused checks cover rod mass reactions and inertia at longitudinal offsets
0, 43 and -1000 m in ODE and DAE modes, the existing Rod, UniversalSpherical and
JointUSR fixtures, and droplink length/power conservation during axle jounce
and steering. The translated axle checks use DASSL and stock dense IDA at
1e-9. Stock sparse IDA fails initialization on that fixture; the dense checks
isolate the mechanical equations from the separate sparse finite-difference
runtime defect. No fixture geometry or constraint is relaxed.

Single-run maneuver wall times, at 1e-7 with the same retained IDA adapter:

| Maneuver | Previous formulation | Relative-position formulation |
| --- | ---: | ---: |
| Step | 17.76 s | 9.55 s |
| Ramp | 54.98 s | 28.96 s |
| Four-cycle sine | 103.89 s | 58.99 s |

These runs used CPU 14 and one BLAS/OMP/MKL thread while the baseline refresh
was active. Step and ramp reached their configured termination conditions;
sine reached its requested horizon. These timings are not repeatability or
qualified accuracy results. At 1e-7, step passes the seven shared scalar
trajectory gates, ramp exceeds the longitudinal-speed gate (1.65e-4 m/s versus
1e-4 m/s), and sine exceeds the lateral-acceleration, lateral-speed and yaw-rate
gates. A 1e-9 native CVODE ramp comparison before/after the model change passes
all seven gates, supporting physical equivalence for that maneuver.

For sine, the before/after native CVODE runs at 1e-9 agree within all seven
gates at 2,499 shared output timestamps (maximum yaw-rate difference 3.62e-8
rad/s). The original linear-resampling comparison fails the yaw-rate gate
because a few event output timestamps differ: the maximum gaps are 5.83 ms
and 7.83 ms. The shared-time check does not certify the unsampled event
neighborhoods. The much larger 1e-7 DAE sine discrepancy persists with both
linear and cubic interpolation and remains an accuracy failure. The retained
comparison artifacts preserve both results rather than rewriting the gates.

The representation change is **not a complete tight-tolerance event fix**.
At 1e-8, step completes, but ramp and sine still fail. The new ramp failure is
at the 2.2 s sample event: residuals fall to roughly 1e-11 while the weighted
correction norm remains about 0.0066, above IDA's unchanged 0.0033 threshold.
Rear bellcrank/stabilizer accelerations still dominate the correction. A
derivative-only consistency Jacobian does not recover the full ramp. The
clutch law, tolerances, baseline expectations and application defaults remain
unchanged. Artifacts and exact commands are under `temp/dae_joint_relative/`,
`temp/dae_joint_droplink/` and `temp/dae_joint_droplink_native/`.

The required `make regression-baseline RUN= PYTHON=<venv-python>` refresh was
attempted with two workers. After the build and ramp stage, the remaining
targets were resumed with `BOBSIM_SEED_CONFIGS=1` and eight workers. Seven
12.5 m/s steady-cornering cases failed at the 420 s wall-clock cap; one completed.
The bulk run was stopped at that failed gate. The remaining steady cases,
transient/four-post refresh and final baseline comparison were not completed,
so the earlier 14-pass/7-fail baseline count is **not** a result for this patch.
All validation processes were stopped and baseline expectations were unchanged.
Sixteen focused checks passed. Generic component-test collection also remains
blocked by the pre-existing coverage-map omissions for `TabularBearingTorsion`
and `TabularBearingSpring`; the three affected existing component fixtures were
invoked directly. See `temp/dae_joint_droplink/summary.json` for the compact
evidence and source/artifact hashes.

### Joint-fixed native, FMU and external DAE comparison

The fresh exports under `temp/representation_joint_fixed/` share the standalone
VehicleFMI wrapper, source fingerprint and default calibration. This is a
two-second, 15 m/s constant-command reference, not the app step/ramp/sine suite.
Run timings exclude compilation and use one pinned CPU, one numerical thread,
2 ms saved outputs and requested integration tolerance 1e-7. Native CVODE uses
the mixed nonlinear solver; FMU Co-Simulation uses its bundled CVODE.

| Case | Native CVODE median | FMU CS median | Experimental DAE/IDA, single run |
| --- | ---: | ---: | ---: |
| Coast | 7.235 s | 8.244 s | 3.576 s |
| Drive | 8.994 s | 9.544 s | 3.531 s |
| Steering | 14.259 s | 16.120 s | Failed at 0.030903 s simulation time |

All 27 pairwise native/FMU comparisons across three interleaved repeats pass
the existing trajectory gates. Corrected IDA coast and drive pass against all
six corresponding reference trajectories. Stock IDA fails initialization in
all three DAE cases. The corrected IDA executable is still a native binary;
it must not be presented as an external Python integrator.

The raw export has 49 states and 1,911 algebraics. Its Python API measures
0.158 ms per residual, 21.235 ms per colored Jacobian, 2.249 ms per sparse
factorization and 0.109 ms per solve with that factorization. Import and
initialization take 1.079 s; a separate consistency solve takes 0.093 s in three
corrections, with residual maximum 1.48e-12 and matching initial native outputs.
Consistency is not a steady-state condition.

The historical constant-curvature operating-point closure passed its exact
state-layout guard on the rebuilt export. At 15 m/s and zero along-path
acceleration, lateral targets 0, 1, 2 and 4 m/s² were accepted in 0.110, 0.122,
0.150 and 0.098 s, including mode corrections. The separate seed cost was 0.121 s.
The first two points are locked; the last two slide. Equation, physical and
post-event checks remain enabled. FMU Model Exchange trim attempts hit embedded
nonlinear-solver failures with two predictors. Seeding a fresh FMU with the DAE
neutral solution recovered matching outputs, but continuation to 1 m/s² failed.
These are results of the tested algorithms, not a general limitation of FMI.

This supports retaining raw equations for operating-point development, where
states and algebraics can be corrected together and matrices reused. It does
not establish a complete-envelope speedup, transient reachability, or an external
event-localizing integrator. Native CVODE and FMU CS are the completed transient
paths in this comparison. Application defaults remain unchanged.

`comparison.md` and `comparison.json` in the experiment directory retain the
combined results, scope, source identities, copied operating-point harness and
all pairwise errors. The benchmark now rejects CVODE's fatal tiny-step assertion
even if a success banner follows it; its 13 focused checks pass.
