# Frontend conventions

Read `app/README.md` for module ownership before changing the UI.

- Migrated React controls live in `frontend/`; follow `frontend/AGENTS.md` and
  extend those components instead of restoring their removed vanilla renderers.
  Study setup and Run Study own React subtrees with explicit mount/update/dispose
  lifecycle. Keep the main setup view to baseline/sweep and simulation controls;
  disclose variant management. Do not restore a duplicate selection tree.

- Use `ui/forms.js` for scalar inputs, editable numeric lists, value collection,
  field sections, and analysis setup forms. Extend this shared implementation
  when another screen needs the same behavior; do not copy its markup or parser.
- Describe fields with the existing backend `FieldSpec` payload shape. Keep
  analysis-specific field definitions and validation in `analyses/`.
- Shared UI components must not read application state or make network requests.
  Callers own persistence and execution. Rendering must not launch a job.
- Use `ui/result_header.js` and its stylesheet for Study Results selection,
  status and document actions, including native analyses. Keep analysis-specific
  plot controls in the plot workspace; do not add another run picker or heading.
- Use `ui/result_plot.js` for plot navigation and `ui/study_progress.js` for
  execution summaries. Keep solver-specific views as adapters within that shell.
- Use `ui/result_chart.js` for interactive report curves and `ui/result_metrics.js`
  for archived metric tables. Pass resolved data and the plotting library from the
  controller; keep workflow physics and API calls out of these components.
- Application state owns navigation and selection; DOM controls display it and
  dispatch changes. Do not infer execution mode from the current DOM layout.
- Prefer native controls and semantic labels, fieldsets, buttons, and disclosures.
  Preserve keyboard focus, disabled states, unit conversion, original-value
  precision, and archived-result behavior.
- Put shared dimensions in `ui/forms.css` and use the semantic theme variables
  from `styles.css`. Avoid per-analysis copies or light/dark literal colors.
- Preview shared changes at `/static/ui/workbench.html`. Its fixtures must never
  write settings or run simulations. Add behavior coverage for validation,
  precision, and lifecycle changes; do not rely on markup snapshots alone.
- Keep functions readable and small. Separate field definitions, rendering,
  persistence, and execution instead of accumulating them in `app.js`.
