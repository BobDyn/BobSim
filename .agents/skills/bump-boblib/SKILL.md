---
name: bump-boblib
description: Move the external/BobLib pin to a new BobLib commit and check what CI does not run. Use when updating BobLib in BobSim, or when a pin pull request fails after the update.
---

# BobLib pin update

CI checks the recorded pin and the Python code. It compiles no vehicle, and the
regression baseline runs Full MBD without the Lite and equation solvers. A new
pin can pass both and still fail a lap.

1. Choose a commit on BobLib main, because an unmerged branch can disappear. Note
   both hashes and read everything that changed between them.

   ```sh
   git rev-parse HEAD:external/BobLib    # OLD
   git -C external/BobLib fetch origin main
   git -C external/BobLib merge-base --is-ancestor NEW origin/main && echo merged
   git -C external/BobLib diff --name-status -M OLD NEW
   ```

2. Find what BobSim takes from BobLib by path, class or parameter name. Start with
   `git grep -nE 'external/BobLib|boblib /|BOBLIB /'` and `git grep` for the first
   seven characters of `OLD`. The bundle lists in `app/desktop/deploy.py` and
   `app/server/runtime.py` name folders that must exist at the pin, so change them
   in the pin pull request. Land other support for a new layout first.
3. Check out the commit, set `provenance.boblib_commit` in
   `tests/regression_baselines/default_vehicle_standard.yml` and commit both. The
   provenance test reads the pin from `HEAD`. It passes from here on, so keep the
   pull request a draft until the checks below are done.
4. Run the checks for the paths that changed. A vehicle change under `BobLib/` needs
   all three. `Tools/` and `Tests/` hold the exporters and solvers, so they need the
   lap. State the evidence for each check that you skip. Without local OpenModelica,
   build the current image with `make docker-build`.

   ```sh
   make regression-baseline
   docker compose -f app/desktop/docker/compose.yml -p bobsim run --rm -T bobsim \
     python -m bobsim.optimization.response.pipeline.vet_runtime \
     --build-dir bobsim/analyses/mbd/BuildBobLib/VehicleSim \
     --exec-name BobLib.Experiments.Standards.VehicleSim --jobs 4 --check
   make lap-eval-qss FMU=setup LITE_BASE=Build/NEW/driving \
     NATIVE_OUT=Build/NEW/native VALIDATION=paired REFRESH=1
   ```

   - The baseline can fail because metrics moved. Trace each one to a BobLib commit
     and follow the [baseline procedure](../regression-baseline-refresh/SKILL.md).
   - The override check reads the executable and Four Post metrics from the baseline run.
   - The paired lap compares Lite with Full MBD at each operating point. For an
     unresolved point, run the lap at `OLD` in a separate clone. If it passes there,
     fix the regression before the pin moves. Keep the grid, tolerances and validation.
   - The lap does not run YMD. Add `make envelope-ymd` with the same variables when its
     solver or exporter changed.
5. Run `make ci`. In the pull request, list the BobLib changes that can move results,
   the metrics that moved with their cause, and each check that you did not run.
