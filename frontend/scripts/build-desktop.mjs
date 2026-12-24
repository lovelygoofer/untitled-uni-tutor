// Static frontend export for the Windows desktop app (#54): `npm run build:desktop`.
// Writes plain files to `out/`, which the local backend serves on its own loopback
// origin. "/" makes the browser call the API on that same origin; values from
// .env.local are overridden, and NEXT_PUBLIC_ values must never hold secrets.
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import path from "node:path";

import { flattenSegments } from "./flatten-segments.mjs";

const next = createRequire(import.meta.url).resolve("next/dist/bin/next");
const result = spawnSync(process.execPath, [next, "build"], {
  stdio: "inherit",
  env: { ...process.env, NEXT_OUTPUT: "export", NEXT_PUBLIC_API_BASE_URL: "/" },
});
if (result.status !== 0) process.exit(result.status ?? 1);
const flattened = flattenSegments(path.resolve(import.meta.dirname, "..", "out"));
console.log(`Desktop export ready in out/ (${flattened.length} prefetch files flattened).`);
