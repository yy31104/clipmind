"""Launch the official release without taking over the existing PyPI name."""
import os
import sys

WHEEL = (
    "https://github.com/yy31104/clipmind/releases/download/v1.6.2/"
    "clipmind-1.6.2-py3-none-any.whl"
    "#sha256=c051ac0b3f9b76be6b36a2ae9e1cffe30f4b5c3d7a6a3959adacfa5bf9d86116"
)


def main():
    args = [sys.executable, "-I", "-m", "uv", "tool", "run", "--isolated",
            "--python", "3.12", "--from", WHEEL, "clipmind", *sys.argv[1:]]
    os.execv(args[0], args)
