# Frontend implementation

- Read README.md before changing the React interface. This is an incremental
  migration; do not create an independent second Study application.
- Use src/ui controls and the existing semantic theme tokens. Library imports
  belong in src/ui, not individual study views. Do not introduce per-screen
  light/dark palettes, inline CSS, or duplicate component markup.
- Shared views consume typed data and callbacks. API requests, persisted
  configuration and job execution belong to controllers. Rendering cannot
  start, cancel, or prepare simulations.
- Keep the legacy adapter narrow. React exclusively owns its mounted subtree;
  dispose its root before another renderer replaces that subtree.
- Preserve numerical precision, units, keyboard behavior, archived identity and
  execution-state semantics when migrating controls. Do not turn backend
  failures or unknown progress into apparent success.
- Run npm run build and npm test -- --update-snapshots=none for UI changes.
  Review both themes, keyboard operation, narrow layouts and busy/error states.
- Reference screenshots in tests are reviewed test fixtures and are committed.
  Generated bundles, browser reports and traces are not committed. Never update
  reference images simply to make a failing test pass: inspect each visual
  difference, explain the intended change, then update only those references.
- Before declaring a new view migrated, test its real controller integration as
  well as the isolated fixture. Keep rendering libraries and large signal arrays
  outside rapidly updating React state, and check initial bundle cost.
