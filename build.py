#!/usr/bin/env python3
"""
Config-driven static discography generator for webb.tj.

Usage:
  python3 build.py                 # build using cached metadata/covers
  python3 build.py --refresh       # re-fetch metadata & cover art
  python3 build.py --check-links   # verify streaming URLs & print YouTube Music titles
"""

import argparse
import colorsys
import hashlib
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "site.json"
UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 9 Pro XL) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)

PLATFORM_ORDER = ["bandcamp", "spotify", "apple", "tidal", "youtube_music"]
PLATFORM_LABELS = {
    "bandcamp": "Bandcamp",
    "spotify": "Spotify",
    "apple": "Apple Music",
    "tidal": "Tidal",
    "youtube_music": "YouTube Music",
    "instagram": "Instagram",
    "threads": "Threads",
    "facebook": "Facebook",
    "twitter": "Twitter",
}

ICONS = {
    "bandcamp": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M0 18.75 7.437 5.25H24l-7.438 13.5H0z"/></svg>',
    "spotify": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 1.8A10.2 10.2 0 1 0 22.2 12 10.2 10.2 0 0 0 12 1.8zm4.68 14.71a.64.64 0 0 1-.88.21c-2.4-1.47-5.43-1.8-9-.99a.64.64 0 1 1-.28-1.24c3.9-.89 7.25-.51 9.95 1.14a.64.64 0 0 1 .21.88zm1.25-2.78a.8.8 0 0 1-1.1.26c-2.75-1.69-6.95-2.18-10.2-1.19a.8.8 0 1 1-.46-1.53c3.72-1.13 8.35-.58 11.5 1.36a.8.8 0 0 1 .26 1.1zm.11-2.89C14.74 8.88 9.29 8.7 6.14 9.65a.96.96 0 1 1-.56-1.84c3.62-1.1 9.64-.89 13.44 1.37a.96.96 0 0 1-.98 1.66z"/></svg>',
    "apple": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19.5 3.2v12.1a3.25 3.25 0 1 1-1.6-2.8V7.6l-8.4 1.75v8.15a3.25 3.25 0 1 1-1.6-2.8V6.1a1.2 1.2 0 0 1 .96-1.18l9.2-1.92a1.2 1.2 0 0 1 1.44 1.18z"/></svg>',
    "tidal": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5.2 5.2 8.6 8.6 5.2 12 1.8 8.6zM12 5.2 15.4 8.6 12 12 8.6 8.6zM18.8 5.2 22.2 8.6 18.8 12 15.4 8.6zM12 12 15.4 15.4 12 18.8 8.6 15.4z"/></svg>',
    "youtube_music": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2zm0 16a6 6 0 1 1 6-6 6 6 0 0 1-6 6zm-2-8.7v5.4L14.8 12 10 9.3z"/></svg>',
    "instagram": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.5 2h9A5.5 5.5 0 0 1 22 7.5v9a5.5 5.5 0 0 1-5.5 5.5h-9A5.5 5.5 0 0 1 2 16.5v-9A5.5 5.5 0 0 1 7.5 2zm0 1.8A3.7 3.7 0 0 0 3.8 7.5v9a3.7 3.7 0 0 0 3.7 3.7h9a3.7 3.7 0 0 0 3.7-3.7v-9a3.7 3.7 0 0 0-3.7-3.7h-9zM12 7a5 5 0 1 1-5 5 5 5 0 0 1 5-5zm0 1.8A3.2 3.2 0 1 0 15.2 12 3.2 3.2 0 0 0 12 8.8zm5.3-3.05a1.2 1.2 0 1 1-1.2 1.2 1.2 1.2 0 0 1 1.2-1.2z"/></svg>',
    "threads": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12.2 2C6.9 2 3 5.7 3 12s3.9 10 9.3 10c4.1 0 6.8-1.9 7.8-4.7l-1.9-.7c-.8 2-2.8 3.4-5.9 3.4-4.2 0-7.2-2.9-7.2-8s3-8 7.1-8c3.6 0 6.2 2 6.8 5.2-1.3-.6-2.9-1-4.8-1-3.3 0-5.4 1.6-5.4 4.1 0 2.3 1.9 3.9 4.7 3.9 2.9 0 4.8-1.7 5.2-4.6 1.1.7 1.8 1.8 1.8 3.2 0 .5-.1 1-.2 1.4l1.9.6c.2-.6.3-1.3.3-2 0-2.5-1.3-4.6-3.6-5.8-.5-4.3-3.6-7.2-8.7-7.2zm1.3 12.3c-1.8 0-2.9-.8-2.9-2 0-1.4 1.4-2.2 3.6-2.2 1.6 0 2.9.3 4 .8-.3 2.2-1.8 3.4-4.7 3.4z"/></svg>',
    "facebook": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13.5 22v-8.8h3l.45-3.4h-3.45V7.63c0-.98.28-1.65 1.7-1.65h1.8V2.92A24.5 24.5 0 0 0 14.37 2.8c-2.6 0-4.37 1.58-4.37 4.48V9.8H7v3.4h3V22h3.5z"/></svg>',
    "twitter": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M22.16 5.64a8.2 8.2 0 0 1-2.36.65 4.12 4.12 0 0 0 1.8-2.27 8.24 8.24 0 0 1-2.6 1 4.11 4.11 0 0 0-7 3.74 11.65 11.65 0 0 1-8.46-4.29 4.11 4.11 0 0 0 1.27 5.48 4.07 4.07 0 0 1-1.86-.51v.05a4.11 4.11 0 0 0 3.3 4.03 4.1 4.1 0 0 1-1.86.07 4.11 4.11 0 0 0 3.84 2.85A8.24 8.24 0 0 1 2 18.29a11.62 11.62 0 0 0 6.29 1.84c7.55 0 11.68-6.25 11.68-11.67 0-.18 0-.35-.01-.53a8.35 8.35 0 0 0 2.2-2.29z"/></svg>',
}


class MetaExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.ld_json = []
        self._in_ld = False
        self._in_title = False
        self._buf = []
        self.title = ""

    def handle_starttag(self, tag, attrs):
        d = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = d.get("property") or d.get("name")
            if key and d.get("content"):
                self.meta[key.lower()] = d["content"]
        elif tag == "script" and "ld+json" in d.get("type", "").lower():
            self._in_ld = True
            self._buf = []
        elif tag == "title":
            self._in_title = True
            self._buf = []

    def handle_data(self, data):
        if self._in_ld or self._in_title:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ld:
            raw = "".join(self._buf).strip()
            if raw:
                self.ld_json.append(raw)
            self._in_ld = False
        elif tag == "title" and self._in_title:
            self.title = "".join(self._buf).strip()
            self._in_title = False


def clean_url(platform, url):
    if not url:
        return url
    url = url.strip()
    if url.lower().startswith("http://") or url.lower().startswith("https://"):
        scheme_end = url.index("://")
        url = url[:scheme_end].lower() + url[scheme_end:]
    if platform == "apple":
        url = re.sub(r"^(https://music\.apple\.com)/[a-z]{2}/", r"\1/", url, flags=re.I)
        parsed = urllib.parse.urlparse(url)
        url = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return url


def fetch_bytes(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(), resp.geturl(), resp.headers.get("Content-Type", "")


def fetch_text(url, timeout=20):
    raw, final_url, _ = fetch_bytes(url, timeout=timeout)
    return raw.decode("utf-8", errors="replace"), final_url


def fetch_apple_cover(apple_url):
    match = re.search(r"/(\d+)(?:\?|$)", apple_url or "")
    if not match:
        return None
    item_id = match.group(1)
    api_url = f"https://itunes.apple.com/lookup?id={item_id}"
    try:
        raw, _ = fetch_text(api_url)
        data = json.loads(raw)
        results = data.get("results") or []
        if results and results[0].get("artworkUrl100"):
            return results[0]["artworkUrl100"].replace("100x100bb", "1000x1000bb")
    except Exception as exc:
        print(f"  [warn] Apple lookup failed for {item_id}: {exc}")
    return None


def fetch_og_image(url):
    if not url:
        return None
    try:
        page, _ = fetch_text(url)
        parser = MetaExtractor()
        parser.feed(page)
        return parser.meta.get("og:image")
    except Exception as exc:
        print(f"  [warn] og:image fetch failed for {url}: {exc}")
        return None


def parse_year(date_str):
    if not date_str:
        return ""
    m = re.search(r"\b(19|20)\d{2}\b", str(date_str))
    return m.group(0) if m else ""


def scrape_bandcamp(bc_url):
    info = {
        "title": "",
        "artist": "TJ Webb",
        "date": "",
        "year": "",
        "release_type": "Release",
        "cover_url": "",
        "embed_type": "",
        "embed_id": "",
        "track_count": 0,
    }
    raw_html, _ = fetch_text(bc_url)
    parser = MetaExtractor()
    parser.feed(raw_html)

    bc_props = parser.meta.get("bc-page-properties")
    if bc_props:
        try:
            props = json.loads(bc_props)
            item_type = props.get("item_type")
            item_id = props.get("item_id")
            if item_type in ("a", "t") and item_id:
                info["embed_type"] = "album" if item_type == "a" else "track"
                info["embed_id"] = str(item_id)
        except Exception:
            pass

    if not info["embed_id"]:
        og_video = parser.meta.get("og:video", "")
        m = re.search(r"/(album|track)=(\d+)", og_video)
        if m:
            info["embed_type"] = m.group(1)
            info["embed_id"] = m.group(2)

    for block in parser.ld_json:
        try:
            ld = json.loads(block)
        except Exception:
            continue
        if isinstance(ld, dict) and ld.get("@type") in ("MusicAlbum", "MusicRecording"):
            info["title"] = str(ld.get("name") or info["title"]).strip()
            by_artist = ld.get("byArtist")
            if isinstance(by_artist, dict) and by_artist.get("name"):
                info["artist"] = str(by_artist["name"]).strip()
            if ld.get("datePublished"):
                info["date"] = str(ld["datePublished"]).strip()
                info["year"] = parse_year(info["date"])
            if ld.get("image"):
                info["cover_url"] = str(ld["image"]).strip()
            tracks = ld.get("numTracks")
            if isinstance(tracks, int):
                info["track_count"] = tracks
            elif isinstance(ld.get("track"), dict):
                info["track_count"] = int(ld["track"].get("numberOfItems") or 0)
            if ld.get("@type") == "MusicRecording" or "/track/" in bc_url:
                info["release_type"] = "Single"
                info["track_count"] = max(info["track_count"], 1)
            elif info["track_count"] == 1:
                info["release_type"] = "Single"
            elif 2 <= info["track_count"] <= 6:
                info["release_type"] = "EP"
            else:
                info["release_type"] = "Album"
            break

    if not info["title"]:
        og_title = parser.meta.get("og:title", "")
        info["title"] = re.sub(r", by .*$", "", og_title).strip() or bc_url.rstrip("/").split("/")[-1]
    if not info["cover_url"]:
        info["cover_url"] = parser.meta.get("og:image", "")
    if not info["year"]:
        info["year"] = parse_year(parser.meta.get("description", ""))
    if info["release_type"] == "Release":
        info["release_type"] = "Single" if "/track/" in bc_url else "Album"
    return info


def extract_palette(image_path, mode="dark"):
    default = "#a3a3a8" if mode == "dark" else "#1f4fa3"
    if not HAS_PIL or not image_path or not Path(image_path).exists():
        return default, "#26262b" if mode == "dark" else "#f5f5f2", True
    try:
        img = Image.open(image_path).convert("RGB").resize((64, 64))
        pixels = list(img.getdata())
    except Exception:
        return default, "#26262b" if mode == "dark" else "#f5f5f2", True

    buckets = {}
    for r, g, b in pixels:
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if v < 0.14 or v > 0.92 or s < 0.18:
            continue
        bucket = int(h * 24) % 24
        weight = s * (1.0 - abs(v - 0.55))
        entry = buckets.get(bucket, [0.0, 0.0, 0.0, 0.0])
        entry[0] += weight
        entry[1] += r * weight
        entry[2] += g * weight
        entry[3] += b * weight
        buckets[bucket] = entry

    total_pixels = len(pixels)
    colored_weight = sum(x[0] for x in buckets.values())
    if not buckets or colored_weight < total_pixels * 0.006:
        return default, "#26262b" if mode == "dark" else "#f5f5f2", True

    best = max(buckets.values(), key=lambda x: x[0])
    r = best[1] / best[0] / 255.0
    g = best[2] / best[0] / 255.0
    b = best[3] / best[0] / 255.0
    h, s, v = colorsys.rgb_to_hsv(r, g, b)

    if mode == "paper":
        accent_rgb = colorsys.hsv_to_rgb(h, max(0.45, min(0.82, s)), max(0.32, min(0.58, v)))
        glow_rgb = colorsys.hsv_to_rgb(h, min(0.35, s * 0.5), 0.92)
    else:
        accent_rgb = colorsys.hsv_to_rgb(h, max(0.38, min(0.78, s)), max(0.68, min(0.92, v)))
        glow_rgb = colorsys.hsv_to_rgb(h, max(0.32, min(0.68, s)), 0.28)

    def to_hex(rgb):
        return "#{:02x}{:02x}{:02x}".format(
            int(round(rgb[0] * 255)),
            int(round(rgb[1] * 255)),
            int(round(rgb[2] * 255)),
        )

    return to_hex(accent_rgb), to_hex(glow_rgb), False


def download_cover(url, dest_path):
    data, _, _ = fetch_bytes(url)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(data)


def load_urls_file(path):
    if not path.exists():
        print(f"  [warn] urls file not found: {path}")
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        out.append(s)
    return out


def normalize_date_sort(date_str, year):
    if date_str:
        for fmt in ("%d %b %Y %H:%M:%S %Z", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ"):
            try:
                return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return f"{year}-01-01" if year else "0000-00-00"


def check_links(releases):
    print("\nChecking streaming links (titles & status):")
    for key, rel in releases.items():
        title = rel.get("title", key)
        print(f"\n• {title} ({key})")
        for plat in PLATFORM_ORDER:
            url = rel.get("links", {}).get(plat)
            if not url:
                continue
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    status = resp.status
                    note = ""
                    if plat in ("youtube_music", "spotify", "apple", "tidal"):
                        body = resp.read(200_000).decode("utf-8", errors="replace")
                        p = MetaExtractor()
                        p.feed(body)
                        page_title = p.meta.get("og:title") or p.title
                        if page_title:
                            note = f' -> "{page_title[:70]}"'
                    print(f"  [{status}] {plat}: {url}{note}")
            except urllib.error.HTTPError as exc:
                print(f"  [{exc.code}] {plat}: {url}  <-- CHECK")
            except Exception as exc:
                print(f"  [ERR] {plat}: {url} ({exc})")


def build_css():
    return """
:root {
  --bg: #0b0b0d;
  --surface: #131317;
  --surface-elev: #1b1b21;
  --ink: #f0f0f2;
  --muted: #9a9aa4;
  --line: rgba(255, 255, 255, 0.12);
  --accent: #b8b8c0;
  --glow: rgba(184, 184, 192, 0.14);
  --cover-border: rgba(255, 255, 255, 0.08);
  --cover-filter: none;
  --shadow: 0 18px 46px rgba(0, 0, 0, 0.52);
  --radius: 6px;
}

body.theme-paper {
  --bg: #f5f5f2;
  --surface: #ffffff;
  --surface-elev: #ecece6;
  --ink: #141414;
  --muted: #5b5b5e;
  --line: rgba(20, 20, 20, 0.15);
  --cover-border: rgba(20, 20, 20, 0.14);
  --shadow: 0 14px 34px rgba(20, 20, 20, 0.09);
}

body.theme-mono {
  --bg: #0a0a0b;
  --surface: #121214;
  --surface-elev: #1b1b1e;
  --ink: #efefef;
  --muted: #96969a;
  --line: rgba(255, 255, 255, 0.14);
  --accent: #d4d4d8;
  --glow: rgba(220, 220, 225, 0.1);
  --cover-filter: grayscale(100%);
}

*, *::before, *::after { box-sizing: border-box; }

html, body {
  margin: 0;
  padding: 0;
  min-height: 100%;
  background: var(--bg);
  color: var(--ink);
  font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  line-height: 1.45;
  -webkit-font-smoothing: antialiased;
}

body {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  background-image: radial-gradient(circle at 50% 38%, var(--glow) 0%, transparent 58%);
  background-attachment: fixed;
}

a { color: inherit; }

/* Header */
.site-header {
  position: sticky;
  top: 0;
  z-index: 40;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px clamp(16px, 4vw, 36px);
  background: color-mix(in srgb, var(--bg) 82%, transparent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom: 1px solid color-mix(in srgb, var(--line) 55%, transparent);
}

.brand {
  text-decoration: none;
  font-size: 0.92rem;
  font-weight: 700;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  white-space: nowrap;
}

.header-title {
  font-size: 0.85rem;
  color: var(--muted);
  letter-spacing: 0.04em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 0 14px;
}

.menu-btn {
  appearance: none;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: 0.8rem;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
  transition: border-color 0.2s, color 0.2s;
  white-space: nowrap;
}

.menu-btn:hover,
.menu-btn:focus-visible {
  border-color: var(--accent);
  color: var(--accent);
  outline: none;
}

/* Slide-out Drawer */
.drawer-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(0, 0, 0, 0.56);
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.22s ease;
}

.drawer-backdrop.open {
  opacity: 1;
  pointer-events: auto;
}

.drawer {
  position: fixed;
  top: 0;
  right: 0;
  z-index: 70;
  width: min(320px, 86vw);
  height: 100vh;
  background: var(--surface);
  border-left: 1px solid var(--line);
  padding: 20px 22px 28px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  transform: translateX(100%);
  transition: transform 0.24s cubic-bezier(0.22, 1, 0.36, 1);
  overflow-y: auto;
}

.drawer.open { transform: translateX(0); }

.drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}

.drawer-label {
  font-size: 0.72rem;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
}

.drawer-close {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--ink);
  font-size: 1.5rem;
  line-height: 1;
  cursor: pointer;
  padding: 4px 6px;
}

.drawer-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 18px 0;
}

.drawer-nav a {
  text-decoration: none;
  padding: 9px 10px;
  border-radius: var(--radius);
  font-size: 0.98rem;
  line-height: 1.3;
  color: var(--ink);
  opacity: 0.82;
  transition: background 0.18s, color 0.18s, opacity 0.18s;
}

.drawer-nav a:hover,
.drawer-nav a:focus-visible {
  background: var(--surface-elev);
  color: var(--accent);
  opacity: 1;
  outline: none;
}

.drawer-nav a[aria-current="page"] {
  opacity: 1;
  color: var(--accent);
  font-weight: 600;
  background: color-mix(in srgb, var(--accent) 10%, transparent);
}

.drawer-links {
  border-top: 1px solid var(--line);
  padding-top: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.drawer-group-label {
  font-size: 0.68rem;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
  margin-bottom: 6px;
}

/* Main */
.page-main {
  flex: 1;
  width: 100%;
  max-width: 1180px;
  margin: 0 auto;
  padding: clamp(24px, 4vw, 48px) clamp(16px, 4vw, 36px) clamp(36px, 5vw, 64px);
  display: flex;
  flex-direction: column;
}

.page-heading {
  text-align: center;
  margin: 0 0 clamp(22px, 3vw, 36px);
}

.page-heading h1 {
  margin: 0;
  font-size: clamp(1.35rem, 2.8vw, 2.1rem);
  font-weight: 600;
  letter-spacing: -0.015em;
}

/* Shared card sleeve */
.sleeve-btn {
  appearance: none;
  background: none;
  border: none;
  padding: 0;
  margin: 0;
  color: inherit;
  font: inherit;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  width: 100%;
}

.sleeve-art-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 1 / 1;
  border-radius: var(--radius);
  overflow: hidden;
  background: var(--surface-elev);
  border: 1px solid var(--cover-border);
  box-shadow: var(--shadow);
  transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1), border-color 0.24s, box-shadow 0.28s;
}

.sleeve-art-wrap img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  filter: var(--cover-filter);
}

.sleeve-btn:hover .sleeve-art-wrap,
.sleeve-btn:focus-visible .sleeve-art-wrap {
  transform: translateY(-4px) scale(1.015);
  border-color: var(--accent);
}

.sleeve-btn:focus-visible { outline: none; }

.sleeve-meta {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}

.sleeve-title {
  font-size: 0.92rem;
  font-weight: 600;
  line-height: 1.3;
}

.sleeve-sub {
  font-size: 0.76rem;
  color: var(--muted);
  letter-spacing: 0.03em;
}

/* Orbit layout */
.orbit-wrap {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}

.orbit-stage {
  position: relative;
  width: 100%;
  min-height: clamp(520px, 72vh, 740px);
}

.orbit-lines {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  z-index: 1;
}

.orbit-lines line {
  stroke: var(--accent);
  stroke-opacity: 0.28;
  stroke-width: 1;
}

.orbit-node {
  position: absolute;
  z-index: 2;
  transform: translate(-50%, -50%);
  will-change: transform;
}

.orbit-hub {
  left: 50%;
  top: 50%;
  width: clamp(196px, min(22vw, 33vh), 295px);
  z-index: 3;
}

.orbit-hub .sleeve-title {
  font-size: 1.08rem;
}

.orbit-sat {
  width: clamp(104px, min(11.5vw, 17vh), 148px);
}

.orbit-sat .sleeve-title {
  font-size: 0.8rem;
}

.orbit-sat .sleeve-sub {
  font-size: 0.7rem;
}

.orbit-drift {
  animation: drift var(--drift-dur, 11s) ease-in-out var(--drift-delay, 0s) infinite alternate;
}

.orbit-stage.solo {
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: clamp(8px, 2vh, 24px) 0;
}

.orbit-stage.solo .orbit-hub {
  position: relative;
  left: auto;
  top: auto;
  transform: none;
  width: clamp(280px, min(86vw, 56vh), 500px);
}

.orbit-stage.solo .sleeve-title {
  font-size: clamp(1.12rem, 2.2vw, 1.38rem);
}

.orbit-stage.solo .sleeve-sub {
  font-size: 0.84rem;
}

@keyframes drift {
  0% { transform: translate(0, 0); }
  50% { transform: translate(var(--dx, 5px), var(--dy, -6px)); }
  100% { transform: translate(calc(var(--dx, 5px) * -0.7), calc(var(--dy, -6px) * 0.8)); }
}

/* Showcase layout */
.showcase-grid {
  flex: 1;
  display: grid;
  align-content: center;
  gap: clamp(24px, 4vw, 48px);
  grid-template-columns: repeat(var(--cols, 3), minmax(0, 1fr));
  max-width: 1020px;
  width: 100%;
  margin: 0 auto;
}

.showcase-grid .sleeve-title {
  font-size: 1rem;
}

/* Grid layout */
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-bottom: 26px;
}

.filter-chip {
  appearance: none;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: 0.78rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  padding: 6px 14px;
  border-radius: 999px;
  cursor: pointer;
  transition: color 0.18s, border-color 0.18s, background 0.18s;
}

.filter-chip:hover,
.filter-chip.active {
  color: var(--ink);
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 12%, transparent);
}

.release-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(195px, 1fr));
  gap: clamp(18px, 2.8vw, 30px);
}

.release-grid .hidden { display: none; }

/* Icon rows */
.icon-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.icon-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 999px;
  border: 1px solid transparent;
  color: var(--muted);
  text-decoration: none;
  transition: color 0.18s, border-color 0.18s, background 0.18s;
}

.icon-link svg {
  width: 16px;
  height: 16px;
  fill: currentColor;
}

.icon-link:hover,
.icon-link:focus-visible {
  color: var(--accent);
  border-color: var(--line);
  background: var(--surface-elev);
  outline: none;
}

/* Footer */
.site-footer {
  border-top: 1px solid color-mix(in srgb, var(--line) 55%, transparent);
  padding: 16px clamp(16px, 4vw, 36px);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 24px;
}

.footer-group {
  display: flex;
  align-items: center;
  gap: 6px;
}

.footer-label {
  font-size: 0.68rem;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--muted);
  margin-right: 4px;
}

/* Modal */
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 90;
  background: rgba(0, 0, 0, 0.72);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  display: none;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.modal-backdrop.open { display: flex; }

.modal {
  position: relative;
  width: min(560px, 100%);
  max-height: 92vh;
  overflow-y: auto;
  background: var(--surface);
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 20px;
  box-shadow: 0 26px 80px rgba(0, 0, 0, 0.55);
}

.modal-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.modal-title {
  margin: 0;
  font-size: 1.25rem;
  font-weight: 600;
  line-height: 1.25;
}

.modal-sub {
  margin: 4px 0 0;
  font-size: 0.8rem;
  color: var(--muted);
}

.modal-close {
  appearance: none;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink);
  width: 34px;
  height: 34px;
  border-radius: 999px;
  font-size: 1.2rem;
  line-height: 1;
  cursor: pointer;
  flex-shrink: 0;
}

.modal-close:hover { border-color: var(--accent); color: var(--accent); }

.modal-player {
  width: 100%;
  margin-bottom: 16px;
  border-radius: var(--radius);
  overflow: hidden;
  background: var(--surface-elev);
}

.modal-player iframe {
  display: block;
  width: 100%;
  border: 0;
}

.modal-art-fallback {
  width: 100%;
  aspect-ratio: 1 / 1;
  max-width: 320px;
  margin: 0 auto;
  display: block;
  object-fit: cover;
  filter: var(--cover-filter);
}

.modal-links {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.plat-btn {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  text-decoration: none;
  font-size: 0.82rem;
  font-weight: 500;
  padding: 8px 13px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: transparent;
  color: var(--ink);
  transition: border-color 0.18s, color 0.18s, background 0.18s;
}

.plat-btn svg {
  width: 15px;
  height: 15px;
  fill: currentColor;
}

.plat-btn:hover,
.plat-btn:focus-visible {
  border-color: var(--accent);
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 10%, transparent);
  outline: none;
}

.modal-util {
  display: flex;
  justify-content: flex-end;
}

.copy-link-btn {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: 0.76rem;
  cursor: pointer;
  padding: 4px 2px;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.copy-link-btn:hover { color: var(--accent); }

/* Mobile compact constellation + responsive grids */
@media (max-width: 760px) {
  .header-title { display: none; }

  .orbit-lines { display: none; }

  .orbit-stage:not(.solo) {
    min-height: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 28px;
    padding: 8px 0 18px;
  }

  .orbit-stage:not(.solo) .orbit-node {
    position: relative;
    left: auto !important;
    top: auto !important;
    transform: none !important;
  }

  .orbit-stage:not(.solo) .orbit-hub {
    width: min(70vw, 260px);
  }

  .orbit-sat-tray {
    width: 100%;
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 16px 14px;
  }

  .orbit-stage:not(.solo) .orbit-sat {
    width: clamp(92px, 28vw, 128px);
  }

  .showcase-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .release-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .site-footer {
    justify-content: center;
  }
}

@media (max-width: 480px) {
  .showcase-grid {
    grid-template-columns: 1fr;
    max-width: 300px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .orbit-drift { animation: none; }
  .sleeve-art-wrap, .drawer, .drawer-backdrop { transition: none; }
}
""".strip() + "\n"


def build_js():
    return r"""
(() => {
  const dataEl = document.getElementById("page-data");
  const pageData = dataEl ? JSON.parse(dataEl.textContent) : { releases: {}, icons: {}, labels: {}, order: [] };
  const RELEASES = pageData.releases || {};
  const ICONS = pageData.icons || {};
  const LABELS = pageData.labels || {};
  const ORDER = pageData.order || [];
  const IS_PAPER = document.body.classList.contains("theme-paper");
  const ACCENT = (pageData.accent || "b8b8c0").replace("#", "");
  const BGCOL = IS_PAPER ? "f5f5f2" : "131317";

  // Drawer
  const menuBtn = document.querySelector(".menu-btn");
  const drawer = document.querySelector(".drawer");
  const drawerBg = document.querySelector(".drawer-backdrop");
  const drawerClose = document.querySelector(".drawer-close");

  function setDrawer(open) {
    if (!drawer) return;
    drawer.classList.toggle("open", open);
    drawerBg.classList.toggle("open", open);
    drawer.setAttribute("aria-hidden", open ? "false" : "true");
    if (menuBtn) menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
    if (open && drawerClose) drawerClose.focus();
    else if (!open && menuBtn) menuBtn.focus();
  }

  if (menuBtn) menuBtn.addEventListener("click", () => setDrawer(true));
  if (drawerClose) drawerClose.addEventListener("click", () => setDrawer(false));
  if (drawerBg) drawerBg.addEventListener("click", () => setDrawer(false));

  // Filter chips (grid layout)
  const chips = document.querySelectorAll(".filter-chip");
  const gridItems = document.querySelectorAll(".release-grid [data-kind]");
  chips.forEach((chip) => {
    chip.addEventListener("click", () => {
      chips.forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      const filter = chip.dataset.filter;
      gridItems.forEach((item) => {
        const show = filter === "all" || item.dataset.kind === filter;
        item.classList.toggle("hidden", !show);
      });
    });
  });

  // Orbit layout + dynamic SVG tethers + subtle pointer parallax
  const stage = document.querySelector(".orbit-stage");
  if (stage && !stage.classList.contains("solo")) {
    const svg = stage.querySelector(".orbit-lines");
    const hub = stage.querySelector(".orbit-hub");
    const sats = Array.from(stage.querySelectorAll(".orbit-sat"));
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const isDesktop = () => window.matchMedia("(min-width: 761px)").matches;
    let pointerX = 0;
    let pointerY = 0;

    const lines = sats.map(() => {
      const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
      svg.appendChild(line);
      return line;
    });

    let chosenLayout = null;

    function rayBoxDist(rad, hw, hh) {
      const c = Math.abs(Math.cos(rad));
      const s = Math.abs(Math.sin(rad));
      const tx = c > 1e-6 ? hw / c : 1e9;
      const ty = s > 1e-6 ? hh / s : 1e9;
      return Math.min(tx, ty);
    }

    function rectsOverlap(a, b, pad) {
      return !(a.r + pad < b.l || a.l - pad > b.r || a.b + pad < b.t || a.t - pad > b.b);
    }

    function circularDist(a, b) {
      const d = Math.abs(a - b) % 360;
      return Math.min(d, 360 - d);
    }

    function measureOrbitBoxes(stageRect) {
      const hubRect = hub.getBoundingClientRect();
      const hubW = hubRect.width || 240;
      const hubH = hubRect.height || 290;
      const satSizes = sats.map((el) => {
        const r = el.getBoundingClientRect();
        return { w: r.width || 130, h: r.height || 175 };
      });
      return { W: stageRect.width, H: stageRect.height, hubW, hubH, satSizes };
    }

    function tryPos(angleDeg, extra, boxes, satSize, margin) {
      const cx = boxes.W / 2;
      const cy = boxes.H / 2;
      const rad = (angleDeg * Math.PI) / 180;
      const maxRx = Math.max(1, cx - satSize.w / 2 - 12);
      const maxRy = Math.max(1, cy - satSize.h / 2 - 12);
      const minR =
        rayBoxDist(rad, boxes.hubW / 2, boxes.hubH / 2) +
        rayBoxDist(rad, satSize.w / 2, satSize.h / 2) +
        margin;
      const maxR = rayBoxDist(rad, maxRx, maxRy);
      if (maxR < minR) return null;
      const r = minR + extra * (maxR - minR);
      return { x: cx + Math.cos(rad) * r, y: cy + Math.sin(rad) * r };
    }

    function toRect(pos, satSize) {
      return {
        l: pos.x - satSize.w / 2,
        r: pos.x + satSize.w / 2,
        t: pos.y - satSize.h / 2,
        b: pos.y + satSize.h / 2,
      };
    }

    function chooseRandomLayout(boxes) {
      const count = sats.length;
      const cx = boxes.W / 2;
      const cy = boxes.H / 2;
      const hubRect = {
        l: cx - boxes.hubW / 2,
        r: cx + boxes.hubW / 2,
        t: cy - boxes.hubH / 2,
        b: cy + boxes.hubH / 2,
      };
      const margin = 26;

      if (count === 2) {
        const valid0 = [];
        for (let deg = 0; deg < 360; deg += 5) {
          if (tryPos(deg, 0, boxes, boxes.satSizes[0], margin)) valid0.push(deg);
        }
        const valid1 = [];
        for (let deg = 0; deg < 360; deg += 5) {
          if (tryPos(deg, 0, boxes, boxes.satSizes[1], margin)) valid1.push(deg);
        }
        for (let attempt = 0; attempt < 80; attempt++) {
          if (!valid0.length || !valid1.length) break;
          const a0 = valid0[Math.floor(Math.random() * valid0.length)];
          const peers = valid1.filter((deg) => {
            const d = circularDist(deg, a0);
            return d >= 75 && d <= 155;
          });
          if (!peers.length) continue;
          const a1 = peers[Math.floor(Math.random() * peers.length)];
          const e0 = 0.1 + Math.random() * 0.45;
          const e1 = 0.1 + Math.random() * 0.45;
          const p0 = tryPos(a0, e0, boxes, boxes.satSizes[0], margin);
          const p1 = tryPos(a1, e1, boxes, boxes.satSizes[1], margin);
          if (!p0 || !p1) continue;
          const r0 = toRect(p0, boxes.satSizes[0]);
          const r1 = toRect(p1, boxes.satSizes[1]);
          if (
            !rectsOverlap(hubRect, r0, 10) &&
            !rectsOverlap(hubRect, r1, 10) &&
            !rectsOverlap(r0, r1, 18)
          ) {
            return [{ angle: a0, extra: e0 }, { angle: a1, extra: e1 }];
          }
        }
        return [{ angle: 180, extra: 0.25 }, { angle: 0, extra: 0.25 }];
      }

      if (count === 3 || count === 4) {
        const base = Math.random() * 360;
        for (let attempt = 0; attempt < 40; attempt++) {
          const picked = [];
          const rects = [];
          let ok = true;
          for (let i = 0; i < count; i++) {
            const angle = (base + (360 / count) * i + (Math.random() * 32 - 16) + 360) % 360;
            const extra = 0.12 + Math.random() * 0.42;
            const p = tryPos(angle, extra, boxes, boxes.satSizes[i], margin);
            if (!p) { ok = false; break; }
            const rc = toRect(p, boxes.satSizes[i]);
            if (rectsOverlap(hubRect, rc, 8) || rects.some((prev) => rectsOverlap(prev, rc, 14))) {
              ok = false;
              break;
            }
            picked.push({ angle, extra });
            rects.push(rc);
          }
          if (ok) return picked;
        }
        return sats.map((_, i) => ({ angle: (base + (360 / count) * i) % 360, extra: 0.25 }));
      }

      return null;
    }

    function placeDesktop() {
      const count = sats.length;
      if (!isDesktop()) {
        sats.forEach((el) => {
          el.style.left = "";
          el.style.top = "";
          el.style.transform = "";
        });
        return;
      }

      if (count >= 5 || count === 1) {
        const startDeg = -90;
        sats.forEach((el, idx) => {
          const angleDeg = startDeg + (360 / count) * idx;
          const rad = (angleDeg * Math.PI) / 180;
          const rx = 36;
          const ry = 35;
          const jitterX = count >= 4 ? (idx % 2 === 0 ? 1.5 : -1.5) : 0;
          const jitterY = count >= 4 ? (idx % 2 === 0 ? -1.2 : 1.4) : 0;
          const x = 50 + Math.cos(rad) * rx + jitterX;
          const y = 50 + Math.sin(rad) * ry + jitterY;
          el.dataset.bx = String(x);
          el.dataset.by = String(y);
          el.dataset.depth = String(0.6 + (idx % 3) * 0.35);
          el.style.left = `${x}%`;
          el.style.top = `${y}%`;
        });
        return;
      }

      const stageRect = stage.getBoundingClientRect();
      if (!stageRect.width || !stageRect.height) return;
      const boxes = measureOrbitBoxes(stageRect);
      if (!chosenLayout || chosenLayout.length !== count) {
        chosenLayout = chooseRandomLayout(boxes);
      }

      sats.forEach((el, idx) => {
        const spec = chosenLayout[idx];
        const pos =
          tryPos(spec.angle, spec.extra, boxes, boxes.satSizes[idx], 26) ||
          tryPos(spec.angle, 0, boxes, boxes.satSizes[idx], 12);
        const cx = boxes.W / 2;
        const cy = boxes.H / 2;
        const px = pos
          ? pos.x
          : cx + Math.cos((spec.angle * Math.PI) / 180) * Math.max(1, cx - boxes.satSizes[idx].w / 2 - 12);
        const py = pos
          ? pos.y
          : cy + Math.sin((spec.angle * Math.PI) / 180) * Math.max(1, cy - boxes.satSizes[idx].h / 2 - 12);
        const xPct = (px / boxes.W) * 100;
        const yPct = (py / boxes.H) * 100;
        el.dataset.bx = String(xPct);
        el.dataset.by = String(yPct);
        el.dataset.depth = String(0.6 + (idx % 3) * 0.35);
        el.style.left = `${xPct.toFixed(2)}%`;
        el.style.top = `${yPct.toFixed(2)}%`;
      });
    }

    function updateLines() {
      const rect = stage.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      svg.setAttribute("viewBox", `0 0 ${rect.width} ${rect.height}`);
      const hArt = hub.querySelector(".sleeve-art-wrap").getBoundingClientRect();
      const hx = hArt.left + hArt.width / 2 - rect.left;
      const hy = hArt.top + hArt.height / 2 - rect.top;

      sats.forEach((sat, i) => {
        const sArt = sat.querySelector(".sleeve-art-wrap").getBoundingClientRect();
        const sx = sArt.left + sArt.width / 2 - rect.left;
        const sy = sArt.top + sArt.height / 2 - rect.top;
        lines[i].setAttribute("x1", hx.toFixed(1));
        lines[i].setAttribute("y1", hy.toFixed(1));
        lines[i].setAttribute("x2", sx.toFixed(1));
        lines[i].setAttribute("y2", sy.toFixed(1));
      });
    }

    function tick() {
      if (isDesktop() && !reduced) {
        sats.forEach((sat) => {
          const d = parseFloat(sat.dataset.depth || "0.8");
          const px = pointerX * 12 * d;
          const py = pointerY * 10 * d;
          sat.style.transform = `translate(calc(-50% + ${px.toFixed(1)}px), calc(-50% + ${py.toFixed(1)}px))`;
        });
      }
      updateLines();
      if (!document.hidden && !reduced) {
        requestAnimationFrame(tick);
      }
    }

    window.addEventListener("pointermove", (e) => {
      if (!isDesktop() || reduced) return;
      pointerX = (e.clientX / window.innerWidth) * 2 - 1;
      pointerY = (e.clientY / window.innerHeight) * 2 - 1;
    }, { passive: true });

    window.addEventListener("resize", () => {
      placeDesktop();
      updateLines();
    });

    placeDesktop();
    updateLines();
    window.addEventListener("load", () => {
      placeDesktop();
      updateLines();
    }, { once: true });
    if (!reduced) {
      requestAnimationFrame(tick);
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) requestAnimationFrame(tick);
      });
    }
  }

  // Modal + lazy Bandcamp player + deep linking
  const modalBg = document.getElementById("release-modal");
  const mTitle = modalBg ? modalBg.querySelector(".modal-title") : null;
  const mSub = modalBg ? modalBg.querySelector(".modal-sub") : null;
  const mPlayer = modalBg ? modalBg.querySelector(".modal-player") : null;
  const mLinks = modalBg ? modalBg.querySelector(".modal-links") : null;
  const mClose = modalBg ? modalBg.querySelector(".modal-close") : null;
  const mCopy = modalBg ? modalBg.querySelector(".copy-link-btn") : null;
  let lastTrigger = null;
  let activeKey = "";

  function openRelease(key, triggerEl) {
    const rel = RELEASES[key];
    if (!rel || !modalBg) return;
    activeKey = key;
    lastTrigger = triggerEl || document.activeElement;

    mTitle.textContent = rel.title || key;
    const parts = [];
    if (rel.year) parts.push(rel.year);
    if (rel.release_type) parts.push(rel.release_type);
    mSub.textContent = parts.join(" · ");

    mPlayer.innerHTML = "";
    if (rel.embed_type && rel.embed_id) {
      const isAlbum = rel.embed_type === "album" && (rel.track_count || 0) > 1;
      const height = isAlbum ? 400 : 120;
      const tracklistParam = isAlbum ? "tracklist=true/artwork=small/" : "tracklist=false/artwork=small/";
      const src = `https://bandcamp.com/EmbeddedPlayer/${rel.embed_type}=${rel.embed_id}/size=large/bgcol=${BGCOL}/linkcol=${ACCENT}/${tracklistParam}transparent=true/#`;
      const iframe = document.createElement("iframe");
      iframe.src = src;
      iframe.height = String(height);
      iframe.title = `${rel.title} player`;
      iframe.loading = "lazy";
      iframe.seamless = true;
      mPlayer.appendChild(iframe);
    } else if (rel.cover) {
      const img = document.createElement("img");
      img.src = rel.cover;
      img.alt = rel.title;
      img.className = "modal-art-fallback";
      mPlayer.appendChild(img);
    }

    mLinks.innerHTML = "";
    ORDER.forEach((plat) => {
      const url = rel.links && rel.links[plat];
      if (!url) return;
      const a = document.createElement("a");
      a.className = "plat-btn";
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.innerHTML = `${ICONS[plat] || ""}<span>${LABELS[plat] || plat}</span>`;
      mLinks.appendChild(a);
    });

    if (mCopy) mCopy.textContent = "Copy link";
    modalBg.classList.add("open");
    modalBg.setAttribute("aria-hidden", "false");
    history.replaceState(null, "", `#${encodeURIComponent(key)}`);
    if (mClose) mClose.focus();
  }

  function closeModal() {
    if (!modalBg || !modalBg.classList.contains("open")) return;
    modalBg.classList.remove("open");
    modalBg.setAttribute("aria-hidden", "true");
    mPlayer.innerHTML = "";
    activeKey = "";
    if (window.location.hash) {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    if (lastTrigger && typeof lastTrigger.focus === "function") lastTrigger.focus();
  }

  document.querySelectorAll("[data-release]").forEach((btn) => {
    btn.addEventListener("click", () => openRelease(btn.dataset.release, btn));
  });

  if (mClose) mClose.addEventListener("click", closeModal);
  if (modalBg) {
    modalBg.addEventListener("click", (e) => {
      if (e.target === modalBg) closeModal();
    });
  }

  if (mCopy) {
    mCopy.addEventListener("click", async () => {
      if (!activeKey) return;
      const shareUrl = `${window.location.origin}${window.location.pathname}#${encodeURIComponent(activeKey)}`;
      try {
        await navigator.clipboard.writeText(shareUrl);
        mCopy.textContent = "Copied";
      } catch {
        mCopy.textContent = shareUrl;
      }
    });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (modalBg && modalBg.classList.contains("open")) closeModal();
      else if (drawer && drawer.classList.contains("open")) setDrawer(false);
    }
  });

  // Auto-open release from deep link hash
  const initialHash = decodeURIComponent((window.location.hash || "").replace(/^#/, ""));
  if (initialHash && RELEASES[initialHash]) {
    openRelease(initialHash);
  }
})();
""".strip() + "\n"


def render_icon_row(items):
    out = []
    for item in items:
        pid = item["id"]
        label = html.escape(item.get("label") or PLATFORM_LABELS.get(pid, pid))
        url = html.escape(item["url"])
        svg = ICONS.get(pid, "")
        out.append(
            f'<a class="icon-link" href="{url}" target="_blank" rel="noopener noreferrer" '
            f'aria-label="{label}" title="{label}">{svg}</a>'
        )
    return "".join(out)


def render_sleeve(key, rel, extra_classes="", drift_idx=None, include_kind=False):
    title = html.escape(rel.get("title") or key)
    cover = html.escape(rel.get("cover") or "")
    sub_parts = []
    if rel.get("year"):
        sub_parts.append(str(rel["year"]))
    if rel.get("release_type"):
        sub_parts.append(str(rel["release_type"]))
    sub = html.escape(" · ".join(sub_parts))
    kind = "single" if rel.get("release_type") == "Single" else "release"
    kind_attr = f' data-kind="{kind}"' if include_kind else ""
    img_html = f'<img src="{cover}" alt="{title}" loading="lazy" />' if cover else ""
    sub_html = f'<span class="sleeve-sub">{sub}</span>' if sub else ""
    btn = (
        f'<button type="button" class="sleeve-btn" data-release="{html.escape(key)}">'
        f'<div class="sleeve-art-wrap">{img_html}</div>'
        f'<div class="sleeve-meta"><span class="sleeve-title">{title}</span>'
        f"{sub_html}</div>"
        f"</button>"
    )
    if drift_idx is not None:
        dx = [6, -7, 5, -5, 7, -6][drift_idx % 6]
        dy = [-7, 5, 7, -6, -5, 6][drift_idx % 6]
        dur = [10, 12.5, 11.2, 13.4, 10.8, 12.0][drift_idx % 6]
        delay = -(drift_idx * 1.7)
        style = f"--dx:{dx}px;--dy:{dy}px;--drift-dur:{dur}s;--drift-delay:{delay:.1f}s;"
        return f'<div class="orbit-node {extra_classes}" style="{style}"><div class="orbit-drift">{btn}</div></div>'
    if extra_classes:
        return f'<div class="{extra_classes}"{kind_attr}>{btn}</div>'
    return f'<div{kind_attr}>{btn}</div>'


def write_redirect(from_path, to_path, label, base_url):
    rel_dir = from_path.strip("/")
    if not rel_dir:
        return
    dest_dir = ROOT / rel_dir
    dest_dir.mkdir(parents=True, exist_ok=True)
    canonical = base_url.rstrip("/") + (to_path if to_path.startswith("/") else f"/{to_path}")
    target = to_path if to_path.startswith("/") else f"/{to_path}"
    safe_label = html.escape(label)
    safe_target = html.escape(target)
    safe_canonical = html.escape(canonical)
    doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_label}</title>
  <link rel="canonical" href="{safe_canonical}" />
  <meta http-equiv="refresh" content="0; url={safe_target}" />
  <script>window.location.replace({json.dumps(target)} + window.location.search + window.location.hash);</script>
  <style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#0a0a0b;color:#efefef;font-family:system-ui,sans-serif}}a{{color:#d4d4d8}}</style>
</head>
<body>
  <p>Redirecting to <a href="{safe_target}">{safe_label}</a>&hellip;</p>
</body>
</html>
"""
    (dest_dir / "index.html").write_text(doc, encoding="utf-8")


def page_href(path):
    p = "/" + path.strip("/")
    return "/" if p == "/" else p + "/"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="Re-fetch metadata and covers")
    ap.add_argument("--check-links", action="store_true", help="Check streaming URLs & print playlist titles")
    args = ap.parse_args()

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    site = cfg["site"]
    base_url = site.get("base_url", "https://webb.tj").rstrip("/")
    assets_name = site.get("assets_dir", "page-assets").strip("/")
    assets_dir = ROOT / assets_name
    covers_dir = assets_dir / "covers"
    cache_dir = assets_dir / "cache"
    cache_path = cache_dir / "releases.json"
    assets_dir.mkdir(parents=True, exist_ok=True)
    covers_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    # Normalize links in-memory
    releases_cfg = dict(cfg.get("releases", {}))
    for key, entry in releases_cfg.items():
        links = entry.get("links", {})
        entry["links"] = {plat: clean_url(plat, u) for plat, u in links.items() if u}

    # Expand urls_file pages (e.g. Creepy Christmas -> urls.txt)
    page_url_keys = {}
    for page in cfg.get("pages", []):
        urls_file = page.get("urls_file")
        if not urls_file:
            continue
        p_slug = page["path"].strip("/") or "home"
        keys = []
        for raw_url in load_urls_file(ROOT / urls_file):
            bc = clean_url("bandcamp", raw_url)
            slug = re.sub(r"[^a-z0-9-]+", "-", bc.rstrip("/").split("/")[-1].lower()).strip("-")
            rkey = f"{p_slug}-{slug}"
            if rkey not in releases_cfg:
                releases_cfg[rkey] = {"links": {"bandcamp": bc}}
            keys.append(rkey)
        page_url_keys[page["path"]] = keys

    # Load cache
    cache = {}
    if cache_path.exists() and not args.refresh:
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    # Populate metadata + covers
    resolved = {}
    for key, entry in releases_cfg.items():
        links = entry.get("links", {})
        bc_url = links.get("bandcamp", "")
        cached = cache.get(key)
        if cached and not args.refresh and cached.get("bandcamp_url") == bc_url:
            meta = dict(cached)
        else:
            print(f"Fetching: {key}")
            meta = {"bandcamp_url": bc_url}
            if bc_url:
                try:
                    meta.update(scrape_bandcamp(bc_url))
                except Exception as exc:
                    print(f"  [warn] Bandcamp scrape failed for {bc_url}: {exc}")

        if entry.get("title"):
            meta["title"] = entry["title"]
        if not meta.get("title"):
            meta["title"] = key.replace("-", " ").title()

        cover_file = covers_dir / f"{key}.jpg"
        if args.refresh or not cover_file.exists():
            cover_url = ""
            if entry.get("cover_source") == "apple" and links.get("apple"):
                cover_url = fetch_apple_cover(links["apple"]) or ""
            if not cover_url and entry.get("cover_source") in ("apple", "spotify") and links.get("spotify"):
                cover_url = fetch_og_image(links["spotify"]) or ""
            if not cover_url:
                cover_url = meta.get("cover_url", "")
            if cover_url:
                try:
                    download_cover(cover_url, cover_file)
                    meta["cover_source_url"] = cover_url
                except Exception as exc:
                    print(f"  [warn] Cover download failed for {key}: {exc}")

        meta["links"] = links
        meta["cover"] = f"/{assets_name}/covers/{key}.jpg" if cover_file.exists() else ""
        meta["sort_date"] = normalize_date_sort(meta.get("date", ""), meta.get("year", ""))

        accent_dark, glow_dark, is_neutral = extract_palette(cover_file, mode="dark")
        accent_paper, glow_paper, _ = extract_palette(cover_file, mode="paper")
        meta["palette"] = {
            "dark_accent": accent_dark,
            "dark_glow": glow_dark,
            "paper_accent": accent_paper,
            "paper_glow": glow_paper,
            "neutral": is_neutral,
        }
        cache[key] = {k: v for k, v in meta.items() if k != "links"}
        resolved[key] = meta

    cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Shared CSS / JS
    css_text = build_css()
    js_text = build_js()
    (assets_dir / "site.css").write_text(css_text, encoding="utf-8")
    (assets_dir / "site.js").write_text(js_text, encoding="utf-8")
    css_ver = hashlib.sha256(css_text.encode("utf-8")).hexdigest()[:8]
    js_ver = hashlib.sha256(js_text.encode("utf-8")).hexdigest()[:8]

    # Nav + Footer HTML pieces
    nav_pages = [p for p in cfg["pages"] if p.get("in_nav", True)]
    streaming_icons = render_icon_row(site.get("streaming", []))
    social_icons = render_icon_row(site.get("socials", []))

    colors_lines = ["# Extracted Palette Reference", ""]
    if not HAS_PIL:
        colors_lines.append("> Note: Install Pillow (`pkg install python-pillow`) for cover color extraction.")
        colors_lines.append("")

    # Build pages
    for page in cfg["pages"]:
        raw_path = page["path"]
        out_dir = ROOT if raw_path == "/" else ROOT / raw_path.strip("/")
        out_dir.mkdir(parents=True, exist_ok=True)

        title = page["title"]
        layout = page.get("layout", "grid")
        theme = page.get("theme", "auto")

        if layout == "orbit":
            main_key = page["main"]
            sat_keys = list(page.get("satellites", []))
            keys = [main_key] + sat_keys
            palette_ref = main_key
        else:
            keys = list(page_url_keys.get(raw_path, page.get("releases", [])))
            if layout == "grid":
                default_sort = "date_desc" if page.get("urls_file") else "manual"
                sort_mode = page.get("sort", default_sort)
                if sort_mode == "date_desc":
                    keys.sort(key=lambda k: resolved[k].get("sort_date", ""), reverse=True)
            palette_ref = page.get("accent_from") or (keys[0] if keys else "")

        # Theme & accent selection
        body_cls = ""
        accent = "#b8b8c0"
        glow = "rgba(184, 184, 192, 0.14)"
        if theme == "mono":
            body_cls = "theme-mono"
            accent = "#d4d4d8"
            glow = "rgba(220, 220, 225, 0.1)"
        elif theme == "paper":
            body_cls = "theme-paper"
            if palette_ref and palette_ref in resolved:
                accent = resolved[palette_ref]["palette"]["paper_accent"]
                if resolved[palette_ref]["palette"]["neutral"]:
                    accent = "#1f4fa3"
            else:
                accent = "#1f4fa3"
            glow = "rgba(31, 79, 163, 0.06)"
        else:
            if palette_ref and palette_ref in resolved:
                accent = resolved[palette_ref]["palette"]["dark_accent"]
                glow = f"{resolved[palette_ref]['palette']['dark_glow']}55"

        if page.get("accent"):
            accent = page["accent"]

        colors_lines.append(f"- **{title}** (`{raw_path}`, `{layout}`, `{theme}`): accent `{accent}`")

        # Body content by layout
        if layout == "orbit":
            main_key = page["main"]
            sat_keys = list(page.get("satellites", []))
            if not sat_keys:
                hub_html = render_sleeve(main_key, resolved[main_key], "orbit-hub")
                content_html = f'<section class="orbit-wrap"><div class="orbit-stage solo">{hub_html}</div></section>'
            else:
                hub_html = render_sleeve(main_key, resolved[main_key], "orbit-hub", drift_idx=0)
                sats_html = "".join(
                    render_sleeve(sk, resolved[sk], "orbit-sat", drift_idx=i + 1)
                    for i, sk in enumerate(sat_keys)
                )
                content_html = (
                    '<section class="orbit-wrap"><div class="orbit-stage">'
                    '<svg class="orbit-lines" aria-hidden="true"></svg>'
                    f'{hub_html}<div class="orbit-sat-tray">{sats_html}</div>'
                    "</div></section>"
                )
        elif layout == "showcase":
            cols = max(1, min(3, len(keys)))
            cards = "".join(render_sleeve(k, resolved[k]) for k in keys)
            content_html = f'<section class="showcase-grid" style="--cols:{cols};">{cards}</section>'
        else:
            has_singles = any(resolved[k].get("release_type") == "Single" for k in keys)
            has_larger = any(resolved[k].get("release_type") != "Single" for k in keys)
            filters_html = ""
            if has_singles and has_larger:
                filters_html = (
                    '<div class="filter-bar" role="group" aria-label="Filter releases">'
                    '<button type="button" class="filter-chip active" data-filter="all">All</button>'
                    '<button type="button" class="filter-chip" data-filter="release">Albums &amp; EPs</button>'
                    '<button type="button" class="filter-chip" data-filter="single">Singles</button>'
                    "</div>"
                )
            cards = "".join(render_sleeve(k, resolved[k], include_kind=True) for k in keys)
            content_html = f'{filters_html}<section class="release-grid">{cards}</section>'

        # Nav links
        nav_links = []
        for np in nav_pages:
            href = page_href(np["path"])
            label = html.escape(np.get("nav_label") or np["title"])
            cur = ' aria-current="page"' if np["path"] == raw_path else ""
            nav_links.append(f'<a href="{href}"{cur}>{label}</a>')

        # Embedded JSON for modal
        page_releases = {
            k: {
                "title": resolved[k].get("title", k),
                "year": resolved[k].get("year", ""),
                "release_type": resolved[k].get("release_type", ""),
                "cover": resolved[k].get("cover", ""),
                "embed_type": resolved[k].get("embed_type", ""),
                "embed_id": resolved[k].get("embed_id", ""),
                "track_count": resolved[k].get("track_count", 0),
                "links": resolved[k].get("links", {}),
            }
            for k in keys
        }
        payload = json.dumps(
            {
                "releases": page_releases,
                "icons": {p: ICONS[p] for p in PLATFORM_ORDER},
                "labels": {p: PLATFORM_LABELS[p] for p in PLATFORM_ORDER},
                "order": PLATFORM_ORDER,
                "accent": accent,
            },
            ensure_ascii=False,
        ).replace("</", "<\\/")

        canonical = base_url + page_href(raw_path)
        page_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(title)} · {html.escape(site['name'])}</title>
  <link rel="canonical" href="{html.escape(canonical)}" />
  <link rel="stylesheet" href="/{assets_name}/site.css?v={css_ver}" />
  <style>:root{{--accent:{accent};--glow:{glow};}}</style>
</head>
<body class="{body_cls}">
  <header class="site-header">
    <a class="brand" href="/">{html.escape(site['name'])}</a>
    <span class="header-title">{html.escape(title)}</span>
    <button type="button" class="menu-btn" aria-expanded="false" aria-controls="site-drawer">Menu</button>
  </header>

  <div class="drawer-backdrop" aria-hidden="true"></div>
  <aside id="site-drawer" class="drawer" aria-hidden="true" aria-label="Site navigation">
    <div>
      <div class="drawer-head">
        <span class="drawer-label">Collections</span>
        <button type="button" class="drawer-close" aria-label="Close menu">&times;</button>
      </div>
      <nav class="drawer-nav">{"".join(nav_links)}</nav>
    </div>
    <div class="drawer-links">
      <div><div class="drawer-group-label">Listen</div><div class="icon-row">{streaming_icons}</div></div>
      <div><div class="drawer-group-label">Follow</div><div class="icon-row">{social_icons}</div></div>
    </div>
  </aside>

  <main class="page-main">
    <div class="page-heading"><h1>{html.escape(title)}</h1></div>
    {content_html}
  </main>

  <footer class="site-footer">
    <div class="footer-group"><span class="footer-label">Listen</span><div class="icon-row">{streaming_icons}</div></div>
    <div class="footer-group"><span class="footer-label">Follow</span><div class="icon-row">{social_icons}</div></div>
  </footer>

  <div id="release-modal" class="modal-backdrop" role="dialog" aria-modal="true" aria-hidden="true">
    <div class="modal">
      <div class="modal-top">
        <div>
          <h2 class="modal-title"></h2>
          <p class="modal-sub"></p>
        </div>
        <button type="button" class="modal-close" aria-label="Close">&times;</button>
      </div>
      <div class="modal-player"></div>
      <div class="modal-links"></div>
      <div class="modal-util"><button type="button" class="copy-link-btn">Copy link</button></div>
    </div>
  </div>

  <script id="page-data" type="application/json">{payload}</script>
  <script src="/{assets_name}/site.js?v={js_ver}" defer></script>
</body>
</html>
"""
        (out_dir / "index.html").write_text(page_html, encoding="utf-8")

    # Redirect stubs (only writes index.html; leaves existing directory files untouched)
    for redir in cfg.get("redirects", []):
        write_redirect(redir["from"], redir["to"], redir.get("label", site["name"]), base_url)

    # Save palette summary
    colors_lines.extend(["", "## Per-Release Extracted Accents", ""])
    for key in sorted(resolved.keys()):
        p = resolved[key]["palette"]
        note = " (neutral fallback)" if p["neutral"] else ""
        colors_lines.append(
            f"- `{key}` ({resolved[key]['title']}): dark `{p['dark_accent']}` · paper `{p['paper_accent']}`{note}"
        )
    (assets_dir / "colors.md").write_text("\n".join(colors_lines) + "\n", encoding="utf-8")

    print(f"\nBuilt {len(cfg['pages'])} pages and {len(cfg.get('redirects', []))} redirect(s) into {ROOT}")

    if args.check_links:
        check_links(resolved)


if __name__ == "__main__":
    main()
