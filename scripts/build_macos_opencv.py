"""Build the locked OpenCV release for image processing without a second FFmpeg."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
# The macOS wheel can import libx264 and libx265 through its video I/O backend.
# ClipMind decodes with a separate executable. OpenCV only needs image operations.
OPTIONS = """
-DBUILD_LIST=core,imgproc,imgcodecs,calib3d,features2d,flann,objdetect,video,python3
-DWITH_ADE=OFF -DWITH_KLEIDICV=OFF
-DWITH_FFMPEG=OFF -DWITH_AVFOUNDATION=OFF -DWITH_GSTREAMER=OFF -DWITH_IPP=OFF
-DWITH_OPENEXR=OFF -DWITH_OPENJPEG=OFF -DWITH_JASPER=OFF -DWITH_TIFF=OFF
-DWITH_WEBP=OFF -DWITH_AVIF=OFF -DWITH_OPENCL=OFF -DWITH_ITT=OFF
-DBUILD_JPEG=ON -DBUILD_PNG=ON -DWITH_LAPACK=OFF -DBUILD_opencv_videoio=OFF
"""


def build(dest: Path):
    locked = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in locked["package"] if p["name"] == "opencv-python-headless")
    sdist = package["sdist"]
    dest.mkdir(parents=True, exist_ok=False)
    archive = dest / sdist["url"].split("/")[-1]
    if path := os.environ.get("CLIPMIND_OPENCV_ARCHIVE"):
        shutil.copyfile(path, archive)
    else:
        subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                        "--retry", "2", sdist["url"], "-o", archive], check=True)
    with archive.open("rb") as f:
        if "sha256:" + hashlib.file_digest(f, "sha256").hexdigest() != sdist["hash"]:
            raise ValueError("OpenCV source differs from uv.lock")
    env = dict(os.environ, ENABLE_HEADLESS="1", ENABLE_CONTRIB="0",
               CMAKE_BUILD_PARALLEL_LEVEL=os.environ.get("CLIPMIND_BUILD_JOBS", "6"),
               CMAKE_ARGS=" ".join(OPTIONS.split()))
    # The locked sdist still uses scikit-build's legacy CMaker API.
    constraints = dest / "build-constraints.txt"
    constraints.write_text("scikit-build==0.18.1\ncmake==3.31.6\nwheel==0.45.1\n")
    subprocess.run(["uv", "build", "--python", sys.executable, "--wheel", "--out-dir",
                    dest, "--build-constraints", constraints, archive], check=True, env=env)
    wheel, = dest.glob("opencv_python_headless-*.whl")
    subprocess.run(["uv", "pip", "install", "--no-deps", "--python", sys.executable, wheel],
                   check=True)
    subprocess.run([sys.executable, "-c",
                    "import cv2; print(cv2.__version__); "
                    "assert not hasattr(cv2, 'VideoCapture'); "
                    "assert not cv2.CascadeClassifier(cv2.data.haarcascades + "
                    "'haarcascade_frontalface_default.xml').empty()"], check=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
