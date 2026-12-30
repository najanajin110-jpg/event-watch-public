#!/usr/bin/env python3
"""Collect source-level metadata from public HTTPS RSS/Atom feeds only."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "monitor" / "feeds.json"
OUT = ROOT / "data" / "feed_discoveries.json"
MAX_BYTES = 2_000_000
TIMEOUT = 20
HEADERS = {"User-Agent": "EventWatchPublic/1.0 (+public RSS metadata monitor)"}

def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

def lname(tag):
    return tag.rsplit("}", 1)[-1].lower()

def child_text(node, names):
    for child in node.iter():
        if lname(child.tag) in names and child.text:
            return child.text.strip()
    return ""

def parse_date(value):
    if not value:
        return None
    try:
        try:
            d = parsedate_to_datetime(value)
        except Exception:
            d = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat()
    except Exception:
        return None

def read_feed(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("feed exceeds 2 MB limit")
    return ET.fromstring(payload)

def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"items": []}
    records = {x["id"]: x for x in old.get("items", []) if isinstance(x, dict) and x.get("id")}
    run_at, errors = now(), []
    feeds = config.get("feeds", [])
    for feed in feeds:
        name, url = str(feed.get("name", "")).strip(), str(feed.get("url", "")).strip()
        if not name or not url.startswith("https://"):
            errors.append({"source": name or "unnamed", "error": "Only named HTTPS feeds are accepted"})
            continue
        try:
            root = read_feed(url)
            for node in root.iter():
                if lname(node.tag) not in ("item", "entry"):
                    continue
                link = ""
                for c in node:
                    if lname(c.tag) == "link":
                        candidate = (c.attrib.get("href") or c.text or "").strip()
                        if candidate:
                            link = candidate
                            break
                if not link:
                    link = child_text(node, {"guid", "id"})
                if not link.startswith("https://"):
                    continue
                key = hashlib.sha256((name + "|" + link).encode("utf-8")).hexdigest()
                if key not in records:
                    records[key] = {
                        "id": key,
                        "source": name,
                        "source_url": link,
                        "source_published_at": parse_date(child_text(node, {"pubdate", "published", "updated", "date"})),
                        "first_seen_at": run_at
                    }
        except Exception as exc:
            errors.append({"source": name, "error": str(exc)[:200]})
    result = {
        "generated_at": run_at,
        "monitor_status": "active" if feeds else "waiting_for_feed_configuration",
        "feed_count": len(feeds),
        "notice": "Only publisher name, article URL, publisher-provided publication date and first-seen timestamp are stored. No people, precise locations, gathering details or operational information are collected.",
        "items": sorted(records.values(), key=lambda x: x.get("first_seen_at", ""), reverse=True),
        "errors": errors
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"feeds={len(feeds)} discoveries={len(records)} errors={len(errors)}")

if __name__ == "__main__":
    main()
