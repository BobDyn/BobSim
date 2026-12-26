---
name: shark-import
description: Import Lotus SHARK suspension geometry into vehicle.yml or investigate missing roll-centre and four-post jacking metrics after an import.
---

# SHARK suspension import

Each SHARK file describes one corner in millimetres. Confirm the axle and
[coordinate conventions](../../../bobsim/vehicle/README.md) before importing.
Run from the repository root in the BobSim environment. Replace the example
filenames and use a fresh variant directory.

```bash
python -m bobsim.vehicle.shark_import front.shk -o variant/vehicle.yml --name "Test car"
```

Check the frame and vertical datum in the report and `vehicle.datum.json`.
The wheel centre must agree with the baseline in X and Y within 0.05 mm.
Resolve frame discrepancies at the source.

For the second axle, merge into the variant and compare the datum against
the original vehicle. Comparing the variant to itself can hide an offset.

```bash
python -m bobsim.vehicle.shark_import rear.shk -o variant/vehicle.yml \
  --baseline variant/vehicle.yml --datum-baseline vehicle.yml
make shark-overlay SHARK=variant/vehicle.yml
make shark-overlay SHARK=front.shk ARGS="--four-post"
```

A `shared_ground_plane` verdict permits height-dependent results. An
`unresolved` datum withholds roll-centre height, migration and four-post
jacking metrics. Confirm whether the offset reflects ride height or a
frame shift and re-import. Editing geometry invalidates the sidecar digest.
