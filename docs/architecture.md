# Architecture

BobSim runs vehicle studies using three sibling physics tools.

| Engine | Model | Runtime |
| --- | --- | --- |
| `engines/kinpy` | Suspension geometry | Python |
| `engines/dynpy` | 3, 6, 10 or 14 generalized DOF | Python |
| `engines/boblib` | Modelica multibody dynamics (MBD) | OpenModelica compiled executable |

DynPy supports both quasi-steady trim and transient integration. QSS describes
an analysis method, not a DOF count. BobLib is a separate git submodule.

## Layout

| Directory | Contents |
| --- | --- |
| `engines/` | Physics tools |
| `simulations/response/` | Dynamic response studies, with MBD and reduced implementations |
| `simulations/envelope/` | DynPy GGV and YMD maps and vehicle reports |
| `simulations/lap/` | Track tools, QSS racing lines and transient laps |
| `optimization/` | MBD and envelope sweeps, setup solving and trade studies |
| `common/` | Vehicle I/O, templates, plotting, reporting and packaging |
| `visualization/` | Capture and replay data |
| `app/` | Browser UI, workflow registry and local server |

Engines and common helpers must not import simulation workflows or the app.
Studies reuse `common/plotting` and `common/reporting`. Optimization calls these
workflows. It is separate from the simulation families and their model choices.

`common/results` defines the scientific output boundary: versioned quantity
definitions, observations at explicit conditions, calculation recipes and
separate presentation metadata. BobLib owns physical channels and their frames;
Python analysis owns experiment-dependent quantities such as response times,
gradients and envelopes. These quantities do not add equations to the MBD system.
The app consumes the result contract through `app/study_results.py`; it does not
calculate vehicle metrics while drawing cards. Raw histories, full operating
states and solver diagnostics remain separate archived artifacts. Numerical
acceptance never implies correlation with measured data.

Response studies currently have MBD and reduced implementations. Envelopes and
laps use DynPy. There is no shared backend selection API yet.

The intended direction is to make BobLib MBD the vehicle-physics source for all
studies. Python remains responsible for orchestration, analysis and reporting.
Steady-state envelope points should come from MBD integration with confirmed
settling; QSS lap calculations can consume those MBD-derived maps. Transient
studies should retain the Modelica dynamics. This migration is not implemented
for envelopes and laps yet. Retire DynPy only after its replacement workflows
have validated outputs, supported configurations and practical runtimes; a
reduced-model fallback must not silently stand in for an MBD study.

`make help` lists the entry points. Existing make target names are retained.
Python imports use the new directories, such as `engines.dynpy` and
`simulations.response.mbd`. Run the browser app with `python -m app.app`.

The app's `contracts.py` and `registry.py` declare workflows. Its cards identify
the engine, selected fidelity and runtime. Saved results retain the model
selection captured when the job started. See [../app/README.md](../app/README.md).

`common/model_bundles.py` groups native executable and DAE exports by the same
Modelica experiment wrapper. Format-specific cache and compatibility metadata
remain separate. The binary catalog packages both formats for S3; FMU pairing is
planned, while BobLib's standalone FMU exporter remains available. Native DAE
equations, sparse Jacobian information and Python runtime come from BobLib's
`Tools/export_dae_system.py` and `Tools/native/`. These exports do not by themselves
add a vehicle-specific YMD workflow or establish runtime calibration equivalence.

## Vehicle and configuration

`vehicle.yml` is the shared vehicle definition. Python reads it directly.
BobLib studies read generated records under `engines/boblib/BobLib/Records/VehicleDefn`.
Those records can drift from the YAML. `make sync-vehicle` checks them and
`make sync-vehicle-write` regenerates them deliberately.

The vehicle writer keeps vectors and table rows on one line. The schema and
physical values are unchanged by the directory migration.

MBD study configs are checked-in seeds. The app edits copies under
`app/user_data/config/active`. `common/config_io.py` resolves those copies for
both the app and CLI. Envelope and optimization configs resolve relative paths
against their own directories.

Generated builds, results and app state are ignored by Git. Moving from the
numbered layout requires rebuilding executables. Existing local vehicles need
their `paths.boblib` and `paths.tire_templates` updated to the new locations.

The response source move retains build and result paths under `simulations/mbd`
and `simulations/reduced` for existing consumers. Optimization assets now live
under `optimization`. Existing make commands and app workflow IDs are unchanged.
Direct Python imports must use the new package paths.

## Repository tooling

Python lint, type-check and pytest settings live in `pyproject.toml`.
Container definitions live under `common/deploy/docker/`; the make targets and
CI select that Compose file explicitly. The Docker build context and `/workspace`
bind mount remain the repository root. Desktop deployment tooling remains in
`common/deploy/`. See [workflows](workflows.md) for execution and packaging commands.

## Model representation contract

Keep the **physical model**, **experiment**, **compiled representation**, and
**numerical method** separate when identifying a result. A matching architecture
name alone does not make two artifacts equivalent.

| Layer | Required identity | Consequence |
| --- | --- | --- |
| Physics | Exact BobLib source contents, library versions, structural choices, complete calibration | Dirty source edits and fixed array capacities are part of the identity. |
| Experiment | Modelica wrapper, inputs/controllers, initial conditions, constraints, requested outputs | VehicleFMI, VehicleSim, axle KnC and YMD are different experiments, even with the same suspension. |
| Representation | Executable / FMI interface / index-reduced residual package, compiler flags, toolchain, runtime and artifact hashes | Files are alternatives only when they implement the same physics and experiment; state counts need not match after reduction. |
| Numerical method | Integrator or operating-point solver, tolerances/scales, event policy, sampling, initialization and continuation policy | Equal tolerances do not imply identical solver work or accuracy. Check output agreement before comparing speed. |

The supported meanings are:

- **Native executable:** OpenModelica owns initialization, generated inner
  algebraic solves, event handling and integration. DASSL and IDA are solver
  choices, not different vehicle models.
- **FMI 2 Co-Simulation:** the compiled FMU owns its solver (currently the patched
  OpenModelica CVODE runtime); Python provides commands and communication points.
  An FMU communication interval is not the adaptive integrator's internal step.
- **FMI Model Exchange:** the host receives state derivatives and events. The
  generated derivative function can perform algebraic solves internally. This
  interface does not expose the complete DAE residual/sparsity contract. Its
  presence in the archive is not certification of a host's ME integration.
- **Native DAE:** `F(t,x,xdot,z,u)=0` after OpenModelica index reduction, generated
  residual C, sparse Jacobian metadata, and the Python/compiled bridge. It is
  neither the original symbolic equation graph nor a transient solver.
  Residual/Jacobian trials hold discrete modes fixed; callers must implement
  valid event handling and operating-point constraints. A consistency solve
  finds derivatives and algebraics at fixed states; it does not establish steady
  state. A generated DAE executable can separately integrate with OpenModelica
  IDA; that is distinct from implementing an integrator around the Python API.

`common/model_bundles.py` pairs the current app executable and DAE wrappers.
Standalone plant FMUs have a separate build/validation path; they are not yet
interchangeable per-vehicle app artifacts. The registered native YMD source is
also a separate compiled calibration. The current standard GGV workflow includes
DynPy reduced models. Neither may be silently treated as the same plant used in
a three-format transient benchmark.

`simulations/benchmarks/representations.py` locks one standalone VehicleFMI source
and wrapper across all three exports, records phase timings, and checks complete
sampled trajectories before making comparisons. See [workflows.md](workflows.md)
for execution and interpretation. Runtime optimizations should first preserve
this contract; derivative imposition, continuation and reduced formulations need
additional experiment-specific acceptance rather than a relabelled timing test.
