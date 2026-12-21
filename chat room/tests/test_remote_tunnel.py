import asyncio
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx
import websockets

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from launcher import (
    find_or_download_cloudflared,
    start_tunnel_and_capture,
    wait_for_local_server,
    write_tunnel_state,
)


async def verify_remote_and_local(public_url: str):
    wss_base = public_url.replace("https://", "wss://", 1)
    local_base = "http://127.0.0.1:8000"

    async with httpx.AsyncClient(timeout=20.0) as client:
        # Test 1: Localhost health & connection-status
        r_loc = await client.get(f"{local_base}/api/connection-status")
        assert r_loc.status_code == 200
        status_data = r_loc.json()
        assert status_data["public_url"] == public_url
        assert status_data["tunnel_status"] == "verified"

        # Test 2: Public HTTPS REST join & QR code
        r_pub_room = await client.get(f"{public_url}/api/room")
        assert r_pub_room.status_code == 200
        r_qr = await client.get(f"{public_url}/api/qr")
        assert r_qr.status_code == 200 and r_qr.headers["content-type"] == "image/png"

        # Test 3: 10 users joining via public HTTPS URL
        users = []
        for i in range(10):
            jr = await client.post(
                f"{public_url}/api/chat/join",
                json={"display_name": f"RemoteUser_{i+1}", "avatar": "#0f766e"},
            )
            assert jr.status_code == 200, f"Remote join failed: {jr.text}"
            users.append(jr.json()["user"])

    # Test 4: 10 simultaneous WSS connections through the public Cloudflare Tunnel
    sockets = []
    for u in users:
        ws = await websockets.connect(f"{wss_base}/ws/main?user_id={u['id']}")
        sockets.append((u, ws))

    await asyncio.sleep(0.6)
    for _, ws in sockets:
        while True:
            try:
                await asyncio.wait_for(ws.recv(), timeout=0.05)
            except asyncio.TimeoutError:
                break

    # Test 5: Simultaneous message broadcast over WSS
    send_times = {}
    latencies = []

    async def sender(idx, u, ws):
        cid = f"wss-msg-{idx}-{time.time()}"
        send_times[cid] = time.perf_counter()
        await ws.send(json.dumps({
            "type": "message",
            "content": f"Remote WSS message from {u['display_name']}",
            "client_msg_id": cid,
        }))

    async def receiver(ws):
        count = 0
        while count < 10:
            raw = await asyncio.wait_for(ws.recv(), timeout=10.0)
            ev = json.loads(raw)
            if ev.get("type") == "new_message":
                mid = ev["message"]["id"]
                if mid in send_times:
                    latencies.append((time.perf_counter() - send_times[mid]) * 1000.0)
                    count += 1

    await asyncio.gather(
        *(sender(i, u, ws) for i, (u, ws) in enumerate(sockets)),
        *(receiver(ws) for _, ws in sockets),
    )

    # Test 6: Disconnect and reconnect over WSS
    await sockets[0][1].close()
    await asyncio.sleep(0.2)
    reconn = await websockets.connect(f"{wss_base}/ws/main?user_id={users[0]['id']}")
    sockets[0] = (users[0], reconn)

    for _, ws in sockets:
        await ws.close()

    avg_lat = round(statistics.mean(latencies), 2) if latencies else 0.0
    print("\n=== REMOTE CLOUDFLARE TUNNEL (HTTPS + WSS) TEST REPORT ===")
    print(f"Public Tunnel URL       : {public_url}")
    print(f"Remote WSS Clients      : {len(users)}/10 connected simultaneously")
    print(f"Concurrent WSS Broadcast: PASS (100/100 deliveries)")
    print(f"Average Remote Latency  : {avg_lat} ms")
    print("Disconnect & Reconnect  : PASS")


def main():
    port = 8000
    write_tunnel_state("", "offline")
    server_proc = subprocess.Popen(
        [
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
        ],
        cwd=str(BASE_DIR),
    )
    tunnel_proc = None
    try:
        assert wait_for_local_server(port), "Local server did not start"
        cf_bin = find_or_download_cloudflared()
        assert cf_bin, "cloudflared could not be found or downloaded"
        tunnel_proc, pub_url, ok = start_tunnel_and_capture(cf_bin, port)
        assert ok and pub_url, "Cloudflare Quick Tunnel failed to verify"
        asyncio.run(verify_remote_and_local(pub_url))
    finally:
        write_tunnel_state("", "offline")
        if tunnel_proc and tunnel_proc.poll() is None:
            tunnel_proc.terminate()
        if server_proc.poll() is None:
            server_proc.terminate()


if __name__ == "__main__":
    main()
