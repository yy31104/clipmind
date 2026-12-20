import tempfile
import unittest
from pathlib import Path

from scripts.check_macos_bundle import check_names, check_tool

LICENSE = "GNU Lesser General Public\nLicense, version 2.1 of the License"
FLAGS = ("--disable-gpl --disable-nonfree --disable-version3 --disable-libx264 "
         "--disable-libx265 --disable-static --enable-shared")


class MacBundleTests(unittest.TestCase):
    def test_reads_wrapped_license_and_requires_explicit_lgpl_flags(self):
        check_tool(LICENSE, FLAGS)
        with self.assertRaises(ValueError):
            check_tool(LICENSE.replace("Lesser ", ""), FLAGS)
        for flag in FLAGS.split():
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                check_tool(LICENSE, FLAGS.replace(flag, ""))
        for flag in ("gpl", "nonfree", "libx264", "libx265", "version3"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                check_tool(LICENSE, FLAGS + " --enable-" + flag)

    def test_rejects_transitive_encoders_even_outside_the_tools_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deps = root / "Frameworks" / "cv2" / ".dylibs"
            deps.mkdir(parents=True)
            (deps / "libavcodec.63.dylib").touch()
            check_names(root)
            for name in ("libx264.164.dylib", "libx265.215.dylib"):
                library = deps / name
                library.touch()
                with self.assertRaisesRegex(ValueError, "codec library"):
                    check_names(root)
                library.unlink()
