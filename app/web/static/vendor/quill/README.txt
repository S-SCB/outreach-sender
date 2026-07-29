quill.min.js and quill.snow.css in this directory are build artifacts —
do not edit or commit them directly (see .gitignore).

They're vendored from the "quill" npm package (see package.json) by
scripts/copy-quill-assets.js, which runs automatically as npm's
"postinstall" step. Run `npm install` from the project root to (re)generate
them; re-run it after bumping the quill version in package.json.

Referenced from compose.html/thread_new.html as
/static/vendor/quill/quill.min.js and /static/vendor/quill/quill.snow.css.
Still no bundler/build step for the app itself — this is a one-time asset
copy, not a frontend build pipeline.
