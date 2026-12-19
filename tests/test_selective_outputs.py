import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clipmind import evidence, pipeline, server
from clipmind.asr import Segment, Transcript
from clipmind.fetch import Media
from clipmind.index import EvidenceIndex
from clipmind.jobs import JobStore
from clipmind.media import Frame
from tests.pack_fixture import make_complete_pack


class OutputTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "job.json").write_text("{}", encoding="utf-8")
        self.item = Media(self.root / "source.mp4", {"duration": 120, "title": "Sample"})

    async def test_speech_skips_all_image_work(self):
        store = JobStore(self.root)
        with (patch.object(pipeline, "fetch", return_value=self.item) as fetch,
              patch.object(pipeline.media, "sample_frames", side_effect=AssertionError),
              patch.object(pipeline.media, "extract_audio", return_value=self.root / "x.wav"),
              patch.object(type(store.providers.transcript), "transcribe",
                           return_value=Transcript([Segment(0, 1, "hello")])),
              patch.object(pipeline.visual_states, "annotate", side_effect=AssertionError)):
            await pipeline.process("file", self.root, store.pools, lambda *args: None,
                                   providers=store.providers, options={"outputs": ["speech"]})
        pack = evidence.load_complete_pack(self.root)
        self.assertEqual(fetch.await_args.kwargs["config"].fetch_format, "ba/b")
        self.assertEqual(pack["counts"]["transcript_segments"], 1)
        self.assertEqual(pack["completeness"]["visual_states"], "skipped")
        self.assertFalse(list(self.root.rglob("*.jpg")))

    async def test_missing_audio_is_distinct_from_skipping_speech(self):
        store = JobStore(self.root)
        with (patch.object(pipeline, "fetch", return_value=self.item),
              patch.object(pipeline.media, "extract_audio", return_value=None)):
            await pipeline.process("file", self.root, store.pools, lambda *args: None,
                                   providers=store.providers, options={"outputs": ["speech"]})
        pack = evidence.load_complete_pack(self.root)
        self.assertEqual(pack["completeness"]["transcript"], "unavailable")
        self.assertEqual(pack["diagnostics"]["asr_error"], "no audio track")

    async def test_keyframes_bounded_without_asr_or_ocr(self):
        store = JobStore(self.root)
        frames = []
        for i in range(80):
            p = self.root / f"{i}.jpg"
            p.write_bytes(b"image")
            frames.append(Frame(i, i, p))
        with (patch.object(pipeline, "fetch", return_value=self.item),
              patch.object(pipeline.media, "sample_frames", return_value=frames) as sample,
              patch.object(pipeline.media, "extract_audio", side_effect=AssertionError),
              patch.object(pipeline.visual_states, "annotate", side_effect=AssertionError)):
            await pipeline.process("file", self.root, store.pools, lambda *args: None,
                                   providers=store.providers, options={"outputs": ["frames"]})
        sample.assert_awaited_once()
        pack = evidence.load_complete_pack(self.root)
        self.assertEqual(pack["counts"]["canonical_visual_states"], 24)
        self.assertEqual(pack["counts"]["preview_visual_states"], 24)
        self.assertEqual(pack["completeness"]["ocr"], "skipped")
        self.assertEqual(pack["completeness"]["transcript"], "skipped")
        self.assertEqual(pack["configuration"]["preflight"]["estimated_ocr_seconds"], 0)

    async def test_mixed_batch_and_reuse(self):
        store = JobStore(self.root)
        url = "https://youtu.be/dZ8P7zevuGw"
        with patch.object(server, "store", store), patch.object(store, "_schedule"):
            batch = server.SubmitBody(text=url + "\nhttps://www.douyin.com/video/1234567891234567890\n"
                                      "https://vimeo.com/98765\n" + url, outputs=["speech"])
            jobs = (await server.submit(batch))["jobs"]
            self.assertEqual(len(jobs), 3)
            self.assertEqual((await server.submit(batch))["skipped"], 3)
            again = await server.submit(server.SubmitBody(text=url, outputs=["frames"]))
            self.assertEqual(len(again["jobs"]), 1)
            job = store.jobs[jobs[0]["id"]]
            job.status = "done"
            make_complete_pack(self.root / "cached", name=job.id)
            store.workdir = lambda name: self.root / "cached" / name
            self.assertIsNone(store.reusable(url))
            self.assertEqual((await server.submit(batch))["reused"], 1)
            self.assertEqual((await server.reprocess(job.id))["options"]["outputs"], ["speech"])

    def test_bad_selection_rejected(self):
        for outputs in [[], ["unknown"]]:
            with self.assertRaises(ValueError):
                server.SubmitBody(text="url", outputs=outputs)

    def test_warm_index_skips_parse_and_sees_repairs(self):
        pack = make_complete_pack(self.root)
        index = EvidenceIndex(self.root / "index.sqlite")
        self.assertTrue(index.sync(pack.name, pack))
        with patch("clipmind.index._jsonl", side_effect=AssertionError):
            self.assertFalse(index.sync(pack.name, pack))
        (pack / "ocr.jsonl").write_text(json.dumps({"text": "repaired"}), encoding="utf-8")
        self.assertTrue(index.sync(pack.name, pack))
