#!/usr/bin/env python3
"""Collect minimal public RSS metadata and assign broad, non-operational topic labels."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "monitor" / "feeds.json"
OUT = ROOT / "data" / "feed_discoveries.json"
MAX_BYTES = 2_000_000
TIMEOUT = 20
HEADERS = {"User-Agent": "EventWatchPublic/1.2 (+public RSS/Atom metadata monitor)"}

def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

def lname(tag):
    return tag.rsplit("}", 1)[-1].lower()

def child_text(node, names):
    for child in node.iter():
        if lname(child.tag) in names and child.text:
            return child.text.strip()
    return ""

def normalize(value):
    return re.sub(r"\s+", " ", value or "").strip().lower()

def broad_topic(title):
    """Classify only broad editorial subject; never detect calls or retain their details."""
    t = normalize(title)
    if any(k in t for k in ("اعتراض", "تجمع", "راهپیمایی", "حقوق شهروندی", "آزادی بیان")):
        return "گزارش‌های مدنی و حقوق شهروندی"
    if any(k in t for k in ("کارگر", "بازنشسته", "معیشت", "دستمزد", "دانشجو", "مطالبات اجتماعی")):
        return "مطالبات و مسائل اجتماعی"
    if any(k in t for k in ("وزارت", "استاندار", "سخنگو", "دولت", "قوه قضاییه", "فرمانده", "مسئولان")):
        return "واکنش‌ها و مواضع رسمی"
    return "سایر موضوعات"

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
    run_at, errors, feed_status = now(), [], {}
    feeds = list(config.get("feeds", []))
    platform_config_path = ROOT / "monitor" / "platform_feeds.json"
    platform_config = json.loads(platform_config_path.read_text(encoding="utf-8")) if platform_config_path.exists() else {"feeds": []}
    allowed_platforms = {"telegram", "instagram", "tiktok", "eitaa", "rubika"}
    platform_feed_counts = {platform: 0 for platform in allowed_platforms}
    for entry in platform_config.get("feeds", []):
        if not isinstance(entry, dict):
            continue
        platform_id = str(entry.get("platform_id", "")).strip().lower()
        if platform_id not in allowed_platforms:
            errors.append({"source": "platform_feeds", "error": "Unknown platform_id"})
            continue
        feeds.append({**entry, "platform_id": platform_id})
    for feed in feeds:
        name, url = str(feed.get("name", "")).strip(), str(feed.get("url", "")).strip()
        if not name or not url.startswith("https://"):
            errors.append({"source": name or "unnamed", "error": "Only named HTTPS feeds are accepted"})
            continue
        checked = {"checked_at": run_at, "status": "checking", "items_seen": 0, "new_items": 0}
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
                checked["items_seen"] += 1
                key = hashlib.sha256((name + "|" + link).encode("utf-8")).hexdigest()
                if key not in records:
                    title = child_text(node, {"title"})
                    checked["new_items"] += 1
                    records[key] = {
                        "id": key,
                        "source": name,
                        "source_url": link,
                        "source_published_at": parse_date(child_text(node, {"pubdate", "published", "updated", "date"})),
                        "first_seen_at": run_at,
                        "topic": broad_topic(title),
                        **({"platform_id": feed["platform_id"]} if feed.get("platform_id") in allowed_platforms else {})
                    }
        except Exception as exc:
            checked["status"] = "error"
            checked["error"] = str(exc)[:200]
            errors.append({"source": name, "error": str(exc)[:200]})
        else:
            checked["status"] = "ok"
            if feed.get("platform_id") in allowed_platforms:
                platform_feed_counts[feed["platform_id"]] += 1
        feed_status[name] = checked
    result = {
        "generated_at": run_at,
        "monitor_status": "active" if feeds else "waiting_for_feed_configuration",
        "feed_count": len(feeds),
        "platform_feed_counts": platform_feed_counts,
        "feed_status": feed_status,
        "notice": "Only public-feed source name, item URL, publisher-provided date, first-seen time and broad editorial topic are stored. No private groups, user identities, call-to-action extraction, exact gathering time/place, routes, coordinates, live positions or operational details are collected.",
        "items": sorted(records.values(), key=lambda x: x.get("first_seen_at", ""), reverse=True),
        "errors": errors
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"feeds={len(feeds)} discoveries={len(records)} errors={len(errors)}")

if __name__ == "__main__":
    main()
