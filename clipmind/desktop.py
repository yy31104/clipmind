"""Small desktop launcher for packaged builds and local installations."""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import webbrowser


def _prepare_dependency_path() -> None:
    """Make Homebrew tools visible when Finder supplies its minimal PATH."""
    current = os.environ.get("PATH", "")
    if sys.platform == "win32":
        entries = [
            os.path.dirname(sys.executable),
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Tesseract-OCR"),
            os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "WinGet", "Links"),
        ]
    elif sys.platform == "darwin":
        entries = ["/opt/homebrew/bin", "/usr/local/bin"]
        if getattr(sys, "frozen", False):
            entries.insert(0, os.path.join(sys._MEIPASS, "tools"))
    else:
        return
    entries.extend(item for item in current.split(os.pathsep) if item)
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(entries))


def prepare_progress_lock() -> None:
    """Keep the Mac server's MLX progress bars within this process."""
    if sys.platform != "darwin":
        return
    try:
        from tqdm import tqdm
    except ImportError:
        return
    # tqdm otherwise creates a multiprocessing semaphore even for hidden
    # progress bars. The server may exit by signal before Python finalizers.
    tqdm.set_lock(threading.RLock())


def _open_when_ready(host: str, port: int) -> None:
    for _ in range(120):
        try:
            with socket.create_connection((host, port), timeout=.25):
                webbrowser.open(f"http://{host}:{port}")
                return
        except OSError:
            time.sleep(.25)


def entrypoint(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if getattr(sys, "frozen", False):
        # A frozen executable cannot run Python's -m or a script path.
        if argv == ["--vision-worker"]:
            from .ocr_worker import main
            main()
            return
        if argv[:1] == ["--probe-worker"] and len(argv) >= 3:
            from .probe_worker import run
            print(json.dumps(run(int(argv[1]), int(argv[2]), argv[3:])), flush=True)
            return
        if argv[:1] == ["--download-worker"]:
            import yt_dlp
            yt_dlp.main(argv[1:])
            return

    parser = argparse.ArgumentParser(prog="clipmind-app")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8420)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    _prepare_dependency_path()
    prepare_progress_lock()

    if not args.no_browser:
        threading.Thread(target=_open_when_ready, args=(args.host, args.port), daemon=True).start()

    import uvicorn
    from .server import app

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    entrypoint()
