# Agent Notes

BobSim is the workflow layer over BobLib's Modelica vehicle physics. Read
[`docs/README.md`](docs/README.md) before non-trivial work.

## How to use `docs/`

Don't read the whole folder. Route by task:

| Task | Read |
| --- | --- |
| Anything non-trivial, first time in the repo | [`docs/architecture.md`](docs/architecture.md) |
| Running / building / testing something | [`docs/workflows.md`](docs/workflows.md) |
| Parameter sweeps and sensitivities, solving for a setup from target metrics, trade studies across standard sims (`opt-*`) | [`docs/doe-reverse-engineering.md`](docs/doe-reverse-engineering.md) |
| Reduced 3/6/10/14DOF dynamics, QSS envelopes, BobLib correlation | [`docs/reduced-order-dynamics.md`](docs/reduced-order-dynamics.md) |
| QSS racing lines, speed profiles, and transient laps | [`docs/lap-time-simulation.md`](docs/lap-time-simulation.md) |
| Modelica missing, build fails, BobLib edits | [`docs/boblib-submodule.md`](docs/boblib-submodule.md) |
| Touching `app/` | [`app/README.md`](app/README.md) — module-by-module ownership |
| Touching `visualization/` or the app's Replay tab | [`visualization/README.md`](visualization/README.md) — BobVis: capture, templates, and the browser viewer |
| Touching physics / regression baselines | [`CONTRIBUTING.md`](CONTRIBUTING.md) |
| Editing Modelica models | `engines/boblib/AGENTS.md` (package boundary rules) |
| Reading/writing `vehicle.yml` geometry, importing SHARK data | [`docs/conventions.md`](docs/conventions.md) |
| Doing a repeated multi-step task by hand (SHARK import, baseline refresh) | [`docs/skills/README.md`](docs/skills/README.md) |
| Adding or changing a skill, or a doc check failed | [`docs/doc-checks.md`](docs/doc-checks.md) |

`docs/` explains *why* and how layers connect. The makefile and `make help` are
authoritative for *what commands exist* — prefer reading the makefile over
trusting a doc if they disagree, and fix the doc when they do.

When you add a doc, add a row to the table in `docs/README.md` and to the table
above. Keep the set small; a stale doc is worse than no doc.

`make test` fails when a doc names a path, a link or a `make` target that does
not exist (`tests/test_docs_check.py`). When you move or rename code, fix the
docs that name it in the same PR. If a skill was wrong or missing a step when
you used it, fix the skill in the same PR.

## Before you start

1. `git submodule status` — a `+` or `-` prefix means BobLib is wrong and
   Modelica builds will fail confusingly. `make init` fixes the common case.
   See [`docs/boblib-submodule.md`](docs/boblib-submodule.md).
2. `make help` — the real target list.

## Repo rules

- **Use NumPy-style docstrings.** Keep the existing headings and the Parameters,
  Returns, and related sections where applicable. Preserve this structure during
  comment cleanup.
- **Keep engines separate from workflows.** `engines/kinpy`, `engines/dynpy`,
  and `engines/boblib` are sibling physics tools. `simulations/` contains workflows,
  `optimization/` sweeps and solves across them,
  `common/` shared helpers, `visualization/` replay data, and `app/` the browser UI.
  Engines and common helpers must not import workflows or the app. Reuse
  `common/plotting` and `common/reporting` in studies.
- **Never commit generated content.** `Build/`, `BuildBobLib/`, `results/`,
  `generated_results/`, `population/`, `app/user_data/`, and deploy outputs
  (`.exe`, `.app`, `.zip`, `.tar.gz`) are runtime artifacts. They are gitignored;
  keep it that way.
- **Never hand-edit generated Modelica records.** `BobLib/Records/VehicleDefn/*.mo`
  are written by `app/modelica_generator.py`. Change `vehicle.yml` or the
  generator.
- **`vehicle.yml` and the BobLib record can drift.** BobSim's Python workflows
  read `vehicle.yml`; the Modelica entry points read checked-in BobLib records.
  If simulated numbers disagree with `vehicle.yml`, suspect an unregenerated
  record before suspecting physics.
- **Use `common/vehicle_io.py` for paths** (`repo_root()`, `vehicle_yaml_path()`)
  instead of new `Path(__file__).parents[n]` chains. Read the vehicle through
  `vehicle_yaml_path()` (or `active_vehicle()` for a config's path) and write
  generated files through `output_path()`, so `BOBSIM_VEHICLE` and `BOBSIM_OUT`
  keep working. See [Bring your own car](docs/workflows.md#bring-your-own-car-and-output-folder).
- **BobLib changes are a separate repo.** They need a PR in `BobDyn/BobLib` plus
  a pin bump here — not an edit committed from inside the submodule directory.
- **CI runs only the newest commit.** Every workflow that runs on pull requests
  or on pushes to `main` has a `concurrency` group per PR or branch with
  `cancel-in-progress: true`, so a new push cancels the run it replaces. Only
  release and tag workflows keep `cancel-in-progress: false`. Give a new
  workflow the same block.

## Common agent mistakes

- **`vehicle.yml` vs. the checked-in BobLib Modelica record can silently drift.**
  Python workflows read `vehicle.yml`; Modelica entry points read the generated
  `.mo` record. Editing `vehicle.yml` alone and expecting a Modelica-backed
  study (StandardSim, FourPostSim) to reflect it is the single most common
  mistake — run `make sync-vehicle` to see whether the records still match, and
  `make sync-vehicle-write` to regenerate them, or you'll be debugging "wrong"
  physics that are actually a stale record.
- **Z-dependent outputs can be silently withheld, not wrong.** After a SHARK
  import, roll-centre height/migration and four-post jacking metrics may come
  back empty rather than incorrect if the vertical datum couldn't be verified
  (`common/shark_import.py:datum_gate`). Don't treat missing z-metrics as a
  bug before checking the datum sidecar — see
  [`docs/conventions.md`](docs/conventions.md#vertical-datum-z) and
  [`docs/skills/shark-import/SKILL.md`](docs/skills/shark-import/SKILL.md).

- **An OpenModelica `-override` can be accepted and do nothing.** A parameter
  that OpenModelica folds into the executable still reports
  `isValueChangeable="true"`, the override gives no warning, and the simulated
  car does not change. Before BobLib #71 that was static toe and camber (the
  wheel's `toHub.R_rel`) and every mass and CG (`combineMassRecords`); #71
  builds both at initialisation. Only the variables in `RUNTIME_SAFE_PATHS`
  (`optimization/response/pipeline/overrides.py`) are proven to follow an
  override. Compile every other variable. When the BobLib pin moves, run
  `python -m optimization.response.pipeline.vet_runtime --check` against the new
  build, and before adding a knob compare an override run with a compiled
  variant, as the comment in that file says. The runner catches the
  other failures. Before any case runs, it rejects a name that is not in the
  init XML, a parameter that is not changeable, a name with no start value, and
  a value of the wrong kind. After each run, it fails unless `run.log` reads
  back each written override.
  See [Runtime overrides](docs/simulation-entrypoints.md#runtime-overrides).
- **OptSim is three tools. The wrong tool wastes hours.** `opt-standard`
  samples a space to learn what matters. `opt-solve` inverts for the setup that
  hits target metrics. `opt-trade` compares vehicles that you name. None of them
  finds a "best" car, and none replaces another. A consumer that needs variable
  specs or compiled vehicles should use `pipeline/variants.py::VariantStore`. It
  must never rewrite the sweep's committed `_doe_config.yaml`. That file records
  the scope of its population, and `opt-search` needs it. Read the sweep through
  `active_doe_config()` (`optimization/response/pipeline/active_inputs.py`), so a
  run with `BOBSIM_VEHICLE` or `BOBSIM_OUT` finds its own sweep.
- **Git Bash on Windows rewrites container paths.** `make` targets send
  `/workspace/...` to Docker. MSYS changes that to
  `C:/Program Files/Git/workspace/...`, and the run stops in seconds with a
  file-not-found error. Put `MSYS_NO_PATHCONV=1` before the command. The same
  conversion also breaks `git show origin/main:path`.

## Verifying a change

```bash
make ci          # lint + typecheck + test — the fast gate, matches GitHub CI
```

Do not claim a physics or model change is safe on `make ci` alone.
`make test` and `make regression-invariants` check *existing* artifacts; only
`make regression-baseline` reruns the simulations. Run it for any change to
BobLib, `vehicle.yml`, study configs, or the runners, and report honestly if you
could not (it needs OpenModelica and is slow).

`make ci` does catch a *stale* baseline: the baseline records the BobLib pin and
a digest of the inputs it was generated against, and a non-simulating test fails
when they drift. See [`CONTRIBUTING.md`](CONTRIBUTING.md) before editing that
`provenance` block — refreshing it to get a green run is how the baseline rotted
for 79 commits once already.

`make opt-doe-smoke` checks the DOE pipeline (config generation, record
sampling, variant writing) without an OpenModelica toolchain, so it runs on any
machine. Use it after touching `optimization` or the BobLib records it reads.

Most targets shell out to `docker compose` unless you are already inside the
container. `make app` also runs in a container, the `app` service, which has a
network so it can publish its port. `deploy-*` runs on the host.

Paths that get written into configs, JSON payloads, or anything consumed on
another machine must be `as_posix()`, never `str(Path)` — native Windows
separators have broken the DOE config and the app's file APIs before.

## Baselines

Update `tests/regression_baselines/default_vehicle_standard.yml` only when
behavior changed intentionally *and* the regenerated reports were reviewed.
Never update a baseline to make a failing test pass — that is the one change
that silently destroys the value of this repo's test suite. Follow the procedure
in [`CONTRIBUTING.md`](CONTRIBUTING.md).
