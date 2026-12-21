import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
RECON_DIR = ROOT_DIR / "RECON_AI"
CHAT_DIR = ROOT_DIR / "chat room"


def main() -> int:
    port = os.getenv("PORT", "8000")
    recon_port = os.getenv("RECON_PORT", "8001")

    recon_env = os.environ.copy()
    recon_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(recon_port),
    ]
    print(f"[RENDER] Starting RECON AI on 127.0.0.1:{recon_port}...")
    recon_proc = subprocess.Popen(recon_cmd, cwd=str(RECON_DIR), env=recon_env)

    chat_env = os.environ.copy()
    chat_env.setdefault("RECON_AI_ENABLED", "true")
    chat_env.setdefault("RECON_AI_URL", f"http://127.0.0.1:{recon_port}")

    chat_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        str(port),
        "--proxy-headers",
        "--forwarded-allow-ips=*",
    ]
    print(f"[RENDER] Starting NetPulse Group Chat on 0.0.0.0:{port}...")
    chat_proc = subprocess.Popen(chat_cmd, cwd=str(CHAT_DIR), env=chat_env)

    def _shutdown(*_):
        for proc in (chat_proc, recon_proc):
            if proc.poll() is None:
                proc.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    while True:
        rc = chat_proc.poll()
        if rc is not None:
            if recon_proc.poll() is None:
                recon_proc.terminate()
            return rc
        time.sleep(1.0)


if __name__ == "__main__":
    raise SystemExit(main())
