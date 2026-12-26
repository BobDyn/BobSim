# Architecture

BobSim turns a vehicle configuration and a study definition into a run, then
records its inputs, model selection and results. The
[study index](../README.md#study-entry-points) links to the implementations.

## Ownership

- [App](../app/README.md) owns the browser interface, [workflow registry](../app/registry.py)
  and [job dispatch](../app/actions.py). The [native service](../app/native_service.py)
  schedules builds and runs.
- [Common](../common/) resolves [user paths](../common/storage.py), generates
  [Modelica inputs](../common/modelica_generator.py) and checks
  [binary identity](../common/native_artifacts.py) before a run.
- [Studies](../simulations/) implement the experiments. [Optimization](../optimization/)
  combines study runs for sweeps and setup searches. Both can run without the app.
- The [engines directory](../engines/) contains the pinned BobLib submodule and the KinPy
  and DynPy Python implementations. BobLib owns the Modelica components and
  export tools. The [import checks](../tests/test_layer_imports.py) keep engine
  and common code independent of the app and studies.

## Model and execution path

The workflow determines which models and interfaces are available.
[Native response](../simulations/response/native/) applies
[calibration](../simulations/response/native/calibration.py) to compiled
experiments and records [run provenance](../simulations/response/native/runs.py).
The same package contains [maneuvers](../simulations/response/native/maneuver.py),
[four-post](../simulations/response/native/four_post.py),
[KnC processing](../simulations/response/native/knc.py),
[suspension travel](../simulations/response/native/travel.py) and
[static balance](../simulations/response/native/balance.py).

The [registered YMD](../simulations/envelope/native/ymd.py) path uses BobLib's
native operating-point tools. The [driver](../simulations/lap/driver/vehicle.py)
steps an FMU through BobDIL. Both adapters support the older tool locations in
the pinned BobLib revision. The Python envelope and reduced response studies
still use DynPy. A [QSS lap](../simulations/lap/core/qss.py) uses a racing line
and acceleration limits to calculate a speed profile.

## Vehicle and configuration

`common/storage.py` owns relative workspace paths for the app, configuration
loader and desktop packager. `common/modelica_generator.py` generates and
stages BobLib records for CLI builds, studies, optimization and the app.

`vehicle.yml` is the shared vehicle definition. Python reads it directly.
BobLib studies read generated records under `engines/boblib/BobLib/Records/VehicleDefn`.
Those records can drift from the YAML. `make sync-vehicle` checks them and
`make sync-vehicle-write` regenerates them deliberately.

When the vehicle file sets `brake.front_bias`, the generated VehicleSim
template binds `brakes.frontBrakeBias` to it. This value is the front share of
mechanical brake torque, from 0 to 1. The generator stops when the value is not
a number or is outside 0 to 1. When the key is missing, the template binds
nothing. BobLib `BasicVCUBrakes` then uses its own default, 0.55 at the pinned
BobLib. `make sync-vehicle` prints which case applies.

DynPy and the envelope use the same value when the key is set. The two tiers
describe the same split only when the VCU `regenBrakeBlend` is 0, the default.
The Modelica bias splits the mechanical brake torque only, and regen acts on
the rear axle. When the key is missing, DynPy and the envelope use 0.84, not the
BobLib default. This difference is a known gap.

The vehicle writer keeps vectors and table rows on one line. The schema and
physical values are unchanged by the directory migration.

MBD study configs are checked-in seeds. The app edits copies under
`app/user_data/config/active`. `common/config_io.py` resolves those copies for
both the app and CLI. Envelope and optimization configs resolve relative paths
against their own directories.

Generated builds, results and app state are ignored by Git. Moving from the
numbered layout requires rebuilding executables. Existing local vehicles need
their `paths.boblib` and `paths.tire_templates` updated to the new locations.
The Modelica builds load `engines/boblib/BobLib`. The generator stops before
it writes anything when `paths.boblib` resolves to another directory or that
package has no `package.mo`. An old BobLib tree left on disk by a layout move
also fails. The error names both paths. The generator also refuses to write a
file that resolves outside that package. The app build stops with the same
error.

The response source move retains build and result paths under `simulations/mbd`
and `simulations/reduced` for existing consumers. Optimization assets now live
under `optimization`. Existing make commands and app workflow IDs are unchanged.
Direct Python imports must use the new package paths.

## Repository tooling

Python lint, type-check and pytest settings live in `pyproject.toml`.
The Compose file lives under `common/deploy/docker/`; the make targets and
CI select it explicitly. The `Dockerfile` stays at the repository root, because
the image workflow and lhre build it from there. The Docker build context and `/workspace`
bind mount remain the repository root. Desktop deployment tooling remains in
`common/deploy/`. See [workflows](workflows.md) for execution and packaging commands.
