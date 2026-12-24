// Normalise the static export's per-segment prefetch files (#54).
//
// The browser asks for flat names such as `courses/__next.courses.__PAGE__.txt`.
// On Windows, Next 16.5 writes those as nested folders instead
// (`courses/__next.courses/__PAGE__.txt`), so every prefetch would 404. This turns
// any such folder back into the flat files; on Linux and macOS it finds none.
import fs from "node:fs";
import path from "node:path";

function filesUnder(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    return entry.isDirectory() ? filesUnder(full) : [full];
  });
}

/** Flatten `__next.*` folders under `root`; returns the files written (relative). */
export function flattenSegments(root) {
  const written = [];
  const visit = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      const full = path.join(dir, entry.name);
      if (!entry.name.startsWith("__next.")) {
        visit(full);
        continue;
      }
      for (const file of filesUnder(full)) {
        const parts = path.relative(full, file).split(path.sep);
        const target = path.join(dir, [entry.name, ...parts].join("."));
        if (fs.existsSync(target)) throw new Error(`refusing to overwrite ${target}`);
        fs.copyFileSync(file, target);
        written.push(path.relative(root, target).split(path.sep).join("/"));
      }
      fs.rmSync(full, { recursive: true });
    }
  };
  visit(root);
  return written.sort();
}
