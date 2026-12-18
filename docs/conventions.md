# Vehicle geometry conventions

Reference for the `boblib.vehicle.v1` schema (`vehicle.yml`). Everything here was derived from the code; if no citation appears, treat it as unverified.

## Quick reference

| Axis | Direction | Units | Notes |
| --- | --- | --- | --- |
| **+X** | Forward (front of car) | metres | Origin at front-axle centreline |
| **+Y** | Left / outboard | metres | Only left side stored; right side derived by Y-flip |
| **+Z** | Up | metres | ⚠ See vertical datum section below |
| **Angles** | Camber, toe, roll | degrees | See sign conventions below |

**Frame:** Right-handed, chassis-fixed. Origin: front `wheel_center_m` is `[0, +0.6061, ...]`.

## Sign conventions

- **Camber**: inward tilt is negative (`engines/kinpy/kinematics.py`)
- **Toe**: `atan2(forward_y, forward_x)`. Toe-in on +Y (left) is positive.
- **Roll**: sampled in radians from Modelica; four-post report scales to degrees by 57.2958.
- **Heave**: negated from raw signal, so positive heave = chassis moves *up* relative to contacts.

## TTX25 MkII damper settings

Under either `front.actuation.shock` or `rear.actuation.shock`, replace the entire
`damper_table` entry with the following `damper` mapping. Retain the shock's other
fields (mount, spring table, and free length). This is an example setting, not a
recommended vehicle setup:

```yaml
damper:
  model: ohlins_ttx25_mkii
  dataset: ttx25_mkii_c12_r12_pdf_v1
  compression:
    valve: C12
    low_speed_clicks_from_closed: 6
    high_speed_turns_from_open: 4.3
  rebound:
    valve: R12
    low_speed_clicks_from_closed: 10
    high_speed_turns_from_open: 4.3
```

Specify exactly one of `damper` and `damper_table`. Explicit velocity/force tables
remain supported, in m/s and N, sorted by increasing velocity, with negative
rebound values, an exact `[0, 0]` row, and positive compression values. The
independent variable is **minus the derivative of shock length**, not wheel speed.

The initial dataset digitizes page 2 of `_TTX25 MkII Dyno N vs mmps.pdf` (C12/R12).
Only the following measured sweeps and interpolation within them are supported,
independently for compression and rebound:

- HS=4.3 turns from open, LS=0..25 integer clicks from closed. Measured clicks:
  0, 2, 4, 6, 10, 15, 25. Other integer clicks interpolate force at common speeds.
- LS=0 clicks, HS=0..4.3 turns. Measured turns: 0, 1, 2, 3, 4.3.

Other valve specifications and combinations such as LS=6/HS=2 fail explicitly.
No extrapolation in adjuster setting or interpolation between valve specs occurs.

#### Measured adjuster sweeps

A local CSV can supply a family of measured curves for one damper and valve
combination. The columns, in order, are `low_speed,high_speed,velocity_mps,force_n`.
Each adjuster pair uses the same signed velocity grid, including the origin.
The two adjuster columns use the units of the measurement fixture.

```bash
python -m common.damper_data.fit_table measurements.csv --compression 2 1 --rebound 5 0
```

The command prints a `damper_table` mapping for an axle or corner, including
the input digest and selected settings. A single adjuster sweep interpolates
between adjacent settings. For two varying adjusters, the fit normalizes both
ranges and blends the three curves of the surrounding Delaunay triangle.
The convex hull sets the interpolation boundary. A gap inside that boundary
can span unmeasured settings, so separate sweeps belong in separate files
when interpolation across the gap has no physical basis. All curves pass the
same force sign and terminal slope checks as an explicit table.

#### Inspect, generate, and run

From the BobSim root, inspect the resolved table and its provenance:

```bash
python -m common.damper_curves vehicle.yml --output resolved_dampers.json
make standard-eval-transient
```

Standard VehicleSim studies resolve the active `vehicle.yml`
damper settings at launch. Each simulation case receives its own
`damper_tables.txt` and `damper_curves.json` under its ignored run directory.
BobLib reads the named front and rear tables during simulation initialization.
For independent settings, `shock.damper_by_side` contains both `left` and `right`.
Each side accepts the same `damper` or `damper_table` mapping as the axle.
The axle curve remains the embedded fallback. If one axle has side settings,
the other axle supplies its shared curve to both wheels. These studies require
a VehicleSim build with corner table support. The fitted Compact suspension
uses its own damping calibration and rejects runtime curve replacement.
After one initial build with runtime-table support, changing supported damper
settings reuses the same executable. No record write, submodule commit, or
rebuild is needed for a damper-only change. Changes apply to the next study;
a launched batch of cases keeps its settings snapshot.
When only the damper curves differ, the status check keeps the runtime build
usable and warns that its embedded fallback tables are older. The CLI prints
the warning; the app marks the MBD Vehicle Definition status amber and explains
the difference in its tooltip. Runs without runtime loading use the embedded curves.
FourPostSim retains the quasi-static rig on main: damping is disabled and no
runtime damper file is loaded. Use VehicleSim's transient study to check damping.
Transient damper plots use the captured curves returned with the results, including
after temporary run-file cleanup. They do not reread the current vehicle settings.
Results without captured curves omit the reference overlay and issue a warning;
the simulated force-versus-speed samples remain available.

Older executables are rejected with a request to rebuild once. Standalone
BobLib simulations retain their record-based defaults; BobSim explicitly enables
runtime tables and passes each case's file path. Unsupported settings fail
before cases are queued. Geometry and other compiled vehicle changes still
require the normal Modelica generation/build workflow.
Automatic table loading owns `useRuntimeDamperTables` and `damperTableFile`;
conflicting per-case overrides fail before dispatch. Set
`simulation.runtime_damper_tables: false` to supply those overrides manually.
The resolved JSON records dataset SHA-256, settings, contributing curves,
interpolation weights, and limitations. Result archives include
`damper_curves.json`; packaged builds include only the runtime TTX25 dataset JSON.
The existing full-stack `make sync-vehicle-write` and app **Write to MBD** actions
rewrite other Modelica files, so do not use them for a damper-only settings change.
For a standalone BobLib fallback, use the normal record generator with an explicitly
selected vehicle and initialization; the obsolete flat-record patch command has been removed.

Curve generation works with the existing BobLib tabular component. The additional
table validation and diagnostic outputs require the updated BobLib checkout.
The sibling `BobLib` repository and BobSim's `engines/boblib` submodule
are separate checkouts: editing one does not update the other. Publish the BobLib
changes separately, advance BobSim's submodule to that commit, and build once.
Commit that submodule pointer with the BobSim
changes so other users receive the same implementation.

Reduced-order 6/10/14DOF models now evaluate the full table. Their existing static
motion ratio is wheel travel / shock travel: shaft speed = wheel jounce speed / MR,
and wheel damping force = shaft force / MR. If FourPost metrics are absent, the
existing MR=1 fallback remains; accurate wheel damping requires valid motion
ratios. The scalar damping parameter remains an endpoint-equivalent diagnostic.
3DOF has no suspension dynamics. Modal review values are local linearizations.

#### Fidelity and diagnostics

This is a chart-derived approximation, not a validated calibration of an
individual shock. The dataset assigns positive plotted force to compression and
negative to rebound; the PDF does not explicitly label these branches. Confirm
this assignment against a known-direction dyno test before relying on absolute
compression/rebound calibration.

The first sample is 12.5 mm/s. An imposed zero-force origin and linear segment to
that point approximate the near-zero loops; the occluded R12 LS25/HS4.3 sample
uses interpolation from the origin to 20 mm/s. Hysteresis, friction, gas preload,
temperature and acceleration effects are not independently identified. Interpolation
between adjuster settings is a modeling assumption, not an extra measurement.

Maximum digitized shaft speed is 0.25 m/s. Both engines extrapolate using the last
two points. Updated BobLib exposes `TabularDamper.extrapolating` and
`dissipatedPower`; reduced transients expose `damperCompressionVelFL` and
`damperExtrapolatedFL` (and FR/RL/RR equivalents). The extrapolation channels describe
saved samples; they are not a bound on intermediate solver evaluations.

The source digest, raw pixel samples and processed data live in
`common/damper_data`. Reproduce the extraction with a Python environment containing
`pypdf`, `numpy`, and Pillow:

```bash
python common/damper_data/digitize_ttx25.py "path/to/_TTX25 MkII Dyno N vs mmps.pdf" temp/ttx25
```

Inspect both generated trace overlays before replacing a dataset. Add new
calibrations under a new dataset version and extend the resolver's explicit
registry. The bundled `vehicle.yml` explicitly selects C6/R10 at HS4.3 on both
axles; other vehicles retain their explicitly configured tables or settings.

## Mirroring and hardpoint naming

Only one side is stored. The opposite corner is derived by negating Y. Asymmetric left/right geometry cannot be represented; importers must fail rather than pick a side.

**In a pure bump sweep**, both sides receive equal jounce, so roll centre lies exactly on the centreline (`rc_y_mm = 0.0`).

**Hardpoint suffixes:**
- `_i` = inboard (chassis-side)
- `_o` = outboard (upright-side)
- `fore`/`aft` = two inboard pickups of a wishbone

Instant centres are derived from the *midpoint* of each wishbone's two inboard pickups.

## Importing external geometry

External suspension exports (e.g. Lotus SHARK `.shk`) are typically in **millimetres** with a potentially different origin.

**Before importing:**
1. Compare a shared reference point (wheel centre is good).
2. If X, Y match to within ±0.01 mm, frames are aligned; use coordinates as-is.
3. If they differ, establish the datum shift explicitly — do not silently assume.
4. **Z is separate**: X/Y agreement does not mean Z is correct. See "Vertical datum" below.

**What gets withheld:** If Z datum is unclear, z-dependent outputs are suppressed (roll-centre height, migration, absolute heights, four-post jacking metrics). Angles and lengths are unaffected.

### Vertical datum (Z)

Unresolved: Z may be the road surface, or it may not, depending on whether reference radii in external files are loaded or unloaded. A SHA-256 digest (`<vehicle>.datum.json` sidecar per axle) records the verdict. If the digest does not match the current geometry, z-dependent output is withheld until someone confirms the frame with the data source.

This is deliberate: better to withhold than to publish silently wrong height-dependent metrics.

## Motor curves and scheduled gearing

The optional motor curve limits torque magnitude in drive and regeneration.
The horizontal axis is absolute shaft speed in rpm and the vertical axis is
torque in Nm. Linear interpolation holds the endpoint values outside the
table. The current and power limits still apply.

This six-speed example extends the existing `powertrain` records. A total
first-gear reduction of 19.25 and a final drive of 3.33 give a gearbox ratio
of 19.25 / 3.33 ≈ 5.78078. The example shift speeds suit the 0.2045 m wheel
and stay below 6500 rpm during acceleration through each upshift.

```yaml
pMotor:
  useTorqueTable: true
  torqueTable: [[0, 150], [3000, 120], [6000, 60]]
pDriveline:
  finalDriveRatio: 3.33
pTransmission:
  gearRatios: [5.78078, 4.20420, 3.50450, 3.03604, 2.74174, 2.54054]
  upshiftSpeeds: [6.0, 8.3, 10.1, 11.7, 13.0]
  downshiftSpeeds: [5.0, 7.1, 9.0, 10.5, 12.0]
  initialGear: 1
  shiftTime: 0.1
```

Each gear multiplies `pDriveline.finalDriveRatio`. The driven wheel radius
converts shaft speed to road speed in m/s. The shift thresholds apply at
each boundary and the ratio approaches its target with a time constant
of `shiftTime` seconds. Between 5 and 6 m/s the example retains whichever of
first and second gear was already engaged. Clutch slip and torque interruption fall outside this approximation.

VehicleSim uses the scheduled ratio in the transmission and VCU. A custom
schedule requires a vehicle-specific build and `modelica_initialization: legacy`
for a settling start with the supplied fixed-gear vehicle. The reusable native
binary supports a fixed reduction. GGV and the reduced acceleration limits
use the strongest available gear below the motor speed limit at each speed.
Their force envelope omits shift timing and hysteresis.

## Vehicle response measurements

The standard transient study samples the model every millisecond for the
sine fit. The solver still chooses its internal integration steps. Step
response endpoints use the time average over the final 0.5 seconds,
matching the settling hold. A positive `simulation.measurement_window_s`
sets this interval in seconds. Older step configurations that omit the field
use their final 20 samples.

In steady-state studies, `simulation.steady_state_strategy: continuation`
keeps the vehicle running through successive lateral acceleration targets
at the same speed. Each accepted target has its own settling event. A limit
at a later target leaves previously accepted results available.
