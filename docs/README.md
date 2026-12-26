# BobSim Docs

[Linux practice EV and Michigan study package](example.md)

Documentation for this checkout. The public documentation is at
[bobdyn.org](https://bobdyn.org).

| Document | Contents |
| --- | --- |
| [architecture.md](architecture.md) | Engines, workflows and [Lite's FMI and equation interfaces](architecture.md#lite-driving-interfaces) |
| [simulation-entrypoints.md](simulation-entrypoints.md) | Model fidelity and simulation entry points |
| [four-post-static-balance.md](four-post-static-balance.md) | FourPost static balance checks, tolerances and limits |
| [workflows.md](workflows.md) | App, simulation, optimization, and test commands |
| [doe-reverse-engineering.md](doe-reverse-engineering.md) | Parameter sweeps, target-metric solving, and vehicle comparisons |
| [reduced-order-dynamics.md](reduced-order-dynamics.md) | DynPy and KinPy retirement, migration and reproduction |
| [four-post-metrics.md](four-post-metrics.md) | FourPost metric meanings, statuses and key migration |
| [lap-time-simulation.md](lap-time-simulation.md) | Racing lines, speed profiles, and transient laps |
| [boblib-submodule.md](boblib-submodule.md) | BobLib setup and Modelica build troubleshooting |
| [conventions.md](conventions.md) | Vehicle geometry, axes, signs, hardpoints, and SHARK imports |
| [Visualization](../visualization/README.md) | Scene capture and 3D replay |
| [SHARK import](../.agents/skills/shark-import/SKILL.md) | Suspension geometry and vertical datum checks |
| [Regression baseline](../.agents/skills/regression-baseline-refresh/SKILL.md) | Review and refresh expected metrics |
| [doc-checks.md](doc-checks.md) | Markdown references and skill metadata |

Paths are relative to the repository root unless stated otherwise.
`make help` lists the available commands. The [architecture](architecture.md)
describes the source layout. Builds, results, and app state are generated locally
and excluded from Git.
