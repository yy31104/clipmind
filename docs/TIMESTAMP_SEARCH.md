# Finding a moment in an Evidence Pack

This experiment asks whether a literal search leads to the right evidence. It
runs entirely on generated packs. It uses no screen-selection recordings,
labels or predictions. Nothing here measures change-point precision, extraction
speed, human satisfaction or performance on an unseen real talk.

## Run locally

Use Python 3.12 with the project's test dependencies. From the repository root,
choose an empty directory outside the checkout for the generated files. For
example, set `work` to an absolute path and create it first.

```sh
export PYTHON_DOTENV_DISABLED=1 PYTHONDONTWRITEBYTECODE=1
export CLIPMIND_OUT="$work/demo"
python -m scripts.timestamp_fixture --split dev --out "$CLIPMIND_OUT"
python -m clipmind.cli search --json retry_limit
python -m clipmind.cli serve --host 127.0.0.1 --port 0
```

Open the loopback address printed by the server. In Library search for
`retry_limit`. The original search spent all five buttons on the early setting.
The candidate offers the initial setting and the change to 5 at 00:36. Select
the second result with Tab and Enter, inspect the card and press Escape.
Search for `drain the buffer` to try the spoken cue at 00:27. The jump opens
evidence at that time. The fixture has no recorded voice or external player.
Pass `--clips "$work/cards"` when building to render silent 2 fps MP4 files
with FFmpeg. They are optional and play no role in the score.

## Protocol

[The fixture](../eval/timestamp_search.json) fixes the two recording splits,
settings, cue times, expected text, literal queries and five-second tolerance.
The SHA-256 lock is checked by the scorer. All eight 64-second scripts are
original synthetic stress cases written with AI assistance. The script is the
source of truth. No human annotation or independent review took place.
Only development cases informed the change. The held split uses different
recordings by the same author with related patterns. It tests transfer between
scripts and cannot establish generalisation to real media.

For each split, generate packs once with the public pack writers. Pass the
same packs to both implementations. Keep the driver in the candidate checkout.
Set `base` to an absolute path to the unmodified checkout. Use separate new
report paths. Decide the change and lock it on development data before using
`held`.

```sh
split=dev
python -m scripts.timestamp_fixture --split "$split" --out "$work/$split"
PYTHONPATH="$base:$PWD" python -P -m scripts.benchmark_timestamp_search \
  --runtime "$base" --split "$split" --packs "$work/$split" --out "$work/$split-base.json"
PYTHONPATH="$PWD" python -P -m scripts.benchmark_timestamp_search \
  --runtime . --split "$split" --packs "$work/$split" --out "$work/$split-candidate.json"
```

- Each mode gets a fresh SQLite index. The speech and OCR ablations remove
  the other document kind before ranking. Combined uses the original index
  population and must match `PackLibrary.search` on every query. Title-only
  matches supply no jump. The fixture has no title-only targets.
- Keep the order returned to Library, including the five-hit cap per recording.
  Count one jump per recording and authored cue start. A burst of pictures
  sharing a card is one cue. Simultaneous speech and screen starts count once.
  Only the first button for an interval is scored. No target information
  enters ranking. A hit must match recording, evidence kind, expected snippet
  and literal source support within [start − 5 s, end + 5 s], inclusive.
- Top-1, top-3 and mean reciprocal rank use all positive query intents, including
  ones unavailable to a single modality. A missing target contributes zero
  reciprocal rank. Different intended recordings for a shared phrase are
  separate intents. Miss counts for screen-only text use both top three
  and any returned rank. A source-negative query with any timestamp is a
  false jump, including an OCR hallucination. The control queries with no
  indexed text are also broken out separately.
- Index timing measures `EvidenceIndex.search` including its connection.
  Cold is the first search of a separate populated index copy per query.
  Warm is 20 passes over a shared file. Report nearest-rank p95 and compact
  database bytes after VACUUM and WAL checkpoint. Separate combined SDK
  measurements include discovery and sync, with one empty-index lookup and
  three cached lookups per intent. OS caches remain enabled. These local
  timings are exploratory, with no service-level or speedup claim.
- The change keeps identical consecutive OCR matches within five seconds of
  the first displayed match in one slot. Punctuation, speech, pack scores and
  per-pack raw matches stay intact. Long runs can consume further slots.
  Different content can still have identical OCR. A full-pack search retains
  those individual rows. Reverting the patch restores the old selection
  without re-extraction or database migration.
- Run `python -m unittest tests.test_timestamp_search tests.test_timestamp_interfaces`.
  The browser check additionally needs Playwright and installed Chrome.
  Run `python scripts/check_search_ui.py --help` for the output directory
  option. Use disposable libraries only.
