#!/usr/bin/env python3
"""End-to-end smoke test against a running FlowBridge Docker Compose stack.

Usage:
    python3 scripts/e2e_compose.py
    python3 scripts/e2e_compose.py --up --base-url http://localhost:5173
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def _mint_e2e_cookie() -> str:
    """Create or reuse an E2E user inside the API container and return a signed session cookie."""
    script = (
        "import base64, json, os, itsdangerous; "
        "from sqlalchemy import select; "
        "from app.database import SessionLocal, User; "
        "db = SessionLocal(); "
        "user = db.scalar(select(User).where(User.github_id == 999999999)); "
        "user = user or User(github_id=999999999, login='e2e-bot', name='E2E Bot'); "
        "db.add(user); db.commit(); db.refresh(user); "
        "secret = os.getenv('FLOWBRIDGE_SECRET_KEY', 'local-dev-only-change-this-secret'); "
        "payload = base64.b64encode(json.dumps({'user_id': str(user.id)}).encode()); "
        "print(itsdangerous.TimestampSigner(secret).sign(payload).decode())"
    )
    out = subprocess.check_output(
        ["docker", "compose", "exec", "-T", "api", "python", "-c", script],
        text=True,
    )
    return out.strip().splitlines()[-1]


def _request(opener: urllib.request.OpenerDirector, method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        raise RuntimeError(f"{method} {url} failed ({exc.code}): {raw}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Run FlowBridge Compose E2E webhook smoke test.")
    parser.add_argument("--base-url", default="http://localhost:5173", help="Frontend/proxy base URL")
    parser.add_argument("--up", action="store_true", help="Start docker compose up --build -d first")
    args = parser.parse_args()

    if args.up:
        subprocess.check_call(["docker", "compose", "up", "--build", "-d"])

    base = args.base_url.rstrip("/")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    deadline = time.monotonic() + 60.0
    while True:
        try:
            status, health = _request(opener, "GET", f"{base}/health")
            if status == 200 and health.get("status") == "ok":
                break
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(2.0)

    cookie_value = _mint_e2e_cookie()
    parsed_base = urllib.parse.urlsplit(base)
    origin = f"{parsed_base.scheme}://{parsed_base.netloc}"
    opener.addheaders.append(("Cookie", f"flowbridge_session={cookie_value}"))
    opener.addheaders.append(("Origin", origin))

    workflow_def = {
        "schema_version": 1,
        "name": "E2E Smoke Webhook",
        "description": "Created by scripts/e2e_compose.py",
        "nodes": [
            {"id": "hook", "type": "webhook", "name": "Webhook", "params": {"http_method": "POST"}},
            {"id": "shape", "type": "data_processing", "name": "Tag", "params": {"operation": "set", "fields": {"verified": True}}},
        ],
        "edges": [{"id": "e1", "source": "hook", "target": "shape"}],
    }
    status, created = _request(opener, "POST", f"{base}/api/workflows", workflow_def)
    assert status == 201, f"unexpected create status {status}"
    workflow_id = created["id"]
    webhook_url = f"{base}{created['webhook_url']}"

    try:
        hook_status, queued = _request(opener, "POST", webhook_url, {"hello": "compose"})
        assert hook_status == 202, f"unexpected webhook status {hook_status}"
        execution_id = queued["execution_id"]

        poll_deadline = time.monotonic() + 30.0
        while True:
            _, execution = _request(opener, "GET", f"{base}/api/executions/{execution_id}")
            if execution["status"] in {"success", "failed", "cancelled"}:
                break
            if time.monotonic() > poll_deadline:
                raise RuntimeError(f"execution {execution_id} timed out in status {execution['status']}")
            time.sleep(1.0)

        assert execution["status"] == "success", f"execution failed: {execution}"
        print(f"E2E OK: workflow={workflow_id} execution={execution_id} nodes={len(execution['node_runs'])}")
    finally:
        _request(opener, "DELETE", f"{base}/api/workflows/{workflow_id}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
