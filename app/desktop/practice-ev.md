# Michigan 2019 practice EV

The Linux x86-64 example contains the desktop application, a double-wishbone
electric vehicle, its MF5.2 tire fit, BobLib binaries, the Michigan course
and the BobDIL driver host. The packaged vehicle has a clutch differential,
outboard brakes and two stabilizer bars. The included studies work offline
on a compatible Linux host. The desktop uses a local display or browser.

## Opening the example

After extraction into a writable directory, `./BobSim` opens the app.
**Open Michigan example** opens the saved study with its vehicle, racing
line, a GGV, a yaw moment diagram and a QSS lap. The results include PDFs
and CSV files. The lap archive retains the actual GGV used for the solve.

**Create from a template → Practice EV** starts a separate vehicle with
the same calibration. **Files → Save As** makes the copy active. Damper
adjusters are under **Setup → Suspension → Damper** for each axle.

**Study → Study options → New study** defaults to a copy of the active
library vehicle. Opening the Michigan study leaves that selection unchanged.
**Add simulation → Maneuver** with **Step** uses Full MBD. **Run → Run simulation**
executes the selected cases and **View results** opens their plots.

**Add simulation → YMD** uses Lite with each assigned study vehicle.
At 15 m/s the default slice contains nine sideslip angles and thirteen
handwheel angles. **YMD (registered vehicle)** is a separate option for
a preconfigured local source and uses its own calibration.

**Create parameter sweep** adds variants to the study snapshot. For a two-car comparison, **Results** shows both
traces together and **Export → Report PDF** includes both configurations.

| Command in the extracted directory | Calculation |
| --- | --- |
| `./BobSim --studies` | Run the linked Study, archive its inputs and check the GGV passed to the lap |
| `./BobSim --ggv` | Generate signed limits at seven speeds with eight acceleration directions |
| `./BobSim --ymd` | Evaluate the yaw moment grid at 15 m/s |
| `./BobSim --lap` | Compute the QSS profile on the minimum-curvature line |
| `./BobSim --driver` | Drive the 2019 marker course and repeat the lap with a fresh FMU |

The QSS workflow uses 150 paired boundary gates, a width derived from the
vehicle and 0.15 m clearance on each side. The driver uses a separate cone
course, a fixed body footprint and 120 Hz command updates. Its timing and
telemetry appear in **Study → Michigan driver & advanced studies**. These simulation results
have no measured vehicle correlation or real-time deadline guarantee.

## Scope

The packaged Lite build has an undriven front axle, one rear motor, a plate
limited-slip differential and outboard brakes. Both axles use bellcranks
and anti-roll bars. The front rod attaches to the lower wishbone and the rear
rod to the upper wishbone. Wheel-bearing compliance is disabled.

The included Full MBD comparisons cover the packaged calibration and tested
grids. A new grid or calibration can require a local compiler, OpenModelica
and fresh comparison runs. Other layouts can still support native response
and suspension experiments. The [archive guide](../../bobsim/results/archives/README.md)
describes earlier studies.

## Building from source

The source target `make RUN= example` uses the pinned BobLib submodule, the
public vehicle and tire, desktop dependencies, OpenModelica, a C/C++ toolchain, patchelf and a BobDIL
checkout with its Linux host built. The default sibling directory can be
overridden with `BOBSIM_BOBDIL`. The build prepares and checks the vehicle,
runs the comparison grids and creates a new example directory. The
`EXAMPLE_OUTPUT` option selects another unused location.
