"""End-to-end API, RBAC security, human approval/rollback, and NetPulse Group Chat independence tests."""

import asyncio
from fastapi.testclient import TestClient

from backend.main import app
from monitoring_agent.netpulse_chat.server import app as chat_app, tracker as chat_tracker


def test_api_security_approval_and_rollback():
    with TestClient(app) as client:
        # 1. Health endpoint
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "healthy"

        # 2. Unauthenticated write must fail with 401
        r_unauth = client.post("/api/diagnosis/analyze", json={})
        assert r_unauth.status_code == 401

        # 3. Login as viewer -> forbidden from approval/analyze
        v_login = client.post("/api/auth/login", json={"username": "viewer", "password": "recon-viewer-2026"})
        assert v_login.status_code == 200
        v_headers = {"Authorization": f"Bearer {v_login.json()['access_token']}"}
        assert client.post("/api/diagnosis/analyze", json={}, headers=v_headers).status_code == 403

        # 4. Login as admin -> run diagnosis on network congestion scenario -> creates pending recommendation
        a_login = client.post("/api/auth/login", json={"username": "admin", "password": "recon-admin-2026"})
        assert a_login.status_code == 200
        a_headers = {"Authorization": f"Bearer {a_login.json()['access_token']}"}

        diag_resp = client.post(
            "/api/diagnosis/analyze",
            headers=a_headers,
            json={
                "client_id": "test-ecom-server",
                "horizon_minutes": 5,
                "has_alternative_paths": True,
                "features_override": {
                    "bandwidth_utilization_pct": 91.0,
                    "packet_loss_pct": 3.4,
                    "latency_ms": 155.0,
                    "cpu_utilization_pct": 46.0,
                    "ram_utilization_pct": 54.0,
                    "network_queue_length": 45.0,
                    "active_connections": 260.0,
                },
            },
        )
        assert diag_resp.status_code == 200
        rec = diag_resp.json()["recommendation"]
        assert rec["status"] == "pending"  # Must NEVER auto-apply!
        rec_id = rec["id"]

        # 5. Approve & Apply
        app_resp = client.post(f"/api/recommendations/{rec_id}/approve", headers=a_headers, json={"notes": "Approved in test"})
        assert app_resp.status_code == 200
        exp_id = app_resp.json()["experiment_id"]

        # 6. Export experiment report
        exp_md = client.get(f"/api/experiments/{exp_id}/export?fmt=markdown")
        assert exp_md.status_code == 200
        assert exp_id in exp_md.text

        # 7. Rollback
        rb_resp = client.post(f"/api/recommendations/{rec_id}/rollback", headers=a_headers, json={"notes": "Rollback test"})
        assert rb_resp.status_code == 200
        assert rb_resp.json()["recommendation"]["status"] == "rolled_back"


def test_netpulse_group_chat_independence_and_12_participants():
    # Point NetPulse chat at an unreachable AI port to verify chat is NOT dependent on AI server
    chat_tracker.ai_server_url = "http://127.0.0.1:59999"
    chat_tracker.ai_reporting_enabled = True

    with TestClient(chat_app) as chat_client:
        assert chat_client.get("/health").status_code == 200

        # Disconnect AI monitoring via control endpoint without affecting chat
        ctrl = chat_client.post("/monitoring/control", json={"enabled": False})
        assert ctrl.status_code == 200
        assert ctrl.json()["chat_status"] == "unaffected_running"

        # Open 10+ simultaneous WebSocket participants (minimum 10 required)
        sockets = []
        try:
            for i in range(12):
                ws = chat_client.websocket_connect(f"/ws/user-{i}")
                ws.__enter__()
                sockets.append(ws)
            # Send a message from user-0 and confirm broadcast delivery to peers
            sockets[0].send_text('{"text":"hello netpulse"}')
            received = sockets[1].receive_text()
            assert "hello netpulse" in received

            snap = chat_client.get("/metrics/recon").json()
            assert snap["application"]["custom_metrics"]["active_users"] >= 12
            assert snap["application"]["custom_metrics"]["total_messages"] >= 1
        finally:
            for ws in sockets:
                ws.__exit__(None, None, None)
