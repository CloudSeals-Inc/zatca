# CloudSeals Assurance Control Room

## Experience

The operator interface is a compact enterprise RegTech control room for CFO, tax, finance, audit, and integration stakeholders. Its information hierarchy answers, in order: verdict, filing exposure, population failure, urgent remediation, and evidence strength.

The shell uses a controlled midnight navigation rail and a quiet light application canvas. Cobalt identifies navigation and information, cyan supports flow, red identifies direct control failure, amber identifies urgency, and green is reserved for factual clean or persisted states. Dark mode reuses the same semantic tokens.

## Frontend Architecture

The maintainable source lives under `frontend/`:

- `components/` contains layout, accessible primitives, charts, feedback states, and the exception grid.
- `features/` contains the six operator views.
- `lib/api.ts` owns timeout, cancellation, validation, parameter construction, and structured errors.
- `lib/format.ts` owns SAR, date, deadline, percentage, and identifier display.
- `lib/meta.ts` owns category, priority, and difference language.
- `types/api.ts` mirrors the verified FastAPI response.

Vite writes hashed production assets to `src/zatca_assurance/api/static/`. FastAPI serves `/` and `/assets/*` from the same origin. The Lambda Dockerfile compiles the frontend in a Node build stage and copies only generated static files into the Python runtime.

## Domain Decisions

- Exposure is displayed only from `exposure_sar`, which represents C \\ B.
- All four differences remain visible and independent, including zero-value differences.
- Returned exception and invoice caps are disclosed; client exports are labelled as loaded data.
- Cause and property values explain overlap and are never presented as additive filing exposure.
- Affected chain units are shown, but absent units are not called healthy without API coverage data.
- Evidence distinguishes persisted KMS evidence, development signing, not persisted, and unavailable states.
- Failed refreshes preserve the last successful run and display a stale-data warning.
- The interface does not fabricate workflows, history, trends, approvals, correction actions, or evidence downloads.

## Interaction and Accessibility

Navigation supports number keys 1-6, responsive mobile drawer behaviour, focus-visible controls, semantic tables and tabs, keyboard row selection, focus-trapped detail drawers, Escape close, and reduced-motion preferences. Dense data remains horizontally scrollable on narrow screens. Print removes controls and navigation and keeps report panels together where practical.
