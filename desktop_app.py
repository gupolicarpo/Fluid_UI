from __future__ import annotations

import subprocess
import sys
import time
from urllib.request import urlopen

import webview

PORT = 8510
URL = f"http://127.0.0.1:{PORT}"


def wait_until_ready(url: str, timeout_s: int = 25) -> bool:
    start = time.time()
    while time.time() - start < timeout_s:
        try:
            with urlopen(url, timeout=1):
                return True
        except Exception:
            time.sleep(0.4)
    return False


def main() -> None:
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app.py",
            "--server.headless",
            "true",
            "--server.port",
            str(PORT),
        ]
    )

    try:
        if not wait_until_ready(URL):
            raise RuntimeError("Streamlit server did not start in time.")
        webview.create_window("Fluid OS", URL, width=1400, height=900)
        webview.start()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()