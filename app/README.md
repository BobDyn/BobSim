# BobSim App

The browser app configures vehicles, runs simulations, and displays results.
[BobSim setup guide](https://bobdyn.org/bobsim/section-reference#setup).

The frontend is migrating incrementally to React and TypeScript, with
Study setup and Run Study. See [frontend development](../frontend/README.md) for component
ownership, build requirements and Playwright visual regression checks. Run
`make frontend-build` before launching Python directly; `make app` builds it.

```bash
make app                  # Docker
python -m app.app         # host Python and local simulation tools
```

Open `http://127.0.0.1:8765`.

## Views

| View | Contents |
| --- | --- |
| Architecture | Suspension, differential, brake placement, and reusable native binaries |
| Setup | Calibration, geometry preview, and saved vehicles |
| Study | One or more simulations, vehicle variants, sweeps, and comparison results |

Setup uses the architecture templates in `common/vehicle_templates`, including
direct, bellcrank, and bellcrank-stabar suspension. The preview shows hardpoints,
links, masses, and inertia.

Architecture groups drive configuration by axle: Front is fixed to Undriven;
Rear offers SingleMotorTransmission with its differential selection nested below.
The rear drive selector retains the existing powertrain implementation binding.

## Data

Development data lives under `app/user_data`. Packaged builds use the user's
BobSim runtime directory. `common/storage.py` defines these paths:

| Path under `user_data/` | Contents |
| --- | --- |
| `config/app` | App settings and OpenModelica selection |
| `config/vehicles` | Saved vehicles |
| `config/simulations` | Saved run configs |
| `config/active` | Active simulation configs |
| `results/saved` | Archive packages |
| `workspaces/vehicles` | Per-vehicle generated configs and results |
| `cache/modelica` | Cached Modelica builds |

The UI assets are in `static/`. Default run configs live with their workflows.
`visualization/` captures scenes. `visual.py` and `static/visual.js` load and draw
them under Simulation → Captured scenes. Captures are separate from ordinary
simulation runs.

The app defaults to dark mode. The theme toggle saves `bobsim-theme` in
`localStorage`. The early `static/theme.js` bootstrap applies the saved theme before first paint.
Colors are defined in `static/styles.css` and `canvasPalette()` in `static/app.js`.
Theme changes repaint canvas plots and refresh report previews without replacing
edited forms. BobVis uses the same surface palette, with contrasting neutral
links in dark mode. Preview colors follow the app; PDF exports keep print styling.

The outline groups simulations under Kinematics, Performance envelopes, Vehicle
response, Track and Laptime. Kinematics and vehicle response use Modelica/BobLib;
vehicle response no longer offers reduced-model selection. Performance envelopes
retain DynPy fidelity selection, Track uses the local Python racing-line generator,
and laptime retains its Python QSS/transient workflows. Historical reduced response
results remain readable, but their configurations cannot be run or silently
converted into Modelica handwheel-angle inputs. Each overview shows inputs and
results, with the method in a disclosure. QSS Lap connects to reusable GGV and racing-line analyses.
Its Run action is available when both linked results are valid. Existing BobLib
steady-state studies remain accessible under Vehicle response.

Four Post runs the cached front/rear KnC and rear traction binaries directly;
it does not generate a vehicle record or invoke OpenModelica. Missing, stale, or damaged
bundles are built automatically when OpenModelica is configured. Cached bundles
can run without the compiler. Procedure amplitudes and the saved
setup are applied at runtime. The adapter joins front/rear signals into the same
four-corner report, retaining static balancing, contact-load validation, stiffness
and frequency estimates, metrics and plot layouts. Setup → Report lets the user
select individual plots; all existing plots are included by default. Rear heave
force response uses shaft traction for anti-squat. Binary provenance and combined
signals are archived alongside the report.
Force-based settings specify front brake-force share and independent front/rear
left lateral-force shares. Brake share weights anti-dive relative to total braking
force; anti-squat remains rear-drive normalized. The per-axle probe magnitude is
unchanged. Lateral shares are applied in the native rigs, and the report uses the
same roll-axis reaction and posed-CG calculations as the geometry view. These
inputs are applied force shares, not an Ay-derived vertical load-transfer model.

Named simulations are stored in `workspaces/vehicles/<vehicle>/simulations.json`.
Completed runs retain the simulation name, vehicle and config used at run time.
Removing a simulation keeps its saved runs.

Native response runs default to the hybrid nonlinear solver without forcing
sparse KINSOL routing. General plate-clutch builds can contain mixed nonlinear
systems without an analytical Jacobian; forcing sparse routing caused zero-slip
event chattering in maneuver validation. Explicit advanced solver settings are
preserved. The artifact's initialization-only solver check does not qualify its
transient behavior. Each speed has a configurable `simulation.case_timeout_s`
(180 seconds by default). Parallel fail-fast execution cancels and reaps sibling
native processes. Study failures retain solver diagnostics in Failure details.
Ramp Steer explicitly selects open-loop handwheel ramp mode; longitudinal speed
control remains active. Its velocity list creates one trajectory per speed for
each vehicle variant.
The automatic raw-signal PDF appendix includes the maneuver's analysis signals;
animation coordinates remain in the archived CSV for replay and signal exploration.
The current maneuver binary still seeds suspension pose from its saved default
`pInitialization` record, then evolves dynamically before steering starts. This
is not a per-vehicle, per-speed equilibrium initialization; the velocity-mismatch
warning remains in native run logs. Successful integration alone does not validate
that starting equilibrium for arbitrary geometry or calibration changes.

## Module layout

- `app.py`: compatibility facade for existing imports plus the CLI entrypoint.
- `contracts.py`: shared dataclasses for workflows, actions, configs, fields,
  and outputs.
- `registry.py`: declarative workflow/action/build-target/config-field
  registry.
- `python_simulations.py`: app entry point for steering maneuvers, racing lines and DynPy lap runs.
- `runtime.py`: packaged-app runtime seeding, manifests, and cache invalidation.
- `toolchain.py`: OpenModelica discovery, verification, and environment setup.
- `server.py`: HTTP routing, JSON/file responses, and static/repo file serving.
- `actions.py`: job start, workflow dispatch, subprocess environment setup, and
  action result handling.
- `modelica_build.py`: Modelica executable detection, build signatures, build
  cache archives, and cache restore logic.
- `data_services.py`: app data layer for configs, vehicle libraries, result
  archives, processing workflows, and CSV result exploration.
- `jobs.py`: thread-safe job log/state store.
- `http_utils.py`: small HTTP parsing helpers.
- `common/storage.py`: canonical folder layout for shipped app assets and mutable user
  data.
- `tracks.py`: track CSV import and boundary previews.
- `tire_eval.py`: MF52 tire-load and curve payload generation for the UI.
- `common/modelica_generator.py`: vehicle YAML to BobLib Modelica generation.
  `plan_modelica_stack` plans the files without writing. `write_modelica_plan`
  writes a plan into BobLib, or into a staged copy of BobLib so a consumer
  such as an FMU export can build without touching the submodule.
- `desktop.py`: desktop/webview wrapper for packaged builds.
- `static/`: `index.html`, `app.js`, `styles.css`, and the vendored Inter font.

## Shared frontend interfaces

`static/ui/forms.js` is the common form renderer and value reader. It uses native
HTML inputs, labels, fieldsets, legends, and disclosure elements, with no runtime
package or CDN dependency. It has no application state or network access.
`static/ui/forms.css` owns shared control dimensions and analysis form layout;
colors come from the existing semantic light/dark theme tokens.

`static/ui/tabs.js` provides native-button ARIA tabs with arrow, Home, and End
keyboard navigation. It controls focus and panel visibility without owning
application state or fetching data; callers retain the selected view.
`static/ui/result_header.js` and its stylesheet own the common Study Results
header: saved run, simulation, archived vehicle, optional analysis, status and
document actions. Selecting another simulation retains the saved run. Missing
simulations produce an explicit empty view rather than selecting a different run. Standard reports and native YMD use this same component. Native plot
controls stay in the plot workspace, without a second run selector or heading.
`static/ui/result_plot.js` and its stylesheet own the shared plot selector,
previous/next buttons and position indicator. GGV, standard reports and YMD
use it; YMD adds its 2D/3D controls and captured-state inspector.
`static/ui/study_progress.js` groups execution by simulation type, retaining
per-variant status, elapsed time and failures. Its header disclosure opens for
active runs and remains available after completion. Progress bars count finished
cases; successful and failed cases remain distinct. Native YMD counts accepted
points per velocity. Unknown solver progress has no fabricated percentage.
The component reads no app state or network resources; Study supplies snapshots
and the existing job log. The workbench previews the same controls with fixtures.

Vehicle scalar fields and simulation setup forms delegate to this module.
Numeric lists share one editor, including add/remove controls. Geometry vectors
and matrices retain their specialized editors and use the same value reader.
Unchanged rounded displays preserve the exact original numeric value. Disabled
controls are excluded from patches; invalid numeric and structured values prevent
saving. Labels are associated with their actual input controls.

An analysis supplies the existing `FieldSpec` payload shape (`key`, `path`,
`label`, `kind`, `value`, `group`, units and choices). `BobSimForms.analysis`
renders sections and places numerical/execution controls under Advanced.
`static/analyses/native_ymd.js` contains only native YMD field definitions and
settings validation. Its UI uses that same renderer; execution and captured-state
visualization remain in `static/operating_points.js`. Study results selection is
held in application state, rather than inferred from a select element.

The component workbench at `/static/ui/workbench.html` renders these production
components with fixture data. It includes Four Post, transient response, GGV,
and the actual native YMD field definition, light/dark themes, disabled and invalid
states, and inspectable field definitions. It never starts jobs or edits saved
vehicles. Fixture values for non-native analyses are presentation examples, not
solver defaults. Run `pytest tests/test_shared_forms.py` for the shared input
contracts; browser verification also covers live setup and results navigation.

The rest of `app.js` remains legacy orchestration and visualization code. This
extraction does not claim that the entire frontend has been converted to separate
components, or that native YMD accepts arbitrary study vehicle variants.

## Native architecture workflow

This integration branch pins BobLib PR #58 (`f35fa2f`) before merge. Select front
and rear suspension, differential, and brake placement in Architecture.
Full-vehicle simulations always include spatial rotor mechanics. This is fixed
model behavior, not a configuration option. Legacy `architecture.rotor_effects`
values are ignored by native execution and removed when vehicle data is normalized.
KnC and Four Post rigs continue without rotor effects. Each supported combination has separate front KnC, rear braking KnC, rear traction,
and maneuver executables. Rear traction uses the existing static differential-input
shaft/housing reaction path, independent of rear brake placement. It applies
equal contact forces and equal shaft torques; differential slip/locking dynamics,
CV-joint force distribution and shaft bending are outside this geometry test. Other included components are listed in that view.

Run prepares missing executables automatically; **Build locally** in Architecture
can also prepare them ahead of time. Compilation requires OpenModelica,
Modelica 4.1.0, and VehicleInterfaces 2.0.2. Builds run as cancellable app jobs.
Successful bundles are cached in `app/user_data/cache/native`; subsequent runs
reuse them. Architecture, BobLib source, wrapper, or host-platform changes select
a different cache entry. Bundle checksums detect missing or changed files.
Executables still depend on the compatible local OpenModelica runtime libraries;
this is a local cache, not a portable artifact distribution service.

Setup values are validated against the compiled parameter contract and applied
in a fresh process. Unknown, structural, and dependent parameters are rejected.
Spring/damper tables support 64 points and aero maps 16 points per axis. Native
halfshaft inertia is a separate physical calibration (initial reference: 0.02
kg m²); the old equivalent damping inertia is not imported. Retired clutch and
shaft damping fields are hidden; differential choice belongs to Architecture.

The plot picker exposes native heave, roll, and front steering sweeps. Heave is
positive chassis-up displacement; steering is pinion angle, not rack travel or
road-wheel angle. Heave/roll curves use zero steering. Geometry is sampled from
unloaded plateaus with the bar removed. Geometric RC height uses front-view
wishbone midpoint/outer-joint projections from native positions, relative to the
mean contact plane; singular projections remain missing. A separate force-based
RC equivalent height uses the incremental roll reaction plus the separately
grounded front steering support reaction. The equivalent force acts at world
y=0; its height is shifted from the world origin to the mean unloaded contact
plane. This includes actual force lever arms rather than nominal track. The
test still uses equal left/right lateral force pulses. Geometric anti-roll is RC height
divided by posed sprung CG height above the same contact plane; it can be
negative even when net jacking is zero. It is a geometric proxy, not a whole-car
roll-resistance percentage. Jacking subtracts
the unloaded same-pose response from each 1000 N pulse. Processed longitudinal
outputs are front anti-dive and rear anti-squat. Both remain axle-normalized:
`100 * (signed jacking / axle Fx) * reference wheelbase / posed CG height`,
with a negative sign for front anti-dive and positive for rear anti-squat.
Brake bias and drive-force split are deliberately excluded. The sprung-plus-driver
CG is mass-weighted, translated with imposed heave, rotated with roll, then
referenced to the mean unloaded contact plane at each pose; missing/invalid
references and unloaded tire contacts remain missing. Front braking uses the selected brake reaction path;
rear anti-squat uses the separate shaft traction run. Rear longitudinal jacking
plots also use traction, matching the processed percentage. Rear braking CSVs
remain available from Simulation. Missing traction binaries leave anti-squat
unavailable with a build message rather than substituting braking results.
The front, rear braking, and rear traction runs execute concurrently,
repeated setups reuse results, and the UI coalesces edits and redraws without
waiting for tire diagnostics. Simulation runs the complete KnC protocol with an
explicit load amplitude and optional configured stabilizer. Front runs include
steering sweeps. Maneuvers currently run the standard ramp-steer experiment and
report its termination reason. CSV signals and input provenance are retained in
`app/user_data/results/native`; failed runs retain diagnostics. A model limit is
not reported as solver failure. Maneuvers use DASSL with an internal numerical
Jacobian, matching BobLib's simulation settings.

Maneuvers currently inherit BobLib's saved starting pose. Changed setups are not
automatically re-equilibrated; do not interpret their initial transient as a
settled-state comparison. KnC and maneuver runtime validation does not certify
all catalog combinations. KinPy remains a dependency of the reduced DynPy
workflows. The legacy generated-record/DOE workflows still require migration to
the new BobLib record layout; their regression gate is separate from native runs.
The legacy record writer is blocked on this revision to prevent overwriting the
new architecture models with incompatible generated files.

[Native study modules](../simulations/response/native/) handle calibration,
execution and result conversion. [App jobs](native_service.py) launch the
[builder](../common/native_artifacts.py) and study processes.

Geometry's **Travel** button opens heave, roll and front pinion sliders. They
impose simultaneous displacements on the cached native KnC axle binaries through
[travel.py](../simulations/response/native/travel.py), using an unloaded initialization solve rather than the full
plot protocol. Positions come from solved multibody frames; rear steering stays
locked and stabilizer rate is zero. Positive heave raises the chassis, and roll
is about +X. Travel never writes setup coordinates; hardpoint dragging is disabled
until travel is closed. Missing binaries can be built in Architecture. Requests
are coalesced while dragging and successful poses are cached in memory.

Native heave, roll and steering trajectories are sampled in the background for
the current values of the other two inputs. Once ready, slider input interpolates
those samples locally in the same render cycle, with no network wait. Releasing
runs an exact native solve and prepares trajectories for the new combination.
Only one background trajectory runs at a time, with the active slider taking
priority. A completed trajectory repaints the current drag immediately, even
when the thumb has stopped moving. Queued paths for old poses or closed sessions
are discarded. Failures appear in the Travel panel rather than a global busy indicator.
This interpolation is only a visual preview; plots and saved calibration use
native results. While a trajectory is preparing or unavailable, the view falls
back to coalesced native solves with animated transitions.

Roll plots also expose the loaded and unloaded roll-axis reaction, their
same-pose difference, and that difference per unit lateral load. These use
`-chassisActuator.rollDOF.tau`: positive is the suspension reaction onto the rig
about world +X through the origin, opposite the actuator holding torque.
The normalized response has units of metres and is not an RC height without
accounting for the reference axis and all external reaction paths; the front
rig includes the grounded steering actuator support reaction. Native integration
checks close the moment balance against contact forces and that steering reaction,
and repeat with halved and reversed lateral loads. The existing
compiled binaries expose this signal, so no BobLib rebuild is required.


### Force-split controls

The existing heave and roll horizontal axes remain unchanged. Front anti-dive,
rear anti-lift, rear anti-squat, force-based equivalent RC height, lateral jacking /
applied force, moment / applied force, and force-based anti-roll each have
an independent force-share slider in their plot card and expanded view. Moving
it changes the entire travel curve locally, without another simulation.

Anti-dive scales by front brake-force share; anti-lift scales by its rear
complement. RWD anti-squat retains the whole heave curve with its drive-share
control fixed at 100% rear. These are actual tire-force shares, not necessarily
hydraulic pressure bias.

At every roll sample, equivalent RC height combines the independent lateral
responses: `h = share * h_left + (1-share) * h_right`. Native tests verify equal
and 75/25 loading. Lateral-force share is distinct from vertical load transfer;
both lateral forces have the same sign. Invalid native samples remain missing.

The KnC wrapper's `lateralLeftShare` setter changes only lateral-force gains;
longitudinal probes remain symmetric. Compiled artifacts and independent native
responses are cached and reused.

The displayed anti-roll percentage uses `100 * h_equivalent / h_CG`, with both
heights above the same contact plane. It is a force-response measure and follows
the chosen lateral-force split. The old geometry-only RC/CG proxy remains an
internal diagnostic, not the displayed anti-roll curve. Moment/applied force
retains its documented rig-axis reference; the equivalent RC includes the
steering support correction and contact-plane reference.

KnC artifact selection uses only the chosen axle's suspension type and brake
reaction path. The opposite axle, differential model, and spatial rotor setting
cannot invalidate a KnC artifact. Rear traction aliases the locked rear
DifferentialInput artifact, while its result processing still labels the run as
traction. `make knc-catalog` prebuilds all 15 unique artifacts; see
[the workflow](../docs/workflows.md#precompiled-geometry-catalog).

Field help popups link to the relevant BobDocs Vehicle Dynamics section, or to
the BobSim app guide for operational controls.

Section help maps Setup areas and registered workflows to the public
[Section Reference](https://bobdyn.org/bobsim/section-reference). The maps in
`static/app.js` are checked by `tests/app_help_traceability.cjs`; add a documented
topic when adding a section/workflow. To verify built BobDocs anchors locally,
pass its `docs/.vitepress/dist` directory as the test's third command-line
argument (after a JSON array of workflow IDs). Keep field-level physics links
more specific than the section landing page.

Four Post Report also offers five optional native geometry plots: geometric RC
height and lateral position, jacking/applied force, moment/applied force, and
the geometric anti-roll proxy. They default off, retain undefined measurements,
and reuse the Geometry view's processed native values. Axle quantities use
front/rear panels; existing corner-alignment plots retain their quad layouts.

For a local BobDocs preview, set the webview's `localStorage` key
`bobsim-docs-origin` to `http://127.0.0.1:5173` and reload. Help links retain
page paths and exact anchors while using that local origin. Only HTTP(S)
localhost/127.0.0.1 overrides are accepted. Remove the key to restore public
links. This is a development preview setting, not a packaged-app default.

Report page choices live in a collapsed Pages dropdown with a live selected
count. Expanding it exposes the checkboxes and metric help; collapsing it does
not change selections or omit them from saved configuration.

Simulation outline ordering is saved per vehicle. Drag an analysis title to
reorder whole groups, or a simulation title to reorder within its group; a
highlighted horizontal bar marks the insertion point. The actions menus also
provide Move up / Move down, disabled at the ends. Reordering preserves active
setup edits, saved inputs, visualizations, and linked results. Dragging Results
onto a QSS input still creates the existing GGV/racing-line connection.

## Editable report canvas

Results opens the saved run as a continuous report document after every plot page
has preloaded. Axis labels select named metrics and independent views from the
recorded report definitions. Changing a view replaces both X and Y data together,
preserving corner-specific signs and conversions. The complete axis label opens one popup for the metric/view and display units.
Edits remain pending until Apply, which updates the group and closes the popup;
Cancel discards them without re-rendering the report. Standard subplot titles identify the
provided values and are fixed. Metric choices show the number of values and maximum
layout size; smaller layouts can select which values to display.

Single/dual/triple/quad pages can combine independent metric groups. A dual metric
and a single metric can occupy a triple page; edits affect only their own group.
Plots may be split into independent groups or filled from one metric. Mixed pages
allow custom subplot titles. Clicking a graph opens appearance controls only: curve
styles, legend, fits, limits and shared limits. Linear fits show their equations
on the plot and in PDF exports, using displayed axis units. Advanced YAML still edits the mapping consumed by `PlotEngine`.
Page handles reorder the document; disabled pages are omitted from PDF export.
Mouse-wheel scrolling uses the browser's smooth-scroll animation instead of
per-frame JavaScript position updates; small trackpad gestures and reduced-motion
settings retain native scrolling. Loading replaces the old preview before the
first request, and hidden Results views do not instantiate a legacy PDF viewer.
`report_metrics.js` maps named metric views onto the underlying plot definitions.

`report_editor.py` reads archived inputs, caches processed plot data, and renders
previews with BobSim's palette. Every page is preloaded; scrolling does not launch
new render requests. Export renders the same definitions with print styling and
writes a separate PDF and layout YAML. Original run files remain unchanged.
`report_editor.js` owns document interaction and plot-local controls. Report viewing
and exporting do not reserve the simulation execution workspace. Explicitly reusing
a layout for future runs does reserve it, like other input changes.

`ReportEngine` retains processed series in a `.report-data.json` sidecar, copied
into saved runs. Older native Four Post runs can reconstruct plots using their
archived vehicle, combined signals and native force curves. Other old runs expose
recorded CSV signals and identify unavailable processed series. Layouts are saved
per run; shared-engine simulation layouts can also be reused for subsequent runs.
Custom Four Post layouts bypass automatic replacement of default plot definitions.

Simulation results default to Animation for BobLib/Modelica and Signal Explorer
for Python analyses, including YMD and GGV. Reports remain available for both.
Modelica output archives trigger geometry conversion automatically; native Four
Post uses its archived binaries and calibration. Animation failures preserve the
simulation results and are recorded on the saved run. Legacy results without
geometry need a new run. Reduced Python states are not offered as animations.

YMD uses 14DOF only. Every run solves nine speeds from one ninth of the
vehicle drivetrain speed limit through that limit, using up to four workers.
The report reference speed selects the nearest accepted recorded slice; it
does not restrict coverage. Legacy optional speed-sweep settings are ignored.
Its Raw CSV retains every computed speed-sweep map. Signal Explorer defaults to yaw moment versus lateral
acceleration, with a velocity slider through recorded speeds. Both constant
sideslip and constant steering families retain gaps at rejected points. All
slices are preloaded and use common axis limits; dragging never starts a solve.
Older archives with one speed remain viewable at that speed.

YMD exports the sampled outer yaw-moment limits versus lateral acceleration
and speed as CSV, PNG, and a PDF page. The explorer overlays those limits on
each recorded carpet. Unsolved or slip-invalid triangles and empty speed slices remain gaps.
These are sampled bounds within the configured steer/sideslip grid, not a
guarantee of a global optimum; internal gaps in yaw authority still require
reading the carpet. Motor power/force and braking limits also gate acceptance.
Tire load-fit excursions are advisory in the file-backed YMD workflow: those
states stay visible. CSV rows record equilibrium convergence, slip-fit validity,
load-fit validity, actuator validity, actual min/max tire loads and fit limits.
The velocity slider flags the number of displayed extrapolated states and its
hover text gives the load range. Surface images/PDFs label extrapolation, and
surface CSVs include a per-slice extrapolation flag. Legacy `converged` means
accepted for display; `equilibrium_converged` distinguishes numerical closure.
The low-level generator can still enforce load validity for strict comparisons.
Rejected moment-state solves get bounded cold and neutral-state retries; CSV `solver_attempts` records
this separately from convergence and fit-validity flags.

### Lap envelope usage

Lap results include GGV usage images and downloadable operating-state and state-
frequency CSVs. Frequency weights each state by time, with separate QSS prediction
and actual transient outputs. The lap PDF includes these pages automatically.
The exact linked GGV is archived with the run. See
[Operating-state frequency](../docs/lap-time-simulation.md#operating-state-frequency)
for axis, binning and validity conventions.

### Architecture owns compilation

All app vehicle-response workflows (ramp steer, steady state, transient, step steer
and configurable maneuver) run the cached Architecture maneuver executable through
[maneuver.py](../simulations/response/native/maneuver.py). Four Post uses the cached axle rigs. Simulation resolves its required bundles within the run job, using the same
preparation path as Study. Missing, stale or damaged bundles are built with the
configured OpenModelica toolchain; compilation failures or cancellation stop the
run before simulation. Setup-only changes reuse compatible binaries, while
structural changes select a different cache entry. Runtime execution does not require the OpenModelica compiler.

Before each app MBD setup runs, [balance.py](../simulations/response/native/balance.py) performs fresh, short neutral
checks with the front and rear KnC binaries. It solves for effective spring free
lengths using measured fixture reactions, with a per-corner tolerance of 2 N or
0.5% of supported load (whichever is larger). Nonlinear curves are evaluated by
the native model. Four Post applies its selected spring-rate overrides before
balancing; maneuver workflows calibrate the current vehicle snapshot. Missing
axle binaries are built locally once. No preparation button or manual preload
adjustment is needed.

The derived lengths are run-only: saved vehicle and study definitions keep their
original physical free lengths. The maneuver manifest and Four Post provenance
retain the original/effective lengths, installed lengths, target and measured
forces, residuals, and native-run evidence. A failure to converge, unsettled or
invalid reactions, or lateral weight distribution requiring independent corner
preload stops execution rather than silently using the saved lengths.

This is zero-speed **sprung-load support** balancing in gravity-free axle rigs.
It does not establish full-vehicle equilibrium with suspension-link weight,
tire deflection under total gravity load, or aero. The existing maneuver pose
initialization and settling limitations still apply. Four Post's historical
analytical setup summary is separate from this measured pre-run verification.

Saved setup values are validated against the binary contract and applied to every
case, with the derived free lengths substituted in the runtime overrides. Native driver aliases map legacy report settings onto the current `driver`
parameters. Unknown or frozen overrides fail rather than being silently ignored.
Reports and captured Modelica signals retain the existing processing paths. The
standalone CLI standard-study commands retain their explicit build workflow.

YMD Setup offers Quick, Standard, Fine and Custom angular resolution, with full
vehicle speed coverage and 14DOF in every mode. Angular ranges/custom point counts
sit under Advanced; report reference speed affects only the exported report.
Results retain the velocity slider. Completed speed slices are reused when vehicle,
tires, solver sources and numerical settings match; report edits do not trigger
new equilibrium solves. Job logs show cached and completed slice counts.

Results opens directly as the interactive report for a completed run, with inline
layout editing, Save and Export PDF. There is no separate editor or Files/back
mode. Setup retains report generation options and page selection. Right-click
analysis views remain available. Opening a report does not save unrelated pending
simulation settings. Legacy runs with only a PDF show that report directly.

## Vehicle studies and sweeps

`static/study_plan.js` normalizes the vehicle-case and registered DAE execution
adapters into one simulation contract for Setup and Run review. YMD is added
through the simulation picker, appears only when configured, and uses the same
Configure button and per-simulation run selection. Removing its configuration
preserves its saved runs. Existing registered calibrations retain their scope;
the native solver does not yet bind arbitrary Study vehicle variants. Existing
QSS YMD configurations and results retain their original model identity.


**Study** uses **Setup**, **Run** and **Results** navigation. Setup contains the
baseline, parameter-sweep action and configured simulations. Existing variants
and removal controls are disclosed on demand. Add simulation opens a compact
picker; adding a simulation opens its settings directly. Vehicle and simulation
settings reuse the original editors. Switching selections saves pending study
edits; leaving Study restores the editors to their normal screens.

The run log stays in the Study header. **Run** opens the review page and does not
launch simulations. The review page
lists the actual vehicle/simulation pairs, including required lap inputs, using
`run_plan` from the backend dependency planner. It also shows the configured native
YMD sweep and its compiled vehicle in that same table. Each simulation can be
included or excluded explicitly. Required inputs follow their consumer selection. **Run simulation** starts the displayed selection
and stays on the review page with progress and cancellation; **View results** opens
the shared result viewer. Empty selections and invalid dependency plans cannot run.
Pending edits are saved before review, and changes detected at submission require
reviewing the refreshed plan. A submission guard prevents duplicate clicks.

`frontend/src/study/RunReview.tsx` is the pure shared review component; `studies.js` owns navigation,
selection and requests. Native sweep registration happens before the vehicle batch
reserves the shared workspace; both retain their existing execution budgets and
archives. If one launch succeeds and the next fails, the error identifies which
group started. Cancel run cancels both active groups; native cancellation does not
require the workspace lock. `tests/study_run_browser.cjs` exercises the flow with
all execution requests intercepted, so it never runs simulations.

Results shows live case status, progress logs, cancellation, saved run history,
and archived report comparisons. Case and batch runtimes include preparation,
simulation, and result archiving; batch time also includes input restoration.
Completed durations are saved with each batch. Older runs without timing show a dash. Switching to a vehicle or simulation keeps the
batch running; Study Results returns to its progress. New study and package
import/export remain under Study options.

Vehicles are editable snapshots; add saved vehicles/templates, duplicate a card,
or use Create sweep to create additional variants. Opening a vehicle card
shows the complete registered Setup fields, grouped by section, using the same
unit-aware controls, matrices and tables as ordinary Setup. Apply changes only
that variant; Save to vehicle library promotes it under a new name. Pending
edits must be applied or discarded before navigation.

Generate sweep supports explicit values and numeric start/end/count ranges.
Multiple dimensions can vary one at a time, in paired rows, or in all combinations.
Preview lists the generated variants and total analysis count before generation.
The source and existing variants remain included. The overview's Vehicles table
supports individual removal and bulk selection, including all variants or a
recorded sweep. Vehicle menus also expose Remove vehicle and Remove sweep.
Removal updates explicit simulation assignments and reparents retained descendants
to the nearest surviving ancestor. Archived batches and results remain intact.
Vehicle removal is disabled while study cases are queued or running. A study is limited to 200
vehicles and a batch to 1,000 cases. Sweeps change only the requested values:
saved free lengths stay unchanged. Native suspension runs calibrate neutral spring support
in the run workspace for every setup, including spring-rate variants.

Add simulations directly in Study → Simulations, or copy a configured simulation
from the existing simulation library. Open simulation exposes its own setup and
results. Each simulation targets all vehicles (including future variants), or
an explicit selection of one or more vehicles. Removing a targeted vehicle never
silently changes that selection to all vehicles. Vehicle targeting remains inside each simulation's setup; the main view
runs all configured pairs. Adding a simulation opens its setup immediately. Edits update only
that study simulation; previous run snapshots stay intact.
Four Post, GGV, YMD, racing lines, QSS laps, and the native Modelica response workflows are supported. QSS laps run their linked GGV and racing-line cases first for each vehicle; a failed prerequisite blocks that lap. Transient laps are not yet supported in studies.

Run cases creates an immutable batch of the targeted vehicle/simulation pairs.
Native cases execute concurrently in private workspaces within the device CPU/RAM
budget. Shared-input workflows execute exclusively in dependency order. Native bundles are reused or built locally
when missing. Each successful case retains the normal report, vehicle/config
snapshot, and available signal files. Failures remain visible and do not discard
successful cases; cancellation stops the active subprocess and remaining cases.
Results presents report pages for one vehicle or overlays up to 12 vehicles.
The selected reference vehicle supplies the report layout, including saved layout
edits; the same PlotEngine used by the simulation report renders the processed
signals, units, grouped speed traces, and subplot arrangements. Vehicle colors
remain stable within a batch. Comparison PDF export uses those same pages.
Unavailable signals are reported explicitly. GGV archives reconstruct plot
definitions from their recorded envelope CSV when a report snapshot is absent.
New GGV reports save those definitions alongside the PDF. Both paths retain SI
units, acceleration/braking feasibility and disconnected segments; no solver or
interpolation is invoked. Original PDFs remain documents under Diagnostics,
including PDF-only archives without reconstructible plot data. Metrics and raw comparisons
are available in the Signals tab. Old batches
remain unchanged when the study is edited.

`studies.py` owns storage, sweep expansion, execution, comparisons and export;
`study_reports.py` shares the archived report inputs and renderer;
`common/reporting/envelope_results.py` supplies GGV and native YMD plot definitions
from recorded samples. Native YMD uses the same load/preview/export report API,
validates study attachment and exports one accepted-grid plot per velocity.
PDFs identify the compiled calibration and acceptance status; missing grid points
remain gaps. This does not make that calibration an editable study vehicle.
`study_insights.py` derives parameter axes and input differences from archived batch vehicles;
`static/study_insights.js` supplies workflow output labels and sensitivity comparisons;
`static/studies.js` owns the study UI. Data lives in
`app/user_data/workspaces/studies`. The runners still consume shared active
inputs: a durable journal restores their exact original bytes on completion,
cancellation or next app startup after interruption. Inputs remain locked for
other app edits while a batch runs. External CLI jobs must not edit those same
inputs concurrently. Binary compilation and output generation use the existing
runners and caches; studies do not change their physics.


The Study overview lists analyses, vehicle assignments, case counts, and batch
status. Simulation views show output quantities; formulation details remain in
the Method disclosure. Sweep previews show additional and total
case counts, including linked prerequisites, and flag simulations whose explicit
vehicle selection excludes new variants.

Results offers parameter-versus-metric plots and baseline deltas from immutable
batch inputs. By default it includes only cases where every other input matches
the reference; categorical and architectural differences count as other changes.
Combined changes can be included as a scatter plot. Failed/missing results stay
missing, and percentage deltas are undefined for a zero baseline. CSV export
includes parameter, units, metric, reference, and exclusion information.

Study Results starts with a study-type selector across all archived batches.
Selecting a type exposes the selected archive's vehicle results: Baseline,
Variant 1, Variant 2, and so on (or their custom names). Selecting a variant
sets the report reference and displays that vehicle; Compare vehicles adds
overlays. The archive library selects a different imported or retained batch.
Native YMD retains its named calibration results in the same header.
Opening the index does not load comparison data or render plots.
The Analysis selector appears only when the selected result set has multiple
analyses of that type. Result-set selection persists separately for each type.
Standard results open on Plot, with Sensitivity and Signals in separate tabs.
Reference and vehicle selection are under Compare vehicles; export is in the
header, while Diagnostics and Run details follow the result panels. Failures
automatically expand Diagnostics. After selection, the plot selector and previous/next
buttons navigate the archived layout; only the selected page renders. A bounded
24-preview cache makes revisiting plots immediate. Vehicle visibility, reference,
parameter, metric, isolation filter, plot, and raw axes persist per study and
analysis in session storage. The same vehicle selection and isolation filter apply
to report overlays, sensitivity plots, scalar tables, raw overlays, and exports.
The reference is always included and supplies the report layout and scalar deltas.

Execution status appears separately from recorded acceptance metrics. Case
failures, model fidelity, archived report notes, and configured acceptance criteria
are available alongside the plots. Missing acceptance diagnostics remain explicit;
configured thresholds alone do not establish that an archived result passed them.
Native YMD uses the same Results selectors and actions, retaining its
2D/3D plots, accepted-point inspector, and study-scoped history. Its run, velocity,
and view mode persist in session storage. Its compiled calibration and separate
generation lifecycle remain explicit; it does not inherit vehicle sweep edits.

The Four Post LLTD page compares the elastic prediction
`(K_front / track_front) / (K_front / track_front + K_rear / track_rear)`
with a **derived cornering equilibrium**. Both stiffnesses include springs and
anti-roll bars. The arbitrary 40/50/60% reference lines are removed.

`simulations/response/mbd/four_post/load_transfer.py` closes roll-moment balance
using measured unloaded MBD reaction moments and pulse-minus-unloaded response
per unit lateral force. Sprung lateral-force shares follow longitudinal CG
position and zero steady yaw moment. Lateral acceleration is solved for each
roll pose; the sprung gravity moment and moving axle mass-height contributions
are included. At zero roll, LLTD uses its tangent limit instead of 0/0. Singular,
unstable, or wheel-unloaded points remain missing. Acceleration, axle transfers,
and moment residuals are archived alongside the plot. The balance follows the
elastic/geometric decomposition in
[Hsu's vehicle dynamics thesis, Chapter 2](https://ddl.stanford.edu/sites/g/files/sbiybj25996/files/media/file/2009_thesis_hsu_estimation_control_of_lateral_tire_forces_0.pdf).

This is a force-linear reduction at nominal ride height and neutral track widths,
with moving axle masses lumped at their neutral CG heights. It does not solve
heave/jacking equilibrium, tire saturation, aero, or a full vehicle DAE trim.
Recorded force-pulse linearity can be checked independently; extending the curve
beyond the probed force range relies on that linearity assumption. It is not a
validated tire-grip envelope.

Old unloaded-response signals and metrics remain available for custom layouts;
their difference from stiffness distribution is not a pure geometric contribution.
Existing default reports reconstruct the new curves from archived signals and
vehicle snapshots without changing stored results or rerunning the solver.

## Portable study packages

**Study Results → Archives** lists result archives with editable names
and descriptions. Search includes the names, descriptions, vehicles and analyses.
The details include a variant/configuration table, archived simulation settings and a configuration fingerprint;
recording time is secondary metadata. Existing unnamed runs receive descriptive
analysis labels, with ordinals for repeated names. Renaming changes only
metadata, never captured inputs or results.

Generated vehicles receive stable Variant N names across Setup, the overview,
report legends and archived results. The overview and archive library use the
same configuration-difference display to identify each variant. Legacy sweep
labels are resolved by vehicle ID, while custom names remain intact. Numeric
YAML spelling changes are excluded from these displayed differences. Deleted
vehicles remain identifiable in their archived configuration tables.

**Export results** writes a `.run.bobsim` package for the selected result set.
**Import results** adds it to the current study, with new archive identities and
rebased attachments. It preserves the editable vehicle and simulation setup.
Standard batches carry their archived vehicle/configuration snapshots, report
layouts, signals and available scenes; native YMD packages retain the calibration
contract, captured operating-point states and slice results. Imported native
archives do not register or execute code. Repeated imports remain distinct.
The Results header's **Export → Archive package** uses the same export operation;
report PDF export remains separate.

`study_status.py` compares current vehicle and simulation inputs with captured
batch inputs, including linked simulation dependencies. The overview distinguishes
matching successful inputs, changed inputs and cases that have not run. This is
input coverage, not source/binary equivalence or physical validation. Historical
completion is shown in run review; active progress remains visible throughout Study.
`study_setup.py` derives procedure summaries for the execution review. The GGV
summary describes the effective automatic nine-speed grid, not ignored legacy
speed settings. The reference-metric speed remains editable independently.

`study_runs.py` owns result-set descriptions and metadata updates;
`static/study_runs.js` owns the saved-run library interface. `packages.py` handles validated
attachments for result sets and whole studies through the same package format.
`study_variants.py` owns stable variant names and configuration summaries;
`static/ui/variant_summary.js` renders those differences in setup and archives.

**Export study** writes a `.study.bobsim` package. **Import study** opens it as a
new study with its vehicles, simulation setups, run history, report layouts,
reports, signals, available animations, and referenced tire/track input files.
A study containing one simulation uses the same format and UI as a larger study.
The simulation library can also export/import an existing vehicle workspace,
including linked simulations and their saved results.

Packages are versioned ZIP containers with a JSON manifest and SHA-256 checked
attachments. Import rebases paths for the receiving runtime and allocates new
identities where shared workspace/animation IDs could collide. Existing vehicles
and studies are never overwritten. Import validates all attachments before
publishing a document; missing referenced inputs cause export to fail clearly.
Packages support up to 4 GiB of uncompressed attachments and 20,000 files.

Native executables are intentionally resolved from the recipient's binary cache
or built for their platform. They are not copied into every study. Archived
results can be viewed without rerunning a solver; rerunning requires a compatible
BobSim version and the appropriate native binaries. Study batch execution supports the workflows listed above.

`packages.py` owns portable attachment discovery, integrity checks, and import;
`static/packages.js` provides the import/export controls. Import uses a streamed
ZIP upload and never extracts archive entries into arbitrary filesystem paths.

`study_dependencies.py` owns QSS lap input creation and dependency ordering for
Study execution. Study laps reuse the shared Setup and input picker, and
`data_services.linked_lap_config` validates and binds archived inputs for both
ordinary laps and study cases. Study binding receives only the current vehicle's
successful dependency results from the current batch; it cannot fall back to
workspace archives.

Wheel-bearing compliance is edited under Suspension as Wheel translation and
Wheel rotation. Six signed tables are stored in each axle's
`wheel_compliance.translation_tables` and `rotation_tables` X/Y/Z mappings.
The editor accepts displacement in mm or angle in degrees alongside force in N
or moment in N·m; storage and Modelica use metres/radians. Each table accepts
2–64 finite rows, includes the unloaded origin, and requires strictly increasing
displacement and load. Both plots and simulation interpolate linearly and
extrapolate using the end-segment slopes. Legacy scalar rates migrate to
equivalent straight-line tables. These are lumped upright-to-wheel rates, separate
from tire vertical stiffness and rigid suspension links. Existing vehicles stay
rigid (`enabled: false`); the displayed 1e7 N/m and 1e5 N·m/rad starting rates
match BobLib's illustrative values and require physical calibration.

Enabling an axle's compliance changes its native architecture identity. KnC uses
BobLib's elastic element; maneuvers use its damped element with BobLib's existing
damping calibration, using the mean one-sided stiffness at the unloaded origin.
Table values and active row counts are runtime parameters of the same binary.
Runtime table edits go through the manifest setter checks;
a rigid or obsolete binary cannot silently accept them. Reduced-order envelope
and lap models do not consume these wheel-bearing rates. Compliant variants
require compatible local builds until corresponding artifacts are published.

### Differential setup

Architecture offers Open, Plate LSD, Helical / torque-biasing, and Locked.
The default vehicle uses Plate LSD. Its starting calibration is 20 N m transfer
preload, 0.35 drive and 0.15 coast locking fractions, and a 0.85 sliding/static
friction ratio. Preload is transfer torque: the output torque difference is twice
that value. These are generic engineering defaults, not measured hardware data.

Helical selection exposes separate drive/coast torque-bias ratios (3:1 and 1:1
initially); 1:1 coast means no coast bias. Its effective torque-ratio model has no
plate preload or plate friction drop. Open and Locked have no LSD calibration
controls. Inactive tuning remains saved when switching types, but is not sent to
the native runner. Missing values receive defaults; explicit saved values win.
The architecture selection remains a compiled choice and requires its matching
maneuver executable. Scalar settings use the executable's validated setters.

The experimentally investigated velocity-strengthening plate friction curve is
not adopted by this configuration change. Its successful settling benchmark does
not establish a hardware calibration; the existing 0.85 reference law is retained.

## Native operating-point grid

Study → **Simulations → YMD** runs speed slices of the exported BobLib DAE
through the shared **Run analysis** / **Cancel run** commands. Settings remain
in the analysis view; **Study Results → study type → analysis → run** opens
the saved output. The 2D view shows yaw moment versus
lateral acceleration at a selected velocity; the rotatable 3D view adds velocity
as its third axis. Click or keyboard-select a computed point in either view to
open the same vehicle-state inspector. Curves preserve missing-point gaps; no
interpolated surface or inferred operating points are added.

The sideslip × steering-command grid remains under **Run progress**,
opening automatically while a batch runs. Red cells are queued/solving;
green cells have passed residual, native-mode and physical checks. Percentages
measure reduction of the DAE residual, capped at 95% until acceptance; they are
not time estimates and may decrease during retries. Unresolved cells retain a
cross and cannot be opened as valid states. Cancellation reaps native processes
and preserves completed point files. Archived batches survive app restarts.

Analysis settings are separate from the results. Validation notes and full
variable tables remain available alongside the plots. Selecting an accepted point loads its exact captured MBD linkage and wheel poses
in BobVis. The inspector includes state derivatives, algebraics, controls, tire
loads and a JSON download. These are held operating points, not time histories
or restartable integrator checkpoints. A green cell does not imply long-duration
transient or measured-vehicle validation.

The development adapter uses an explicitly registered **compiled calibration**;
it does not apply the currently open Setup vehicle. Register trusted local code
and an existing dedicated YMD native export using:

```sh
python -m app.operating_points --package /path/to/ymd_package \
  --boblib /path/to/BobLib --label "My compiled vehicle"
```

The BobLib checkout must include `Tools/native/native_ymd.py` with `--speed`,
`--jacobian-cache` and `--capture-signals` support. Older checkouts use the runner under `Tests/`. Each slice runs in a separate
native process with one numerical thread. The UI permits 1–4 workers and 1–16
speeds, defaults to two workers, and limits each slice to 300 seconds. No FMU or
reduced model substitutes for the registered DAE. Preparing an export for an
arbitrary Setup configuration is not yet automated by this view.

`app/operating_points.py` owns registration, status and archives;
`simulations/envelope/native/ymd.py` supervises the processes;
`visualization/operating_point.py` maps native frames into the existing viewer;
`static/operating_points.js` owns the grid and inspector. Data resides under
`app/user_data/results/operating-points/`. Local code paths are registered by CLI,
not accepted from browser requests.

Native YMD plots are embedded in the shared Study results workspace. The Run study page owns launch and cancellation requests;
the native component owns setup, 2D/3D plots, progress and captured-state inspection.
Compiled-source selection, speeds and worker count are saved in the study's
`operating_points` record, together with references to its archived batches.
Run history is scoped to that study. Existing `?operating_points=<id>` links
attach the archived batch to the current study and open its YMD results.
These native batches use their own compiled-sweep runner and archive, selected
in the common simulation table on Run study; they do not apply study vehicle variants.

Navigation status inspects native readiness in a request-local context. Source
fingerprints, artifact identities and action readiness are shared within that
response. Unchanged runtime-file digests use a bounded UI cache keyed by device,
inode, size, modification/change timestamps and mode. Each request checks file
metadata again; changed or missing binaries invalidate readiness. Execution
outside status still hashes runtime bytes directly. Source fingerprints remain
fresh per request, including both Modelica build targets.


### Study workspace responsiveness

`static/study_workspace.css` owns the native-analysis styling and compact Study
chrome. Setup, Run and Results share a compact navigation strip; there is no
second vehicle/simulation selection tree. The editor scrolls within the workspace,
including in smaller windows. Plot colors follow the app theme.
A plot is one keyboard tab stop: arrow keys move between recorded points and
Enter or Space opens the state inspector. Loading a different point clears the
old state and download until the new snapshot arrives.

Startup reads independent configuration resources concurrently. Vehicle and
saved-scene metadata use `common.yaml_io.safe_load`, which selects LibYAML's
safe parser when installed and otherwise uses the Python safe parser. Values
and object-construction restrictions remain the same. Diagnostics are loaded
for the visible setup panel; stale tire responses cannot replace newer data.
Job polling reads job status without re-verifying binaries, prevents overlapping
polls, and refreshes result catalogs on completion instead of every poll. It
preserves focused or dirty simulation forms. Study navigation serializes editor
transitions, and simulation-readiness refreshes share an outstanding request.

Saved-scene menus cache only parsed source metadata for unchanged definitions;
they still enumerate files and check that signal data exists on every read.
Paused BobVis scenes redraw when camera, time, layers, theme, viewport or scene
changes. Playing trajectories and explicit export frames continue rendering.
Study vehicle responses include their workspace identity, so the editor can open
while readiness checks finish in the background. Run controls remain gated until
those checks complete; their response does not rebuild edited forms.

Report inputs use a twelve-entry LRU cache, enough for the supported comparison
size, with a 64 MiB retained-container budget. Each lookup validates file stat
signatures; edited layouts remain separate. Oversized inputs can still render
but are not retained. Processed report bundles avoid redundant configuration
parsing, and legacy YAML uses the same safe compiled parser as vehicle loading.

### Local compute budget

`common/compute_budget.py` sizes worker pools from the available CPU affinity and
free RAM, including Linux cgroup v2 limits. It reserves 2 GiB and up to two CPU
threads for the UI and other applications. The CPU reserve is at most a quarter
of the host, so a 4-thread CI runner keeps 3 workers. `BOBSIM_RESERVED_CPUS`
sets the reserve, for example 0 on a CI runner. Study cases budget 1.5 GiB each, with a default
ceiling of eight workers; isolated axle probes budget 512 MiB each. Unknown memory
capacity falls back to one worker. `BOBSIM_MAX_WORKERS` can lower the ceiling.
These are conservative admission estimates, not enforced OS memory limits.

`app/study_workers.py` runs independent Four Post and MBD response cases in
separate processes under `workspaces/study-runs`. Inputs and outputs are private;
verified runtime files are hard-linked where possible, then copied by the binary
runner before execution. Completed archives appear in the ordinary result library.
Worker directories retain the raw results and diagnostics. Each worker caps its
inner pools and BLAS threads to one. The coordinator rechecks free RAM before
admitting another case, records the budget on the batch, and cancellation kills
all worker process trees. Shared-input envelope and lap workflows still execute
exclusively in dependency order; native study cases no longer wait on each other.

A standalone Four Post run also evaluates its front/rear neutral calibrations
concurrently, followed by parallel front, rear braking, and rear traction rigs.
Each calibration keeps its own vehicle copy; successive balance iterations remain
ordered. The solver equations, integration settings, and acceptance checks are
unchanged. `BOBSIM_RUN_ROOT` is the internal subprocess workspace override, not a
user-facing configuration setting.


## Study result coverage

The Study results contract has four parts: plotted curves, scalar metrics,
raw signals, and diagnostics/provenance. The archive is authoritative. Viewing
results never solves a model or substitutes the current setup for archived inputs.
The following inventory was checked against the workflow producers and registry;
individual archives may contain only the configured subset of these outputs.

| Study | Recorded information | Presentation and interpretation |
| --- | --- | --- |
| Four Post | Heave/roll curves for camber, toe, caster, KPI, trail, scrub, wheel/spring and stabar motion ratios; spring/stabar/total axle roll stiffness; anti-dive/squat/roll, jacking, equivalent force-based roll-centre height; nominal elastic and derived cornering-equilibrium LLTD; contact and static-balance diagnostics | Interactive corner/axle plots, scalar gains and stiffnesses, raw rig signals. Equilibrium LLTD uses the archived force-linear rig response; it is not a full-vehicle tire-limit trim. Units on legacy wide tables come from metric identifiers, not current display-scale settings. |
| Ramp steer | Time and lateral-acceleration curves; roadwheel/handwheel, understeer, sideslip and roll gradients; nonlinear-limit gradients/acceleration; peak steering torque; fit errors, velocity context and success counts | Plot response against time or measured lateral acceleration; compare gradients at their recorded source velocity. A ramp gradient is not automatically a settled trim gradient. |
| Settled cornering | Settled responses and gradients versus acceleration/velocity; nonlinear-limit values; settling/acceptance diagnostics and failed cases | Operating curves plus acceptance criteria. The time-integrated approach remains distinct from the continuation-based envelope. |
| Step steer / transient step | Lateral acceleration, yaw rate, sideslip and roll histories; peaks, final values, DC gains, rise/peak/settling times, overshoot and velocity sensitivity | Time histories and metrics, with source velocity and representative maneuver retained. Empty or nonfinite metrics remain unavailable. |
| Sine / transient frequency | Steering and response histories; lateral/yaw gain and phase versus frequency; peak gain/frequency, approximate bandwidth, lag, phase thresholds/slopes, gain variation and sine-fit errors | Gain/phase plots plus metric definitions. Step and frequency metrics with the same name retain separate group keys; they must not overwrite each other. |
| MBD maneuver | Configured steering-input response, recorded vehicle signals and associated report curves | Time-domain inspection. Available outputs depend on the maneuver/report configuration; this is not a promise of an FRF for every arbitrary input. |
| GGV | Velocity, lateral acceleration, acceleration/braking boundary values and feasibility flags; envelope area/volume, reference/mean/min/max limits, speeds of extrema, fill factor and longitudinal balance; configured track-proxy metrics | Interactive 2D boundaries, velocity slices, 3D closed surfaces with recorded points, sampled extrema versus velocity, scalar metrics and CSV. Invalid samples split curves. Complete closed slices are triangulated between adjacent recorded velocities, with end caps at the sampled speed limits. Incomplete or open boundaries remain unfilled. The surface interpolates between samples; its faces are not additional solved states. Sampled peak acceleration is distinct from zero-lateral acceleration. This registered workflow and the inspected archive use DynPy QSS; their CSV has no full MBD state. |
| Native YMD | Accepted/rejected steering × sideslip × velocity cells; lateral acceleration, yaw moment, residual/contact/acceptance data; captured state, derivatives/algebraics, controls, tire loads and scene geometry where capture supplies them | Existing 2D/3D grid, progress and point/state inspector. A held operating point is not a restartable integrator checkpoint. The selected compiled calibration does not apply editable vehicle variants automatically. |
| Legacy YMD | Raw yaw-moment map, scalar metrics, limit-surface CSV/image and zero-yaw trim CSV where exported | Preserve these as separate archived products; they do not imply a native capture. Native and legacy exports must not be silently interchanged. |
| Racing line | Line coordinates, path/track geometry and clearance signals, saved line JSON and original report | Raw signals and saved line product. A dedicated linked track view remains a presentation gap. |
| QSS lap | Lap times, speed/acceleration versus distance, line and optimizer convergence, GGV range/use, track length, model/power/provenance context, selected track/usage images | Top-level saved Summary scalars, raw signals and original report. A linked track/distance/limit-utilization view remains a presentation gap. Summary structures and line geometry are not flattened into scalar metrics. |

### Interactive report adapter

`common/reporting/interactive.py` resolves the same processed curves, axis scales,
linear fits and references as the PDF plot definitions. `app/study_reports.py`
serves them with `action: data`, enforcing the existing study/archive/vehicle
selection. No Matplotlib rasterization occurs for browser plots. GGV capability
curves use only finite feasible samples and are explicitly labelled sampled limits.
PDF export retains the common report pipeline.

`ui/plot_camera.js` supplies the common above/front orientation for GGV and YMD:
lateral acceleration and response span the horizontal plane; velocity is
vertical, so velocity slices stack from low speed at the bottom to high speed at
the top. Initial views and reset use the same orthographic camera convention.

`ui/envelope_plot.js` is the shared SVG renderer for GGV and native YMD. Their
adapters supply the recorded curves, point identity and labels. Velocity remains
vertical in 3D; both views share rotation, zoom, reset, selection and the compact
legend. GGV displays every recorded point over a translucent surface, built by
`ui/envelope_surface.js` from explicit branch/completeness metadata. Mesh faces
are batched by color and depth for responsive rotation; missing slices and
vehicles are never bridged. YMD retains its grid curves and marker density limit;
all samples remain in paths and hit testing.

`ui/result_chart.js` accepts resolved data and uses that renderer for envelope
plots, with an injected Plotly instance for other report curves. It provides
expansion, keyboard-accessible numeric sample inspection, and plot CSV. `result_assets.js`
lazily loads the pinned offline Plotly bundle; shared UI components make no result
API calls. Charts purge their render state and resize observers when replaced.
`ui/result_summary.js` is the shared scientific-results component for standard
studies and native YMD. It presents key values at an explicit condition, quantity
definitions, model/method context, a searchable full-value table and summary JSON.
`ui/result_catalog.js` provides pure selection of quantities, conditions and result
groups. Conditions are the union across compared vehicles; missing observations
stay missing, and repeated frequency samples are not arbitrarily collapsed into
one headline value. Comparison cards show each selected vehicle explicitly.
Result groups connect headline values, plot navigation and the values table;
scalar-only groups clear the plot instead of leaving an unrelated curve visible.
The plot catalog includes pages recorded by any selected vehicle. Each overlay
retains its owning vehicle's curves and speed slices; missing pages are identified,
and incompatible axis definitions or conditions are omitted with an explicit note.
The table renders at most 25 observations at a time, retaining all observations in
the summary export. Search and condition/group changes reset its page.
The Study Results tab keeps these values alongside the existing curve/surface
viewer; raw signals live under Diagnostics. `ui/result_metrics.js` retains the
legacy metric-table adapter for other consumers. Neither shared component reads
application state or calls APIs.

Remaining data-contract gaps: GGV's configured track-performance and velocity
profile CSVs are produced outside the currently registered archive outputs, so
older packages cannot recreate those detailed curves from the aggregate metrics.
`common/reporting/lap_results.py` now adapts saved lap/line CSVs into common views
for speed versus distance, path, curvature and tracking errors. QSS path-axis and
transient body-axis accelerations occupy separate plots. Missing samples and
station wraps break curves; track-coordinate views preserve equal axis scale.
Measured telemetry import/alignment and a linked track/limit-utilization inspector
remain separate work. No proxy is relabeled as a measured or MBD result.

### Standard scientific results

New archives also contain the study archive entry **files/study-results.json**, schema
`bobsim.study-results.v1`. Native YMD saves the same contract at sweep completion,
including failed/cancelled runs. The machine-readable transport schema is
`common/results/study-results.schema.json`; `schema.py` additionally validates
definition references, duplicate identities, finite coordinates, units and
acceptance/availability relationships.

The contract separates:

- **Definitions:** stable meaning, stored units, shape (scalar, curve or surface),
  dimension names and definition/calculation version.
- **Observations:** values, operating conditions, acceptance, frame/reference
  point, producer recipe, source and unavailable-value reasons.
- **Presentation:** readable label, family and default priority, independent of
  physical values and definitions.
- **Method/correlation:** recorded engine and procedure, model assumptions,
  measurable counterpart and conditions needed for a fair comparison.

`common/results/catalog.py` declares the public quantities and expected units.
`common/results/view_catalog.py` declares curve/surface families and physical
dimensions independently of plot layouts. Unknown views retain their archived
axis definitions and appear under Other outputs.
Only matching definitions are promoted into the primary viewer. Unit spelling
equivalents are recognized without changing values; incompatible or unregistered
producer quantities remain supplementary. Registered meaning does not certify
the producer calculation or J670 compliance. `producer.recorded` version 1
identifies the adapter, not a newly audited version of every legacy algorithm;
original producer descriptions, calculation details and source hashes remain
available. Unknown conventions remain explicit.

`assemble.py` adapts the metric observations and registers archived curve/surface
references. Large arrays stay in processed report data. `app/study_results.py`
loads durable results as authoritative and adapts older archives read-only.
`POST /api/studies/report` with `action: results` returns selected cases using the
same study/archive membership checks as plots. Optional `scope: summary` excludes
pointwise operating records, records the omitted count, and avoids transferring
the full YMD table for the headline view. Point selection still loads its captured
state. Summary JSON is this declared projection; portable result packages retain
the complete stored contract and source artifacts.

`common/results/calculations.py` supports declarative version 1 `difference` and
`ratio` recipes in the archived analysis configuration. Example:

```yaml
results:
  derived:
    - id: user.front_rear_roll_ratio
      label: Front / rear elastic roll stiffness
      description: Front elastic roll stiffness divided by rear elastic roll stiffness.
      version: 1
      operation: ratio
      units: ratio
      inputs:
        - {name: elastic_roll_stiffness_front_Nm_per_rad, group: roll_stiffness, units: 'N·m/rad'}
        - {name: elastic_roll_stiffness_rear_Nm_per_rad, group: roll_stiffness, units: 'N·m/rad'}
```

Recipes are computed when results are assembled/saved. They require exact scope
and condition matches, compatible recorded conventions and declared units.
Ambiguous, missing or rejected inputs and zero denominators produce unavailable
results with reasons. There is no expression evaluation, implicit interpolation,
unit conversion or dependency chaining. Definitions currently enter through
configuration; a graphical definition editor is not implemented.

The result viewer makes no favorable/unfavorable judgments from metric magnitude.
It distinguishes QSS estimates, reduced transient models, MBD outputs and a
transient lap with a QSS reference. Correlation is `not_assessed` until a separate
measured-data comparison exists; numerical feasibility is recorded independently.
No vehicle simulation or solver setting changes are introduced by this layer.

Browser regression coverage lives in `tests/result_viewer_browser.cjs`. Run it
against an app server with `BOBSIM_URL`, `PLAYWRIGHT_MODULE` (or an installed
`playwright-core`) and `CHROMIUM_EXECUTABLE` configured. Default mode checks the
fixture-only workbench. `--live` additionally navigates existing GGV, Four Post
and native YMD archives and selects a captured state; it never launches a study.

### Study metric records

New saved runs include the study archive entry **files/study-metrics.json** (`bobsim.study-metrics.v1`).
Native YMD writes the same schema alongside `run.json` when the sweep terminates,
including failed or cancelled sweeps. The existing metrics CSV, report data and
raw signals remain intact. `app/study_metrics.py` reads the durable artifact when
present; legacy archives are adapted in memory without rewriting their files.
Study report action `metrics` returns this contract for selected standard cases
or an attached native run, independently of plot rendering. This is the data
source contract for the standard scientific-results layer above. Pointwise
observations remain available without putting thousands of rows in the main view.

Each observation carries a stable identifier, producer name/group, typed value,
native units and their provenance, definition, scope, operating conditions,
source locator, extraction method, availability and validation separately.
Missing/nonfinite values become JSON `null`, never zero. Failed points remain
available as diagnostics but cannot contribute to accepted sampled extrema.
Repeated metric names in different test groups or operating conditions remain
separate. A finite observation alone does not establish physical acceptance.
Frame, reference point and sign convention are explicit fields; unknown
conventions are recorded as such. No automatic body/path/intermediate-frame
conversion is performed by the recorder.

The artifact includes model provenance, captured analysis settings and hashes of
its metric/report/input sources. Identifiers are independent of wall-clock time
and file paths. Unit scaling for presentation is deliberately excluded. Report
bundles additionally retain their producer metric definitions, velocity summaries
and frequency series. Large state histories and scenes stay in their original
artifacts; metrics do not duplicate them.

| Study | Useful metric families to retain | Conditions and interpretation |
| --- | --- | --- |
| Four Post | Camber/toe/caster/KPI/trail/scrub gradients; motion ratios; spring, anti-roll-bar and total elastic roll stiffness; nominal distribution and equilibrium LLTD; anti-dive/squat/roll and force-based jacking; static balance/contact diagnostics | Preserve axle/corner, imposed ride/roll/force settings and fit interval. The existing generic kinematic gain scalars refer to the **front-left wheel**; per-corner curves are retained separately. Equilibrium LLTD and elastic roll distribution are distinct. |
| Ramp steer | Steering-wheel and roadwheel angle gradients, understeer, sideslip and roll gradients; nonlinear response limits; steering torque and fit quality | Save each recorded velocity group, plus the report summary/trends. These are ramp-derived estimates; steady-state terminology does not certify settling. Legacy `steer_sensitivity` angle/acceleration names are gradients, not response/input gains. |
| Settled cornering | Accepted steady-state responses, steering/understeer/sideslip/roll gradients, nonlinear limits and convergence diagnostics | Retain velocity groups, selected report velocity, settling criteria and unsuccessful cases in source artifacts. A converged solver and a settled physical trajectory are separate claims. |
| Step / transient | Final/peak response, rise and peak response times, DC gains, absolute/percent overshoot and available settling measures, for acceleration/yaw/sideslip/roll | Preserve velocity and maneuver settings. Do not conflate a final-window average with independently established steady state. Generic/legacy step implementations require their own timing-method audit. |
| Sinusoidal / frequency | Per-frequency lateral-acceleration and yaw gains, phase and normalized fit residuals; reported bandwidth, resonance/peak gains and velocity trends | Retain both velocity and frequency on every fitted observation. Phase is in degrees in the current evaluator. Bandwidth requires an observed crossing; missing coverage cannot establish a bandwidth. |
| GGV | Existing area/volume, reference-speed and track-proxy metrics; additionally per-speed signed acceleration/braking and left/right lateral extrema, extremum location and feasible/rejected sample counts | New per-slice values are **sampled extrema**, not interpolated limits or zero-lateral trims. Global producer metrics retain their original definitions. No surface interpolation becomes an additional solved operating point. |
| Native YMD | Per-speed accepted/rejected/unresolved counts and sampled lateral/yaw extrema; pointwise acceleration, yaw moment, residual, acceptance and reported differential state | Retain velocity, sideslip and steering coordinates. Rejected finite values remain diagnostic. Full captured states are separate. Derivatives, normalized moments, stability index and yaw-moment reserve require verified constraints/reference quantities before being introduced. |
| Legacy YMD | Existing peak/trim/gradient/range/balance and convergence metrics, including producer speed-sweep summaries | Preserve producer definitions and raw/trim/limit-surface files; do not equate legacy calibration or acceptance with native YMD. |
| Maneuver | Existing producer summaries/metrics and full response signals | An arbitrary maneuver does not automatically define a step-response or frequency-response experiment. Additional reductions need an explicit procedure. |
| Racing line | Recorded line length, gate count, clearance, vehicle width and construction method | Keep geometry and its source signature; line geometry is not a tire-limit performance result. |
| QSS / transient lap | Lap time and delta, completion/convergence, track length and maximum speed, tracking errors, runtime and recorded GGV-range/usage diagnostics | Preserve method, linked envelope/line provenance and time-weighted usage. Nested `envelope_usage` scalar diagnostics are retained explicitly; arbitrary nested state arrays are not flattened. |

#### SAE J670 terminology basis

The checked local reference is **SAE J670 JAN2008, Vehicle Dynamics Terminology**.
`common/reporting/metric_catalog.py` stores section references and producer-specific
clarifications, without bundling the publication. These are marked
`reference_only`, not a statement that every existing calculation conforms.
The recorder distinguishes producer standard labels from verified terminology.

The terminology audit must establish:

- Axis orientation (J670 permits Z-up and Z-down), component frame and vehicle
  reference point (§3, §4.2). Path-normal acceleration, vehicle-axis lateral
  acceleration and intermediate-axis lateral acceleration are not synonymous.
- Input/output definitions for gain versus gradient (§9.2.4), including steering
  wheel versus roadwheel/reference steer angle. At constant speed the understeer
  gradient includes the Ackermann-gradient subtraction (§11.3.3.1).
- Input onset, response threshold, initial/final windows, tolerance band and
  evidence of settling (§9.1, §9.2, §11.4). The current TransientEval uses 50%
  steering-input to 90% response timing and a final 20-sample mean; its absolute
  thresholds/overshoot assume a zero initial state. Its peak-time extraction does
  not require positive overshoot. These limitations remain explicit audit items.
- Elastic roll-stiffness distribution (§5.8.6) versus tire lateral load-transfer
  distribution (§11.1.3), and rig response versus cornering equilibrium.
- The moment method (§11.6.3): normalization requires operating weight and
  wheelbase; a sweep derivative is not automatically a partial stability/control
  derivative when other states vary. Sampled extrema do not by themselves supply
  zero-yaw trim, stability index or yaw-moment reserve.

`coverage` reports missing units, missing definitions and unavailable values so
incomplete legacy metadata remains visible. The standard result interface groups
observations by quantity and condition, preserving quality separately from
execution status and measured correlation.

### Study usability checks

`tests/study_usability_browser.cjs` verifies that a saved multivehicle run survives
simulation switching, a missing simulation is explicit, vehicle selections remain
scoped to their archive, and both themes fit the result plot in a 1366 × 768 viewport.
It also checks YMD speed selection and the selected-state inspector. It uses the
same browser environment variables as `tests/result_viewer_browser.cjs` and rejects
configuration writes and execution requests. `tests/study_run_browser.cjs` checks
launch and cancellation with intercepted requests; it does not execute solvers.

Result summaries and plots share a plot/inspector layout. Displayed acceleration
metrics use m/s² to match the plots; the stored metric units, original values and
JSON exports remain unchanged. Solver diagnostics and report formatting are
secondary disclosures. Sweep labels include component context; raw array cells
and categorical configuration fields remain under All configuration fields.

`tests/study_workspace_browser.cjs` checks study switching and failed-switch
recovery, sweep preview, direct simulation picking and creation into settings.
Creation is intercepted and no simulations run. Opening an existing simulation
uses its normal load endpoint, which installs the saved settings as the active
configuration. The test requires two saved studies and a Four Post setup.

Single-vehicle results show the vehicle name instead of a disabled selector.
Sensitivity navigation appears only when multiple successful vehicle cases exist;
a single recorded operating condition does not get a selector. Switching result
sets or simulation types returns to the plot controls without changing archive
identity implicitly.
