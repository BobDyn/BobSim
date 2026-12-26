# Simulation entry points

Full MBD and Lite are BobLib vehicle formulations. The study method determines
how the model is evaluated. For example, a Lite driving FMU exposes a
Co-Simulation interface for the driver and a separate residual library for
operating-point calculations.

## Models

| Formulation | Representation | Practice EV use |
| --- | --- | --- |
| Full MBD | Explicit multibody joints and constraints | Native steering response and the matched reference for operating points |
| Lite | Independent chassis and suspension coordinates with attached wheel and tire models | GGV, YMD and driver-controlled laps |

## App simulations

**Study → Setup → Add simulation** offers the following analyses.

| Simulation | Calculation | Inputs and results |
| --- | --- | --- |
| Four Post | BobLib prescribes chassis roll about global x and heave along rotated local z. Contact-patch global heights remain fixed while other contact motions are free. | Vehicle suspension, heave, roll, handwheel input and test forces. Reports geometry, motion ratios, loads and stiffness metrics. |
| Maneuver | Full MBD integrates a ramp, step or sine input with speed control. | Handwheel angle, speed and waveform timing. Results include signal histories, replay and a response report. |
| GGV | Lite solves radial acceleration limits. | Speed grid and direction count. The resulting envelope supplies the QSS lap. |
| YMD | Lite sweeps sideslip and handwheel angle at each speed. | The grid records lateral acceleration, yaw moment and residuals at each point. |
| Racing line | Periodic boundary splines interpolate the cones. A bounded sparse optimization minimizes integrated squared path curvature. | Paired-boundary CSV and edge clearance. Vehicle width and wheelbase come from Setup. Results include the saved path, curvature and report. |
| QSS lap | Forward acceleration and backward braking passes solve a closed-lap speed profile on the saved path. | Linked GGV and racing-line results. Fidelity and power limits come from the GGV. Results include lap time, speed and acceleration along the path. |

The Linux x86-64 app uses the saved study vehicles for GGV and YMD. A
separately registered calibration enables **YMD (registered vehicle)**.
**Michigan driver & advanced studies** includes fixed lateral acceleration
sweeps and a driver-controlled lap with a fresh FMU for the repeat.

The [Practice EV bundle](example.md) includes the compiled vehicle and
comparison evidence. New builds require OpenModelica and a native toolchain.
[Earlier results](reduced-order-dynamics.md) keep their original conventions.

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
| `envelope-ggv`, `envelope-ymd`, `envelope-all` | [Compiled Setup or named FMU](workflows.md#matched-lite-studies) |
| `native-ggv`, `native-ymd`, `native-lap` | [Compiled BobLib maps and QSS lap](workflows.md#compiled-ggv-ymd-and-lap-studies) |
| `lap-eval-qss`, `lap-eval-transient`, `lap-eval` | Compiled QSS study and repeat-checked Michigan driver |

The standalone lap runner can generate its own inputs. In Study, a QSS lap
uses linked GGV and racing-line cases. The run plan schedules missing inputs first.

Legacy output directories remain `simulations/mbd/generated_results` for
standard reports and `simulations/reduced` for reduced response artifacts.
Envelope maps and reports use `simulations/envelope/Build` and
`simulations/envelope/results`. The compiled studies share
`simulations/envelope/Build/native`. Other standalone laps use `simulations/lap/results`.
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

StandardSens sweeps Full MBD response studies. EnvelopeSens evaluates each
vehicle variant with the compiled Lite GGV and YMD solvers.
[DOE workflows](doe-reverse-engineering.md) describes parameter sweeps, target
solving and vehicle comparisons.

Passing solver checks establishes internal consistency. Agreement with BobLib
or measured vehicle data requires separate correlation. Local envelope and
racing-line optimization do not establish a global optimum or dynamic stability.
