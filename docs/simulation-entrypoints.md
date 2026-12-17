# Simulation entry points

Each result identifies its analysis method, vehicle model and runtime.
QSS is a method, not a model fidelity.

## Models

| Engine | Representation | Runtime |
| --- | --- | --- |
| KinPy | Suspension geometry and corner lookups | Python |
| DynPy 3 DOF | Planar body motion, four tire contacts and algebraic load transfer | Python |
| DynPy 6 DOF | Adds body heave, roll and pitch | Python |
| DynPy 10 DOF | Adds four wheel rotations | Python |
| DynPy 14 DOF | Adds four unsprung vertical motions | Python |
| BobLib MBD | Multibody vehicle with joints and constraints | OpenModelica compiled executable |

DynPy uses KinPy corner geometry and independent front and rear MF5.2 tire
models. App workflows generate corner lookups automatically. Runtime depends
on the vehicle, sampling and convergence. BobLib compilation is a separate cost.

## App simulations

| Simulation | Calculation | Inputs and results |
| --- | --- | --- |
| Four post | BobLib prescribes chassis roll about global x and heave along rotated local z. Contact-patch global heights remain fixed while other contact motions are free. | Vehicle suspension, heave, roll, handwheel input and test forces. Reports geometry, motion ratios, loads and stiffness metrics. |
| Maneuver | DynPy or BobLib integrates a ramp-and-hold, finite-rise step or sine input with speed control. | Speed, waveform magnitude and timing. DynPy steering is nominal mean front roadwheel angle. BobLib steering is handwheel angle. Results include histories and a response report. |
| Steady state | BobLib advances through time until speed, lateral acceleration and monitored handling signals settle. | Speed and lateral-acceleration targets. Reports settled steering, roll, sideslip and handling gradients. |
| GGV | DynPy solves constrained algebraic operating points and searches acceleration boundaries across speed. | Vehicle definition and selected DOF. Speed coverage and acceleration searches are automatic. Results include path-tangential and path-normal acceleration envelopes. |
| YMD | DynPy sweeps sideslip and nominal roadwheel steer at prescribed speed and yaw rate. Longitudinal, vertical and retained wheel states are equilibrated. | Steering and sideslip grids. Lateral acceleration and yaw moment remain outputs. Most points are not steady cornering equilibria. |
| Racing line | Periodic boundary splines interpolate the cones. A bounded sparse optimization minimizes integrated squared path curvature. | Paired-boundary CSV and edge clearance. Vehicle width and wheelbase come from Setup. Results include the saved path, curvature and report. |
| QSS lap | Forward acceleration and backward braking passes solve a closed-lap speed profile on the saved path. | Linked GGV and racing-line results. Fidelity and power limits come from the GGV. Results include lap time, speed and acceleration along the path. |
| Transient lap | A feedback driver follows a generated QSS reference while DynPy integrates the vehicle states. | Model DOF, track, line mode, event power cap and driver settings. Reports tracking, lap completion and time histories. |

Four post uses zero world gravity and spring preload with scheduled test forces.
It is a constrained rig, not a free-running vehicle. Its handwheel input acts
on the rack pinion through the vehicle C-factor.

GGV points constrain angular acceleration without setting yaw rate to zero.
Both turn directions are solved independently when enabled. QSS Lap does not
integrate suspension transients or optimize the linked path. Racing-line
clearance is enforced at gates, not over the complete swept vehicle between gates.

Maneuver uses RK45 for DynPy 3/6 DOF and Radau for 10/14 DOF. Transient Lap uses
RK45 for 3 DOF and Radau for 6/10/14 DOF. Output sampling is separate from the
integrators' adaptive steps. A single sine maneuver represents one frequency
and amplitude, not a frequency sweep.

The DynPy yaw moment diagram (YMD) stores completed speed slices. Matching
vehicle, tire, solver and grid inputs allow reuse when the report reference
speed changes. The native BobLib operating-point workflow solves the exported
vehicle equations. Both workflows describe equilibria at individual operating
points. Steering transients and handwheel torque histories come from Maneuver.

## CLI workflows

`make help` lists the available targets. Source entry points live under
`simulations/response`, `simulations/envelope` and `simulations/lap`.

| Targets | Workflow |
| --- | --- |
| `standard-eval-four-post` | BobLib four-post rig |
| `standard-eval-ramp-steer` | BobLib continuous handwheel ramps across speeds |
| `standard-eval-steady-state` | BobLib settled cornering cases |
| `standard-eval-transient` | BobLib step and sine case suite |
| `standard-eval-all` | All four standard studies |
| `reduced-eval` | DynPy step response |
| `envelope-ggv`, `envelope-ymd`, `envelope-all` | DynPy envelope workflows |
| `lap-eval-qss`, `lap-eval-transient`, `lap-eval` | Standalone lap runner with optional envelope and line generation |
| `lap-eval-all-dof` | Standalone laps across 3/6/10/14 DOF |

The standalone lap runner can generate its own inputs. App QSS Lap instead
requires explicit links to completed GGV and racing-line results.

Legacy output directories remain `simulations/mbd/generated_results` for
standard reports and `simulations/reduced` for reduced response artifacts.
Envelope maps and reports use `simulations/envelope/Build` and
`simulations/envelope/results`. Standalone laps use `simulations/lap/results`.
The app archives run inputs and results under its vehicle workspace.

## BobLib runtime overrides

A study passes each case to `ModelicaRunner` as a dictionary. The runner
writes each key as an OpenModelica `-overrideFile` line, with these exceptions:

- It skips a key that starts with `_`. That key is Python metadata.
- It passes `startTime`, `stopTime` and `stepSize` as command-line flags.
- It uses `timeout_s` itself.

`MODELICA_OVERRIDE_ALIASES` maps short names such as `targetVel` to model names.

The executable cannot apply some overrides. It then writes one `run.log`
warning and exits 0. So the runner checks every case against the build's
`*_init.xml` before it starts any process. One `OverrideError` lists every
rejection. Its reasons are:

| Reason | Cause |
| --- | --- |
| `unknown_name` | The model has no variable with this name. |
| `no_start_value` | The init XML gives the variable no start value. |
| `not_changeable` | The init XML marks it `isValueChangeable="false"`, for example a `calculatedParameter`. |
| `conflicting_aliases` | Two keys set the same model name to different values. |
| `missing_init_xml` | The build has no init XML. |
| `invalid_value` | The value does not fit the variable's kind in the init XML: `Real`, `Integer` or `Boolean`. |
| `not_applied` | `run.log` refuses an override, reads back a different value, or has no readback line for it. |

The executable can read a value of the wrong kind, such as `fast` for a
`Real`, as 0 and still exit 0. So the runner writes a `Real` as a finite
number, an `Integer` as a whole number and a `Boolean` as `true` or `false`.

A changeable variable whose value equals the compiled start value is not
written. The runner records it as `already_compiled`. A rejection stops the
whole run. It never becomes one failed case, because a study drops failed cases
from its fits.

The runner always adds `LOG_SOLVER` to `-lv`. It merges a `-lv=` entry in
`extra_args` into the same flag, because a second `-lv` replaces the first.
With `LOG_SOLVER`, the executable writes `override NAME = VALUE` for each
override that it applied. This is a readback of the parameter value only.
`LOG_SOLVER` also writes lines for each solver step, so `run.log` gets larger.

Each run directory has `run.log` and `manifest.json`. A failed run keeps its
directory. With `execution.cleanup: true`, a run that succeeds deletes it. The
manifest records the command line as `argv` and the requested solver options
under `runtime`. Steady runs also record the effective parameter values and
hashes of the executable, initialization XML and override file. The
`overrides` block tracks each value from request through readback.

| Field | Meaning |
| --- | --- |
| `requested` | The case keys and values, before aliases. |
| `written` | The model names and values in `overrides.txt`. |
| `already_compiled` | The changeable model names whose request equals the compiled start value. |
| `rejected` | The `not_applied` rejections of a failed run. |
| `readback` | For each written name: `requested`, `observed` and `status` (`match`, `mismatch` or `unavailable`). |
| `file_sha256` | The SHA-256 of `overrides.txt`. |

The check cannot see a changeable parameter that OpenModelica evaluates at
compile time, such as static toe before BobLib #71. The override then applies and reads back,
but the physics does not change. Only an achieved signal shows that a change
took effect. See `RUNTIME_SAFE_PATHS` in
`optimization/response/pipeline/overrides.py`.

## Comparing native, FMU and DAE runs

The Linux benchmark builds three representations of the same standalone
VehicleFMI plant. Coast, drive and steer start at 15 m/s with constant inputs.
The default protocol interleaves three native and FMU runs per case, then
runs separate DAE diagnostics. Compilation and simulation have separate timings.

```bash
python -m simulations.benchmarks.representations build --output /tmp/plant-benchmark
python -m simulations.benchmarks.representations profile --output /tmp/plant-benchmark
```

The measurements directory contains the protocol, individual traces,
`summary.json` and `report.md`. Runtime comparisons depend on completion
and agreement with the native trajectory. Whole-process timings include
startup. A driving deadline requires separate per-update latency measurements.

## Optimization and validation

StandardSens sweeps BobLib standard studies. EnvelopeSens uses a separate
legacy capacity model, not the DynPy DOF selected for GGV or YMD.
[DOE workflows](doe-reverse-engineering.md) describes parameter sweeps, target
solving and vehicle comparisons.

Passing solver checks establishes internal consistency. Agreement with BobLib
or measured vehicle data requires separate correlation. Local envelope and
racing-line optimization do not establish a global optimum or dynamic stability.
