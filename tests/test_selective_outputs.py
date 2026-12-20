import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clipmind import evidence, outputs, pipeline, server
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

    async def test_quick_frames_keep_every_distinct_slide_when_they_fit(self):
        store = JobStore(self.root)
        frames = []
        for i in range(65):
            image = self.root / f"{i}.jpg"
            image.write_bytes(b"image")
            frames.append(Frame(14 * i, i, image))
        item = Media(self.root / "source.mp4", {"duration": 960, "title": "Lecture"})
        with (patch.object(pipeline, "fetch", return_value=item),
              patch.object(pipeline.media, "sample_frames", return_value=frames) as sample,
              patch.object(pipeline.media, "extract_audio", side_effect=AssertionError),
              patch.object(pipeline.visual_states, "annotate", side_effect=AssertionError)):
            await pipeline.process("file", self.root, store.pools, lambda *args: None,
                                   providers=store.providers, options={"outputs": ["frames"]})
        sample.assert_awaited_once()
        self.assertAlmostEqual(sample.await_args.kwargs["fps"], 0.25)
        pack = evidence.load_complete_pack(self.root)
        self.assertEqual(pack["counts"]["preview_visual_states"], 65)
        self.assertEqual(pack["counts"]["canonical_visual_states"], 65)
        self.assertEqual(pack["configuration"]["preview_algorithm"], outputs.QUICK_ALGORITHM)
        self.assertEqual(pack["completeness"]["ocr"], "skipped")
        self.assertEqual(len(list((self.root / "visual_states").rglob("*.jpg"))), 65)

    def test_quick_budget_scales_and_caps_dense_video(self):
        for seconds, cap in [(0, 24), (90, 24), (240, 24), (241, 25), (960, 96),
                             (3600, 360), (36000, 720)]:
            self.assertEqual(outputs.quick_frame_limit(seconds), cap)
        for seconds in (60, 960, 3600, 36000):
            rate = outputs.quick_sample_fps(seconds, 2)
            self.assertLessEqual(rate, 0.5)
            self.assertLessEqual(seconds * rate, 1440)
            self.assertLessEqual(outputs.quick_sample_fps(seconds, 0.05), 0.05)
        self.assertGreater(outputs.quick_sample_fps(3600, 2) * 3600, 240)
        for bad_duration in (float("nan"), float("inf"), -1):
            self.assertEqual(outputs.quick_frame_limit(bad_duration), 24)
            self.assertEqual(outputs.quick_sample_fps(bad_duration, 2), 0.5)
        dense = [Frame(i, i, self.root / f"{i}.jpg") for i in range(901)]
        with self.assertRaises(ValueError):
            outputs.compact_frames(dense, 1)
        for cap in (24, 96, 720):
            kept = outputs.compact_frames(dense, cap)
            times = [frame.timestamp for frame in kept]
            self.assertEqual(len(kept), cap)
            self.assertEqual(times, sorted(set(times)))
            self.assertEqual((times[0], times[-1]), (0, 900))
            self.assertEqual(outputs.compact_frames(dense[:cap], cap), dense[:cap])

    async def test_old_24_frame_pack_remains_readable_but_is_not_reused(self):
        store = JobStore(self.root)
        url = "https://youtu.be/dZ8P7zevuGw"
        for wanted in (["frames"], ["speech", "frames"]):
            with patch.object(server, "store", store), patch.object(store, "_schedule"):
                batch = await server.submit(server.SubmitBody(text=url, outputs=wanted))
            job = store.jobs[batch["jobs"][0]["id"]]
            job.status = "done"
            folder = make_complete_pack(self.root / "cached", name=job.id)
            store.workdir = lambda name: self.root / "cached" / name
            manifest = folder / "manifest.json"
            pack = json.loads(manifest.read_text())
            pack["configuration"].update(outputs=wanted, preview_algorithm="compact-24")
            manifest.write_text(json.dumps(pack))
            self.assertEqual(evidence.load_complete_pack(folder)["status"], "complete")
            self.assertIsNone(store.reusable(url, outputs=wanted))
            pack["configuration"]["preview_algorithm"] = outputs.QUICK_ALGORITHM
            manifest.write_text(json.dumps(pack))
            self.assertIs(store.reusable(url, outputs=wanted), job)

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
