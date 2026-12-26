# BobSim

BobSim builds BobLib vehicles, runs studies and compares results. BobLib
supplies the Full MBD and Lite Modelica formulations.

[User guide](https://bobdyn.org/bobsim/section-reference) |
[Development](bobsim/README.md) |
[Contributing](CONTRIBUTING.md)

## Start the app

From a checkout with Git, Make and Docker Compose installed, run

```sh
make init
make docker-build
make app
```

Open [localhost:8765](http://127.0.0.1:8765). The containers provide OpenModelica,
Python and Node. With a local toolchain, `make app RUN= PYTHON=.venv/bin/python`
uses the host instead. [Practice EV](app/desktop/practice-ev.md) includes a
saved Michigan study and compiled Linux models.

## Python

After `make init` and `uv sync --locked`, run `uv run python` in this checkout.
The racing line uses the outside tire span to calculate track clearance.

```python
from bobsim.analyses.racing_line.racing_line_sim import vehicle_width_m
from bobsim.vehicle.vehicle_io import load_yaml, repo_root, vehicle_yaml_path

vehicle = load_yaml(vehicle_yaml_path())
print(f"Vehicle width {vehicle_width_m(vehicle, repo_root()):.3f} m")
```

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
The [Michigan driver](bobsim/analyses/lap/README.md) runs separately from the six analyses.

The [migration guide](bobsim/results/archives/README.md) maps retired KinPy and DynPy studies to current workflows.

## Source

| Directory | Responsibility |
| --- | --- |
| [bobsim](bobsim/README.md) | Vehicle data, builds, analyses, optimization and results |
| [app](app/README.md) | Browser UI, server, study orchestration and desktop packaging |
| [external/BobLib](external/BobLib) | Pinned Modelica library and export tools |
| [tests](tests) | Package, integration and regression tests |

`make help` lists the [commands](bobsim/workflows.md). The
[architecture guide](bobsim/architecture.md) describes how the same Lite vehicle
supports driving and equilibrium studies.
