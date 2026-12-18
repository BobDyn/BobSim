# Reduced-order vehicle dynamics

**TL;DR:** `engines/dynpy` is a fast, inspectable reduced-order vehicle model for envelopes and transient lap simulation. Intentionally lower fidelity than BobLib but explicitly correlated against it. Choose 3/6/10/14 DOF to quantify the value of each added state.

KinPy owns the suspension geometry. DynPy and the app reach it through a
vehicle YAML adapter, `CornerKinematics`. The adapter solves each corner with
`engines/kinpy/corner_solver.py`. That solver has the same unknowns and
residual as the original `QuarterCar` assembly, written on plain floats, and
uses Newton's method with an exact Jacobian. The same Jacobian gives the
contact-patch motion per unit jounce, so instant links need no extra solves.
`tests/test_corner_solver.py` holds the two in step. Lookup tables are sampled
from that solver.

## Using the unified vehicle interface

```python
from engines.dynpy import Vehicle

vehicle = Vehicle.from_yaml()
wheel_state = vehicle.kinematics_at([0.01, -0.01, 0.0, 0.0])  # all four wheels
model_14dof = vehicle.model(14)                               # 14DOF transient
trim = vehicle.steady_state(14, speed_mps=12.0)              # QSS trim at 12 m/s
```

The vehicle definition and kinematics cache are shared across all DOF models. Import `create_kinematics` from `engines.kinpy`. Dynamics constructors, QSS and
transient solvers are exposed by `engines.dynpy`.

## Fidelity ladder

"DOF" counts generalized coordinates. A second-order mechanical model has two
first-order states per coordinate.

| Model | Generalized coordinates | First-order states | Added physics |
| --- | --- | ---: | --- |
| 3DOF | global x, global y, yaw | 6 | planar motion, algebraic pitch/roll load transfer, fixed drive/brake distribution |
| 6DOF | body x/y/z and roll/pitch/yaw | 12 | heave, roll, pitch, instant-link suspension load transfer, aero pitch |
| 10DOF | 6DOF body + four wheel angles | 20 | individual wheel speed/slip and torque balance |
| 14DOF | 10DOF + four unsprung vertical positions | 28 | tire vertical compliance, wheel hop, and road-height inputs |

Each row is nested in the next. The 3DOF planar equations are therefore the
planar projection of the 6DOF model, and the 10/14DOF models do not carry a
second copy of the body or tire equations.

## Dynamics equations

**Coordinate frame:** x = forward, y = left, z = up.

**Body motion:**
```
v_dot = sum(F) / m - omega × v          (translational, body frame)
omega_dot = I^-1 (sum(M) - omega × I·omega)  (rotational)
```

**Load transfer:**
- 3DOF: pitch/roll moments closed algebraically (longitudinal ∝ ride height + wheelbase, lateral ∝ roll-stiffness split)
- 6DOF: heave/roll/pitch integrated with wheel rates, damping, anti-roll stiffness, preload
- 10DOF: adds wheel rotation dynamics
- 14DOF: integrates unsprung vertical motion and tire vertical compliance

**Tire model:**

Front and rear use their own `tire.template` selections. `aero.tire_template`
is a fallback only when an axle has no selection. Load validity is checked
against each corner's active fit.
- Contact patch position/velocity from kinematics evaluator (includes bump toe, camber, migration effects)
- Slip evaluated in individual wheel frames
- MF5.2 Fx, Fy, Mx, My and Mz curves with load and camber dependence
- MF5.2 combined slip, shifts, scale factors and post-peak force reduction

**Drive and brake:**
- Drive torque: `drive_distribution_front` from `vehicle.yml` (0 = RWD)
- Brake torque: front brake fraction from `vehicle.yml`
- Capability limited by: motor/VCU peak torque, FSAE motoring-power limit, peak power, rpm ceiling
- Competition limit (80 kW) ≠ hardware rating (124 kW)

**Driver inputs (pedals):** the plant integrates wheel torques (`ModelInputs`).
Drivers, lap controllers and maneuver cases give `PedalInputs` (steering,
accelerator pedal, brake pedal). `PedalMap` in `engines/dynpy/pedals.py`
resolves them with the law of `BobLib.Controllers.VCU`, so the same commands
drive DynPy and BobLib's `VehicleFMI`:

- Accelerator: pedal × `pVCU.tau_max` × final drive × active gear ratio at
  the driven axle. The
  motor, power, gear and rpm limits then saturate that demand.
- Brake: pedal × `pVCU.mechanicalBrakeTorqueLimit` (1500 N m when `vehicle.yml`
  does not set it, the BobLib record default), split by `brake.front_bias`.
- Regenerative braking is off, as in the BobLib default VCU.
- A pedal-driven run adds `acceleratorPedalCommand` and `brakePedalCommand` to
  its signals. `Vehicle.pedal_map.pedals_for_wheel_torques` gives the pedals of
  a QSS trim.

QSS trims and the GGV still solve for wheel torque. A trim has no driver.

**Power limiting (event studies):** Use `Vehicle.with_power_limit()` to cap capability without modifying `vehicle.yml`. Endurance default is 32 kW constant cap (energy-budget proxy, not thermal model).

The 10/14DOF QSS constraints retain wheel inertia. A prescribed vehicle
acceleration therefore gives each wheel the corresponding rolling angular
acceleration rather than incorrectly imposing zero wheel acceleration. In the
14DOF equations, longitudinal and lateral translation use total vehicle mass;
sprung mass is used only for the independently released chassis heave equation.

DynPy interpolates drag, downforce and all three CFD moments at the current
front and rear axle ride heights. Heights come from the chassis-mounted
reference points in `vehicle.yml`, mirrored for the right side, as in BobLib.
Queries outside the CFD grids clamp to the grid edges. The force acts at
`aero_ref_m`, with the interpolated free moment added to its moment about the CG.
Loads scale with air density and full three-dimensional speed. DynPy currently
assumes still air. The 3 DOF model keeps the nominal chassis pose and closes
vertical aero loads algebraically. The 6, 10 and 14 DOF models update the aero
map as the chassis moves.

`vehicle.yml` supplies geometry, component mass/inertia, wheel/tire values,
suspension tables, aero maps, and powertrain layout. Shock motion ratios and
anti-roll stiffness come from the YAML geometry. FourPost calibration requires
an explicit `four_post_metrics_path`.

## Double-wishbone kinematic coupling

The dynamic system receives suspension hardpoints, not hand-entered curves,
instant centers, or jacking coefficients. The KinPy `CornerKinematics` adapter uses the original
`QuarterCar` constraint solver to derive contact-patch
and wheel-center migration; camber, toe, caster, KPI, trail, and scrub; and the
contact-patch tangent across wheel travel. At each corner's current jounce and
the commanded rack displacement, DynPy consumes one four-corner kinematic state. Steering headings are taken from the solved wheel
poses, including the linkage's Ackermann behavior. The existing `steering_rad`
input specifies mean front-wheel heading at nominal ride height and is converted
to rack travel through KinPy. `ModelInputs.rack_displacement_m` supplies rack
travel directly when provided. The reciprocal instantaneous
links remain:

```text
Fz_geometric / Fx = -dx_contact / dz_contact
Fz_geometric / Fy = -dy_contact / dz_contact
```

That returned state retains the requested `FL, FR, RL, RR` jounce vector. Each
`dyn_py` force evaluation exposes the individual jounces and rates together
with contact-patch position/tangent, wheel-center migration, camber, toe,
caster, KPI, mechanical trail, scrub radius, and longitudinal/lateral
instant-link coefficients. Transient results publish the same corner channels
with `FL`, `FR`, `RL`, and `RR` suffixes, so suspension motion can be inspected
without reconstructing it from chassis roll, pitch, and heave.

This is equivalent to the side-view and front-view swing-arm line of action,
but remains valid when the 3D wishbone pivot axes are swept and a simple 2D
hardpoint projection is not. Left/right geometry is mirrored at the lookup
boundary; longitudinal coefficients retain their axle sign.

The app selects cached KinPy evaluation automatically. Front corners use a
jounce/rack grid that fills as a run visits new regions. The 3 DOF model stays
on the zero-jounce steering row. Rear corners use jounce curves. Each front
cell is checked against an exact midpoint solve before interpolation. Failed
checks and travel outside the grid use the direct solve. Contact positions
and their jounce derivatives share the same interpolation polynomial.

The Python API retains `nonlinear` evaluation as a correlation reference.
It costs about 0.3 ms for four corners. Each solve starts from a guess
predicted off a cached solve on a fixed 2.5 mm jounce by 1 mm rack grid, so a
result does not depend on call order. The existing benchmark covers zero-rack
travel curves:

```bash
make reduced-kinematics-benchmark
make reduced-eval REDUCED_KINEMATICS=nonlinear
```

Spring/damper and stabilizer-bar forces remain a separate elastic path. Springs
are projected through the BobLib/FourPost motion ratio to an equivalent wheel
rate. Dampers evaluate the full compression-positive shaft force table at wheel
jounce speed divided by the static wheel/shock motion ratio; force is divided
by that same ratio to preserve power. Named TTX25 settings resolve to the same
table used by BobLib (see `conventions.md`). Bar torsion is projected to axle roll stiffness and
applied as equal-and-opposite corner force. In 6/10DOF the massless-upright
closure is

```text
Fz_tire = Fz_spring/damper/bar + Fz_geometric
```

In 14DOF the geometric force acts upward on the sprung body and with equal and
opposite sign on the explicit unsprung mass.

Repeat the hardpoint-force correlation against a fresh BobLib FourPost report:

```bash
make standard-eval-four-post
make reduced-suspension-correlation
```

For the default vehicle used during implementation, the nominal longitudinal
jacking coefficients differed from BobLib by 2.23% at the front axle and 1.55%
at the rear. Symmetry predicts zero net axle heave from equal left/right lateral
force; BobLib returned residual coefficients below `8.4e-5`.

## QSS is a constraint on the transient model

QSS does not use a parallel force implementation. It evaluates the transient
equations and constrains selected generalized accelerations:

- constant-radius trim: all generalized accelerations are zero in the body
  frame; centripetal acceleration remains through `omega x v`;
- GGV point: path-tangential and path-normal accelerations are solved with
  constant sideslip and heading rate `psi_dot = an / V`. Retained body angular
  accelerations and world-vertical acceleration are zero. Wheel acceleration
  preserves the local slip ratio. At each normal demand, the solver maximizes and minimizes tangential acceleration under the
  same tire and actuator limits. The lateral endpoint maximizes normal
  acceleration with tangential acceleration free.
- YMD point: sideslip and steer are imposed, longitudinal/vertical/wheel states
  are equilibrated, and lateral acceleration plus yaw moment are outputs.

Acceleration and constant-radius trims solve rack travel directly. Tire loads
and massless-wheel slips are algebraic unknowns solved alongside body equilibrium.
MF5.2 is evaluated directly at those slips, without nested tire-force inversion.
These algebraic unknowns do not add dynamic DOFs. The GGV solver maximizes
each boundary with the same equations and retains the trim search as a fallback.
Each accepted boundary is then polished with a few Newton steps until the
equations close to about 1e-10 in scaled units. SLSQP alone only meets them to
its own tolerance, and at the lateral limit the coasting torque sits on the
drive/brake distribution switch, so the leftover error depended on float
rounding and differed between CPUs. The polish works on each side of that
switch separately and moves the boundary value only by about the residual.
File-backed GGV runs, and GGVs that lap evaluation generates, solve speed slices
in separate processes, one per slice up to the CPU count.
Lateral samples within each slice retain their continuation order.
SLSQP's finite-difference Jacobians dominate a GGV solve, so the constraint
Jacobians are built by `engines/dynpy/jacobian.py` with the same steps and
quotients SciPy uses, but every column point is handed to
`model.evaluate_batch` first. The 3DOF model evaluates those rows as arrays,
including the tire calls, and the scalar `evaluate` reads them from a cache.
Batch rows match row-by-row evaluation to rounding, so the solve follows the
same path. Other fidelities batch by looping rows until they get their own
vectorized path.
GGV checks independent tire-force inversion at the solved loads, then verifies
load and wheel-torque balance. Near tire peaks, transient evaluation starting
from static loads can select a different saturated branch. A valid QSS point
does not guarantee identical transient initialization.
Drive power is evaluated from wheel torque and angular speed. An upper tangential
acceleration limit can be negative when drag exceeds available propulsion.
`QSSResult` keeps its body-axis acceleration properties. GGV uses the explicit
`path_longitudinal_acceleration_mps2` and `path_lateral_acceleration_mps2` properties.

This is a local QSS approximation. Zero angular acceleration does not imply zero
yaw rate or, with a full inertia tensor, zero net moment. Along a real racing
line, `psi_ddot = curvature * at + V² * d(curvature)/ds` when sideslip is constant.
The envelope omits this yaw-acceleration demand and does not certify dynamic
stability. Continuation and optional multistart reduce local-solver failures,
but do not prove global optimality. DynPy solves both turn directions independently. Signed lateral acceleration
is retained through GGV storage and lap interpolation.

QSS rejects equilibria outside each corner's fitted slip-angle or slip-ratio
range. GGV requires positive load at every wheel. Below `FZMIN`, the existing
tire model scales the wrench toward zero load. This region is outside the fitted
data. `enforce_tire_load_range` retains the upper `FZMAX` check. YMD still checks
both fitted load limits. GGV and lap workflows select numerical settings internally
and ignore legacy search controls in saved configs. Speed samples follow the
vehicle's drivetrain limit. Acceleration bounds expand until the envelope closes,
then lateral samples span the solved range. A failed search reports an error
rather than a clipped envelope. Multistart follows failed continuation. Sideslip
and roadwheel-steer limits remain model assumptions, recorded in lap summaries.


Select the GGV backend in `simulations/envelope/ggv/ggv_config.yml`:

```yaml
generation:
  model_dof: 6  # 3, 6, 10, or 14
```

YMD is fixed to 14DOF. The file-backed YMD and GGV workflows share nine
positive speed samples through the drivetrain speed ceiling. Zero speed is
excluded because the slip-based quasi-static formulation is singular at rest.
YMD evaluates a steering/sideslip carpet at every speed and reports sampled
outer bounds in **speed, lateral acceleration, and yaw moment**, plus the
zero-yaw-moment trim curve. This differs from GGV's speed/ax/ay surface.
YMD holds the configured yaw rate; it does not solve a full combined-acceleration
GGV surface or impose steady circular motion on every nonzero-moment point.

Only solved, slip-valid states within drivetrain/brake force and power limits
contribute to the YMD surface. Tire load-fit bounds are advisory: out-of-range
loads remain visible and are tagged as extrapolated, with actual loads and fit
bounds exported per point. File-backed YMD disables the legacy load rejection
switch; the low-level generator retains it for strict validation studies.
Equation convergence, tire-slip validity and tire-load validity are recorded
separately, so exceeding the fit range is not mislabeled solver failure.
A rejected moment-state solve receives independent cold and neutral-state retries with a tighter
optimizer tolerance. This avoids treating a bad continuation guess or an
inadmissible slip branch as proof that the operating point is impossible.
Residual acceptance and tire-fit bounds are unchanged; `solver_attempts` records
the attempts (at most four equation solves including the neutral seed). Successful first attempts are retained. YMD's reported body-lateral
acceleration uses the full body-rate transport term, including roll/pitch,
instead of substituting the prescribed world yaw rate. Adjacent valid grid triangles define the sampled bounds; no convex
hull closes rejected regions. Outer bounds do not encode internal gaps in yaw
authority. Surface faces between recorded velocities are display interpolation.
A speed with no accepted sampled states remains in the CSV and slider; that
alone is not proof that no feasible state exists. Increase angular resolution
or widen the steering/sideslip bounds when assessing boundary convergence.

## Transient runs and BobLib comparison

Run a reduced-order step steer from a solved straight-line trim:

```bash
make reduced-eval REDUCED_DOF=6
```

Compare common time histories with an existing OpenModelica result CSV:

```bash
make reduced-eval \
  REDUCED_DOF=10 \
  REDUCED_BOBLIB_CSV=simulations/mbd/BuildBobLib/VehicleSim/results/run_.../BobLib.Experiments.Standards.VehicleSim_res.csv
```

The comparison reports RMSE, range-normalized RMSE, maximum absolute error, and
bias for common channels such as `velX`, `velY`, `yawVel`, `sideslip`, `accX`,
`accY`, and `roll`. Steering inputs must represent the same roadwheel motion;
do not compare handwheel and roadwheel degrees without applying the steering
ratio.

For a real validation pass, run `standard-eval-transient`, retain its result
CSV, then compare all four reduced fidelities against the same case. Use the
error movement between adjacent fidelities to identify whether disagreement is
caused by body attitude, wheel rotation, unsprung motion, or physics that still
belongs only to BobLib.

The repeatable fidelity-discrimination suite makes that comparison directly:

```bash
make reduced-fidelity-suite
make reduced-fidelity-suite REDUCED_MBD_DIR=path/to/boblib_case_csvs
```

It writes common-axis 3/6/10/14DOF overlays under
`temp/fidelity_validation/`. When `REDUCED_MBD_DIR` is supplied, the directory
may contain `step_steer.csv`, `slalom.csv`, `brake_in_turn.csv`, and
`four_wheel_bump.csv`. Each available BobLib CSV is drawn as `MBD (BobLib)`, a
reduced-minus-MBD residual page is added, and RMSE/normalized RMSE/max error/
bias are written to JSON. Each case holds the trim pedals and `brake_in_turn`
ramps to a 20% brake pedal, so the same steering and pedal commands can drive
`VehicleFMI` for the reference CSV.

The cases are intentionally not redundant:

| Case | Difference it should expose | Lowest useful model |
| --- | --- | --- |
| Step steer | yaw/ay response and sprung roll buildup | 3DOF for planar response; 6DOF for roll |
| 1.2 Hz slalom | gain, phase, and transient load transfer | 6DOF |
| Brake in turn | combined slip, pitch transfer, wheel slip dynamics | 10DOF when wheel-speed transients matter |
| Four-wheel bump | tire vertical compliance, wheel hop, road input | 14DOF |

BobLib is the MBD implementation reference, not automatically physical truth.
Agreement with measured vehicle data remains the final validation layer. This
distinction is kept explicit in the artifact names and metrics.

Before BobLib correlation, run the internal all-fidelity acceptance bundle:

```bash
make lap-validation-visuals
```

This exercises model-specific GGV and YMD calculations and a complete QSS plus
transient lap for 3/6/10/14DOF. Inspect the generated figures under
`temp/lap_time_validation/`; this folder is disposable and gitignored.

## Current reduction limits

- Left and right corners have independent travel and opposite rack inputs,
  but their hardpoints still come from mirrored axle geometry. Midpoint checks
  limit interpolation error locally, but do not prove an error bound throughout
  every grid cell.
- Pushrod/bellcrank motion ratio remains a nominal tangent projection, and
  compliance plus detailed individual link loads remain BobLib validation
  targets.
- Tire forces and moments use BobLib's steady-state MF5.2 curves.
  Relaxation-length states are not included. The 3/6DOF models solve algebraic
  wheel slip within the tire fit bounds and reject trims that miss wheel torque
  demand, including rolling resistance. The 10/14DOF models obtain slip from
  wheel rotation with `J*omega_dot = torque + My - Fx*radius`. The chassis
  moment balance excludes torque accelerating wheel spin. Wheel gyroscopic
  coupling and steering inertia remain outside the reduced model.
- The powertrain is represented by wheel torque in the transient equations.
  The pedal map is static: it has no motor, inverter or brake-line dynamics.
  The GGV power cap remains an outer feasibility constraint.
- The 32 kW endurance setting is a constant event cap, not an accumulator-energy
  or motor/inverter thermal state. A defensible endurance study must add those
  histories or treat the cap as a sensitivity case.
- Aero uses the nominal ride-height map projection rather than reevaluating the
  full map during body motion.
- The 14DOF road interface currently supports vertical road height/speed only.

The early Longhorn Racing Electric transient prototypes inspired the model
ladder and state-count convention, but BobSim's implementation is original.
The linked repository has no license file, and its incomplete source was not
copied.
