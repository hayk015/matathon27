import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx

BASE_DIR = Path(__file__).resolve().parent
TOOLS_DIR = BASE_DIR / "tools"
CLOUDFLARED_EXE = TOOLS_DIR / "cloudflared.exe"
CLOUDFLARED_DOWNLOAD_URL = (
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
)
TUNNEL_URL_FILE = BASE_DIR / ".tunnel_url"
TUNNEL_STATUS_FILE = BASE_DIR / ".tunnel_status"

sys.path.insert(0, str(BASE_DIR))
from backend.app.config import settings
from backend.app.qr_service import detect_lan_ip, qr_service


def write_tunnel_state(url: str, status: str) -> None:
    try:
        if url:
            TUNNEL_URL_FILE.write_text(url, encoding="utf-8")
        elif TUNNEL_URL_FILE.exists():
            TUNNEL_URL_FILE.unlink()
        TUNNEL_STATUS_FILE.write_text(status, encoding="utf-8")
    except Exception:
        pass


def find_or_download_cloudflared() -> str | None:
    if CLOUDFLARED_EXE.is_file() and CLOUDFLARED_EXE.stat().st_size > 1_000_000:
        return str(CLOUDFLARED_EXE)

    system_cf = shutil.which("cloudflared")
    if system_cf:
        return system_cf

    print("[TUNNEL] cloudflared not found. Downloading Windows binary...")
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = CLOUDFLARED_EXE.with_suffix(".tmp")
    try:
        with httpx.stream("GET", CLOUDFLARED_DOWNLOAD_URL, follow_redirects=True, timeout=60.0) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length", 0))
            downloaded = 0
            with open(tmp_path, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=65536):
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        pct = int((downloaded / total) * 100)
                        print(f"\r[TUNNEL] Downloading cloudflared.exe: {pct}%", end="", flush=True)
        print()
        tmp_path.replace(CLOUDFLARED_EXE)
        print(f"[TUNNEL] Saved cloudflared to {CLOUDFLARED_EXE}")
        return str(CLOUDFLARED_EXE)
    except Exception as exc:
        print(f"\n[WARNING] Failed to download cloudflared automatically: {exc}")
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        return None


def wait_for_local_server(port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/api/health"
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=1.5)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


def validate_public_url(public_url: str, timeout: float = 18.0) -> bool:
    deadline = time.time() + timeout
    health_url = f"{public_url}/api/health"
    while time.time() < deadline:
        try:
            r = httpx.get(health_url, timeout=3.0)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(1.2)
    return False


def start_tunnel_and_capture(cf_bin: str, port: int):
    write_tunnel_state("", "starting")
    cmd = [cf_bin, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    found_url: list[str] = []
    pattern = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")

    def _reader():
        assert proc.stdout is not None
        for line in proc.stdout:
            if not found_url:
                m = pattern.search(line)
                if m:
                    found_url.append(m.group(0))

    t = threading.Thread(target=_reader, daemon=True)
    t.start()

    deadline = time.time() + 25.0
    while time.time() < deadline:
        if found_url:
            break
        if proc.poll() is not None:
            break
        time.sleep(0.3)

    if not found_url:
        write_tunnel_state("", "offline")
        return proc, "", False

    pub_url = found_url[0].rstrip("/")
    print(f"[TUNNEL] Captured URL: {pub_url}")
    print("[TUNNEL] Validating public HTTPS reachability...")
    ok = validate_public_url(pub_url)
    if ok:
        write_tunnel_state(pub_url, "verified")
        qr_service.set_public_url(pub_url)
    else:
        write_tunnel_state("", "offline")
        pub_url = ""
    return proc, pub_url, ok


def print_dashboard(port: int, lan_ip: str, pub_url: str, tunnel_ok: bool) -> None:
    localhost_url = f"http://127.0.0.1:{port}"
    lan_url = f"http://{lan_ip}:{port}"
    share_url = pub_url if tunnel_ok and pub_url else lan_url

    print("\n" + "=" * 64)
    print(f"  {settings.APP_NAME} - CONNECTION DASHBOARD")
    print("=" * 64)
    print(f"  Server Status    : RUNNING (Port {port})")
    print(f"  Localhost URL    : {localhost_url}")
    print(f"  LAN Wi-Fi URL    : {lan_url}")
    if tunnel_ok and pub_url:
        print(f"  Public HTTPS URL : {pub_url}")
        print("  Tunnel Status    : CONNECTED & VERIFIED (Remote / Mobile Data Ready)")
    else:
        print("  Public HTTPS URL : Not available")
        print("  Tunnel Status    : OFFLINE (Localhost & LAN mode active)")
    print(f"  Admin Dashboard  : {localhost_url}/admin")
    print("  Note             : Quick Tunnel URLs are temporary and change on restart.")
    print("-" * 64)
    print(f"  QR Code for: {share_url}")
    print("-" * 64)
    try:
        print(qr_service.generate_ascii_qr(share_url))
    except Exception:
        pass
    print("=" * 64)
    print("  Keep this window open. Press Ctrl+C or run Stop.bat to exit.\n")


def main() -> int:
    port = settings.PORT
    lan_ip = detect_lan_ip()
    write_tunnel_state("", "offline")

    print("[SERVER] Starting FastAPI + WebSocket server...")
    server_cmd = [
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
        "--ws-ping-interval",
        "20",
        "--ws-ping-timeout",
        "20",
        "--log-level",
        "warning",
    ]
    server_proc = subprocess.Popen(server_cmd, cwd=str(BASE_DIR))

    if not wait_for_local_server(port):
        print("[ERROR] FastAPI server failed to start.")
        server_proc.terminate()
        return 1

    tunnel_proc = None
    pub_url = ""
    tunnel_ok = False

    cf_bin = find_or_download_cloudflared()
    if cf_bin:
        tunnel_proc, pub_url, tunnel_ok = start_tunnel_and_capture(cf_bin, port)
        if not tunnel_ok:
            print("[WARNING] Public tunnel could not be verified. Continuing in LAN/Localhost mode.")

    print_dashboard(port, lan_ip, pub_url, tunnel_ok)

    # Open browser to Join Page and Admin Dashboard
    try:
        webbrowser.open(f"http://127.0.0.1:{port}")
        webbrowser.open(f"http://127.0.0.1:{port}/admin")
    except Exception:
        pass

    def _shutdown(*_):
        print("\n[SHUTDOWN] Stopping NetPulse server and tunnel...")
        write_tunnel_state("", "offline")
        if tunnel_proc and tunnel_proc.poll() is None:
            tunnel_proc.terminate()
        if server_proc.poll() is None:
            server_proc.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        while server_proc.poll() is None:
            time.sleep(1.0)
    except KeyboardInterrupt:
        _shutdown()

    return server_proc.returncode or 0


if __name__ == "__main__":
    raise SystemExit(main())
