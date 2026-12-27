# BobSim

Before starting work, pulling or pushing, run `python3 .github/scripts/bobdyn_migrate.py`
from the repository root. Repeat after switching branches. On failure, stop work, preserve
local changes and follow [checkout recovery](.github/checkout.md). Never merge
a superseded branch into a fresh checkout.

Start with the [developer index](bobsim/README.md), [architecture](bobsim/architecture.md)
and [workflows](bobsim/workflows.md). Run `make init` for a new checkout and
`git submodule status` to verify the BobLib pin. Use `make help` for commands.
On Git Bash, use `MSYS_NO_PATHCONV=1` if it rewrites Docker paths.

## Vehicle and simulation

- Keep `bobsim/` independent of the app. Vehicle data and build helpers stay independent of analyses.
  Reuse `bobsim/plotting` and `bobsim/reporting` in studies. Use NumPy-style
  Python docstrings.
- Resolve vehicle and output paths through `bobsim/vehicle/vehicle_io.py`.
  Use `repo_root()`, `vehicle_yaml_path()`, `active_vehicle()` and
  `output_path()` to respect `BOBSIM_VEHICLE` and `BOBSIM_OUT`.
  Persist paths with `.as_posix()`.
- Python reads `vehicle.yml`. Modelica entry points use generated records.
  Check for drift with `make sync-vehicle`. For an intentional update, use
  `make sync-vehicle-write` and review the diff. Change record generation in
  `bobsim/build/modelica_generator.py`. Never hand-edit the generated records.
- Submit library changes to BobLib first, following its own instructions.
  Update the submodule pin in a separate BobSim PR. Rebuild and run
  `python -m bobsim.optimization.response.pipeline.vet_runtime --check` on a new pin.
- Only paths in `RUNTIME_SAFE_PATHS` in `bobsim/optimization/response/pipeline/overrides.py`
  have verified runtime behavior. Compile other variants. An accepted override
  can be folded away. Compare against a compiled run before adding a path
  and keep the initialization checks and run log readbacks.
- Use `VariantStore` for compiled vehicles and `active_doe_config()` for
  sweep inputs. Preserve the population recorded in `_doe_config.yaml`.
- Follow the [SHARK import procedure](.agents/skills/shark-import/SKILL.md)
  for suspension hardpoints and missing vertical metrics.

## App and frontend

Read [app ownership](app/README.md) and the [frontend guide](app/ui/README.md).

- Controllers own selection, requests, persistence and jobs. Views receive
  typed data and callbacks. Rendering and fixtures must never launch a job.
- Each mounted React subtree has one owner. Update or dispose it explicitly
  before replacing it. Keep study selection in one place and variant controls
  in a disclosure. Keep plotting libraries and large signal arrays outside
  frequently updated React state.
- Use `app/ui/src/ui/` for library imports and shared React controls. In
  `app/ui/static/ui/`, use `forms.js` for backend `FieldSpec` inputs. Field
  definitions and validation belong in `app/ui/static/analyses/`.
- Reuse `result_header.js`, `result_plot.js`, `result_chart.js`,
  `result_metrics.js` and `study_progress.js` for results and execution.
  Preserve units, precision, archive identity, unknown progress and failures.
- Use semantic theme tokens, shared form dimensions and native accessible
  controls. Check keyboard focus, narrow layouts, both themes and busy/error
  states in the workbench and the real app. Test controller integration.
- In `app/ui/`, run `npm run build` and `npm test -- --update-snapshots=none`.
  Check bundle cost. Review each visual change before updating a reference
  screenshot. Exclude bundles, browser reports and traces.

## Verification

Run `make ci` and, for DOE changes, `make opt-doe-smoke`. CI checks baseline
provenance and available artifacts. Full simulation requires
`make regression-baseline`. Follow the [baseline procedure](.agents/skills/regression-baseline-refresh/SKILL.md)
for intentional physics or reporting changes. Keep generated builds, local
state and run outputs out of Git.

Cancel superseded CI runs by PR or branch. Keep release and tag runs.
