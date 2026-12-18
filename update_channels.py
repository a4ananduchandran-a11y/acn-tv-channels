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
        *[f"- {c['name']} (`{c['tvg_id']}`)" for c in sports],
        "",
        "</details>",
    ]
    Path(summary_path).write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    cfg = json.loads(CUSTOM_FILE.read_text(encoding="utf-8"))
    excluded = [k.lower().strip() for k in cfg.get("excluded_keywords", []) if k.strip()]
    skip_geo = bool(cfg.get("skip_geo_blocked", True))
    include_all_sports = bool(cfg.get("include_all_global_sports", False))
    india_sports_kw = [
        k.lower().strip()
        for k in cfg.get("india_sports_keywords", cfg.get("sports_keywords", []))
        if k.strip()
    ]
    global_sports_kw = [
        k.lower().strip()
        for k in cfg.get("global_sports_keywords", cfg.get("sports_keywords", []))
        if k.strip()
    ]

    fetched_mal = []
    for url in MALAYALAM_SOURCES:
        fetched_mal.extend(parse_m3u(fetch_text(url), "Malayalam"))

    india_entries = parse_m3u(fetch_text(INDIA_SOURCE), "India")
    india_sports = [
        c
        for c in india_entries
        if "sports" in c["group"].lower()
        or any(kw in c["name"].lower() or kw in c["tvg_id"].lower() for kw in india_sports_kw)
    ]

    global_sports = parse_m3u(fetch_text(SPORTS_SOURCE), "Sports")
    if not include_all_sports:
        global_sports = [
            c
            for c in global_sports
            if ".in" in c["tvg_id"].lower()
            or any(kw in c["name"].lower() or kw in c["tvg_id"].lower() for kw in global_sports_kw)
        ]

    malayalam_out = merge_channels(cfg.get("malayalam", []), fetched_mal, excluded, skip_geo)
    sports_out = merge_channels(
        cfg.get("sports", []), india_sports + global_sports, excluded, skip_geo
    )

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {"malayalam": malayalam_out, "sports": sports_out}
    OUT_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"Wrote {len(malayalam_out)} Malayalam and {len(sports_out)} Sports channels to {OUT_FILE}"
    )
    write_summary(malayalam_out, sports_out)


if __name__ == "__main__":
    main()
