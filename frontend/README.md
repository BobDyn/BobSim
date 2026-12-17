# BobSim frontend

React and TypeScript own migrated component subtrees. The Python API, model
exports and simulation workers retain their existing contracts. Study setup and Run Study use shared React views. Simulation parameter forms,
progress and results retain the existing controllers and shared components.

## Development

`make frontend-build` runs npm in a pinned Node 22 container by default, so
Docker is the only tool it needs. It builds from a copy of `frontend/` and
writes only `app/static/dist`, as your user. The host's
`frontend/node_modules` is not touched, so a macOS or Windows host keeps its
own native packages. `FRONTEND_DOCKER_FLAGS` passes extra `docker run`
options, for example a proxy.

Node 22.12 or newer and Python 3 are needed to work on the frontend on the
host, and for the Playwright tests:

```sh
make frontend-build RUN=   # host npm
make frontend-test         # always host npm: Playwright browsers live there
make app RUN=
```

`make app` and `make deploy` build the frontend. For a direct Python launch,
run `make frontend-build` once first. Built assets live under `app/static/dist`
and are included by desktop packaging; users of a packaged app do not need Node.
The Python server returns an actionable 503 for the homepage if assets are missing.
The existing component workbench remains `/static/ui/workbench.html`.

```sh
cd frontend
npx playwright install chromium
npm test -- --update-snapshots=none
npm run preview
```

The fixture preview is at http://127.0.0.1:8779. It serves fixed data without
loading the application, mutating settings or invoking OpenModelica.

## Ownership and design

- `src/ui/controls.tsx` wraps Blueprint controls. Add common engineering
  controls here before using them across views. React 18 is pinned because
  Blueprint's current transitive react-popper dependency declares support through
  React 18; do not suppress incompatible peer dependencies.
- `src/ui/theme.css` maps the application's existing semantic palette onto
  shared controls. Vendor CSS is scoped to `.bs-ui` by the build so it cannot
  restyle unmigrated screens. Use Inter, tabular numerals, 32 px controls and the
  shared spacing/layout rules. Both themes use the same component structure.
- `src/study/types.ts` defines the common simulation presentation contract.
  `app/static/study_plan.js` adapts vehicle cases and registered DAE sweeps to that
  contract; React has no YMD-specific rows, selection scopes or launch controls.
  The backend continues to validate execution requests; TypeScript is not
  runtime JSON validation.
- `src/study/Overview.tsx` renders the baseline, sweep action, disclosed variants
  and simulation list. It owns no jobs or settings.
- `src/study/RunReview.tsx` renders configuration, selection, readiness and
  execution state without network access. The existing controller handles
  navigation and run/cancel requests through its existing event delegation.
- `src/legacy.tsx` is the temporary mount/update/dispose bridge. Selection stays
  controller-owned, and roots are disposed before legacy DOM replacement.

Each configured simulation has one selection control in Run Study. Selecting a
consumer also selects its required input simulations; deselecting an input
deselects its consumers. Solver dispatch remains controller-owned.

New shared interactions need one implementation, typed inputs, an isolated
fixture and real workflow coverage. Continue the migration through common
simulation forms, progress and results; delete each old renderer when its
replacement is integrated. Do not combine that migration with physics changes.

## Visual regression

Playwright runs fixed fixtures at 1280 px and 800 px in light and dark themes,
plus active/error states and keyboard/lifecycle checks. Fonts are local, the
browser version is locked, and CI runs on Ubuntu 24.04. Reference images were
reviewed locally with Playwright's Ubuntu 24.04 Chromium fallback on Linux.
The initial GitHub Actions run also passed all eight checks on Ubuntu 24.04,
confirming cross-host agreement for these reference images.

CI never updates references and uploads expected/actual/difference images and
traces on failure. To change an intended visual result, inspect it in both themes,
run `npm run test:update -- -g '<specific test>'`, review the changed PNGs, then
run the normal comparison again. Baseline edits belong in the PR diff with their
reason. A screenshot comparison does not assess scientific validity or whether
the original design was appropriate.

The new GitHub job is `Frontend visual and behavior checks`. It fails the workflow
on regressions; requiring it in branch protection is a separate repository setting.

Study uses Setup / Run / Results navigation. The main setup view contains the
sweep action and simulation configuration; variant management stays in a
disclosure. Avoid adding status dashboards, duplicate selection trees or controls
that have only one meaningful choice. The overview fixtures and real controller
walkthrough (`tests/study_workspace_browser.cjs`) cover this contract.
