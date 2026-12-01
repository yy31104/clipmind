import asyncio
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from clipmind import ocr, server
from clipmind.config import Settings
from clipmind.jobs import JobStore
from clipmind.providers import TranscriptProvider, default_providers
from tests.test_result_reading import APP, HARNESS


FAKE_MODULE = """\
import os
from pathlib import Path
import time

root = Path(__file__).parent
with (root / "imports").open("a") as log:
    print(__name__, os.getpid(), file=log)
if (root / "fail").exists():
    raise ImportError("controlled provider import failure")
deadline = time.monotonic() + 8
while not (root / "release").exists():
    if time.monotonic() > deadline:
        raise RuntimeError("test did not release the provider")
    time.sleep(0.01)
"""


async def get(path):
    messages = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        messages.append(message)

    await server.app(
        {"type": "http", "method": "GET", "scheme": "http", "path": path,
         "query_string": b"", "headers": [], "http_version": "1.1"},
        receive, send,
    )
    if messages[0]["status"] != 200:
        raise AssertionError(messages)
    return json.loads(messages[-1]["body"])


class ASRHealthTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in ("mlx_whisper", "faster_whisper"):
            (self.root / f"{module}.py").write_text(FAKE_MODULE, encoding="utf-8")
        self.enterContext(patch.dict(os.environ, {"PYTHONPATH": str(self.root)}))
        exiting = threading.Event()
        self.enterContext(patch.object(ocr, "_worker_exiting", exiting))
        self.enterContext(patch.multiple(
            server, _worker_exiting=exiting, _ocr_health_started=True, _ocr_health_result=True,
        ))
        self.addCleanup(setattr, server, "_asr_health", server._asr_health)
        self.enterContext(patch.dict(sys.modules, {"mlx_whisper": None, "faster_whisper": None}))
        self.children = []
        self.popen = subprocess.Popen
        self.enterContext(patch.object(subprocess, "Popen", side_effect=self.spawn))
        self.addCleanup(self.reap)

    def spawn(self, *args, **kwargs):
        child = self.popen(*args, **kwargs)
        self.children.append(child)
        return child

    def reap(self):
        for child in self.children:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=2)

    def configure(self, provider="mlx", **mock_options):
        store = JobStore(self.root / "library", config=Settings(asr_provider=provider))
        self.enterContext(patch.object(server, "store", store))
        return self.enterContext(patch.object(type(store.providers.transcript), "available", **mock_options))

    def configure_custom(self, **mock_options):
        provider = Mock(spec=TranscriptProvider, available=Mock(**mock_options))
        provider.name = "custom-asr"
        config = Settings()
        providers = replace(default_providers(config), transcript=provider)
        store = JobStore(self.root / "library", config=config, providers=providers)
        self.enterContext(patch.object(server, "store", store))
        return provider.available

    async def imports(self):
        log = self.root / "imports"
        async with asyncio.timeout(3):
            while not log.exists() or not log.read_text().strip():
                await asyncio.sleep(.01)
        return [line.split() for line in log.read_text().splitlines()]

    async def settled(self):
        async with asyncio.timeout(3):
            while (status := await get("/api/health"))["asr_checking"]:
                await asyncio.sleep(.01)
        return status["asr"]

    async def test_slow_child_leaves_health_and_jobs_responsive_and_runs_once(self):
        def slow_parent_import():
            if parent.call_count == 1:
                time.sleep(1.2)
            return True

        parent = self.configure(side_effect=slow_parent_import)
        async with server.lifespan(server.app):
            async def timed_get(path):
                if path == "/api/jobs":
                    await asyncio.sleep(.02)
                response = await get(path)
                return time.monotonic() - started, response

            started = time.monotonic()
            health, second_health, jobs = await asyncio.gather(
                timed_get("/api/health"), timed_get("/api/health"), timed_get("/api/jobs"),
            )
            print(f"health={health[0]:.3f}s concurrent_health={second_health[0]:.3f}s "
                  f"jobs={jobs[0]:.3f}s", flush=True)
            self.assertLess(max(health[0], second_health[0], jobs[0]), 1)
            self.assertEqual(jobs[1]["jobs"], [])
            for _, status in (health, second_health):
                self.assertIs(status["asr"], False)
                self.assertIs(status["asr_checking"], True)
            imports = await self.imports()
            await asyncio.sleep(1.1)
            pending = await asyncio.gather(*(get("/api/health") for _ in range(8)))
            self.assertTrue(all(result["asr_checking"] for result in pending))
            (self.root / "release").touch()
            self.assertIs(await self.settled(), True)
            self.assertIs(await self.settled(), True)
            self.assertEqual(len(self.children), 1)
            child, = self.children
            self.assertEqual(child.args[0], sys.executable)
            self.assertEqual(imports, [["mlx_whisper", str(child.pid)]])
            self.assertEqual(await self.imports(), imports)
            self.assertIsNotNone(child.returncode)
            parent.assert_not_called()

    async def test_faster_whisper_import_error_settles_and_is_cached(self):
        parent = self.configure("faster-whisper", return_value=True)
        (self.root / "fail").touch()
        async with server.lifespan(server.app):
            status = await get("/api/health")
            self.assertEqual(status["asr_provider"], "faster-whisper")
            self.assertIs(await self.settled(), False)
            self.assertIs(await self.settled(), False)
            child, = self.children
            self.assertEqual(await self.imports(), [["faster_whisper", str(child.pid)]])
            self.assertNotEqual(child.returncode, 0)
            parent.assert_not_called()

    async def assert_safe_child_import(self, provider, module):
        parent = self.configure(provider, return_value=True)
        cwd = self.root / "working-directory"
        cwd.mkdir()
        (cwd / f"{module}.py").write_text('"""Synthetic working-directory module."""\n', encoding="utf-8")
        (self.root / "release").touch()
        imports = self.root / "imports"
        imports.touch()
        env = dict(os.environ)
        env.pop("PYTHONSAFEPATH", None)

        def spawn(*args, **kwargs):
            return self.spawn(*args, cwd=cwd, env=env, **kwargs)

        with patch.object(subprocess, "Popen", side_effect=spawn):
            async with server.lifespan(server.app):
                self.assertIs(await self.settled(), True)

        child, = self.children
        self.assertEqual(child.args[0], sys.executable)
        self.assertEqual(imports.read_text(encoding="utf-8").splitlines(), [f"{module} {child.pid}"])
        parent.assert_not_called()

    async def test_mlx_whisper_probe_ignores_child_working_directory(self):
        await self.assert_safe_child_import("mlx", "mlx_whisper")

    async def test_faster_whisper_probe_ignores_child_working_directory(self):
        await self.assert_safe_child_import("faster-whisper", "faster_whisper")

    async def test_timeout_marks_unavailable_and_reaps_the_real_child(self):
        self.configure(return_value=True)
        self.assertEqual(getattr(server, "_ASR_HEALTH_TIMEOUT", None), 300)
        with patch.object(server, "_ASR_HEALTH_TIMEOUT", .35):
            async with server.lifespan(server.app):
                self.assertIs((await get("/api/health"))["asr_checking"], True)
                await self.imports()
                self.assertIs(await self.settled(), False)
                child, = self.children
                async with asyncio.timeout(1):
                    while child.returncode is None:
                        await asyncio.sleep(.01)
                self.assertIs(await self.settled(), False)

    async def test_shutdown_reaps_an_import_in_progress(self):
        self.configure(return_value=True)
        async with server.lifespan(server.app):
            self.assertIs((await get("/api/health"))["asr_checking"], True)
            await self.imports()
            child, = self.children
            self.assertIsNone(child.poll())
            started = time.monotonic()
        self.assertLess(time.monotonic() - started, 2)
        self.assertIsNotNone(child.returncode)

    async def test_shutdown_owns_child_during_process_creation(self):
        self.configure(return_value=True)
        in_spawn = threading.Event()
        release_spawn = threading.Event()

        def spawning(*args, **kwargs):
            child = self.spawn(*args, **kwargs)
            in_spawn.set()
            release_spawn.wait(3)
            return child

        with (
            patch.object(subprocess, "Popen", side_effect=spawning),
            patch.object(server, "_ASR_HEALTH_TIMEOUT", .15),
        ):
            lifespan = server.lifespan(server.app)
            await lifespan.__aenter__()
            shutdown = None
            try:
                self.assertIs((await get("/api/health"))["asr_checking"], True)
                self.assertTrue(await asyncio.to_thread(in_spawn.wait, 2))
                await asyncio.sleep(.2)
                expired = await get("/api/health")
                self.assertIs(expired["asr_checking"], False)
                self.assertIs(expired["asr"], False)
                shutdown = asyncio.create_task(lifespan.__aexit__(None, None, None))
                await asyncio.sleep(.05)
                self.assertFalse(shutdown.done())
            finally:
                release_spawn.set()
                await asyncio.wait_for(shutdown or lifespan.__aexit__(None, None, None), 2)
        child, = self.children
        self.assertIsNotNone(child.returncode)

    async def test_frozen_probe_runs_once_in_a_background_thread(self):
        release = threading.Event()
        threads = []

        def available():
            threads.append(threading.current_thread())
            return release.wait(1.2)

        parent = self.configure(side_effect=available)
        with patch.object(sys, "frozen", True, create=True):
            async with server.lifespan(server.app):
                try:
                    started = time.monotonic()
                    first, second = await asyncio.gather(get("/api/health"), get("/api/health"))
                    self.assertLess(time.monotonic() - started, 1)
                    for response in first, second:
                        self.assertIs(response["asr_checking"], True)
                        self.assertIs(response["asr"], False)
                finally:
                    release.set()
                self.assertIs(await self.settled(), True)
                self.assertIs(await self.settled(), True)
        parent.assert_called_once_with()
        self.assertIsNot(threads[0], threading.current_thread())
        self.assertTrue(threads[0].daemon)
        self.assertEqual(self.children, [])

    async def test_frozen_timeout_and_shutdown_finish_while_import_is_still_running(self):
        release = threading.Event()
        finished = threading.Event()

        def available():
            release.wait(3)
            finished.set()
            return True

        self.configure(side_effect=available)
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(server, "_ASR_HEALTH_TIMEOUT", .15),
        ):
            try:
                async with server.lifespan(server.app):
                    self.assertIs((await get("/api/health"))["asr_checking"], True)
                    self.assertIs(await self.settled(), False)
                    started = time.monotonic()
                self.assertLess(time.monotonic() - started, .5)
                self.assertFalse(finished.is_set())
                self.assertEqual(self.children, [])
            finally:
                release.set()
                self.assertTrue(await asyncio.to_thread(finished.wait, 1))

    async def test_custom_probe_caches_availability_results(self):
        for expected, options in (
            (True, {"return_value": True}),
            (False, {"return_value": False}),
            (False, {"side_effect": RuntimeError("controlled provider error")}),
        ):
            with self.subTest(**options):
                available = self.configure_custom(**options)
                async with server.lifespan(server.app):
                    status = await get("/api/health")
                    self.assertEqual(status["asr_provider"], "custom-asr")
                    self.assertIs(await self.settled(), expected)
                    self.assertIs(await self.settled(), expected)
                available.assert_called_once_with()
                self.assertEqual(self.children, [])

    async def test_custom_probe_times_out_and_shutdown_skips_running_thread(self):
        release = threading.Event()
        entered = threading.Event()
        finished = threading.Event()
        threads = []

        def available():
            threads.append(threading.current_thread())
            entered.set()
            release.wait(3)
            finished.set()
            return True

        probe = self.configure_custom(side_effect=available)
        with patch.object(server, "_ASR_HEALTH_TIMEOUT", .15):
            try:
                async with server.lifespan(server.app):
                    status = await get("/api/health")
                    self.assertIs(status["asr_checking"], True)
                    self.assertIs(status["asr"], False)
                    self.assertTrue(await asyncio.to_thread(entered.wait, 1))
                    self.assertIs(await self.settled(), False)
                    self.assertIs(await self.settled(), False)
                    started = time.monotonic()
                self.assertLess(time.monotonic() - started, .5)
                self.assertFalse(finished.is_set())
            finally:
                release.set()
                if entered.is_set():
                    self.assertTrue(await asyncio.to_thread(finished.wait, 1))

        probe.assert_called_once_with()
        thread, = threads
        self.assertIsNot(thread, threading.current_thread())
        self.assertTrue(thread.daemon)
        self.assertEqual(self.children, [])


@unittest.skipUnless(shutil.which("node"), "Node required")
class ASRHealthUITests(unittest.TestCase):
    def test_settings_displays_status_and_polls_until_both_probes_finish(self):
        body = r"""
  const timers = [];
  context.setTimeout = (callback, delay) => timers.push({callback, delay});
  const states = [
    {asr: false, asr_checking: true, ocr: true, ocr_checking: false},
    {asr: true, asr_checking: false, ocr: false, ocr_checking: true},
    {asr: true, asr_checking: false, ocr: true, ocr_checking: false},
  ];
  context.fetch = async (url) => {
    assert.equal(url, '/api/health');
    return {ok: true, json: async () => states.shift()};
  };
  run("state.view = 'settings'; renderSettings()");
  const asrRow = () => element('settings-grid').innerHTML.split('</article>')
    .find(row => row.includes('Transcribe speech'));
  assert.match(asrRow(), /Checking…/);
  await run('refreshHealth()');
  for (const label of [/Checking…/, /Ready/]) {
    assert.match(asrRow(), label);
    assert.equal(timers.length, 1);
    const timer = timers.shift();
    assert.equal(timer.delay, 1000);
    await timer.callback();
  }
  assert.match(asrRow(), /Ready/);
  assert.equal(timers.length, 0);
  states.push({asr: false, asr_checking: false, ocr: true, ocr_checking: false});
  await run('refreshHealth()');
  assert.match(asrRow(), /Unavailable/);
  assert.equal(timers.length, 0);
"""
        result = subprocess.run(
            ["node", "-e", HARNESS.replace("BODY", body), str(APP)],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
