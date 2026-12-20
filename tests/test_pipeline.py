import asyncio
import json
import tempfile
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from clipmind import pipeline, visual_states
from clipmind.asr import Segment, Transcript
from clipmind.config import Settings
from clipmind.fetch import FetchError, Media
from clipmind.media import Frame


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.workdir = Path(self.tempdir.name) / "job"
        self.source_path = self.workdir / "source.mp4"
        self.audio_path = self.workdir / "audio.wav"
        self.sample_path = self.workdir / "samples" / "s_00001.jpg"
        self.rendered_ocr_error: str | None = None

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def pools(self) -> pipeline.Pools:
        return pipeline.Pools(
            fetch=asyncio.Semaphore(2),
            asr=asyncio.Semaphore(2),
            ocr=asyncio.Semaphore(2),
        )

    async def fake_fetch(self, url, workdir, on_note=None, config=None) -> Media:
        workdir.mkdir(parents=True, exist_ok=True)
        self.source_path.write_bytes(b"source media")
        if on_note:
            on_note("fake fetch")
        return Media(
            video_path=self.source_path,
            info={
                "id": "video-id",
                "title": "Video title",
                "duration": 52,
                "webpage_url": url,
                "_clipmind_strategy": "fake",
            },
        )

    async def fake_extract_audio(self, video, dest) -> Path:
        dest.write_bytes(b"audio")
        return dest

    async def fake_sample_frames(
        self, video, dest_dir, *, fps=None, width=None
    ) -> list[Frame]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = dest_dir / "s_00001.jpg"
        path.write_bytes(b"high-resolution sample" if width else b"sample")
        return [Frame(index=0, timestamp=0.0, path=path)]

    def fake_dedupe(self, frames, *, threshold=None) -> list[Frame]:
        return frames

    async def fake_transcribe(self, audio) -> Transcript:
        return Transcript([Segment(0.0, 1.0, "spoken text")])

    async def fake_annotate(self, frames, semaphore, recognizer=None) -> str | None:
        frames[0].lines = ("screen text",)
        frames[0].text = "screen text"
        return None

    def copy_preview(self, chosen, dest_dir) -> list[Frame]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        for position, frame in enumerate(chosen):
            dest = dest_dir / f"preview-{position}.jpg"
            dest.write_bytes(frame.path.read_bytes())
            frame.path = dest
        return chosen

    def fake_write_all(
        self,
        dest,
        item,
        transcript,
        ocr_error=None,
        *,
        visual_states=None,
        visual_preview=None,
        build_groups=None,
        candidate_frame_count=None,
        evidence_manifest=None,
        stage_timings=None,
        preflight_result=None,
    ) -> dict:
        self.rendered_ocr_error = ocr_error
        return {
            "title": item.title,
            "duration": item.duration,
            "stage_timings": stage_timings,
        }

    def patched_pipeline(self, **overrides) -> ExitStack:
        replacements = {
            "fetch": self.fake_fetch,
            "extract_audio": self.fake_extract_audio,
            "sample_frames": self.fake_sample_frames,
            "dedupe": self.fake_dedupe,
            "transcribe": self.fake_transcribe,
            "annotate": self.fake_annotate,
            "materialize": visual_states.materialize_preview,
            # Orchestration fixtures contain fake JPEG bytes. Content detection
            # has real-image tests of its own; use the legacy scene view here.
            "select_content": lambda frames, spoken_intervals=(): visual_states.derive_preview(
                frames, spoken_intervals=spoken_intervals),
            "write_pack": pipeline.evidence.write_pack,
            "write_all": self.fake_write_all,
        }
        replacements.update(overrides)
        targets = {
            "fetch": (pipeline, "fetch"),
            "extract_audio": (pipeline.media, "extract_audio"),
            "sample_frames": (pipeline.media, "sample_frames"),
            "dedupe": (pipeline.media, "dedupe"),
            "annotate": (pipeline.visual_states, "annotate"),
            "materialize": (pipeline.visual_states, "materialize_preview"),
            "select_content": (pipeline.visual_content, "select_content_frames"),
            "write_pack": (pipeline.evidence, "write_pack"),
            "write_all": (pipeline.render, "write_all"),
        }
        stack = ExitStack()
        for name, replacement in replacements.items():
            if name == "transcribe":
                continue
            target, attribute = targets[name]
            stack.enter_context(patch.object(target, attribute, new=replacement))
        stack.enter_context(
            patch.object(
                pipeline,
                "default_providers",
                return_value=SimpleNamespace(
                    transcript=SimpleNamespace(
                        name="fake-transcript",
                        available=lambda: True,
                        transcribe=replacements["transcribe"],
                    ),
                    text=SimpleNamespace(
                        name="fake-ocr",
                        available=lambda: True,
                        read_text=lambda path: [],
                    ),
                ),
            )
        )
        stack.enter_context(
            patch.object(
                pipeline,
                "settings",
                Settings(
                    keep_source_video=False,
                    evidence_width=1280,
                    sample_width=640,
                    sample_fps=2.0,
                    dedupe_threshold=6,
                ),
            )
        )
        return stack

    def report(self, stage, progress, note="") -> None:
        pass

    async def test_content_only_preview_does_not_force_a_context_screenshot(self) -> None:
        from PIL import Image

        async def photo_samples(video, dest_dir, **kwargs):
            dest_dir.mkdir(parents=True, exist_ok=True)
            path = dest_dir / "sample.jpg"
            Image.new("RGB", (160, 100), "#5b6d7a").save(path)
            return [Frame(0, 0.0, path)]

        with self.patched_pipeline(
            sample_frames=photo_samples,
            select_content=pipeline.visual_content.select_content_frames,
            write_all=pipeline.render.write_all,
        ):
            result = await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report)
        self.assertEqual(result["preview_frame_count"], 0)
        self.assertEqual(result["visual_preview"], [])
        self.assertEqual(result["canonical_visual_state_count"], 1)
        manifest = json.loads((self.workdir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["configuration"]["preview_algorithm"],
                         pipeline.visual_content.CONTENT_ALGORITHM)
        self.assertEqual(manifest["counts"]["scenes"], 1)
        timeline = [json.loads(line) for line in (self.workdir / "visual_timeline.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(timeline[0]["scene_id"], "scene-00001")
        self.assertEqual(timeline[0]["file"], "visual_states/all/00-00-00000.jpg")

    async def test_quick_dedupe_and_preview_leave_the_service_responsive(self) -> None:
        main_thread = threading.get_ident()
        calls = []

        def dedupe(frames, **kwargs):
            calls.append(("dedupe", threading.get_ident()))
            return frames

        def select(frames, **kwargs):
            calls.append(("preview", threading.get_ident()))
            return frames

        with self.patched_pipeline(dedupe=dedupe, select_content=select):
            for selection in (["frames"], ["ocr", "frames"]):
                await pipeline.process("file", self.workdir, self.pools(), lambda *args: None,
                                       options={"outputs": selection})
        self.assertEqual([name for name, _ in calls], ["dedupe", "dedupe", "preview"])
        self.assertNotIn(main_thread, [thread for _, thread in calls])

    async def test_cancel_during_frame_work_waits_before_removing_samples(self) -> None:
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        release = threading.Event()
        observations = []

        def dedupe(frames, **kwargs):
            loop.call_soon_threadsafe(started.set)
            if release.wait(timeout=3):
                observations.append(frames[0].path.exists())
            return frames

        with self.patched_pipeline(dedupe=dedupe):
            task = asyncio.create_task(pipeline.process(
                "file", self.workdir, self.pools(), lambda *args: None, options={"outputs": ["frames"]}
            ))
            try:
                await asyncio.wait_for(started.wait(), timeout=2)
                for _ in range(2):
                    task.cancel()
                    await asyncio.sleep(0)
                self.assertFalse(task.done())
            finally:
                release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(observations, [True])
        self.assertFalse(self.sample_path.exists())

    async def test_speech_and_vision_overlap_and_join_before_the_pack(self) -> None:
        speech_started = asyncio.Event()
        vision_started = asyncio.Event()
        release = asyncio.Event()
        pack_started = asyncio.Event()
        speech_done = False
        vision_done = False

        async def gated_transcribe(audio) -> Transcript:
            nonlocal speech_done
            speech_started.set()
            await release.wait()
            speech_done = True
            return Transcript([Segment(0.0, 1.0, "speech")])

        async def gated_annotate(frames, semaphore, recognizer=None) -> str | None:
            nonlocal vision_done
            vision_started.set()
            await release.wait()
            vision_done = True
            return None

        real_write_pack = pipeline.evidence.write_pack

        def checking_write_pack(*args, **kwargs):
            self.assertTrue(speech_done)
            self.assertTrue(vision_done)
            pack_started.set()
            return real_write_pack(*args, **kwargs)

        with self.patched_pipeline(
            transcribe=gated_transcribe,
            annotate=gated_annotate,
            write_pack=checking_write_pack,

        ):
            task = asyncio.create_task(
                pipeline.process("https://v.douyin.com/example", self.workdir, self.pools(), self.report)
            )
            await asyncio.wait_for(
                asyncio.gather(speech_started.wait(), vision_started.wait()),
                timeout=1,
            )
            self.assertFalse(pack_started.is_set())
            release.set()
            result = await task

        self.assertTrue(pack_started.is_set())

    async def test_ocr_failure_degrades_without_killing_job(self) -> None:
        async def failed_ocr(frames, semaphore, recognizer=None) -> str:
            return "OCR failed on 1/1 frames: injected failure"

        with self.patched_pipeline(annotate=failed_ocr):
            result = await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report
            )

        self.assertEqual(result["title"], "Video title")
        self.assertEqual(
            self.rendered_ocr_error,
            "OCR failed on 1/1 frames: injected failure",
        )
        self.assertFalse(self.source_path.exists())
        self.assertFalse(self.audio_path.exists())

    async def test_uploaded_filename_replaces_random_storage_provenance(self) -> None:
        with self.patched_pipeline():
            result = await pipeline.process(
                "/private/random-upload-id.mov",
                self.workdir,
                self.pools(),
                self.report,
                options={"uploaded_filename": "../My Recording.MOV"},
            )

        source = json.loads(
            (self.workdir / "source.json").read_text(encoding="utf-8")
        )
        self.assertEqual(result["title"], "My Recording")
        self.assertEqual(source["title"], "My Recording")
        self.assertEqual(source["url"], "local:///My%20Recording.MOV")
        self.assertNotIn("random-upload-id", json.dumps(source))
        self.assertFalse((self.workdir / "samples").exists())

    async def test_asr_failure_degrades_and_cleans_temporary_media(self) -> None:
        async def failed_asr(audio) -> Transcript:
            return Transcript([], error="injected ASR failure")

        with self.patched_pipeline(transcribe=failed_asr):
            result = await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report
            )

        self.assertEqual(result["title"], "Video title")
        self.assertFalse(self.source_path.exists())
        self.assertFalse(self.audio_path.exists())
        self.assertFalse((self.workdir / "samples").exists())

    async def test_explicit_provider_bundle_controls_the_pipeline(self) -> None:
        calls: list[Path | None] = []

        class TranscriptProvider:
            name = "test-transcript"

            def available(self):
                return True

            async def transcribe(self, audio):
                calls.append(audio)
                return Transcript([Segment(0.0, 1.0, "provider transcript")])

        providers = SimpleNamespace(
            transcript=TranscriptProvider(),
            text=SimpleNamespace(
                name="test-ocr",
                available=lambda: True,
                read_text=lambda path: ["provider OCR"],
            ),
        )

        with self.patched_pipeline():
            result = await pipeline.process(
                "https://v.douyin.com/example",
                self.workdir,
                self.pools(),
                self.report,
                providers=providers,
            )

        self.assertEqual(calls, [self.audio_path])
        self.assertEqual(result["title"], "Video title")

    async def test_a_successful_job_writes_no_pre_evidence_pack_outputs(self) -> None:
        """The legacy layer is gone; nothing may quietly start writing it again."""
        # The real renderer, not the fake: a fake cannot prove the writer
        # stopped emitting the legacy outputs.
        with self.patched_pipeline(write_all=pipeline.render.write_all):
            await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report
            )

        self.assertTrue(
            (self.workdir / "metadata.json").exists(),
            "the real compatibility writer did not run, so this proves nothing",
        )
        self.assertFalse((self.workdir / "note.md").exists())
        self.assertFalse((self.workdir / "keyframes").exists())
        # The canonical artifacts are still there.
        self.assertTrue((self.workdir / "manifest.json").exists())
        self.assertTrue((self.workdir / "evidence.md").exists())
        self.assertTrue(any((self.workdir / "visual_states" / "all").iterdir()))

    async def test_fatal_fetch_failure_raises_pipeline_error(self) -> None:
        async def failed_fetch(url, workdir, on_note=None, config=None):
            raise FetchError(
                "media_fetch_failed",
                "ClipMind could not retrieve this video.",
                "Copy a fresh share link and retry.",
            )

        with self.patched_pipeline(fetch=failed_fetch):
            with self.assertRaisesRegex(RuntimeError, "could not retrieve this video"):
                await pipeline.process(
                    "https://v.douyin.com/broken", self.workdir, self.pools(), self.report
                )

    async def test_success_removes_temporary_media(self) -> None:
        with self.patched_pipeline():
            await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report
            )

        self.assertFalse(self.source_path.exists())
        self.assertFalse(self.audio_path.exists())
        self.assertFalse((self.workdir / "samples").exists())

    async def test_over_budget_stops_before_every_expensive_stage(self) -> None:
        sample_calls = 0
        expensive_calls: list[str] = []

        async def low_cost_sample(video, dest_dir, *, fps=None, width=None):
            nonlocal sample_calls
            sample_calls += 1
            if sample_calls > 1:
                expensive_calls.append("high-resolution sampling")
                raise AssertionError("high-resolution sampling must not start")
            return await self.fake_sample_frames(
                video, dest_dir, fps=fps, width=width
            )

        async def must_not_extract_audio(video, dest):
            expensive_calls.append("audio")
            raise AssertionError("audio extraction must not start")

        configured = Settings(
            max_canonical_states=0,
            max_estimated_ocr_seconds=0,
            max_estimated_pack_mb=0,
        )
        with self.patched_pipeline(
            sample_frames=low_cost_sample,
            extract_audio=must_not_extract_audio,
        ):
            with self.assertRaises(pipeline.preflight.CostLimitExceeded) as raised:
                await pipeline.process(
                    "https://youtu.be/expensive",
                    self.workdir,
                    self.pools(),
                    self.report,
                    config=configured,
                )

        self.assertEqual(expensive_calls, [])
        self.assertEqual(sample_calls, 1)
        self.assertEqual(raised.exception.details["estimated_canonical_states"], 1)
        self.assertTrue((self.workdir / "preflight.json").exists())
        self.assertFalse((self.workdir / "manifest.json").exists())
        self.assertFalse((self.workdir / "samples").exists())
        self.assertFalse(self.source_path.exists())

    async def test_time_estimate_is_saved_and_reported_before_audio_or_analysis(self) -> None:
        events = []
        observed = {}

        async def inspect_audio(video, dest):
            self.assertTrue(any(stage == "preflight" for stage, _, _ in events))
            observed.update(json.loads((self.workdir / "preflight.json").read_text()))
            self.assertIsInstance(observed["estimated_analysis_seconds"], list)
            return await self.fake_extract_audio(video, dest)

        with self.patched_pipeline(extract_audio=inspect_audio, write_all=pipeline.render.write_all):
            await pipeline.process("https://example.org/video", self.workdir, self.pools(),
                                   lambda *event: events.append(event))
        preflight_event = next(note for stage, _, note in events if stage == "preflight")
        self.assertIn("Estimated analysis time:", preflight_event)
        self.assertIn("model downloads are extra", preflight_event)
        manifest = json.loads((self.workdir / "manifest.json").read_text())
        self.assertEqual(manifest["configuration"]["preflight"]["estimated_analysis_seconds"],
                         observed["estimated_analysis_seconds"])

    async def test_force_produces_a_complete_untruncated_pack(self) -> None:
        configured = Settings(
            max_canonical_states=0,
            max_estimated_ocr_seconds=0,
            max_estimated_pack_mb=0,
        )
        with self.patched_pipeline(write_all=pipeline.render.write_all):
            result = await pipeline.process(
                "https://youtu.be/expensive",
                self.workdir,
                self.pools(),
                self.report,
                config=configured,
                options={"force": True},
            )

        self.assertTrue(result["preflight"]["forced"])
        self.assertFalse(result["preflight"]["within_budget"])
        self.assertEqual(result["canonical_visual_state_count"], 1)
        manifest = json.loads(
            (self.workdir / "manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["status"], "complete")
        self.assertTrue(manifest["configuration"]["preflight"]["forced"])

    def test_cleanup_preserves_canonical_visual_states(self) -> None:
        canonical = self.workdir / "visual_states" / "all" / "state.jpg"
        canonical.parent.mkdir(parents=True)
        canonical.write_bytes(b"final evidence")
        source_metadata = self.workdir / "source.json"
        source_metadata.write_text('{"source_id":"stable"}', encoding="utf-8")
        self.source_path.write_bytes(b"source")
        self.audio_path.write_bytes(b"audio")
        self.sample_path.parent.mkdir(parents=True)
        self.sample_path.write_bytes(b"candidate")
        evidence_sample = self.workdir / "evidence_samples" / "s_00001.jpg"
        evidence_sample.parent.mkdir()
        evidence_sample.write_bytes(b"high-resolution candidate")

        pipeline.cleanup_temporary(self.workdir)

        self.assertTrue(canonical.exists())
        self.assertTrue(source_metadata.exists())
        self.assertFalse(self.source_path.exists())
        self.assertFalse(self.audio_path.exists())
        self.assertFalse(self.sample_path.parent.exists())
        self.assertFalse(evidence_sample.parent.exists())

    async def test_canonical_and_content_driven_preview_are_not_capped(self) -> None:
        async def many_samples(
            video, dest_dir, *, fps=None, width=None
        ) -> list[Frame]:
            dest_dir.mkdir(parents=True, exist_ok=True)
            frames = []
            for index in range(13):
                path = dest_dir / f"sample-{index}.jpg"
                prefix = b"high-" if width else b""
                content = b"opening-logo" if index == 0 else f"state-{index}".encode()
                path.write_bytes(prefix + content)
                frames.append(Frame(index=index, timestamp=index / 2, path=path))
            return frames

        def dedupe_without_opening(frames, *, threshold=None) -> list[Frame]:
            for frame in frames:
                frame.phash = 0 if frame.index % 2 == 0 else (1 << 64) - 1
            return frames[1:]

        async def annotate_all(frames, semaphore, recognizer=None) -> str | None:
            # Every state is a distinct code example, rather than context-only
            # footage. Useful screenshots have no fixed per-video count cap.
            self.assertEqual([frame.index for frame in frames], list(range(1, 13)))
            for frame in frames:
                frame.lines = (f"def strategy_{frame.index}(close, average):", "    return close > average")
                frame.text = "\n".join(frame.lines)
            return None

        real_write_all = pipeline.render.write_all
        with (
            self.patched_pipeline(
                sample_frames=many_samples,
                select_content=lambda frames, spoken_intervals=(): frames,
                dedupe=dedupe_without_opening,
                annotate=annotate_all,
                materialize=self.copy_preview,
                write_all=real_write_all,
            ),
        ):
            result = await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report
            )

        self.assertEqual(result["candidate_frame_count"], 13)
        self.assertEqual(result["canonical_visual_state_count"], 12)
        self.assertEqual(result["preview_frame_count"], 12)
        self.assertEqual(result["evidence_pack"]["schema"]["version"], "1.3.0")
        self.assertEqual(result["evidence_pack"]["manifest"], "manifest.json")
        self.assertEqual(result["dedupe_failure_count"], 0)
        self.assertEqual(len(result["visual_states"]), 12)
        self.assertEqual(len(result["visual_preview"]), 12)
        persisted = json.loads(
            (self.workdir / "metadata.json").read_text(encoding="utf-8")
        )
        self.assertEqual(persisted["visual_states"], result["visual_states"])
        self.assertEqual(
            [state["timestamp"] for state in result["visual_states"]],
            sorted(state["timestamp"] for state in result["visual_states"]),
        )
        canonical_files = sorted((self.workdir / "visual_states" / "all").glob("*.jpg"))
        self.assertEqual(len(canonical_files), 12)
        self.assertEqual(
            {path.read_bytes() for path in canonical_files},
            {f"high-state-{index}".encode() for index in range(1, 13)},
        )
        self.assertTrue(
            all((self.workdir / state["file"]).exists() for state in result["visual_states"])
        )
        evidence_preview = list(
            (self.workdir / "visual_states" / "preview").glob("*.jpg")
        )
        self.assertEqual(len(evidence_preview), 12)
        # The opening logo was dropped by dedupe, so no preview rule may
        # reintroduce it.
        self.assertNotIn(
            b"opening-logo", {path.read_bytes() for path in evidence_preview}
        )
        self.assertTrue(
            all((self.workdir / state["file"]).exists() for state in result["visual_preview"])
        )
        self.assertFalse((self.workdir / "samples").exists())
        self.assertFalse((self.workdir / "evidence_samples").exists())

    async def test_dedupe_failure_is_retained_and_serialized(self) -> None:
        async def two_samples(
            video, dest_dir, *, fps=None, width=None
        ) -> list[Frame]:
            dest_dir.mkdir(parents=True, exist_ok=True)
            frames = []
            for index in range(2):
                path = dest_dir / f"sample-{index}.jpg"
                prefix = "high-" if width else ""
                from PIL import Image
                Image.new("RGB", (32, 24), "white" if index else "black").save(path)
                frames.append(Frame(index=index, timestamp=float(index), path=path))
            return frames

        actual_dedupe = pipeline.media.dedupe

        def dedupe_with_explicit_threshold(frames, *, threshold=None) -> list[Frame]:
            return actual_dedupe(frames, threshold=0)

        async def annotate_all(frames, semaphore, recognizer=None) -> str | None:
            return None

        real_write_all = pipeline.render.write_all
        with (
            self.patched_pipeline(
                sample_frames=two_samples,
                dedupe=dedupe_with_explicit_threshold,
                annotate=annotate_all,
                materialize=self.copy_preview,
                write_all=real_write_all,
            ),
            patch.object(
                pipeline.media,
                "dhash",
                side_effect=[0, OSError("/Users/private/Cookies")],
            ),
        ):
            result = await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report
            )

        self.assertEqual(result["candidate_frame_count"], 2)
        self.assertEqual(result["canonical_visual_state_count"], 2)
        self.assertEqual(result["preview_frame_count"], 2)
        self.assertEqual(result["dedupe_failure_count"], 1)
        self.assertEqual(
            result["visual_states"][1]["dedupe_warning"],
            "OSError: perceptual hash failed; frame retained",
        )

    async def test_progressive_build_metadata_compacts_only_the_preview(self) -> None:
        async def build_samples(
            video, dest_dir, *, fps=None, width=None
        ) -> list[Frame]:
            dest_dir.mkdir(parents=True, exist_ok=True)
            frames = []
            for index in range(3):
                path = dest_dir / f"sample-{index}.jpg"
                prefix = "high-" if width else ""
                path.write_bytes(f"{prefix}state-{index}".encode())
                frames.append(Frame(index=index, timestamp=float(index), path=path))
            return frames

        async def annotate_build(frames, semaphore, recognizer=None) -> str | None:
            texts = ("Python", "Python FastAPI", "Python FastAPI PostgreSQL")
            for frame, text in zip(frames, texts):
                frame.text = text
                frame.lines = (text,)
            return None

        with self.patched_pipeline(
            sample_frames=build_samples,
            annotate=annotate_build,
            materialize=self.copy_preview,
            write_all=pipeline.render.write_all,
        ):
            result = await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report
            )

        self.assertEqual(result["canonical_visual_state_count"], 3)
        self.assertEqual(result["preview_frame_count"], 1)
        self.assertEqual(len(result["visual_states"]), 3)
        self.assertEqual(len(result["visual_preview"]), 1)
        self.assertEqual(result["visual_preview"][0]["text"], "Python FastAPI PostgreSQL")
        self.assertEqual(result["build_groups"][0]["id"], "build-00001")
        self.assertEqual(len(result["build_groups"][0]["members"]), 3)
        self.assertEqual(
            [state["build_position"] for state in result["visual_states"]],
            [0, 1, 2],
        )


    async def test_compatibility_write_failure_keeps_the_complete_view_record(self) -> None:
        def failed_write(*args, **kwargs):
            raise RuntimeError("injected compatibility write failure")

        with self.patched_pipeline(write_all=failed_write):
            result = await pipeline.process(
                "https://v.douyin.com/example", self.workdir, self.pools(), self.report
            )

        self.assertIn(
            "injected compatibility write failure", result["compatibility_error"]
        )
        self.assertEqual(
            result["visual_preview"][0]["canonical_file"],
            "visual_states/all/00-00-00000.jpg",
        )
        self.assertEqual(len(result["visual_states"]), 1)
        self.assertIn("build_groups", result)
        self.assertTrue((self.workdir / "manifest.json").exists())
        self.assertFalse(self.source_path.exists())
        self.assertFalse(self.audio_path.exists())
        self.assertFalse((self.workdir / "samples").exists())

    async def test_cleanup_failure_does_not_hide_pipeline_failure(self) -> None:
        def failed_evidence(*args, **kwargs):
            raise RuntimeError("original pipeline failure")

        with (
            self.patched_pipeline(),
            patch.object(
                pipeline.evidence,
                "write_pack",
                side_effect=failed_evidence,
            ),
            patch.object(
                pipeline,
                "cleanup_temporary",
                side_effect=RuntimeError("cleanup also failed"),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "original pipeline failure"):
                await pipeline.process(
                    "https://v.douyin.com/example", self.workdir, self.pools(), self.report
                )


if __name__ == "__main__":
    unittest.main()
