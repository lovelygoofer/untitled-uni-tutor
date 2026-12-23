# Frontend

Next.js (App Router) + React + TypeScript + Tailwind CSS.

Setup and run instructions are in the [repository README](../README.md).

## Layout

- `app/` – routes (one folder per page) and the root layout.
- `components/layout/` – the application shell and sidebar.
- `components/ui/` – small reusable building blocks (panels, empty states, status indicators).
- `components/system/` – the system-status panel.
- `lib/api/` – the central API client (`client.ts`) and typed endpoint helpers.
- `lib/hooks/` – React hooks.

## Checks

- `npm run lint` – ESLint
- `npm run typecheck` – TypeScript
- `npm run build` – production build
- `npm run check` – all of the above

## Offline use

What works without internet, how resources are labelled, and the manual offline test: [OFFLINE.md](OFFLINE.md).
