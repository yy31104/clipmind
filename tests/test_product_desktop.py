from __future__ import annotations

import sys
import unittest
from unittest.mock import Mock, patch

from clipmind import desktop, fetch, ocr


class DesktopWorkerTests(unittest.TestCase):
    def test_frozen_vision_entry_runs_worker_without_opening_browser(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch("clipmind.ocr_worker.main") as worker, patch("uvicorn.run") as run:
            command = ocr._vision_worker_command()
            self.assertEqual(command, [sys.executable, "--vision-worker"])
            desktop.entrypoint(command[1:])
            worker.assert_called_once_with()
            run.assert_not_called()

    def test_frozen_probe_keeps_both_limits(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch("clipmind.probe_worker.run", return_value={}) as run, patch("builtins.print"):
            command = fetch._probe_worker_command()
            self.assertEqual(command, [sys.executable, "--probe-worker"])
            desktop.entrypoint([*command[1:], "52", "3", "--ignore-config", "https://example.org"])
            run.assert_called_once_with(52, 3, ["--ignore-config", "https://example.org"])
            self.assertEqual(fetch._downloader_command(), [sys.executable, "--download-worker"])

    def test_mac_service_keeps_progress_lock_process_local(self):
        progress = Mock()
        with (patch.dict(sys.modules, {"tqdm": progress}),
              patch.object(sys, "platform", "darwin"), patch("uvicorn.run")):
            desktop.entrypoint(["--no-browser"])
        progress.tqdm.set_lock.assert_called_once()
        lock, = progress.tqdm.set_lock.call_args.args
        with lock:
            with lock:
                self.assertEqual(type(lock).__module__, "_thread")

    def test_unfrozen_uses_python_safe_path_and_standalone_downloader(self):
        self.assertEqual(ocr._vision_worker_command()[1:], ["-u", "-P", "-m", "clipmind.ocr_worker"])
        self.assertEqual(fetch._downloader_command(), ["yt-dlp"])
        self.assertTrue(fetch._probe_worker_command()[-1].endswith("probe_worker.py"))
