#!/usr/bin/env python3
"""Verify Langfuse credentials and connectivity (local dev)."""

from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from base64 import b64encode
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import get_settings


def _basic_auth(public_key: str, secret_key: str) -> str:
    token = b64encode(f"{public_key}:{secret_key}".encode()).decode()
    return f"Basic {token}"


def _get(url: str, auth: str | None = None) -> tuple[int, str]:
    headers = {"Authorization": auth} if auth else {}
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode()[:500]
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()[:500]
        return exc.code, body


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Langfuse host + API keys")
    parser.add_argument(
        "--host",
        help="Override Langfuse host (default: settings.langfuse.host)",
    )
    args = parser.parse_args()

    settings = get_settings().langfuse
    host = (args.host or settings.host).rstrip("/")
    pk = settings.public_key
    sk = settings.secret_key

    print(f"host: {host}")
    print(f"enabled: {settings.enabled}")
    print(f"public_key: {pk[:16]}..." if pk else "public_key: (empty)")

    if not settings.enabled:
        print("FAIL: LANGFUSE__ENABLED is false")
        return 1
    if not pk or not sk:
        print("FAIL: missing LANGFUSE__PUBLIC_KEY or LANGFUSE__SECRET_KEY")
        return 1

    status, body = _get(f"{host}/api/public/health")
    print(f"health: HTTP {status} — {body}")
    if status != 200:
        return 1

    auth = _basic_auth(pk, sk)
    status, body = _get(f"{host}/api/public/projects", auth=auth)
    print(f"projects (auth): HTTP {status} — {body}")
    if status != 200:
        print(
            "\nFAIL: Invalid API keys for this Langfuse instance.\n"
            "Fix: recreate keys in UI (Agentic RAG → Settings → API Keys) and update .env,\n"
            "or reset langfuse-postgres volume so compose headless init seeds keys (see langfuse-setup.md)."
        )
        return 1

    try:
        from langfuse import Langfuse

        client = Langfuse(public_key=pk, secret_key=sk, host=host)
        client.auth_check()
        print("auth_check: OK")
        client.flush()
    except Exception as exc:
        print(f"auth_check: FAIL — {exc}")
        return 1

    print("\nOK: Langfuse credentials valid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
