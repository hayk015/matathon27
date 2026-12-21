# NetPulse Group Chat

A real-time, high-connection multi-user group chat web application built with **React**, **FastAPI**, **WebSockets**, and **SQLite** (structured for PostgreSQL migration). Supports **Localhost**, **LAN Wi-Fi**, and **Remote WAN / Mobile Data** access via **automatic Cloudflare Quick Tunnel** (`https://*.trycloudflare.com` + `wss://`).

## Connection Modes

1. **Localhost**: `http://127.0.0.1:8000` (on the host computer)
2. **LAN Wi-Fi**: `http://<YOUR_LAN_IP>:8000` (devices on the same Wi-Fi/router)
3. **Remote / Mobile Data (WAN)**: Automatic `https://<random>.trycloudflare.com` public HTTPS + WSS URL via Cloudflare Quick Tunnel (no account, no port forwarding, no app install required).

> **Important Note on Quick Tunnel URLs:** Cloudflare Quick Tunnel URLs (`*.trycloudflare.com`) are temporary and generate a new public URL each time you restart the application. Do not treat a tunnel URL as authentication — admin access remains protected by PBKDF2-HMAC-SHA256 login and signed bearer tokens.

## Quick Start (Windows 10/11)

1. Double-click **`Start.bat`**.
   - Dynamically detects its own directory (works on any drive or folder).
   - Checks Python and creates `.venv` + installs `requirements.txt` if missing.
   - Builds `frontend/dist` if missing.
   - Automatically downloads `cloudflared.exe` into `tools\cloudflared.exe` if not already installed.
   - Starts the FastAPI + WebSocket server on port `8000` with proxy headers and 20s WebSocket keepalive pings.
   - Starts Cloudflare Quick Tunnel, captures the `https://*.trycloudflare.com` URL, validates public HTTPS reachability, generates the QR code, and displays the **Connection Dashboard** in a single terminal window.
   - If the tunnel fails to start (e.g., no internet), the app automatically falls back to **Localhost + LAN** mode.
2. Run **`Stop.bat`** (or press `Ctrl+C` in the launcher window) to stop both the server and tunnel cleanly.

## Features

- **Direct Web Join**: Enter display name + optional badge color and click **JOIN CHAT** (QR code is optional for easy mobile sharing).
- **WhatsApp Web-Style Light UI**: Online member sidebar, **Live Users (`N`)** slide-in drawer, chronological messages, date separators, typing indicators, emoji reactions, reply threads, edit/delete/pin, interactive polls, and image/file sharing with upload progress.
- **Administrator Dashboard (`/admin`)**: Real-time WebSocket count, registered/online users, messages/sec, actual bytes RX/TX, live traffic SVG chart, kick/mute/unkick/unmute, lock/unlock room, clear chat, group announcements, tunnel status, and auto-updating QR code.
- Default admin credentials in `.env`: `admin` / `admin123` (change `ADMIN_PASSWORD` in `.env` before public use).

## Testing Procedures & Observed Results

### 1. Local & 10-User Load Test (`tests/test_load_and_features.py`)
- **Clients tested**: 10 independent WebSocket clients
- **Successful connections**: 10 / 10 (0 failed)
- **Average delivery latency**: 15.17 ms (p95: 17.26 ms)
- **Verified**: Typing indicators, polls & reactions, file upload/download, admin auth & real metrics, reconnection without duplicating users, admin kick.

### 2. Live Remote Cloudflare Quick Tunnel Test (`tests/test_remote_tunnel.py`)
Run with:
```powershell
.\.venv\Scripts\python.exe tests\test_remote_tunnel.py
```
Observed results over live `https://societies-apparent-serious-julia.trycloudflare.com` (`wss://`):
- **Remote WSS Clients**: 10 / 10 connected simultaneously
- **Concurrent WSS Broadcast**: PASS (100 / 100 deliveries)
- **Average Remote Latency**: 168.63 ms
- **Disconnect & Reconnect over WSS**: PASS

### Manual Cross-Device Checklist
1. Open `http://127.0.0.1:8000` on the host computer.
2. Open the **LAN URL** on a second laptop/phone on the same Wi-Fi.
3. Open the **Public HTTPS URL** (or scan the QR code) on an Android phone using **mobile data** (Wi-Fi turned off).
4. Open the **Public HTTPS URL** on a laptop on a **different Wi-Fi network**.
5. Send messages, reactions, polls, and files across all devices and verify real-time sync and `/admin` metrics.

## Troubleshooting

- **Tunnel shows Offline / LAN Only**: Check your internet connection or corporate firewall blocking outbound QUIC/HTTP2 to Cloudflare (`*.trycloudflare.com`). Localhost and LAN access still work normally.
- **LAN devices cannot connect**: Ensure Windows Defender Firewall allows incoming TCP on port `8000` for your Private Wi-Fi profile.
- **Room says Locked**: Sign in at `/admin` and click **Unlock Room**.
- **Public URL changed after restart**: Quick Tunnel assigns a fresh `*.trycloudflare.com` URL on each start; share the new URL or QR code shown in the launcher or `/admin`.
