// Writes the canonical seven-steps Markdown to two places:
//   1. docs/SEVEN_STEPS.md at the repository root   — committed to the repo, browsable on GitHub
//   2. ../public/seven-steps.md    — bundled into the build so the wiki can offer
//                                     it as a download (and the drift test reads it)
// Run from this app's folder:  npm run gen:docs   (vite-node, already in the dev dependency tree)

import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { renderStepsMarkdown } from "./steps-doc";

const targets = [
  ["doc", new URL("../../../../docs/SEVEN_STEPS.md", import.meta.url)],
  ["download", new URL("../public/seven-steps.md", import.meta.url)],
] as const;

for (const [variant, url] of targets) {
  const path = fileURLToPath(url);
  // The `updated:` line belongs to the document stamp (make restamp-docs), so
  // a rewrite keeps the date the file already carries.
  const stamped = existsSync(path) ? /^updated: .*$/m.exec(readFileSync(path, "utf8"))?.[0] : undefined;
  const rendered = renderStepsMarkdown(variant);
  const md = stamped ? rendered.replace(/^updated: .*$/m, stamped) : rendered;
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, md, "utf8");
  console.log(`wrote ${path} (${String(md.length)} bytes)`);
}
