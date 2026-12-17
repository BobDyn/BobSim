# QSS and transient lap-time simulation

QSS Lap computes a speed profile along a fixed racing line using a GGV. Transient Lap integrates the selected DynPy model with a driver following a QSS reference. Differences include driver tracking, transient dynamics and the approximations in the envelope.

See [simulation-entrypoints.md](simulation-entrypoints.md) for fidelity context.

## Running lap simulations

```bash
make lap-eval-qss            # QSS only
make lap-eval-transient      # transient only
make lap-eval                # both
make lap-eval-all-dof        # all fidelities (3/6/10/14 DOF)
make lap-validation-visuals  # quick acceptance matrix across all DOFs
```

**Config:**
- Default: `simulations/lap/lap_time_eval_config.yml`
- Override: `make lap-eval LAP_CONFIG=path/to/config.yml`
- Change `model_dof` (3, 6, 10, or 14) in the config to select fidelity

**GGV behavior:**
- Generated envelopes use nine speed slices through the vehicle's drivetrain limit and automatically expand acceleration search bounds. Linked and supplied envelopes retain their original range.
- Generation solves the speed slices in parallel through `simulations/envelope/ggv/parallel.py`, the same code `make envelope-ggv` uses: one process per slice, up to the CPU count, with no setting to change it. Slices share no solver state, so the CSV is bit-identical to a serial solve. One CPU solves in-process. Each worker applies the event power cap to its own DynPy vehicle.
- The lap summary and report show the GGV speed range and whether its upper edge limits the lap.
- Cached GGV files are reused only when the model, settings, and physical inputs match. Otherwise they are regenerated.
- With `generate_if_missing: false`, an external CSV without provenance is explicitly unverified. Known older BobSim envelopes are rejected. A missing CSV fails.
- High-slip roots (sideslip > `max_abs_beta_rad`, steer > `max_abs_steering_rad`) are rejected; use EnvelopeSim YMD workflow for deliberate high-beta states
- Paths can contain `{model_dof}` placeholder to prevent silent reuse across fidelities
- `summary.json` records the GGV provenance and cache status.

**Power caps:**
- App QSS Lap inherits model fidelity and power limits from its linked GGV. It has no independent power setting.
- Standalone lap generation and Transient Lap use the configured event cap, limited by the vehicle powertrain. The default seed is 32 kW. This constant cap does not model energy depletion or thermal derating.

**Validation visuals:** `make lap-validation-visuals` generates a resumable 3/6/10/14DOF comparison matrix under `temp/lap_time_validation/`:

| Folder | Contains |
| --- | --- |
| `<dof>dof/envelopes/` | GGV 2D/3D, capability metrics, YMD views |
| `<dof>dof/qss/` | track corridor, racing line, speed/accel profiles |
| `<dof>dof/transient/` | path tracking, velocity/yaw/steer/accel histories, body/wheel states |
| `<dof>dof/` | raw CSVs and summary |
| `overlays/` | cross-fidelity GGV, speed, yaw-rate, lap-time comparisons (appears after 2+ DOFs complete) |

**Start here:** inspect `overlays/` to see whether an added DOF changes system-level results.

**Re-run options:**
```bash
make lap-validation-visuals              # resume from cached work
--force-laps                             # refresh laps only (keep envelopes)
--force                                  # regenerate everything
```

(Git ignores the bundle.)

## Track format and racing line

Boundary previews and saved racing-line reports use periodic cubic splines through every boundary point. Spline refinement bounds width between the neighboring cone segments and the wider adjacent cone pair, within 10 mm. It retains every cone and allows the measured width to vary. Optimization gates are evenly spaced along the paired-boundary midpoint reference.
Their target spacing is the nominal wheelbase, adjusted down
to divide the closed circuit evenly. Original CSV pairs preserve boundary
correspondence but do not set the optimization gate locations. Clearance is
checked at the resampled gates, not continuously between them.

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

The app has a Track analysis for importing the CSV and generating a racing line.
QSS Lap requires linked GGV and racing-line results. It uses the saved line
without re-optimization. Track, clearance or derived-width changes invalidate
the line connection until it is regenerated. Results include the boundaries,
line and curvature.

Periodic cubic splines use fixed gate-center chord parameters for both optimization and output. An analytic gradient and sparse spline solves support bounded L-BFGS-B optimization. Eight-point Gauss quadrature integrates squared curvature along each segment.

**Default track:** `simulations/lap/tracks/endurance_michigan_2019.csv` (2019 FSAE Michigan; metres, provenance in `tracks/README.md`).

**For acceptance tests:** `endurance_reference.csv` (synthetic 694 m course, fast for repeated 10/14DOF runs). Full 2 km course → `temp/lap_time_validation/reference_tracks/`. Both are rendered so real course is always visible as a system-level reference, not confused with test-only synthetic track.

The app offers `centerline` and `minimum_curvature` in the Track analysis. The standalone lap runner also supports `minimum_time_qss`:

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

## Forward transient calculation

The transient begins from a steady-state trim at the first QSS path point. If
that interpolated GGV point lies numerically on the feasibility edge, the
initializer searches inward in speed for the nearest valid equilibrium. A
feedforward/feedback driver commands:

- a sparse steady-state roadwheel-steer profile, interpolated along the path,
  plus heading and cross-track correction; and
- QSS longitudinal-acceleration feedforward plus speed-error correction.

Wheel torque is distributed using the vehicle drive and brake fractions. The
same suspension instant links, wheel rates, bar rates, tire forces, body states,
wheel speeds, and unsprung states used elsewhere in `dyn_py` are therefore
active according to the selected fidelity.

`transient_lap.csv` records time, wrapped station, unwrapped progress, tracking
errors, target/actual speed, and yaw rate. `summary.json` reports QSS time,
transient time, their delta, completion, and maximum lateral error.

The summary also records the active model space and validity limits. This is a
single-configuration simulation, so its `swept_parameters` list is empty. DOE
workflows must separately identify the one parameter changed in each variant;
the EnvelopeSens interval-splice table now does that explicitly and writes an
active/swept-space study manifest.

## Interpreting validation

First require the transient run to complete the lap without leaving the legal
corridor. Then compare QSS and transient speed, acceleration, yaw rate, and
attitude histories. Finally replay the same maneuver in BobLib and use the
existing reduced-order signal correlation tools. A smaller QSS/transient delta
does not by itself prove fidelity: agreement with BobLib and measured vehicle
data remains the reference.

The current driver follows a fixed QSS reference; it is not yet a closed-loop
optimal-control solver. Future transient line optimization can replace the
driver/objective without changing the shared track or vehicle equations.

## Verification boundary

The automated tests exercise equation evaluation, constant-radius QSS, a GGV
boundary point, a YMD point, and equilibrium-start transient integration for
all four fidelities. The validation bundle additionally requires every model
to converge its QSS lap, complete the transient lap, and remain inside the
track corridor. Non-converged YMD cells are masked in figures rather than
drawn as valid results.

This establishes internal functionality, not external truth. BobLib and test-
vehicle correlation remain a separate validation phase.

Simulation-only outputs support design trends and raw event-time sensitivities,
not Formula SAE competition points. BobSim does not contain a QSS-to-points
conversion. Such a claim requires controlled correlation, uncertainty, matching
competition telemetry, and demonstrated response-space coverage; absent that
evidence, `summary.json` declares `competition_points_supported: false`.

## Independent cone courses

`python -m simulations.lap.driver.line ../BobDIL/Assets/BobDIL/Config/Tracks/michigan-2019-sae.json Build/line.npz` fits a periodic rear axle path. The destination directory must exist. The input is the BobDIL marker format in metres, with a progress guide, independent markers and a finite timing stripe.

The spline optimizer penalizes curvature, length, irregular spacing and nearby markers at both axles. The optional `--wheelbase` and `--margin` arguments are in metres. The margin is a soft target. The output includes the line, projected marker gaps, fitting parameters and SHA-256 digest of the course. Tire trajectories and overhang clearance still depend on the trajectory that the vehicle actually drives.

## Michigan flying lap

The Michigan controller uses the practice EV, the 2019 or 2022 SAE course and the 120 Hz BobDIL native host. The Linux build needs a trusted local LiteDirect export, FMPy in the Python environment, the BobLib submodule and the BobDIL checkout alongside BobSim. With the line above, a two-pass run from BobSim is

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

Each lap run retains its exact GGV input as `usage_ggv.csv` and exports
`qss_operating_states.csv`, `qss_state_frequency.csv` and `qss_ggv_usage.png`.
Transient runs also export the corresponding `transient_*` artifacts. The app
archives these outputs, exposes their CSVs in the signal explorer, and includes
usage figures in the lap PDF. Existing GGV/racing-line connections select inputs.

Frequency is **time spent**, not sample count: QSS points carry segment duration;
transient points carry the following sample interval, clipped at the first finish
crossing. An incomplete transient describes only its simulated duration. Occupancy
CSVs contain 16 bins per dimension in speed, signed lateral acceleration and
longitudinal acceleration, with explicit edges, counts, seconds and percentage.
The report shows the operating cloud on GGV speed slices and three 24-bin marginal
heatmaps. Bins span the observed range, including points outside the map.

Acceleration uses horizontal velocity-tangent/normal axes. Transient export
rotates the full inertial acceleration (including angular transport) into that
frame. QSS acceleration is a segment average; its local drive/brake margins are
diagnostics, not residuals of the forward/backward propagation. Missing limits,
negative margins and speeds outside the map are retained and flagged; the solver's
endpoint-clamped speed interpolation is unchanged. Occupancy is not a tire-force
utilization percentage. The usage report consumes no YMD surface: the current lap
solver uses GGV alone and does not constrain yaw-moment demand against YMD.
