# Contributing to ClipMind

Start with [the first video tutorial](docs/FIRST_VIDEO.md) and [small contributions](ROADMAP.md#small-contributions). For a bug, include the OS, installation method, selected outputs, and exact error. Reproduce with generated media where possible. Keep private video, cookies, tokens, local paths and complete packs out of GitHub. [Report vulnerabilities privately](https://github.com/yy31104/clipmind/security/advisories/new).

## Make a small change

From the repository root, install FFmpeg, Python 3.12, Node and uv.

```sh
uv sync --frozen
uv pip install -r requirements-test.txt -r scripts/requirements-eval.txt
make test
make eval-synthetic
```

On Windows use `.venv\Scripts\python.exe -m unittest discover -s tests -v` and run the JavaScript checks with Node. The slide test needs OCR. See [development](docs/DEVELOPMENT.md) for platform setup.

For UI work install Chrome and run `python -m scripts.check_product_site --out build/site-checks` and `python -m scripts.check_batch_ui --out build/batch-checks` in the project environment. Both use local samples. Keep generated files out of commits.

Open one focused PR. Include the failing example, before and after results, the commands you ran, and a limitation. Keep legacy Evidence Packs readable. The default output must retain all deduplicated states. If you change search, use the development cases and record query misses. The original held results stay fixed.

## Add a browser export

A bundled extension registers a unique id, label, extension and formatter. An extension gets a query and rows with title, time, numeric seconds, kind, text and local id.
Add it in a local script loaded after `exports.js` and before `app.js`:

```js
ClipMindExports.register("plain", "Plain text", "txt", (query, rows) =>
  rows.map(row => [row.time, row.title, row.text].join(" ")).join("\\n")
)
```

The supported extensions are md, tsv, json and txt. Keep formatters pure, handle untrusted strings and test with tabs, newlines and non-Latin text. Browser extensions here are reviewed, bundled code with page privileges. No remote scripts or automatic plugin discovery. For independent integrations use the [SDK or MCP tools](docs/USAGE.md).
