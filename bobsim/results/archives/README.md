# DynPy and KinPy retirement

[BobSim 12c824b](https://github.com/BobDyn/BobSim/tree/12c824b8d430394afe444ac4b3c133052e568e37)
contains both retired engines and pins BobLib at `7870671`.
Current vehicle studies use BobLib Full MBD or Lite.

| Historical workflow | Current study |
| --- | --- |
| KinPy corner geometry | Hardpoint preview for geometry, BobLib KnC for loaded motion |
| DynPy step, ramp or sine | BobLib Full MBD maneuver with a handwheel input |
| Reduced GGV and yaw moment | Lite equilibrium studies with a matched Full MBD comparison |
| Reduced QSS lap | A qualified GGV and racing line linked to QSS Lap |
| Reduced transient lap | Michigan driver on the corresponding BobDIL marker course |

Saved reports, signals and vehicle snapshots remain accessible. Replaying an
archive uses its recorded steering convention. A roadwheel angle cannot be
copied directly into a handwheel field. The steering linkage and rack ratio
determine that relationship. Old DOF counts and event caps cannot select
equivalent BobLib settings automatically. Current runs use the power limits
in the vehicle calibration. A new study preserves the original archive.

BobSim keeps legacy lap and maneuver settings in place. When the old settings
contain a reduced model selection, new runs start from the BobLib defaults and
save edits under `app/user_data/config/active/boblib/`. The SHARK comparison
uses the native BobLib rig. The independent hardpoint sweep remains a test reference.

The [envelope sweep](../../optimization/envelope/config.yml) varies one vehicle
parameter at a time. `make opt-envelope` computes GGV and YMD from each Lite
calibration. The v2 configuration replaces projection multipliers with vehicle
inputs such as sprung mass and center of mass position.

## Reproducing a historical study

A separate checkout keeps historical dependencies and results apart from active studies.

```sh
git clone https://github.com/BobDyn/BobSim.git historical
git -C historical checkout --detach 12c824b8d430394afe444ac4b3c133052e568e37
git -C historical submodule update --init --recursive
```

The checkout contains its own installation instructions. Reproduction
also requires the archived vehicle, tire files, course and study settings.
Personal workspace data and generated binaries are excluded from the source snapshot.
