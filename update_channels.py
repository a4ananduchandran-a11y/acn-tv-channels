import json
import os
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
CUSTOM_FILE = ROOT / "custom_channels.json"
OUT_FILE = ROOT / "docs" / "my_channels.json"

MALAYALAM_SOURCES = [
    "https://iptv-org.github.io/iptv/languages/mal.m3u",
    "https://iptv-org.github.io/iptv/subdivisions/in-kl.m3u",
]
INDIA_SOURCE = "https://iptv-org.github.io/iptv/countries/in.m3u"
SPORTS_SOURCE = "https://iptv-org.github.io/iptv/categories/sports.m3u"

EXTINF_RE = re.compile(r'#EXTINF:[^"]*(?:"[^"]*"[^"]*)*,(.*)')
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
META_TAG_RE = re.compile(
    r"\s*[\(\[]\s*(?:\d{3,4}p(?:\s+[^)\]]*)?|geo-blocked|not\s+24/7)\s*[\)\]]",
    re.IGNORECASE,
)


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "ACN-TV-Updater/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        print(f"Warning: failed to fetch {url}: {exc}")
        return ""


def normalize_name(name: str) -> str:
    cleaned = META_TAG_RE.sub("", name)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def is_excluded(name: str, excluded_keywords: list[str]) -> bool:
    raw = name.lower()
    norm = normalize_name(name)
    return any(kw in raw or kw in norm for kw in excluded_keywords)


def parse_m3u(text: str, default_group: str) -> list[dict]:
    entries = []
    meta = None
    headers = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("#EXTINF:"):
            attrs = {k.lower(): v.strip() for k, v in ATTR_RE.findall(line)}
            match = EXTINF_RE.match(line)
            name = (match.group(1) if match else line.split(",", 1)[-1]).strip()
            meta = {
                "name": name or "Unknown Channel",
                "tvg_id": attrs.get("tvg-id", ""),
                "logo": attrs.get("tvg-logo", ""),
                "group": attrs.get("group-title", "") or default_group,
            }
            headers = {}
        elif line.startswith("#EXTVLCOPT:http-user-agent=") and meta is not None:
            headers["User-Agent"] = line.split("=", 1)[1].strip()
        elif line.startswith("#EXTVLCOPT:http-referrer=") and meta is not None:
            headers["Referer"] = line.split("=", 1)[1].strip()
        elif line.startswith(("http://", "https://")) and meta is not None:
            meta["url"] = line
            meta["headers"] = headers
            entries.append(meta)
            meta = None
            headers = {}

    return entries


def merge_channels(
    primary: list[dict],
    fetched: list[dict],
    excluded_keywords: list[str],
    skip_geo_blocked: bool,
) -> list[dict]:
    merged = []
    seen_names = set()
    seen_urls = set()

    for ch in primary + fetched:
        name = ch.get("name", "").strip()
        url = ch.get("url", "").strip()
        if not name or not url:
            continue
        if ".mpd" in url.lower():
            continue
        if is_excluded(name, excluded_keywords):
            continue
        if skip_geo_blocked and "geo-blocked" in name.lower():
            continue

        norm = normalize_name(name)
        url_key = url.lower()
        if norm in seen_names or url_key in seen_urls:
            continue

        seen_names.add(norm)
        seen_urls.add(url_key)
        merged.append(
            {
                "name": re.sub(r"\s*\[[^\]]+\]", "", name).strip(),
                "tvg_id": ch.get("tvg_id", ""),
                "logo": ch.get("logo", ""),
                "group": ch.get("group", ""),
                "url": url,
                "headers": ch.get("headers", {}),
            }
        )

    return merged


def write_summary(malayalam: list[dict], sports: list[dict]) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = [
        "### ACN TV Network Playlist Build",
        f"- **Malayalam channels:** {len(malayalam)}",
        f"- **Sports channels:** {len(sports)}",
        "",
        "<details><summary>All Malayalam channels</summary>",
        "",
        *[f"- {c['name']} (`{c['tvg_id']}`)" for c in malayalam],
        "",
        "</details>",
        "",
        "<details><summary>All Sports channels</summary>",
        "",
        *[f"- {c['name']} (`{c['tvg_
