from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import build_offline_demo as demo


class StaticDemoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_lightweight_build_is_local_reproducible_and_flat(self):
        folder = self.root / "web"
        first = self.root / "demo.zip"
        with patch.object(demo.subprocess, "run", side_effect=AssertionError):
            digest = demo.build(first, site_dir=folder)
            self.assertEqual(digest, demo.build(self.root / "again.zip"))
        with zipfile.ZipFile(first) as archive:
            self.assertEqual(set(archive.namelist()), set(demo.PAGES) | {
                "START_HERE.txt", "LICENSE", demo.STILL,
            })
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (folder / name).read_bytes())
            self.assertNotIn(b"../docs/", archive.read("index.html"))
            self.assertNotIn(b"../docs/", archive.read("reader.js"))
            self.assertLess(archive.read("index.html").index(b'id="demo"'),
                            archive.read("index.html").index(b'id="lesson"'))

    def test_never_packages_an_unrelated_local_video(self):
        recording = self.root / "family.mp4"
        recording.write_bytes(b"personal recording")
        with patch.object(demo.subprocess, "run", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "Xous"):
                demo.build(self.root / "demo.zip", source=recording)
        self.assertFalse((self.root / "demo.zip").exists())

    def test_does_not_mix_private_files_into_a_public_site(self):
        private = self.root / ".env"
        private.write_text("test data")
        with self.assertRaisesRegex(ValueError, "empty directory"):
            demo.build(self.root / "demo.zip", site_dir=self.root)
        self.assertEqual(list(self.root.iterdir()), [private])
