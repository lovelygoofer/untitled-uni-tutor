# Frontend

Next.js (App Router) + React + TypeScript + Tailwind CSS.

Setup and run instructions are in the [repository README](../README.md).

## Layout

- `app/` – routes (one folder per page) and the root layout.
- `components/layout/` – the application shell and sidebar.
- `components/ui/` – shared building blocks (buttons, panels, notices, loading and empty states). See [DESIGN.md](DESIGN.md) for the visual language.
- `components/system/` – system status and the read-only AI configuration in Settings.
- `lib/api/` – the central API client (`client.ts`) and typed endpoint helpers.
- `lib/hooks/` – React hooks.

## Checks

- `npm run lint` – ESLint
- `npm run typecheck` – TypeScript
- `npm run build` – production build
- `npm run check` – all of the above

## Offline use

What works without internet, how resources are labelled, and the manual offline test: [OFFLINE.md](OFFLINE.md).

## Hydration warnings (#82)

React in development may log _"A tree hydrated but some attributes of the server rendered HTML didn't match the client properties."_ For this app the cause found was not application code. Browser extensions write attributes into the page before React hydrates, for example `cz-shortcut-listen` on `<body>` (ColorZilla), `data-gr-ext-installed` on `<body>` (Grammarly), a class on `<html>` (dark-mode extensions) or attributes on inputs (password managers). The warning's diff names the attribute.

- **To confirm it is an extension:** reload in a private window or a profile with extensions disabled. If the warning disappears, an extension caused it. The warning is development-only, and React keeps the server HTML, so nothing breaks.
- **Workaround:** disable the extension for `localhost`, or ignore the warning in development. The app does not suppress hydration warnings, so a real mismatch would still show.
- **Regression check:** `browser/hydration.mjs` runs in CI against `next dev`. It hard-reloads the main routes in clean profiles (two locales and time zones, and offline) and fails on any hydration message or console error. Its self-test proves it would catch an attribute added before hydration. Locally: `npx next dev --port 3001`, then `node browser/hydration.mjs`.
