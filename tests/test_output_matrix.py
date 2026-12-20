"""Every selection should survive the actual pack readers and export formats."""
import asyncio
import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image

from clipmind import compact, evidence, fetch, pipeline, server
from clipmind.links import extract_sources
from clipmind.mcp import MCPServer
from clipmind.asr import Segment, Transcript
from clipmind.fetch import Media
from clipmind.jobs import Job, JobStore
from clipmind.media import Frame
from clipmind.outputs import ALL
from clipmind.sdk import EvidencePack, PackLibrary
from clipmind.index import EvidenceIndex
from tests.pack_fixture import make_complete_pack
from scripts.rebuild_preview import rebuild


class SelectionMatrixTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    async def build(self, outputs):
        pack = self.root / "-".join(outputs)
        pack.mkdir()
        (pack / "job.json").write_text(json.dumps({"job": {"id": pack.name}}))
        item = Media(pack / "source.mp4", {"duration": 8, "title": "Lecture", "id": "test"})

        async def sample(video, directory, **kwargs):
            directory.mkdir()
            image = directory / "slide.jpg"
            Image.new("RGB", (480, 320), color="white").save(image)
            return [Frame(0, 0, image)]

        async def annotate(frames, *args):
            frames[0].text = "Queue state"
            frames[0].lines = ("Queue state",)

        store = JobStore(pack)
        with (patch.object(pipeline, "fetch", return_value=item),
              patch.object(pipeline.media, "sample_frames", side_effect=sample) as samples,
              patch.object(pipeline.media, "refine_native_onsets"),
              patch.object(pipeline.media, "extract_audio", return_value=pack / "audio.wav") as audio,
              patch.object(type(store.providers.transcript), "transcribe",
                           return_value=Transcript([Segment(0, 1, "hello")])) as transcribe,
              patch.object(pipeline.visual_states, "annotate", side_effect=annotate) as ocr):
            result = await pipeline.process("file", pack, store.pools, lambda *args: None,
                                            providers=store.providers, options={"outputs": outputs})
        self.assertEqual(audio.await_count, int("speech" in outputs))
        self.assertEqual(transcribe.await_count, int("speech" in outputs))
        self.assertEqual(ocr.await_count, int("ocr" in outputs))
        self.assertEqual(samples.await_count, 2 if "ocr" in outputs else int("frames" in outputs))
        for frame in result["visual_preview"]:
            self.assertTrue((pack / frame["file"]).is_file())
        return EvidencePack.open(pack)

    async def test_partial_packs_require_their_selection_and_cannot_be_rebuilt_as_full(self):
        pack = await self.build(("frames",))
        self.assertEqual(pack.manifest["schema"]["version"], "1.4.0")
        before = {p: p.read_bytes() for p in pack.root.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(evidence.EvidencePackError, "selection"):
            rebuild(pack.root, refresh_ocr=True)
        self.assertEqual(before, {p: p.read_bytes() for p in pack.root.rglob("*") if p.is_file()})
        for selection in (None, [], ["ocr"], ["frames", "frames"], ["video"]):
            pack.manifest["configuration"]["outputs"] = selection
            (pack.root / "manifest.json").write_text(json.dumps(pack.manifest), encoding="utf-8")
            with self.assertRaises(evidence.EvidencePackError):
                EvidencePack.open(pack.root)

    async def test_all_seven_selections_and_three_archive_profiles(self):
        schema = json.loads((Path(__file__).parents[1] / "schemas/evidence-pack-v1.schema.json")
                            .read_text(encoding="utf-8"))["properties"]
        for size in range(1, len(ALL) + 1):
            for outputs in itertools.combinations(ALL, size):
                with self.subTest(outputs=outputs):
                    pack = await self.build(outputs)
                    quick = "frames" in outputs and "ocr" not in outputs
                    self.assertEqual(bool(pack.ocr), "ocr" in outputs)
                    self.assertEqual(bool(pack.transcript), "speech" in outputs)
                    for profile in ("full", "content", "text"):
                        path = (pack.export() if profile == "full" else
                                compact.export_compact_zip(pack.root, image_policy=profile))
                        with zipfile.ZipFile(path) as archive:
                            def read(name):
                                return archive.read(f"{pack.id}/{name}")
                            manifest = json.loads(read("manifest.json"))
                            version = "1.3.0" if outputs == ALL else "1.4.0"
                            self.assertEqual(manifest["schema"]["version"], version)
                            self.assertIn(version, schema["schema"]["properties"]["version"]["enum"])
                            self.assertIn(f"clipmind-evidence-pack@{version}", read("evidence.md").decode())
                            for kind, status in manifest["completeness"].items():
                                self.assertIn(status, schema["completeness"]["properties"][kind]["enum"])
                            if outputs != ALL:
                                self.assertEqual(manifest["configuration"]["outputs"], list(outputs))
                            rows = [json.loads(row) for row in read("visual_timeline.jsonl").splitlines()]
                            images = [p for p in archive.namelist() if p.endswith(".jpg")]
                            if profile == "text":
                                self.assertFalse(images)
                            elif quick:
                                self.assertEqual(len(images), 1)
                                self.assertIsNone(rows[0]["ocr_ref"])
                                self.assertEqual(rows[0]["file"], rows[0]["preview_file"])
                            if "ocr" not in outputs:
                                self.assertEqual(read("ocr.jsonl"), b"")
                                self.assertEqual(manifest["completeness"]["ocr"], "skipped")
                            if "speech" not in outputs:
                                self.assertEqual(manifest["completeness"]["transcript"], "skipped")
                            self.assertEqual(bool(read("transcript.jsonl")), "speech" in outputs)
                            for frame in rows:
                                self.assertTrue(read(frame["file"]))
                    self.assertEqual(evidence.load_complete_pack(pack.root), pack.manifest)

    async def test_unreported_direct_url_duration_comes_from_the_download(self):
        target = self.root / "source.mp4"
        item = Media(target, {"id": "clip"})
        with patch.object(fetch.shutil, "which", return_value="yt-dlp"), \
                patch.object(fetch._engine, "acquire", return_value=item), \
                patch.object(fetch, "_probe_local", return_value={"duration": 12.5}) as measure:
            url = "https://cdn.example/clip.mp4"
            self.assertEqual((await fetch.fetch(url, self.root)).duration, 12.5)
            item.info["duration"] = 20
            self.assertEqual((await fetch.fetch(url, self.root)).duration, 20)
        measure.assert_awaited_once_with(target)

    async def test_same_filename_on_two_origins_is_two_jobs_and_two_search_results(self):
        first, second = ("https://cdn.example:8080/lesson.mp4", "https://cdn.example:8081/lesson.mp4")
        store = JobStore(self.root)
        with patch.object(server, "store", store), patch.object(store, "_schedule"):
            created = await server.submit(server.SubmitBody(text=first + " " + second))
        self.assertEqual([j["url"] for j in created["jobs"]], [first, second])
        for number, url in enumerate([first, second, first]):
            pack = make_complete_pack(self.root, name=f"demo-{number}")
            source = pack / "source.json"
            info = json.loads(source.read_bytes())
            info.update(platform="web", source_id="lesson", url=url)
            source.write_text(json.dumps(info), encoding="utf-8")
        results = PackLibrary(self.root).search("retrieval")
        self.assertEqual(len(results), 2)
        self.assertEqual({row["source_url"] for row in results}, {first, second})

    async def test_invalid_port_cannot_partially_submit_a_batch(self):
        store = JobStore(self.root)
        with patch.object(server, "store", store), patch.object(store, "_schedule"):
            with self.assertRaises(server.HTTPException) as error:
                await server.submit(server.SubmitBody(
                    text="https://cdn.example/one.mp4 https://cdn.example:bad/two.mp4"
                ))
        self.assertEqual(error.exception.status_code, 400)
        self.assertFalse(store.jobs)

    def test_explicit_mixed_inputs_preserve_order_and_path_spaces(self):
        path = self.root / "my lesson.mp4"
        path.write_bytes(b"fixture")
        url = "https://example.test/lesson"
        self.assertEqual(extract_sources([url, str(path), url]), [url, str(path.resolve())])
        self.assertEqual(extract_sources("x" * 2048), [])

    def test_mcp_passes_only_valid_output_selections(self):
        service = MCPServer(self.root)
        request = {"source": "https://example.test/a.mp4", "outputs": ["frames"], "serial": True}
        with patch.object(service.client, "analyze_sync", return_value=[]) as run:
            service.call_tool("clipmind.extract_video", request)
            self.assertEqual(run.call_args.kwargs["outputs"], ["frames"])
            self.assertTrue(run.call_args.kwargs["serial"])
            invalid = service.call_tool("clipmind.extract_video", {**request, "outputs": []})
            self.assertTrue(invalid["isError"])
            run.assert_called_once()

    async def test_resync_cannot_lose_terminal_events(self):
        store = JobStore(self.root)
        pending = {"one", "two"}
        queue = asyncio.Queue()
        queue.put_nowait({"type": "resync"})
        for key in pending:
            store.jobs[key] = Job(id=key, title=key, url="", status="done")
        async with asyncio.timeout(1):
            async for event in store.pending_events(queue, pending):
                pending.remove(event["id"])
        self.assertFalse(pending)

    async def test_library_sync_uses_one_connection_and_detects_a_missing_pack(self):
        for i in range(10):
            make_complete_pack(self.root, name=f"lesson-{i}", source_id=f"v{i}")
        library = PackLibrary(self.root)
        original = EvidenceIndex._connect
        calls = []

        def track(index):
            calls.append(index)
            return original(index)

        with patch.object(EvidenceIndex, "_connect", track):
            self.assertEqual(len(library.search("vector")), 10)
            self.assertLessEqual(len(calls), 3)  # schema, refresh, query
        (self.root / "lesson-2" / "ocr.jsonl").unlink()
        self.assertEqual(len(library.search("vector")), 9)
        (self.root / "lesson-3" / "manifest.json").write_text("null")
        self.assertEqual(len(library.search("vector")), 8)
        (self.root / "lesson-4" / "ocr.jsonl").write_text('{"timestamp": {}, "text":"bad"}')
        self.assertEqual(len(library.search("vector")), 7)

    async def test_batch_can_serialize_work_without_changing_server_capacity(self):
        store = JobStore(self.root)
        started = []
        first_started = asyncio.Event()
        release = asyncio.Event()

        async def hold(url, *args, **kwargs):
            started.append(url)
            first_started.set()
            await release.wait()
            return {"title": url}

        with patch("clipmind.jobs.process", new=hold), patch.object(server, "store", store):
            try:
                reply = await server.submit(server.SubmitBody(
                    text="https://example.org/a.mp4\nhttps://example.org/b.mp4",
                    serial=True,
                ))
                await asyncio.wait_for(first_started.wait(), 2)
                await asyncio.sleep(.01)
                self.assertEqual(len(started), 1)
                self.assertEqual(len(reply["jobs"]), 2)
                self.assertTrue(all(j["options"]["serial"] for j in reply["jobs"]))
                release.set()
                await asyncio.wait_for(asyncio.gather(*store._tasks), 2)
                self.assertEqual(len(started), 2)
            finally:
                await store.close()

    async def test_missing_ocr_in_a_full_pack_still_rejected(self):
        pack = await self.build(ALL)
        (pack.root / "ocr.jsonl").write_text("")
        with self.assertRaises(evidence.EvidencePackError):
            compact.export_compact_zip(pack.root)

    async def test_summary_snapshot_and_events_keep_cover_without_all_ocr(self):
        store = JobStore(self.root)
        frames = [{"file": f"visual_states/all/{n}.jpg", "text": "PRIVATE" * 100} for n in range(200)]
        job = Job(id="view", title="Example", url="recording", status="done",
                  result={"title": "Example", "visual_states": frames, "visual_preview": []})
        store.jobs[job.id] = job
        with patch.object(server, "store", store):
            detail = await server.detail(job.id)
            self.assertEqual(detail["result"]["visual_states"], frames)
            self.assertEqual((await server.listing())["jobs"][0]["result"], job.result)
            snapshot = (await server.listing(summary=True))["jobs"][0]
            self.assertNotIn("PRIVATE", json.dumps(snapshot))
            self.assertEqual(snapshot["result"]["cover"], frames[100]["file"])
            self.assertEqual(snapshot["result"]["preview_frame_count"], 0)
            self.assertLess(len(json.dumps(snapshot)), 1200)
            small = store.subscribe(summary=True)
            regular = store.subscribe()
            store._publish(job)
            self.assertEqual((await asyncio.wait_for(small.get(), 1))["result"], snapshot["result"])
            self.assertEqual((await asyncio.wait_for(regular.get(), 1))["result"], job.result)
            store.unsubscribe(small)
            store.unsubscribe(regular)
