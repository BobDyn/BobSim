# BobLib source and build tools

From the BobSim root, `make init` checks out the [BobLib](https://github.com/BobDyn/BobLib)
revision recorded by Git. A leading space in `git submodule status` indicates
a match. A minus sign indicates an uninitialized checkout, a plus sign indicates
a different revision and `U` indicates an unresolved merge.

| Path | Role |
| --- | --- |
| `external/BobLib` | Pinned Git checkout, normally at a detached HEAD |
| `external/BobLib/BobLib` | Modelica package named by `paths.boblib` in [vehicle.yml](../../vehicle.yml) |
| `external/BobLib/Tools` | Export commands, compiled runtime and equation interfaces |
| [Modelica generator](modelica_generator.py) | Vehicle records and experiment templates |
| [Native builds](native_artifacts.py) and [Lite builds](lite_build.py) | Architecture selection, source identity and local binary reuse |

The pinned revision keeps some solver and export scripts in `Tests`.
Newer BobLib checkouts place the shared solvers in `Tools/native`, the yaw
exporter in `Tools` and the Lite build stages in `Tools/lite`. File hashes
identify the scripts a study actually uses. Changing a separate BobLib checkout
leaves BobSim's pin unchanged.

## Vehicle records

`make sync-vehicle` compares the selected YAML with the pinned records. A fresh
checkout can report differences because the default study vehicle and BobLib's
saved equilibrium have different calibrations. The [staging procedure](../workflows.md)
creates a separate package for a settling start. An intentional record update uses
`make sync-vehicle-write` and a review of the generated changes.

## Updating the pin

Review local changes with `git -C external/BobLib status` before switching revisions.
Modelica changes go through BobLib first. A separate BobSim PR updates the gitlink
and checks the new revision with the [regression procedure](../../CONTRIBUTING.md)
and runtime override verification.

```sh
git diff --submodule=log HEAD -- external/BobLib
python -m bobsim.optimization.response.pipeline.vet_runtime --check
make regression-baseline
```
