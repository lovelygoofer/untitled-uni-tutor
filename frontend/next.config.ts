import type { NextConfig } from "next";

/**
 * `NEXT_OUTPUT=export` builds the static frontend bundled into the Windows desktop
 * app (#54): plain files that the local backend serves on its own loopback origin.
 * Static export does not support Cache Components yet, and every page loads its
 * data in the browser, so the export leaves those two options off. Development,
 * `next start` and CI use the normal configuration.
 */
const staticExport = process.env.NEXT_OUTPUT === "export";

const nextConfig: NextConfig = {
  ...(staticExport
    ? { output: "export" as const }
    : { cacheComponents: true, partialPrefetching: true }),
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
