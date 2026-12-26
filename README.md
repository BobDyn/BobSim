# BobSim

Vehicle setup, simulation studies, and results in one local browser app.
BobLib supplies the Full MBD and Lite Modelica vehicles. BobSim manages their
builds, study inputs, operating-point solves, lap calculations and results.

[Documentation](docs/README.md) · [Simulation guide](docs/simulation-entrypoints.md) ·
[Contributing](CONTRIBUTING.md) · [BobDyn](https://bobdyn.org)

## Start the app

With Git, Docker Compose and Make installed, run from the repository root:

```sh
make init
make docker-build
make app
```

Open **http://127.0.0.1:8765**. The container provides OpenModelica and the Python
dependencies. `make app` builds the frontend in a pinned Node container, so the
host needs no Node. Node 22.12 or newer is needed only with `RUN=` and for the
frontend tests. `make docker-build` reuses the image layers that `main`
publishes to `ghcr.io/bobdyn/bobsim`, so a first build downloads them instead of
rebuilding them. Use `make app APP_PORT=8766` to change the port. With a local toolchain,
use `make app RUN= PYTHON=.venv/bin/python`.

The [Linux Practice EV example](docs/example.md) includes compiled models,
a saved Michigan study and a driver host. The source app builds missing
models on demand with a compatible toolchain. Both keep studies and results local.

## Studies

**Study → Setup → Add simulation** offers six analyses. Each uses the
selected study vehicles. **Run** shows the resulting cases and dependencies.

| Analysis | Computation |
| --- | --- |
| Maneuver | Full MBD response to a ramp, step or sine handwheel input |
| Four Post | BobLib axle rigs for suspension motion, stiffness and reactions |
| GGV | Lite operating points for acceleration limits by speed and direction |
| YMD | Lite operating points across sideslip and handwheel angle |
| Racing line | Path optimization within track boundaries and vehicle clearance |
| QSS lap | Speed profile from the radial GGV and racing line |

**Setup → Geometry → Kinematics** previews suspension motion.
The [Michigan driver](docs/lap-time-simulation.md) runs separately from the six analyses.

The [migration guide](docs/reduced-order-dynamics.md) maps retired KinPy and DynPy studies to current workflows.

### Where the studies run

[Case preparation](simulations/envelope/compiled_case.py) resolves vehicle inputs and
[the study runner](app/compiled_studies.py) dispatches each case.
[Lite setup](simulations/envelope/lite_setup.py) supplies the vehicle for
[GGV](simulations/envelope/native/ggv.py) and [YMD](simulations/envelope/native/ymd.py).
[Parity checks](simulations/envelope/native/parity.py) compare the results.
The [QSS solver](simulations/lap/core/qss.py) consumes the envelope and line.
The [driver](simulations/lap/driver/compiled.py) and
[Practice EV packaging](app/example.py) have separate entry points.

### One vehicle for driving and operating-point studies

BobLib packages two ways to evaluate a vehicle in `LiteDirect.fmu`. BobDIL
advances time through FMI 2.0 Co-Simulation. BobSim uses BobLib's equation
interface to find the drive and brake limits or the yaw moment at a given
speed, without waiting for a simulated maneuver to settle.

[![Lite driving interfaces for BobDIL and BobSim](docs/litedirect.svg)](docs/architecture.md#lite-driving-interfaces)

[How the two interfaces work](docs/architecture.md#lite-driving-interfaces) ·
[Run the compiled studies](docs/workflows.md#matched-lite-studies)

The Linux app prepares and reuses a compatible Lite build for GGV and YMD.
[Archived studies](docs/reduced-order-dynamics.md) retain their original model identity. A linked QSS lap
uses the saved GGV and racing line. The first comparison checks the
operating points against the matching Full MBD model. Later grids can
reuse that comparison within its speed, load and direction coverage.

**Study → Michigan driver & advanced studies** also runs individual maps and laps from
Setup, a saved vehicle or the calibration embedded in a named FMU.
The Michigan driver runs a separate time history and repeats the lap
in a fresh FMU to check determinism.

`make help` lists CLI entry points. See the [workflow guide](docs/workflows.md)
for simulation commands, native builds, desktop packaging, and validation.

## Practice vehicle

The [Michigan example](docs/example.md) includes a compiled electric vehicle,
the linked GGV and QSS studies, a yaw moment grid and a repeatable driver run.
`make RUN= example` prepares the Linux desktop package.

## Find your way around

[Vehicle generation](common/modelica_generator.py) and [binary selection](common/native_artifacts.py)
feed the [native response studies](simulations/response/native/). The
[workflow registry](app/registry.py) and [job dispatch](app/actions.py) connect
these studies to the app. [Storage](common/storage.py) defines user directories.


| Directory | Purpose |
|---|---|
| [app/](app/README.md) | Browser UI and study orchestration |
| [frontend/](frontend/README.md) | Shared React controls and browser regression checks |
| [engines/](engines/) | Pinned BobLib Modelica library |
| [simulations/](simulations/) | Response, envelope, and lap workflows |
| [optimization/](optimization/) | Sweeps, setup solving, and trade studies |
| [common/](common/) | Configuration, reporting, native artifacts, and deployment |
| [visualization/](visualization/README.md) | Scene capture and replay |
| [tests/](tests/) | Unit, integration, and regression checks |
| [docs/](docs/README.md) | Architecture and developer guides |

VehicleSim studies use BobLib records generated from `vehicle.yml`.
`make sync-vehicle` checks that they agree. For Lite studies, `FMU=setup` packages
the same YAML calibration with a compatible driver build.

Run `make ci` for lint, type checks, and tests. Full MBD baseline simulations run
separately with `make regression-baseline`; see [validation](docs/workflows.md#testing).
Run `make frontend-test` for the frontend build and Playwright comparisons.
BobSim is under active development, and simulation outputs require validation
against the vehicle and study being modeled.
