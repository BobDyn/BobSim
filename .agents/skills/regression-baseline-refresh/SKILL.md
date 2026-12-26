---
name: regression-baseline-refresh
description: Review and refresh the BobSim regression baseline after an intentional model, controller, reporting or BobLib revision change. Use to diagnose input provenance failures.
---

# Regression baseline

Never refresh the baseline only to make a failing test pass.

1. Compare the recorded BobLib pin and input digest with the proposed change.
   Follow the [baseline policy](../../../CONTRIBUTING.md#updating-baselines-intentionally)
   for a verified provenance-only change.
2. Run `make regression-baseline` with OpenModelica. For manual reruns set
   `BOBSIM_SEED_CONFIGS=1` so the studies read the committed configuration.
3. Review the regenerated metrics CSVs and PDF reports under
   `bobsim/analyses/mbd/generated_results/`. Investigate unexpected movement, failed setup
   checks and convergence changes before updating any values.
4. Update `tests/regression_baselines/default_vehicle_standard.yml` from
   reviewed reports. Keep discrete values exact, static checks tight and
   response tolerances proportional to observed variation. Explain any
   change in tolerance. Never hand-edit generated reports.
5. Run `make test` and `make regression-baseline` again. Report affected
   studies, metric changes, causes, tolerance decisions and both test results.
