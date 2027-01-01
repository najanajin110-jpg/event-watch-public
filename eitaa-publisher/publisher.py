#!/usr/bin/env python3
"""One-way publisher for manually approved public-interest summaries."""
from __future__ import annotations
import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any
import requests

API_ROOT = "https://eitaayar.ir/api"
MAX_TEXT = 3500

class EitaaAPIError(RuntimeError):
    pass

def api_call(token: str, method: str, data: dict[str, Any]) -> dict[str, Any]:
    if not token or token == "replace_with_your_eitaayar_token":
        raise EitaaAPIError("EITAA_TOKEN is missing.")
    # The token is part of the URL; never print or log this URL.
    url = f"{API_ROOT}/{token}/{method}"
    try:
        response = requests.post(url, data=data, timeout=20)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise EitaaAPIError(f"API request failed: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise EitaaAPIError(f"Eitaayar rejected {method}: {payload!r}")
    return payload

def render_item(item: dict[str, Any]) -> str:
    title = str(item.get("title", "")).strip()
    summary = str(item.get("summary", "")).strip()
    source = str(item.get("source", "")).strip()
    url = str(item.get("url", "")).strip()
    if not title or not summary or not source or not url.startswith("https://"):
        raise ValueError("Each item needs title, summary, source, and an HTTPS source URL.")
    forbidden_fields = {"person", "phone", "address", "coordinates", "meeting_point", "route"}
    if forbidden_fields.intersection(item.keys()):
        raise ValueError("This item includes a prohibited personal/location field.")
    text = (
        f"📰 {title}\n\n{summary}\n\n"
        f"منبع: {source}\nپیوند: {url}\n\n"
        "یادداشت: این مطلب برای اطلاع‌رسانی عمومی است؛ صحت آن را با منبع اصلی بررسی کنید."
    )
    if len(text) > MAX_TEXT:
        raise ValueError(f"Post is too long ({len(text)} characters).")
    return text

def main() -> int:
    parser = argparse.ArgumentParser(description="Publish approved public-interest summaries to Eitaa.")
    parser.add_argument("--queue", default="queue.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    token = os.getenv("EITAA_TOKEN", "")
    chat_id = os.getenv("EITAA_CHAT_ID", "")
    if not chat_id:
        print("EITAA_CHAT_ID is missing.", file=sys.stderr)
        return 2
    try:
        items = json.loads(Path(args.queue).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read queue: {exc}", file=sys.stderr)
        return 2
    if not isinstance(items, list):
        print("Queue must be a JSON array.", file=sys.stderr)
        return 2
    approved = [x for x in items if isinstance(x, dict) and x.get("approved") is True]
    for index, item in enumerate(approved, 1):
        try:
            text = render_item(item)
            if args.dry_run:
                print(f"--- Preview {index} ---\n{text}\n")
            else:
                result = api_call(token, "sendMessage", {"chat_id": chat_id, "text": text})
                print(f"Published item {index}; ok={result.get('ok')}.")
        except (ValueError, EitaaAPIError) as exc:
            print(f"Skipped item {index}: {exc}", file=sys.stderr)
            return 1
    if not approved:
        print("No manually approved items to publish.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
