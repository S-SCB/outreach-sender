// Copies the built Quill.js assets from node_modules (installed via
// `npm install`) into app/web/static/vendor/quill/, where the FastAPI app
// serves them as plain static files. Runs automatically via the
// "postinstall" script in package.json — re-run `npm install` after
// bumping the quill version in package.json to refresh these files.

const fs = require("fs");
const path = require("path");

const SRC_DIR = path.join(__dirname, "..", "node_modules", "quill", "dist");
const DEST_DIR = path.join(__dirname, "..", "app", "web", "static", "vendor", "quill");

const FILES = [
  ["quill.js", "quill.min.js"],
  ["quill.snow.css", "quill.snow.css"],
];

fs.mkdirSync(DEST_DIR, { recursive: true });

for (const [srcName, destName] of FILES) {
  const srcPath = path.join(SRC_DIR, srcName);
  const destPath = path.join(DEST_DIR, destName);
  fs.copyFileSync(srcPath, destPath);
  console.log(`Copied ${srcName} -> ${path.relative(process.cwd(), destPath)}`);
}
