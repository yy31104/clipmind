"""Small durable search index derived entirely from complete Evidence Packs."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
import json
import sqlite3
from pathlib import Path

from .evidence import EvidencePackError, load_complete_pack


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


class EvidenceIndex:
    """SQLite is a rebuildable cache; Evidence Pack files remain canonical."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._database() as database:
            database.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS packs (
                    job_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    selection TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    source_id TEXT NOT NULL DEFAULT '',
                    updated_ns INTEGER NOT NULL DEFAULT 0,
                    source_url TEXT
                );
                CREATE TABLE IF NOT EXISTS documents (
                    job_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    ref TEXT,
                    timestamp REAL,
                    text TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES packs(job_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS documents_job_id ON documents(job_id);
                """
            )
            columns = {
                row["name"]
                for row in database.execute("PRAGMA table_info(packs)").fetchall()
            }
            migrated = False
            if "source_id" not in columns:
                database.execute(
                    "ALTER TABLE packs ADD COLUMN source_id TEXT NOT NULL DEFAULT ''"
                )
                migrated = True
            if "updated_ns" not in columns:
                database.execute(
                    "ALTER TABLE packs ADD COLUMN updated_ns INTEGER NOT NULL DEFAULT 0"
                )
                migrated = True
            if "selection" not in columns:
                database.execute("ALTER TABLE packs ADD COLUMN selection TEXT NOT NULL DEFAULT ''")
                migrated = True
            if migrated:
                # Existing rows must be re-read from their canonical source.json.
                database.execute("UPDATE packs SET fingerprint = ''")

    def _connect(self) -> sqlite3.Connection:
        database = sqlite3.connect(self.path, timeout=5)
        database.row_factory = sqlite3.Row
        database.execute("PRAGMA foreign_keys=ON")
        return database

    @contextmanager
    def _database(self) -> Iterator[sqlite3.Connection]:
        """Commit or roll back the operation, then always release its handle."""
        database = self._connect()
        try:
            with database:
                yield database
        finally:
            database.close()

    def remove(self, job_id: str) -> None:
        with self._database() as database:
            database.execute("DELETE FROM packs WHERE job_id = ?", (job_id,))

    def sync(self, job_id: str, workdir: Path) -> bool:
        """Index one complete pack. Returns False when no work was needed."""
        with self._database() as database:
            return self._sync_one(database, job_id, workdir)

    def sync_many(self, packs: Iterable[tuple[str, Path]]) -> set[str]:
        """Refresh a snapshot in one transaction. Ignore index rows outside that snapshot."""
        eligible = set()
        with self._database() as database:
            for job_id, workdir in packs:
                self._sync_one(database, job_id, workdir)
                eligible.add(job_id)
        return eligible

    @staticmethod
    def _sync_one(database: sqlite3.Connection, job_id: str, workdir: Path) -> bool:
        try:
            metadata = load_complete_pack(workdir)
            config = metadata.get("configuration")
            selection = json.dumps(config.get("outputs", []) if isinstance(config, dict) else [])
            manifest = workdir / "manifest.json"
            stat = manifest.stat()
            # Repairs can replace a JSONL without touching the manifest.
            stats = [stat, *((workdir / name).stat() for name in
                             ("source.json", "transcript.jsonl", "ocr.jsonl"))]
            fingerprint = "|".join(
                f"{s.st_ino}:{s.st_ctime_ns}:{s.st_mtime_ns}:{s.st_size}" for s in stats
            )
            current = database.execute(
                "SELECT fingerprint FROM packs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if current and current["fingerprint"] == fingerprint:
                return False
            source = _json(workdir / "source.json")
            transcript = _jsonl(workdir / "transcript.jsonl")
            ocr = _jsonl(workdir / "ocr.jsonl")
            if not isinstance(source, dict) or not isinstance(source.get("url"), (str, type(None))):
                raise EvidencePackError("Invalid search source")
            # A damaged pack must not abort the transaction for the rest of the library.
            for rows, key in ((transcript, "start"), (ocr, "timestamp")):
                if any(not isinstance(row, dict)
                       or not isinstance(row.get(key), (int, float, type(None)))
                       or not isinstance(row.get("id"), (str, type(None)))
                       or not isinstance(row.get("visual_state_ref"), (str, type(None)))
                       for row in rows):
                    raise EvidencePackError("Invalid search records")
        except (EvidencePackError, OSError, json.JSONDecodeError, UnicodeError, TypeError):
            # A previously complete pack can disappear or become unreadable.
            database.execute("DELETE FROM packs WHERE job_id = ?", (job_id,))
            return False
        database.execute("DELETE FROM packs WHERE job_id = ?", (job_id,))
        database.execute(
            "INSERT INTO packs(job_id, fingerprint, title, platform, source_id, "
            "updated_ns, source_url, selection) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                job_id,
                fingerprint,
                str(source.get("title") or job_id),
                str(source.get("platform") or "unknown"),
                str(source.get("source_id") or ""),
                stat.st_mtime_ns,
                source.get("url"),
                selection,
            ),
        )
        documents = [
            (
                job_id,
                "transcript",
                row.get("id"),
                row.get("start"),
                str(row.get("text") or ""),
            )
            for row in transcript
            if row.get("text")
        ] + [
            (
                job_id,
                "ocr",
                row.get("visual_state_ref") or row.get("id"),
                row.get("timestamp"),
                str(row.get("text") or ""),
            )
            for row in ocr
            if row.get("text")
        ]
        database.executemany(
            "INSERT INTO documents(job_id, kind, ref, timestamp, text) "
            "VALUES (?, ?, ?, ?, ?)",
            documents,
        )
        return True

    def search(
        self, query: str, *, limit: int = 20, eligible_ids: set[str] | None = None,
    ) -> list[dict]:
        needle = query.strip().casefold()
        if not needle:
            return []
        with self._database() as database:
            packs = database.execute(
                """
                SELECT job_id, title, platform, source_id, source_url, updated_ns, selection
                FROM packs
                ORDER BY updated_ns DESC, job_id DESC
                """
            ).fetchall()
            rows = database.execute(
                """
                SELECT d.job_id, d.kind, d.ref, d.timestamp, d.text,
                       p.title, p.platform, p.source_id, p.source_url,
                       p.updated_ns
                FROM documents d
                JOIN packs p ON p.job_id = d.job_id
                WHERE instr(lower(d.text), ?) > 0
                ORDER BY p.updated_ns DESC, d.timestamp
                """,
                (needle,),
            ).fetchall()

        newest: dict[tuple[str, str], sqlite3.Row] = {}
        for pack in packs:
            if eligible_ids is not None and pack["job_id"] not in eligible_ids:
                continue
            source_key = (
                f'{pack["platform"]}:{pack["source_id"]}'
                if pack["source_id"]
                else f'job:{pack["job_id"]}'
            )
            # Generic extractors can use a basename as an ID across unrelated sites.
            if pack["platform"] == "web":
                source_key = json.dumps([source_key, pack["source_url"] or pack["job_id"]])
            # A later frames-only run must not suppress a searchable transcript.
            newest.setdefault((source_key, pack["selection"]), pack)

        grouped: dict[tuple[str, str], dict] = {}
        selected_jobs: dict[str, tuple[str, str]] = {}
        for source_key, pack in newest.items():
            selected_jobs[pack["job_id"]] = source_key
            if needle not in pack["title"].casefold():
                continue
            grouped[source_key] = {
                "job_id": pack["job_id"],
                "title": pack["title"],
                "platform": pack["platform"],
                "source_url": pack["source_url"],
                "score": 5,
                "hits": [],
            }

        for row in rows:
            source_key = selected_jobs.get(row["job_id"])
            if source_key is None:
                continue
            result = grouped.setdefault(
                source_key,
                {
                    "job_id": row["job_id"],
                    "title": row["title"],
                    "platform": row["platform"],
                    "source_url": row["source_url"],
                    "score": 0,
                    "hits": [],
                },
            )
            occurrences = max(row["text"].casefold().count(needle), 1)
            result["score"] += occurrences
            hits = result["hits"]
            if len(hits) < 5:
                # Keep the first jump in a burst. Anchor to the displayed hit so
                # a long run cannot hide the same text indefinitely.
                if (hits and row["kind"] == hits[-1]["kind"] == "ocr"
                        and row["text"] == hits[-1]["text"]
                        and isinstance(row["timestamp"], (float, int))
                        and isinstance(hits[-1]["timestamp"], (float, int))
                        and 0 <= row["timestamp"] - hits[-1]["timestamp"] <= 5):
                    continue
                hits.append(
                    {
                        "kind": row["kind"],
                        "ref": row["ref"],
                        "timestamp": row["timestamp"],
                        "text": row["text"],
                    }
                )
        return sorted(
            grouped.values(),
            key=lambda item: (-item["score"], item["title"].casefold()),
        )[: max(1, min(limit, 100))]
