// Copies the canonical synthetic sample screenshots from ../samples into
// public/samples so the dev server and the production build can serve them.
// Run automatically before `npm run dev` and `npm run build`.
import { cpSync, existsSync, mkdirSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, "..", "..", "samples");
const dest = join(here, "..", "public", "samples");

if (!existsSync(src)) {
  console.warn("[copy-samples] ../samples not found — skipping");
  process.exit(0);
}
mkdirSync(dest, { recursive: true });
let n = 0;
for (const name of readdirSync(src)) {
  if (name.endsWith(".png") || name === "expected.json") {
    cpSync(join(src, name), join(dest, name));
    n += 1;
  }
}
if (!existsSync(join(dest, "expected.json"))) {
  console.warn("[copy-samples] expected.json missing from ../samples");
}
console.log(`[copy-samples] copied ${n} file(s) into public/samples`);
