"""Temporary uploads have a single owner and leave the user's file alone."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from clipmind import acquisition, fetch, server
from clipmind.config import Settings
from clipmind.jobs import JobStore


class Body:
    async def stream(self):
        yield b"lecture"


class TemporaryUploadTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = JobStore(self.root / "library", config=Settings(keep_source_video=True))
        self.addAsyncCleanup(self.store.close)
        self.enterContext(patch.object(server, "store", self.store))
        self.original = self.root / "lecture.mov"
        self.original.write_bytes(b"lecture")

    async def test_processed_in_place_and_discarded_even_if_archive_retention_is_on(self):
        with patch.object(fetch, "_probe_local", return_value={"duration": 3}), \
                patch.object(fetch.shutil, "copy2", side_effect=AssertionError("second copy")), \
                patch("clipmind.pipeline.media.extract_audio", return_value=None):
            data = await server.upload(Body(), filename="../lecture.mov", outputs="speech", temporary=True)
            await asyncio.wait_for(asyncio.gather(*self.store._tasks), 2)
        job = self.store.jobs[data["id"]]
        self.assertEqual(job.status, "done")
        workdir = self.store.workdir(job.id)
        self.assertFalse(acquisition.workspace(workdir).exists())
        self.assertFalse((self.store.storage.root / ".uploads").exists())
        self.assertEqual(self.original.read_bytes(), b"lecture")
        source = json.loads((workdir / "source.json").read_bytes())
        self.assertEqual(source["url"], "local:///lecture.mov")
        self.assertEqual(source["acquisition_strategy"], "temporary upload")
        with self.assertRaises(HTTPException) as retry:
            await server.reprocess(job.id)
        self.assertEqual(retry.exception.status_code, 409)

    async def test_failed_probe_keeps_neither_a_second_copy_nor_the_upload(self):
        with patch.object(fetch, "_probe_local", side_effect=ValueError("broken media")):
            data = await server.upload(Body(), filename="lecture.mov", temporary=True)
            await asyncio.wait_for(asyncio.gather(*self.store._tasks), 2)
        self.assertEqual(self.store.jobs[data["id"]].status, "error")
        self.assertFalse(Path(data["url"]).exists())
        self.assertEqual(self.original.read_bytes(), b"lecture")

    async def test_disconnected_upload_does_not_leave_a_job_or_partial_bytes(self):
        class Broken:
            async def stream(inner):
                yield b"part"
                raise asyncio.CancelledError
        for temporary in (True, False):
            with self.assertRaises(asyncio.CancelledError):
                await server.upload(Broken(), filename="example.mp4", temporary=temporary)
            self.assertFalse(self.store.jobs)
            self.assertFalse(list(self.store.storage.root.rglob("*.mp4")))
            self.assertFalse(list(self.store.storage.root.rglob("job.json")))

    async def test_crash_recovery_does_not_try_to_decode_half_a_file(self):
        captured = {}
        class Interrupted:
            async def stream(inner):
                yield b"partial"
                records = self.store.storage.load()
                self.assertEqual(len(records), 1)
                captured.update(records[0])
                raise ConnectionError
        with self.assertRaises(ConnectionError):
            await server.upload(Interrupted(), filename="example.mp4", temporary=True)
        self.assertEqual(captured["status"], "running")
        # Restore the recorded crash state, without actually killing the service.
        path = Path(captured["url"])
        workdir = self.store.workdir(captured["id"])
        self.assertEqual(path.parent, acquisition.workspace(workdir))
        self.store.storage.save(captured["id"], captured)
        acquisition.open_workspace(workdir)
        path.write_bytes(b"part")
        restored = JobStore(self.store.storage.root)
        with patch.object(restored, "_schedule", side_effect=AssertionError):
            restored.start()
        self.assertFalse(path.exists())
        self.assertEqual(restored.jobs[captured["id"]].status, "interrupted")
        await restored.close()
