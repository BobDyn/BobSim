# BobSim developer index

The [vehicle definition](../vehicle.yml) supplies the inputs for the
[Modelica generator](build/modelica_generator.py). The [architecture guide](architecture.md)
covers Full MBD, Lite, FMI and the equation interface. [Commands](workflows.md)
are grouped by workflow.

| Change | Start here |
| --- | --- |
| Vehicle dimensions and inputs | [Conventions](vehicle/README.md), [templates](vehicle/templates), [tires](vehicle/tires), [dampers](vehicle/dampers) |
| Builds and binary reuse | [BobLib pin](build/README.md), [native artifacts](build/native_artifacts.py), [Lite build](build/lite_build.py) |
| Compiled model access | [Native](interfaces/native), [FMI](interfaces/fmi), [equations](interfaces/equations) |
| Analysis settings and outputs | [Study entry points](analyses/README.md), [Four Post balance](analyses/four_post/README.md), [metrics](analyses/four_post/metrics.md) |
| GGV and YMD | [Case preparation](analyses/envelope/compiled_case.py), [setup](analyses/envelope/lite_setup.py), [GGV](interfaces/equations/ggv.py), [YMD](interfaces/equations/ymd.py), [comparison](interfaces/equations/parity.py) |
| Lap time | [Tracks](tracks/README.md), [racing line](analyses/racing_line), [lap](analyses/lap/README.md), [driver](analyses/driver/compiled.py) |
| Parameter sweeps | [Optimization](optimization/README.md) |
| Study inputs and results | [Configuration](studies/config_io.py), [storage](results/storage.py), [reports](reporting), [plots](plotting), [replay](visualization/README.md) |
| Application | [Server](../app/server), [UI](../app/ui/README.md), [desktop example](../app/desktop/practice-ev.md) |
| Study migration | [KinPy and DynPy archives](results/archives/README.md) |

[Regression baseline](../.agents/skills/regression-baseline-refresh/SKILL.md) |
[BobLib pin update](../.agents/skills/bump-boblib/SKILL.md) |
[SHARK imports](../.agents/skills/shark-import/SKILL.md) |
[Documentation checks](../tests/doc-checks.md)
