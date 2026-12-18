import json
import os
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
CHANNELS_FILE = ROOT / "docs" / "my_channels.json"
CUSTOM_FILE = ROOT / "custom_channels.json"

SOURCES = {
    "malayalam": [
        "https://iptv-org.github.io/iptv/languages/mal.m3u",
        "https://iptv-org.github.io/iptv/subdivisions/in-kl.m3u",
    ],
    "sports": [
        "https://iptv-org.github.io/iptv/countries/in.m3u",
        "https://iptv-org.github.io/iptv/categories/sports.m3u",
    ],
}

EXTINF_RE = re.compile(r'#EXTINF:[^"]*(?:"[^"]*"[^"]*)*,(.*)')
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
META_TAG_RE = re.compile(
    r"\s*[\(\[]\s*(?:\d{3,4}p(?:\s+[^)\]]*)?|geo-blocked|not\s+24/7)\s*[\)\]]",
    re.IGNORECASE,
)
RES_RE = re.compile(r"\((\d{3,4})p", re.IGNORECASE)


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "ACN-TV-Updater/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        print(f"Warning: failed to fetch {url}: {exc}")
        return ""


def normalize_name(name: str) -> str:
    cleaned = META_TAG_RE.sub("", name)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def base_tvg_id(tvg_id: str) -> str:
    return tvg_id.strip().lower().split("@", 1)[0]


def resolution_score(name: str) -> int:
    m = RES_RE.search(name)
    return int(m.group(1)) if m else 0


def parse_m3u(text: str) -> list[dict]:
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
                "group": attrs.get("group-title", ""),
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


def build_lookup(entries: list[dict], skip_geo: bool) -> tuple[dict, dict, dict]:
    by_exact_id = {}
    by_base_id = {}
    by_name = {}

    def put_best(table: dict, key: str, item: dict) -> None:
        if not key:
            return
        existing = table.get(key)
        if existing is None or resolution_score(item["name"]) > resolution_score(existing["name"]):
            table[key] = item

    for ch in entries:
        if skip_geo and "geo-blocked" in ch["name"].lower():
            continue
        exact = ch.get("tvg_id", "").strip().lower()
        base = base_tvg_id(exact)
        norm = normalize_name(ch["name"])

        put_best(by_exact_id, exact, ch)
        put_best(by_base_id, base, ch)
        put_best(by_name, norm, ch)

    return by_exact_id, by_base_id, by_name


def refresh_section(
    channels: list[dict],
    fetched: list[dict],
    skip_geo: bool,
) -> tuple[list[dict], list[str], list[str]]:
    by_exact_id, by_base_id, by_name = build_lookup(fetched, skip_geo)
    updated_notes = []
    unchanged_notes = []
    out = []

    for ch in channels:
        entry = dict(ch)
        if entry.get("auto_update") is False:
            out.append(entry)
            unchanged_notes.append(f"{entry.get('name', 'Unknown')} (locked)")
            continue

        exact = entry.get("tvg_id", "").strip().lower()
        base = base_tvg_id(exact)
        norm = normalize_name(entry.get("name", ""))

        match = (
            (by_exact_id.get(exact) if exact else None)
            or (by_base_id.get(base) if base else None)
            or (by_name.get(norm) if norm else None)
        )

        if match:
            changed = False
            if match["url"] and match["url"] != entry.get("url"):
                entry["url"] = match["url"]
                entry["headers"] = match.get("headers", {})
                changed = True
            elif match.get("headers") and match["headers"] != entry.get("headers", {}):
                entry["headers"] = match["headers"]
                changed = True

            if not entry.get("logo") and match.get("logo"):
                entry["logo"] = match["logo"]
                changed = True

            if changed:
                updated_notes.append(f"{entry.get('name', 'Unknown')} -> {entry['url']}")
            else:
                unchanged_notes.append(f"{entry.get('name', 'Unknown')} (up to date)")
        else:
            unchanged_notes.append(f"{entry.get('name', 'Unknown')} (no iptv-org match, kept as-is)")

        out.append(entry)

    return out, updated_notes, unchanged_notes


def write_summary(
    mal_updated: list[str],
    sp_updated: list[str],
    mal_same: list[str],
    sp_same: list[str],
) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = [
        "### ACN TV Network Link Sync Summary",
        f"- **Malayalam links updated:** {len(mal_updated)} (unchanged/kept: {len(mal_same)})",
        f"- **Sports links updated:** {len(sp_updated)} (unchanged/kept: {len(sp_same)})",
        "",
    ]
    all_updated = mal_updated + sp_updated
    if all_updated:
        lines += ["#### Updated links", *[f"- {x}" for x in all_updated], ""]
    else:
        lines += ["No stream links changed today.", ""]
    lines += [
        "<details><summary>Unchanged / locked channels</summary>",
        "",
        *[f"- {x}" for x in (mal_same + sp_same)],
        "",
        "</details>",
    ]
    Path(summary_path).write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    if not CHANNELS_FILE.exists():
        raise FileNotFoundError(f"Missing {CHANNELS_FILE}")

    data = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))

    skip_geo = True
    if CUSTOM_FILE.exists():
        try:
            cfg = json.loads(CUSTOM_FILE.read_text(encoding="utf-8"))
            skip_geo = bool(cfg.get("skip_geo_blocked", True))
        except Exception as exc:
            print(f"Warning: could not read {CUSTOM_FILE}: {exc}")

    all_fetched = {}
    for section, urls in SOURCES.items():
        entries = []
        for u in urls:
            entries.extend(parse_m3u(fetch_text(u)))
        all_fetched[section] = entries

    mal_pool = all_fetched["malayalam"] + all_fetched["sports"]
    sports_pool = all_fetched["sports"] + all_fetched["malayalam"]

    mal_out, mal_upd, mal_same = refresh_section(data.get("malayalam", []), mal_pool, skip_geo)
    sp_out, sp_upd, sp_same = refresh_section(data.get("sports", []), sports_pool, skip_geo)

    new_data = dict(data)
    new_data["malayalam"] = mal_out
    new_data["sports"] = sp_out

    CHANNELS_FILE.write_text(json.dumps(new_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Sync complete. Updated {len(mal_upd)} Malayalam and {len(sp_upd)} Sports links.")
    write_summary(mal_upd, sp_upd, mal_same, sp_same)


if __name__ == "__main__":
    main()
