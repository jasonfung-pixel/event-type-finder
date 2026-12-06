import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const clientsDir = path.resolve(__dirname, "..");
const repoRoot = path.resolve(clientsDir, "..");
const staticDir = path.join(repoRoot, "static");
const catalogPath = path.join(repoRoot, "data", "catalog.json");
const distWebDir = path.join(clientsDir, "dist-web");

fs.rmSync(distWebDir, { recursive: true, force: true });
fs.mkdirSync(distWebDir, { recursive: true });

for (const filename of ["styles.css", "offline-engine.js", "app.js"]) {
  fs.copyFileSync(path.join(staticDir, filename), path.join(distWebDir, filename));
}

const catalogRaw = fs.readFileSync(catalogPath, "utf-8");
const catalogObj = JSON.parse(catalogRaw);
fs.writeFileSync(path.join(distWebDir, "catalog.json"), catalogRaw, "utf-8");
fs.writeFileSync(
  path.join(distWebDir, "catalog-bundle.js"),
  `window.ETF_BUNDLED_CATALOG = ${JSON.stringify(catalogObj)};\n`,
  "utf-8"
);

let html = fs.readFileSync(path.join(staticDir, "index.html"), "utf-8");
html = html.replace(/\/static\/(styles\.css|offline-engine\.js|app\.js)(\?v=[^"']+)?/g, "./$1");
html = html.replace(
  '<script src="./offline-engine.js"></script>',
  '<script src="./catalog-bundle.js"></script>\n  <script src="./offline-engine.js"></script>'
);
fs.writeFileSync(path.join(distWebDir, "index.html"), html, "utf-8");

console.log(`Prepared dist-web (${catalogObj.items.length} catalog items) at ${distWebDir}`);
