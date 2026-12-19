// Post-build step: turn web/public/sw.js (already copied into dist/ by Vite)
// into a service worker that precaches the app shell and every hashed asset,
// so one online visit is enough for the app to boot offline.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const dist = fileURLToPath(new URL("../dist/", import.meta.url));
const templatePath = fileURLToPath(new URL("../public/sw.js", import.meta.url));
const template = readFileSync(templatePath, "utf8");

function walk(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(p));
    else out.push(p);
  }
  return out;
}

if (!existsSync(join(dist, "index.html"))) {
  console.error("build-sw: dist/index.html not found — run vite build first.");
  process.exit(1);
}

// "/" serves index.html; samples are network-only (large, and the SW skips /samples/*).
const assetUrls = walk(dist)
  .map((p) => "/" + relative(dist, p).split(sep).join("/"))
  .filter((u) => u !== "/sw.js" && u !== "/index.html" && !u.startsWith("/samples/"))
  .sort();
const precache = ["/", ...assetUrls];
const version = createHash("sha256").update(JSON.stringify(precache)).digest("hex").slice(0, 10);

const sw = template
  .replaceAll("__CACHE_VERSION__", version)
  .replaceAll("__PRECACHE__", JSON.stringify(precache, null, 2));

if (sw.includes("__PRECACHE__") || sw.includes("__CACHE_VERSION__")) {
  console.error("build-sw: a placeholder was not replaced");
  process.exit(1);
}
if (!/^const PRECACHE = \[/m.test(sw)) {
  console.error("build-sw: PRECACHE was not injected");
  process.exit(1);
}

writeFileSync(join(dist, "sw.js"), sw);
console.log(`build-sw: precaching ${precache.length} entries (cache pehle24-shell-${version})`);
