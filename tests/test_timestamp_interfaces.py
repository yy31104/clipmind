from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from shutil import copytree
from unittest.mock import patch
from urllib.parse import urlencode
from zipfile import ZipFile

from clipmind import evidence, server
from clipmind.asr import Segment, Transcript
from clipmind.evidence import EvidencePackError
from clipmind.fetch import fetch
from clipmind.jobs import JobStore
from clipmind.sdk import PackLibrary
from clipmind.storage import JobStorage
from tests.pack_fixture import make_complete_pack, write_json


SPEECH_QUERY = "vector retrieval pipeline"
SCREEN_QUERY = "cache::set(64)"
ABSENT_QUERY = "the red moon forecast"
FIRST_SPEECH = "The vector retrieval pipeline starts here."
SECOND_SPEECH = "Keep the vector retrieval pipeline warm."
SCREEN_TEXT = "Threshold cache::set(64) == ready"

FIRST_HIT = {
    "kind": "transcript", "ref": "transcript-00001", "timestamp": 1.25, "text": FIRST_SPEECH,
}
SECOND_HIT = {
    "kind": "transcript", "ref": "transcript-00001", "timestamp": 7.5, "text": SECOND_SPEECH,
}
SCREEN_HIT = {
    "kind": "ocr", "ref": "visual-00001", "timestamp": 2.0, "text": SCREEN_TEXT,
}


class TimestampSearchInterfacesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.fixture = self.temp / "fixture"
        first = self.make_recording(self.fixture, "recording-a", FIRST_SPEECH, 1.25, 4.0)
        self.make_recording(self.fixture, "recording-b", SECOND_SPEECH, 7.5, 8.0)
        write_json(first / "ocr.jsonl", {
            "id": "ocr-00001", "visual_state_ref": "visual-00001",
            "timestamp": 2.0, "text": SCREEN_TEXT, "lines": [SCREEN_TEXT],
        })

    def make_recording(
        self, root: Path, pack_id: str, text: str, start: float, end: float,
        *, status: str = "done",
    ) -> Path:
        pack = make_complete_pack(root, name=pack_id, source_id=pack_id, title=pack_id)
        JobStorage(root).save(pack_id, {
            "id": pack_id, "status": status, "stage": status, "title": pack_id,
            "url": f"https://youtu.be/{pack_id}", "created_at": 1.0,
        })
        write_json(pack / "transcript.jsonl", {
            "id": "transcript-00001", "start": start, "end": end, "text": text,
        })
        return pack

    def run_module(
        self, root: Path, name: str, *args: str, request: dict | None = None,
    ) -> dict | list:
        completed = subprocess.run(
            [sys.executable, "-m", name, *args],
            input=json.dumps(request) + "\n" if request is not None else "",
            capture_output=True, text=True, timeout=15,
            env={**os.environ, "CLIPMIND_OUT": str(root), "PYTHON_DOTENV_DISABLED": "1"},
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return json.loads(completed.stdout)

    async def mcp_call(self, root: Path, tool: str, **arguments) -> dict:
        response = await asyncio.to_thread(self.run_module, root, "clipmind.mcp", request={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": f"clipmind.{tool}", "arguments": arguments},
        })
        self.assertEqual((response["jsonrpc"], response["id"]), ("2.0", 1))
        result = response["result"]
        self.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])
        return result

    async def http_get(self, root: Path, path: str, **params) -> tuple[int, bytes]:
        # Exercise the FastAPI router over ASGI without a socket or extra client dependency.
        messages = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
            "http_version": "1.1", "method": "GET", "scheme": "http",
            "path": path, "query_string": urlencode(params).encode("ascii"), "headers": [],
        }
        with patch.object(server, "store", JobStore(root)):
            try:
                await server.app(scope, receive, send)
            except Exception:
                # Starlette re-raises unhandled exceptions after sending the 500.
                if not messages or messages[0]["status"] != 500:
                    raise
        return messages[0]["status"], b"".join(message["body"] for message in messages[1:])

    async def global_search(self, interface: str, root: Path, query: str) -> list:
        if interface == "SDK":
            return PackLibrary(root).search(query)
        if interface == "CLI":
            return await asyncio.to_thread(
                self.run_module, root, "clipmind.cli", "search", "--json", query,
            )
        if interface == "MCP":
            result = await self.mcp_call(root, "search_evidence", query=query)
            self.assertFalse(result.get("isError"), result)
            payload = result["structuredContent"]
        else:
            status, body = await self.http_get(root, "/api/search", q=query)
            self.assertEqual(status, 200, body)
            payload = json.loads(body)
        self.assertEqual(payload["query"], query)
        return payload["results"]

    async def test_global_results_agree_for_speech_ocr_and_absent_text(self) -> None:
        cancelled = self.make_recording(
            self.fixture, "cancelled", FIRST_SPEECH, 5.0, 6.0, status="interrupted",
        )
        (cancelled / "manifest.json").unlink()
        corrupt = self.make_recording(self.fixture, "corrupt", FIRST_SPEECH, 5.0, 6.0)
        (corrupt / "ocr.jsonl").write_text('{"text":', encoding="utf-8")
        self.make_recording(self.temp / "other-library", "elsewhere", FIRST_SPEECH, 5.0, 6.0)

        cases = {
            SPEECH_QUERY: [("recording-a", [FIRST_HIT]), ("recording-b", [SECOND_HIT])],
            SCREEN_QUERY: [("recording-a", [SCREEN_HIT])],
            ABSENT_QUERY: [],
        }
        reference = {}
        for interface in ("SDK", "CLI", "HTTP", "MCP"):
            # Give each entry point its own initially empty SQLite index.
            root = copytree(self.fixture, self.temp / interface)
            for query, expected in cases.items():
                with self.subTest(interface=interface, query=query):
                    results = await self.global_search(interface, root, query)
                    self.assertCountEqual([(row["job_id"], row["hits"]) for row in results], expected)
                    self.assertEqual(results, reference.setdefault(query, results))

    async def test_all_interfaces_select_the_same_later_ocr_jump(self) -> None:
        path = self.fixture / "recording-a" / "ocr.jsonl"
        path.write_text("".join(json.dumps({
            "id": f"ocr-{i}", "visual_state_ref": f"visual-{i}",
            "text": "count = 3" if i < 6 else "count = 7", "timestamp": t,
        }) + "\n" for i, t in enumerate([1, 2, 3, 4, 5, 6, 12])), encoding="utf-8")
        for interface in ("SDK", "CLI", "HTTP", "MCP"):
            with self.subTest(interface=interface):
                result, = await self.global_search(interface, self.fixture, "count =")
                self.assertEqual(result["job_id"], "recording-a")
                self.assertEqual(result["hits"], [
                    dict(kind="ocr", ref="visual-0", timestamp=1, text="count = 3"),
                    dict(kind="ocr", ref="visual-6", timestamp=12, text="count = 7"),
                ])

    async def test_scoped_results_agree_and_ocr_timestamp_resolves_frame(self) -> None:
        root = self.fixture
        cases = (
            ("recording-a", SPEECH_QUERY, [FIRST_HIT]),
            ("recording-b", SPEECH_QUERY, [SECOND_HIT]),
            ("recording-a", SCREEN_QUERY, [{**SCREEN_HIT, "ref": "ocr-00001"}]),
            ("recording-b", SCREEN_QUERY, []),
            ("recording-a", ABSENT_QUERY, []),
        )
        for pack_id, query, hits in cases:
            with self.subTest(pack_id=pack_id, query=query):
                self.assertEqual(PackLibrary(root).get(pack_id).search(query), hits)
                expected = {"pack_id": pack_id, "query": query, "hits": hits}
                status, body = await self.http_get(root, f"/api/packs/{pack_id}/search", q=query)
                self.assertEqual(status, 200, body)
                self.assertEqual(json.loads(body), expected)
                result = await self.mcp_call(root, "search_evidence", query=query, pack_id=pack_id)
                self.assertFalse(result.get("isError"), result)
                self.assertEqual(result["structuredContent"], expected)

        pack = PackLibrary(root).get("recording-a")
        timestamp = pack.search(SCREEN_QUERY)[0]["timestamp"]
        frame_path, frame = pack.frame(timestamp=timestamp)
        self.assertEqual((frame["id"], frame["start"]), ("visual-00001", 2.0))
        status, body = await self.http_get(root, "/api/packs/recording-a/frame", timestamp=timestamp)
        self.assertEqual(status, 200)
        self.assertEqual(body, frame_path.read_bytes())
        result = await self.mcp_call(root, "get_frame", pack_id=pack.id, timestamp=timestamp)
        self.assertEqual(result["structuredContent"]["visual_state"], frame)
        self.assertEqual(base64.b64decode(result["content"][1]["data"]), body)

    async def test_scoped_search_refuses_incomplete_and_out_of_library_packs(self) -> None:
        root = self.fixture
        interrupted = self.make_recording(
            root, "interrupted", FIRST_SPEECH, 5.0, 6.0, status="interrupted",
        )
        (interrupted / "manifest.json").unlink()
        other_root = self.temp / "other-library"
        self.make_recording(other_root, "elsewhere", FIRST_SPEECH, 5.0, 6.0)
        self.assertTrue(PackLibrary(other_root).get("elsewhere").search(SPEECH_QUERY))

        for pack_id in ("interrupted", "elsewhere"):
            with self.subTest(pack_id=pack_id):
                with self.assertRaises(EvidencePackError):
                    PackLibrary(root).get(pack_id).search(SPEECH_QUERY)
                status, body = await self.http_get(
                    root, f"/api/packs/{pack_id}/search", q=SPEECH_QUERY,
                )
                self.assertEqual(status, 404, body)
                self.assertNotIn(str(self.temp).encode(), body)
                result = await self.mcp_call(
                    root, "search_evidence", query=SPEECH_QUERY, pack_id=pack_id,
                )
                self.assertTrue(result["isError"])
                self.assertNotIn(str(self.temp), result["structuredContent"]["error"])

    async def test_corrupt_pack_returns_a_sanitized_scoped_search_error(self) -> None:
        root = self.fixture
        (root / "recording-a" / "ocr.jsonl").write_text('{"text":', encoding="utf-8")
        with self.assertRaisesRegex(EvidencePackError, "missing or invalid ocr.jsonl"):
            PackLibrary(root).get("recording-a").search(SPEECH_QUERY)
        result = await self.mcp_call(
            root, "search_evidence", query=SPEECH_QUERY, pack_id="recording-a",
        )
        self.assertTrue(result["isError"])
        self.assertNotIn(str(self.temp), result["structuredContent"]["error"])

        status, body = await self.http_get(root, "/api/packs/recording-a/search", q=SPEECH_QUERY)
        self.assertIn(status, range(400, 500), (status, body))
        self.assertIn("detail", json.loads(body))
        self.assertNotIn(str(self.temp).encode(), body)

    async def test_global_search_drops_a_previously_indexed_incomplete_pack(self) -> None:
        for interface in ("SDK", "HTTP"):
            with self.subTest(interface=interface):
                root = copytree(self.fixture, self.temp / interface)
                before = await self.global_search(interface, root, SPEECH_QUERY)
                self.assertCountEqual([row["job_id"] for row in before], ["recording-a", "recording-b"])

                (root / "recording-a" / "manifest.json").unlink()
                after = await self.global_search(interface, root, SPEECH_QUERY)
                self.assertEqual([(row["job_id"], row["hits"]) for row in after], [
                    ("recording-b", [SECOND_HIT]),
                ])

    async def test_export_removes_local_retry_paths_and_preserves_search_evidence(self) -> None:
        local_input = self.temp / "mock-private-source-dir" / "sample.mp4"
        local_input.parent.mkdir()
        local_input.write_bytes(b"local media fixture")
        root = self.temp / "export-library"
        pack = root / "local-recording"
        for folder in ("all", "preview"):
            (pack / "visual_states" / folder).mkdir(parents=True)
        with patch("clipmind.fetch._probe_local", return_value={"duration": 10.0}):
            item = await fetch(str(local_input), pack)
        evidence.write_pack(
            pack, item, Transcript([Segment(1.25, 4.0, FIRST_SPEECH)]),
            [], [], [], candidate_frame_count=0,
        )
        JobStorage(root).save(pack.name, {
            "id": pack.name, "title": item.title, "status": "done",
            "url": str(local_input), "options": {"local_source_path": str(local_input)},
            "result": {"url": local_input.as_uri()},
        })

        status, body = await self.http_get(root, f"/api/jobs/{pack.name}/evidence.zip")
        self.assertEqual(status, 200)
        with ZipFile(BytesIO(body)) as archive:
            for name in archive.namelist():
                with self.subTest(artifact=name):
                    self.assertTrue(name.startswith(f"{pack.name}/"), name)
                    self.assertNotIn(local_input.parent.name.encode(), archive.read(name))
            exported_job = json.loads(archive.read(f"{pack.name}/job.json"))["job"]
            self.assertEqual(exported_job["url"], "local:///sample.mp4")
            self.assertEqual(exported_job["result"]["url"], "local:///sample.mp4")
            self.assertEqual(exported_job["options"], {})
            transcript = json.loads(archive.read(f"{pack.name}/transcript.jsonl"))
            self.assertEqual((transcript["start"], transcript["text"]), (1.25, FIRST_SPEECH))
