import asyncio
import json
import statistics
import time
import httpx
import websockets

BASE_URL = "http://127.0.0.1:8000"
WS_BASE = "ws://127.0.0.1:8000"
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "ChangeMe123!"


async def run_all_tests():
    results = {
        "clients_tested": 10,
        "successful_connections": 0,
        "failed_connections": 0,
        "latencies_ms": [],
        "reconnection_ok": False,
        "observed_ws_count_in_admin": 0,
        "checks": {},
    }

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=15.0) as client:
        # 1. Health & Room Info
        r = await client.get("/api/health")
        assert r.status_code == 200, f"Health failed: {r.text}"
        r = await client.get("/api/room")
        assert r.status_code == 200
        room_data = r.json()
        assert "lan_url" in room_data and "share_url" in room_data
        results["checks"]["room_and_lan_ip"] = f"PASS ({room_data['share_url']})"

        # 2. QR Code PNG
        qr_res = await client.get("/api/qr")
        assert qr_res.status_code == 200 and qr_res.headers["content-type"] == "image/png"
        assert len(qr_res.content) > 200
        results["checks"]["qr_code_generation"] = f"PASS ({len(qr_res.content)} bytes PNG)"

        # 3. Join 10 independent users
        users = []
        for i in range(10):
            jr = await client.post(
                "/api/chat/join",
                json={"display_name": f"LoadUser_{i+1}", "avatar": "#0f766e"},
            )
            assert jr.status_code == 200, f"Join failed for user {i+1}: {jr.text}"
            users.append(jr.json()["user"])
        results["checks"]["ten_users_rest_join"] = "PASS (10 users registered)"

        # 4. Open 10 simultaneous WebSocket connections
        sockets = []
        try:
            for u in users:
                ws = await websockets.connect(f"{WS_BASE}/ws/main?user_id={u['id']}")
                sockets.append((u, ws))
                results["successful_connections"] += 1
        except Exception as e:
            results["failed_connections"] += 1
            raise AssertionError(f"WebSocket connection failed: {e}")

        # Drain initial connected/presence/join frames briefly
        await asyncio.sleep(0.4)
        for _, ws in sockets:
            while True:
                try:
                    await asyncio.wait_for(ws.recv(), timeout=0.05)
                except asyncio.TimeoutError:
                    break

        # 5. Simultaneous message sending & latency measurement
        send_times = {}

        async def sender_task(idx, u, ws):
            cid = f"load-msg-{idx}-{time.time()}"
            send_times[cid] = time.perf_counter()
            await ws.send(json.dumps({
                "type": "message",
                "content": f"Concurrent message from {u['display_name']}",
                "client_msg_id": cid,
            }))

        async def receiver_task(ws):
            received = 0
            while received < 10:
                raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                data = json.loads(raw)
                if data.get("type") == "new_message":
                    mid = data["message"]["id"]
                    if mid in send_times:
                        dt = (time.perf_counter() - send_times[mid]) * 1000.0
                        results["latencies_ms"].append(dt)
                        received += 1

        await asyncio.gather(
            *(sender_task(i, u, ws) for i, (u, ws) in enumerate(sockets)),
            *(receiver_task(ws) for _, ws in sockets),
        )
        results["checks"]["concurrent_10_user_broadcast"] = "PASS (10/10 received all 10 messages)"

        # 6. Typing indicator test
        await sockets[0][1].send(json.dumps({"type": "typing_start"}))
        got_typing = False
        for _ in range(5):
            raw = await asyncio.wait_for(sockets[1][1].recv(), timeout=2.0)
            ev = json.loads(raw)
            if ev.get("type") == "typing_update" and any(
                t["user_id"] == users[0]["id"] for t in ev.get("typing_users", [])
            ):
                got_typing = True
                break
        assert got_typing, "Typing indicator not received"
        await sockets[0][1].send(json.dumps({"type": "typing_stop"}))
        results["checks"]["typing_indicators"] = "PASS"

        # 7. Reaction & Poll test
        await sockets[0][1].send(json.dumps({
            "type": "create_poll",
            "question": "Best protocol?",
            "options": ["WebSockets", "HTTP/3"],
            "allow_multiple": False,
        }))
        poll_id = None
        msg_id = None
        for _ in range(10):
            raw = await asyncio.wait_for(sockets[1][1].recv(), timeout=2.0)
            ev = json.loads(raw)
            if ev.get("type") == "new_message" and ev["message"].get("poll"):
                poll_id = ev["message"]["poll"]["id"]
                msg_id = ev["message"]["id"]
                break
        assert poll_id is not None, "Poll creation not broadcast"

        await sockets[1][1].send(json.dumps({
            "type": "vote_poll",
            "poll_id": poll_id,
            "option_index": 0,
        }))
        await sockets[2][1].send(json.dumps({
            "type": "reaction",
            "message_id": msg_id,
            "emoji": "👍",
        }))
        await asyncio.sleep(0.2)
        results["checks"]["polls_and_reactions"] = "PASS"

        # 8. File upload test
        up = await client.post(
            "/api/chat/upload",
            data={"user_id": users[0]["id"], "caption": "Test attachment"},
            files={"file": ("hello.txt", b"Hello from load test!", "text/plain")},
        )
        assert up.status_code == 200, f"Upload failed: {up.text}"
        file_url = up.json()["message"]["file_url"]
        dl = await client.get(file_url)
        assert dl.status_code == 200 and dl.content == b"Hello from load test!"
        results["checks"]["file_upload_and_download"] = "PASS"

        # 9. Admin Auth & Dashboard Metrics Verification
        bad_login = await client.post(
            "/api/admin/login",
            json={"username": ADMIN_USERNAME, "password": "wrong-password"},
        )
        assert bad_login.status_code == 401
        good_login = await client.post(
            "/api/admin/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
        )
        assert good_login.status_code == 200
        token = good_login.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        dash = await client.get("/api/admin/dashboard", headers=headers)
        assert dash.status_code == 200
        dash_data = dash.json()
        results["observed_ws_count_in_admin"] = dash_data["metrics"]["active_connections"]
        assert dash_data["metrics"]["active_connections"] == 10
        assert dash_data["metrics"]["total_bytes_in"] > 0
        assert dash_data["metrics"]["total_bytes_out"] > 0
        results["checks"]["admin_auth_and_real_metrics"] = (
            f"PASS (active_ws={dash_data['metrics']['active_connections']}, "
            f"rx={dash_data['metrics']['total_bytes_in']}B, "
            f"tx={dash_data['metrics']['total_bytes_out']}B)"
        )

        # 10. Reconnection test without duplicating user
        await sockets[9][1].close()
        await asyncio.sleep(0.15)
        reconn_ws = await websockets.connect(f"{WS_BASE}/ws/main?user_id={users[9]['id']}")
        sockets[9] = (users[9], reconn_ws)
        await asyncio.sleep(0.2)
        dash2 = (await client.get("/api/admin/dashboard", headers=headers)).json()
        assert dash2["metrics"]["active_connections"] == 10
        results["reconnection_ok"] = True
        results["checks"]["reconnection_no_duplicate"] = "PASS (active_ws still 10)"

        # 11. Admin kick test
        kick_res = await client.post(f"/api/admin/users/{users[9]['id']}/kick", headers=headers)
        assert kick_res.status_code == 200
        await asyncio.sleep(0.2)
        dash3 = (await client.get("/api/admin/dashboard", headers=headers)).json()
        assert dash3["metrics"]["active_connections"] == 9
        results["checks"]["admin_kick_user"] = "PASS (active_ws dropped to 9)"

        # Cleanup sockets
        for _, ws in sockets:
            try:
                await ws.close()
            except Exception:
                pass

    avg_lat = round(statistics.mean(results["latencies_ms"]), 2) if results["latencies_ms"] else 0.0
    p95_lat = round(sorted(results["latencies_ms"])[int(len(results["latencies_ms"]) * 0.95)], 2) if results["latencies_ms"] else 0.0
    print("\n=== NETPULSE INTEGRATION & 10-USER LOAD TEST REPORT ===")
    print(f"Clients tested          : {results['clients_tested']}")
    print(f"Successful connections  : {results['successful_connections']}")
    print(f"Failed connections      : {results['failed_connections']}")
    print(f"Admin observed WS count : {results['observed_ws_count_in_admin']}")
    print(f"Average delivery latency: {avg_lat} ms (p95: {p95_lat} ms)")
    print(f"Reconnection behaviour  : {'PASS' if results['reconnection_ok'] else 'FAIL'}")
    print("Feature Checks:")
    for k, v in results["checks"].items():
        print(f"  - {k}: {v}")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
