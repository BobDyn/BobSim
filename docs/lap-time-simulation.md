# QSS and transient lap-time simulation

A QSS lap combines a racing line with the vehicle’s acceleration limits.
A [Michigan flying lap](#michigan-flying-lap) advances the vehicle at
120 Hz under steering, accelerator and brake commands. The two workflows
use different course representations and timing conventions.

## Compiled BobLib laps

The Linux host uses the [installed Lite build](workflows.md#matched-lite-studies)
and the current Setup. The transient run also needs the BobDIL native host.
`BOBSIM_BOBDIL` selects a checkout outside the default sibling directory.

```bash
make RUN= lap-eval
make RUN= lap-eval-transient DRIVER_YEAR=2019
make RUN= lap-eval LAP_SCENARIO=both
```

The first command runs QSS. Its default acceleration map has eight directions
at each of seven speeds from 6 to 35 m/s. The upper edge can limit the lap,
as recorded in `grid_limited`. Speeds below the first slice stop the solve.
`TRACK` selects a boundary CSV, and `NATIVE_WIDTH` overrides the nominal
outside-tire width. A named FMU requires a width.

A new linked QSS analysis with a compiled GGV uses `gate_sampling: track_rows`
for its generated racing line. The 2019 CSV supplies 150 gate pairs.
Clearance is enforced at the sampled gates. The `wheelbase` option resamples
the boundaries and can change the curvature and required speed range.
The Michigan driver checks the moving vehicle footprint against individual
markers in the BobDIL course. Its timed lap uses a separate fitted line.

The transient command runs calibration, a timed lap and a repeat in a fresh
FMU. The published `driver-*/stint/` directory contains `timing.json`,
`telemetry.csv` and `commands.csv`. The host validates the marker set and
checks that the repeat reproduces the commands, vehicle outputs and crossing
times. Setup vehicles must fit the practice EV geometry. With a named FMU,
the driver assumes that geometry.

## Track format and racing line

The Michigan example uses each row of the paired-boundary CSV as a clearance gate.
The optional wheelbase setting resamples the gates at equal intervals along
the midpoint reference. In either case, clearance applies at the gates.
The line can cross a boundary between gates.

**Track input:** closed sequence of paired boundary points (metres):
```csv
x1,y1,x2,y2
...
```

Vehicle width comes from the widest axle spacing plus its tire section width.
The vehicle-center offset is bounded by half the gate width minus half the
vehicle width and the requested edge clearance.

Each row pairs two boundary points across the track. Rows follow the circuit
in order and each boundary stays on the same side. The track closes automatically.
Legacy `left_x_m,left_y_m,right_x_m,right_y_m` headers are also accepted.

**Study → Add simulation → Racing line** generates a reusable path from the CSV.
QSS lap requires linked GGV and racing-line results. It uses the saved line
without re-optimization. Track, clearance or derived-width changes invalidate
the line connection until it is regenerated. Results include the boundaries,
line and curvature.

Periodic cubic splines use fixed gate-center chord parameters for both optimization and output. An analytic gradient and sparse spline solves support bounded L-BFGS-B optimization. Eight-point Gauss quadrature integrates squared curvature along each segment.

**Default track:** `simulations/lap/tracks/endurance_michigan_2019.csv` (2019 FSAE Michigan; metres, provenance in `tracks/README.md`).

The shorter `endurance_reference.csv` is a synthetic course for regression
tests. It has a different length and layout from the Michigan circuit.

The app offers `centerline` and `minimum_curvature` in Racing line. The standalone lap runner also supports `minimum_time_qss`:

- `centerline` uses zero gate offset.
- `minimum_curvature` minimizes integrated squared curvature. This is the default.
  The lap speed profile is solved along this fixed line. Vehicle width constrains the path, but tire grip and power do not enter the curvature objective.
- `minimum_time_qss` starts from the minimum-curvature line and minimizes the
  actual propagated QSS lap time. This optional search takes longer.

Integrated absolute curvature is deliberately not the final objective. It is
nearly fixed at one revolution for many simple closed tracks and does not price
corner radius, acceleration zones, braking zones, or speed-dependent grip.

## QSS calculation

At every path sample, curvature and the GGV lateral boundary set a local speed
ceiling. Alternating closed-loop forward and backward passes then enforce the
available combined acceleration and braking at each speed and lateral load.
The GGV uses path-tangent and path-normal acceleration. The forward pass retains
negative upper acceleration limits, so a vehicle that cannot maintain speed
slows down. The final segment time uses the two endpoint speeds.

The output `qss_lap.csv` contains station, path geometry, speed, longitudinal
and lateral acceleration, and segment time. It is an equilibrium envelope
calculation: it does not include actuator lag, tire relaxation, or the time
needed for roll, pitch, wheel-speed, and wheel-hop states to settle.

## Independent cone courses

`python -m simulations.lap.driver.line ../BobDIL/Assets/BobDIL/Config/Tracks/michigan-2019-sae.json Build/line.npz` fits a periodic rear axle path. The destination directory must exist. The input is the BobDIL marker format in metres, with a progress guide, independent markers and a finite timing stripe.

The spline optimizer penalizes curvature, length, irregular spacing and nearby markers at both axles. The optional `--wheelbase` and `--margin` arguments are in metres. The margin is a soft target. The output includes the line, projected marker gaps, fitting parameters and SHA-256 digest of the course. Tire trajectories and overhang clearance still depend on the trajectory that the vehicle actually drives.

## Michigan flying lap

The Michigan controller uses the practice EV, the 2019 or 2022 SAE course and the 120 Hz BobDIL native host. The Linux build needs a trusted local Lite driving export, FMPy in the Python environment, the BobLib submodule and the BobDIL checkout alongside BobSim. With the line above, a two-pass run from BobSim is

```sh
cmake -S ../BobDIL/native -B ../BobDIL/build/native -DCMAKE_BUILD_TYPE=Release
cmake --build ../BobDIL/build/native
make build-lite LITE_LOW_SPEED=1 LITE_OUTPUT_DIR=Build/driving
python -m simulations.lap.driver.study ../BobDIL/Assets/BobDIL/Config/Tracks/michigan-2019-sae.json Build/line.npz Build/driving Build/lap --plugin ../BobDIL/build/native/libbobdil_fmi.so
```

The calibration pass measures tracking error along the line. The second pass uses a fresh FMU and a speed limit fitted to that error, with additional local caps on the 2019 layout only. Both passes start with an 8 m/s approach. Steering uses curvature preview with heading, yaw rate and cross-track feedback. The default handwheel limit is 90 degrees in each direction with 300 degrees/s slew. The options `--baseline-rate` and `--rate` set the two slew limits. Both speed envelopes default to 94 percent and scale independently with `--baseline-pace` and `--pace`.

For the shorter 2022 course, a wider target clearance and stronger regularization give a smooth line through the slaloms. A two-lap stint with a repeatability check uses the same vehicle and plugin.

```sh
course=../BobDIL/Assets/BobDIL/Config/Tracks/michigan-2022-sae.json
python -m simulations.lap.driver.line "$course" Build/line22.npz --margin 1.57 --regularization 0.00025
python -m simulations.lap.driver.study "$course" Build/line22.npz Build/driving Build/stint --plugin ../BobDIL/build/native/libbobdil_fmi.so --laps 2 --repeat
```

Each run uses a new output directory. The approach ends at the first crossing of the finite timing stripe. Each subsequent crossing completes one timed lap, with no reset between laps. The study checks forward progress, marker sides and rectangular body and wheel envelopes against circular marker footprints at ten subdivisions per step. Estimated clearance depends on the practice vehicle dimensions and the accuracy of the drawing.

The local results include per-lap metrics in `timing.json`, all commands from the approach onward in `commands.csv`, and the continuous trace in `lap.npz`. The fastest lap supplies `telemetry.csv` unless a one-based selection such as `--lap 2` is given. A failed clearance check on any lap invalidates the stint. With `--repeat`, a fresh FMU repeats the approach and first lap. The commands, vehicle outputs and crossing times must match exactly. Host execution times vary and are excluded.

An existing local calibration can replace the fitting pass with `--controller driver.json` and an optional `--profile speeds.npy`. The JSON fields use the scalar arguments of `simulations.lap.driver.controller.run`, including `rate` in radians per second, `lock` in degrees and `start` in metres. The additional `initial` field sets the starting speed in m/s. The profile contains two rows of increasing station in metres and speed limit in m/s. File stems in `line` and `profile` are checked against the explicit inputs. The command line determines the timed lap count. Calibration, vehicle files and recordings remain local.

The BobDIL replay exporter consumes a clean study directory and its matching FMU. For the 2019 example the command is

```sh
python ../BobDIL/tools/export_replay.py Build/lap Build/driving/LiteDirect.fmu
```

## Operating-state frequency

The linked study archives its GGV as `usage_ggv.csv`. Segment durations
weight the operating points in `qss_operating_states.csv` and the bins in
`qss_state_frequency.csv`. The PDF and `qss_ggv_usage.png` show time spent
at each speed and acceleration. Drive and brake margins use segment averages.
The QSS speed calculation uses GGV alone. Yaw moment limits, transient tire
response and the swept vehicle footprint require separate checks.
