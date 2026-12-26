# BobSim

Vehicle setup, simulation studies, and results in one local browser app.
BobSim combines Modelica multibody dynamics from BobLib with Python tools for
suspension geometry, performance envelopes, optimization, and lap simulation.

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

Configure a vehicle, run a study, and inspect its plots, reports, logs, and replay.
Builds, results, and app state stay local and are excluded from Git.

## Study entry points

| Study | Source |
| --- | --- |
| BobLib maneuver and axle studies | [Native maneuvers](simulations/response/native/maneuver.py), [four-post](simulations/response/native/four_post.py) and [KnC](simulations/response/native/knc.py) |
| MBD simulation and reports | [Modelica runner and study configurations](simulations/response/mbd/) |
| Python geometry and reduced response | [KinPy](engines/kinpy/), [DynPy](engines/dynpy/) and [response studies](simulations/response/reduced/) |
| Performance envelopes | [GGV](simulations/envelope/ggv/), [YMD](simulations/envelope/ymd/) and [registered native YMD](simulations/envelope/native/ymd.py) |
| Lap studies | [Track data](simulations/lap/tracks/), [racing lines](simulations/lap/racing_line_sim.py), [QSS](simulations/lap/core/qss.py) and [FMU driver](simulations/lap/driver/study.py) |
| Sweeps, setup solving and comparisons | [Optimization](optimization/) |

## Where to make a change

| Task | Source |
| --- | --- |
| Edit vehicle inputs | [Default YAML](vehicle.yml), [file resolution](common/vehicle_io.py) and [Modelica generation](common/modelica_generator.py) |
| Build or reuse a binary | [Architecture artifacts](common/native_artifacts.py), [driver FMU](common/lite_build.py) and [pinned BobLib](engines/boblib) |
| Add or launch a study | [Workflow registry](app/registry.py), [job dispatch](app/actions.py) and [native requests](app/native_service.py) |
| Change a control or plot | [React UI](frontend/src/), [browser controls](app/static/ui/) and [app ownership](app/README.md) |
| Locate user files and outputs | [Workspace paths](common/storage.py), [reports](common/reporting/) and [replay](visualization/README.md) |

[Architecture](docs/architecture.md) covers dependencies. [Workflows](docs/workflows.md)
covers the commands in `make help`, including `make sync-vehicle` for checking
generated records against the selected vehicle.

Run `make ci` for lint, type checks, and tests. Full MBD baseline simulations run
separately with `make regression-baseline`; see [validation](docs/workflows.md#testing).
Run `make frontend-test` for the frontend build and Playwright comparisons.
BobSim is under active development, and simulation outputs require validation
against the vehicle and study being modeled.
