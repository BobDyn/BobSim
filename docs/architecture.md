# Architecture

BobLib supplies the vehicle and axle models. BobSim solves for operating
points and applies the resulting acceleration limits along a separate racing
line. The Michigan driver advances the vehicle in time using the BobDIL host.
Shared hardpoint and tire utilities live in
`common/` and support archived replay as well as setup previews.

| BobLib formulation | Representation | Application |
| --- | --- | --- |
| Full MBD | Physical joints and constrained multibody components | Native maneuvers and a matched equilibrium reference |
| Lite | Independent coordinates for the chassis and suspension, connected to the rest of the vehicle | Operating-point solves and driver-controlled laps |

Full MBD and Lite describe the model. Native and FMU describe the export.
The Practice EV driving archive has its own residual library under
`resources/bridge.so`. Its standard FMI interface advances time.
The independent Equation API is a separate development effort.

The BobLib submodule pins the model and export tools. A trusted driver
build supplies the default calibration. In the Linux source app, the
[Setup adapter](../simulations/envelope/lite_setup.py) checks each mapped field against the
export and packages changed values as a separate local vehicle. A Study
variant follows the same path without changing the active Setup.

## Lite driving interfaces

At 15 m/s a driver can apply the brake and see how the vehicle responds over
time. A GGV study asks how much braking the same vehicle can sustain at
9 m/s² of lateral acceleration. BobLib packages the compiled vehicle and its
calibration once so the two callers can pose different questions.

![Lite driving archive, entry points and consumers](litedirect.svg)

**Time integration.** The archive declares a single FMI interface in
`modelDescription.xml`. BobDIL sets accelerator, brake and handwheel
commands, calls `fmi2DoStep` and reads motion, tire loads and steering
feedback. The FMU owns the integration between communication points.
This is the [FMI 2.0 Co-Simulation contract, section 4.2](https://fmi-standard.org/assets/releases/FMI_for_ModelExchange_and_CoSimulation_v2.0.pdf#page=99).

**Equation evaluation.** BobSim loads the native library `bridge.so` from
the archive's resources. The BobLib function `bob_res` evaluates the
differential-algebraic equations at a trial point. A residual measures how
far that point is from satisfying the equations. BobSim varies the trial
point until the residuals and the study constraints are small enough.
This second interface is specific to BobLib. An FMI importer can drive the
vehicle without knowing it exists.

### What changes between studies

The vehicle supplies the same equation system in each trim solve.

$$
F(t,x,\dot{x},z,u,p)=0
$$

Here $x$ contains the states, $z$ the algebraic unknowns, $u$ the driver
commands and $p$ the calibration. The study constrains the derivatives
$\dot{x}$ to describe the requested motion. In a steady turn the vehicle
still rotates and accelerates, and its wheels keep spinning.

| Study | Prescribed quantities | Result |
| --- | --- | --- |
| Fixed lateral GGV | Speed and signed lateral acceleration | Maximum and minimum longitudinal acceleration on the selected branches |
| Radial GGV | Speed and direction in the acceleration plane | Verified boundaries that form the acceleration table for the quasi-steady lap |
| Yaw moment diagram (YMD) | Speed, sideslip and handwheel angle at zero longitudinal acceleration | Lateral acceleration and unrestrained yaw moment |

For the **GGV**, a nearby converged state provides the next initial guess.
The solver checks pedal saturation, smooth extrema and clutch breakaway.
Each accepted point must remain valid after the differential mode settles.
The fixed lateral grid ends at the requested acceleration, which is why
the lap solver uses the radial envelope.

For the **YMD**, BobSim adds an unknown world-vertical holding torque to
the three body-axis angular momentum equations. Its components come from
rotating the vertical torque into body coordinates. The reported moment
is the opposite of that torque, $M_z=-M_{hold}$, and lateral acceleration
is $a_y=Vr$ for speed $V$ and yaw rate $r$. The holding torque exists only
in the study and leaves the three driver commands unchanged.

### What another solver would need

| Responsibility | Implementation |
| --- | --- |
| Package the vehicle | BobLib’s [FMU builder](https://github.com/BobDyn/BobLib/blob/7870671fe919b0bb3cf78dcbe6d8568400e3c713/Tests/build_lite_direct_fmu.py) bundles the driver binary, equation library, runtime dependencies, translation metadata and calibration manifest. |
| Evaluate trial points | BobLib’s [native runtime](https://github.com/BobDyn/BobLib/blob/7870671fe919b0bb3cf78dcbe6d8568400e3c713/Tools/native/dae_system.py) wraps the native calls, assembles sparse numerical Jacobians and handles discrete modes. A frozen checkpoint restores the residual evaluation context for a retry. |
| Interpret the translation | [Archive preparation](../simulations/envelope/native/lite.py) checks hashes and identifies the angular equations. The [coordinate adapter](../simulations/envelope/native/scalar_runtime.py) maps body velocities, angular rates, shaft coordinates and their derivatives into the trim solver's convention. |
| Define and validate the study | BobSim calls BobLib’s [trim solver](https://github.com/BobDyn/BobLib/blob/7870671fe919b0bb3cf78dcbe6d8568400e3c713/Tests/benchmark_native_operating_points.py) and [YMD equations](https://github.com/BobDyn/BobLib/blob/7870671fe919b0bb3cf78dcbe6d8568400e3c713/Tests/native_ymd.py), [traces GGV boundaries](../simulations/envelope/native/section_worker.py) and [compares operating points](../simulations/envelope/native/parity.py) before publication. |

The current Linux adapter recognizes one 49-state layout and relies on
OpenModelica's equation metadata. A portable version would need a versioned
description of the residual calls, variable ordering, units, reference
frames, applied loads and discrete event handling. Explicit load locations
would let another solver apply a yaw restraint without matching compiler
expressions.

### Validation boundary

The [paired CLI workflow](workflows.md#matched-lite-studies) builds
a separate full multibody reference from the matching source snapshot,
with the same scalar rotor inertias, calibration and low-speed tire setting.
The YMD reference uses a Modelica component to apply the holding torque. The comparison
checks that the two implementations find the same operating points, including
their active limits and clutch modes. BobSim records the archive hash,
solver identities, study method, comparison tolerances and operating range.
Fixed lateral and yaw sweeps can reuse a comparison inside the checked
range. A radial GGV or lap needs a comparison at every requested speed
and direction. Cached limits remain available when a new speed is added.
`summary.json` identifies the comparison run used for each qualified result.
Transient response and agreement with track measurements require separate
validation.

Two local maxima can satisfy the equations on different clutch branches.
Their lap times may be close while their combined braking limits differ.
The comparison therefore checks every operating point before accepting a
lap. A change of the [front actuation fit](workflows.md#front-suspension-range)
also requires a separate comparison.

## Layout

| Directory | Contents |
| --- | --- |
| [`engines/boblib/`](../engines/boblib/) | Pinned BobLib Modelica source for Full MBD and Lite |
| `simulations/response/` | Full MBD response studies and archived response configurations |
| `simulations/envelope/` | BobLib GGV and YMD maps, comparison records and vehicle reports |
| `simulations/lap/` | Track tools, QSS racing lines and transient laps |
| `optimization/` | MBD and envelope sweeps, setup solving and trade studies |
| `common/` | Vehicle I/O, templates, plotting, reporting and deployment tools |
| `visualization/` | Capture and replay data |
| `app/` | Browser UI, workflow registry and local server |

Engines and common helpers must not import simulation workflows or the app.
Studies reuse `common/plotting` and `common/reporting`. Optimization calls these
workflows. It is separate from the simulation families and their model choices.
The [compiled studies](workflows.md#compiled-ggv-ymd-and-lap-studies) connect BobLib
operating points to the QSS lap solver through a signed acceleration table.
In a linked Study, a GGV result carries its calibration, input signature,
CSV digest and qualification record into QSS. BobSim verifies those inputs
again when the lap starts. The independent [Michigan driver](lap-time-simulation.md)
uses the time-stepping interface with the same Setup export.

Shared vehicle geometry, mass properties, MF5.2 and powertrain calculations
live in `common/`. Historical cases retain their recorded inputs and model
identity. The [retirement record](reduced-order-dynamics.md) covers reproduction.

`make help` lists the entry points. Run the browser app with `python -m app.app`.

The app's `contracts.py` and `registry.py` describe the available workflows.
Study displays a [method for each analysis](simulation-entrypoints.md#app-simulations).
Saved results retain the model identifiers captured at execution. See the
[app guide](../app/README.md).

## Vehicle and configuration

`vehicle.yml` is the shared vehicle definition for Python and VehicleSim.
A named driving FMU retains its embedded calibration. The default `FMU=setup`
path packages the selected YAML values. A Study case uses its saved snapshot.
VehicleSim reads generated records under `engines/boblib/BobLib/Records/VehicleDefn`.
Those records can drift from the YAML. `make sync-vehicle` checks them and
`make sync-vehicle-write` regenerates them deliberately.

When the vehicle file sets `brake.front_bias`, the generated VehicleSim
template binds `brakes.frontBrakeBias` to it. This value is the front share of
mechanical brake torque, from 0 to 1. The generator stops when the value is not
a number or is outside 0 to 1. When the key is missing, the template binds
nothing. BobLib `BasicVCUBrakes` then uses its own default, 0.55 at the pinned
BobLib. `make sync-vehicle` prints which case applies.

The mechanical brake split applies before the rear axle regeneration contribution.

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
