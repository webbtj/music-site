#!/usr/bin/env python3
"""Static builder for the Creepy Christmas Bandcamp archive."""

from __future__ import annotations

import argparse
import colorsys
import json
import math
import re
import time
from email.utils import parsedate_to_datetime
from io import BytesIO
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent
URLS_FILE = ROOT / "urls.txt"
COLORS_MD = ROOT / "colors.md"
DATA_DIR = ROOT / "data"
OUT_JSON = DATA_DIR / "releases.json"
ASSETS_DIR = ROOT / "assets"
COVERS_DIR = ASSETS_DIR / "covers"
OG_IMAGE_PATH = ASSETS_DIR / "og-collage.jpg"
OUT_HTML = ROOT / "index.html"

SITE_TITLE = "Creepy Christmas"
DEFAULT_BASE_URL = "https://webb.tj"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; CreepyChristmasStaticBuilder/1.0)"
}
RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
QUANTIZE_MEDIANCUT = getattr(Image, "Quantize", Image).MEDIANCUT


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "release"


def normalize_hex(value: str, fallback: str = "#d94f56") -> str:
    s = value.strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{3}", s):
        s = "".join(ch * 2 for ch in s)
    if re.fullmatch(r"[0-9a-fA-F]{6}", s):
        return f"#{s.lower()}"
    return fallback


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def hex_to_hls(hx: str) -> tuple[float, float, float]:
    s = normalize_hex(hx).lstrip("#")
    r, g, b = (int(s[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, g, b)


def hue_distance(h1: float, h2: float) -> float:
    d = abs(h1 - h2) % 1.0
    return min(d, 1.0 - d)


def parse_date_info(date_str: str | None) -> tuple[int | None, float]:
    if not date_str:
        return None, 0.0
    try:
        dt = parsedate_to_datetime(date_str)
        return dt.year, dt.timestamp()
    except Exception:
        m = re.search(r"\b(19|20)\d{2}\b", date_str)
        yr = int(m.group(0)) if m else None
        return yr, float(yr or 0) * 31536000.0


def clean_md_cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ").strip()


# ---------------------------------------------------------------------------
# Color extraction & colors.md sync
# ---------------------------------------------------------------------------

def extract_palette(img_path: Path) -> tuple[str, str]:
    """Return (accent_hex, glow_hex) pulled from cover art for a dark UI."""
    try:
        img = Image.open(img_path).convert("RGB").resize((96, 96))
    except Exception:
        return "#d94f56", "#3d5a80"

    quant = img.quantize(colors=16, method=QUANTIZE_MEDIANCUT).convert("RGB")
    raw_colors = quant.getcolors(96 * 96) or []

    scored: list[tuple[float, float, float, float]] = []
    for count, (r, g, b) in raw_colors:
        h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
        if 0.12 <= l <= 0.88 and s >= 0.18:
            weight = count * (s ** 1.35)
            scored.append((weight, h, l, s))

    scored.sort(key=lambda item: item[0], reverse=True)

    if not scored:
        # Monochrome / grayscale cover fallback (moody ice blue + slate)
        return "#b8c7d9", "#4f5d75"

    _, h1, l1, s1 = scored[0]
    accent_l = min(max(l1, 0.57), 0.72)
    accent_s = min(max(s1, 0.48), 0.88)
    ar, ag, ab = colorsys.hls_to_rgb(h1, accent_l, accent_s)
    accent_hex = rgb_to_hex((int(ar * 255), int(ag * 255), int(ab * 255)))

    # Pick a distinct secondary hue for the ambient backdrop glow
    glow_choice = None
    for _, h, l, s in scored[1:]:
        if hue_distance(h1, h) >= 0.08 and s >= 0.22:
            glow_choice = (h, l, s)
            break

    if glow_choice:
        h2, l2, s2 = glow_choice
        glow_l = min(max(l2, 0.36), 0.52)
        glow_s = min(max(s2, 0.42), 0.85)
    else:
        h2 = (h1 + 0.08) % 1.0
        glow_l = 0.40
        glow_s = min(max(accent_s * 0.85, 0.35), 0.8)

    gr, gg, gb = colorsys.hls_to_rgb(h2, glow_l, glow_s)
    glow_hex = rgb_to_hex((int(gr * 255), int(gg * 255), int(gb * 255)))

    return accent_hex, glow_hex


def read_colors_md(path: Path) -> dict[str, tuple[str, str]]:
    """Parse | Title | Accent | Glow | URL | rows from colors.md."""
    overrides: dict[str, tuple[str, str]] = {}
    if not path.exists():
        return overrides

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 4:
            continue
        title_cell, accent_cell, glow_cell, url_cell = cells[:4]
        if (
            url_cell.lower() in {"url", ""}
            or set(url_cell.replace("-", "").replace(":", "").strip()) == set()
            or title_cell.lower() == "release"
        ):
            continue
        if not url_cell.startswith("http"):
            continue
        accent = normalize_hex(accent_cell)
        glow = normalize_hex(glow_cell, fallback=accent)
        overrides[url_cell.rstrip("/")] = (accent, glow)
    return overrides


def write_colors_md(path: Path, releases: list[dict]) -> None:
    lines = [
        f"# {SITE_TITLE} Colors",
        "",
        "Edit any **Accent** or **Glow** hex code below and re-run `python3 build.py`.",
        "Your edits are preserved on future runs. Pass `--regen-colors` to reset all rows from cover art.",
        "",
        "- **Accent**: Buttons, active borders, and the Bandcamp player highlight color.",
        "- **Glow**: Soft blurred ambient backdrop tint behind the cover and modal.",
        "",
        "| Release | Accent | Glow | URL |",
        "| --- | --- | --- | --- |",
    ]
    for r in releases:
        label = clean_md_cell(f"{r['title']} ({r['year']})" if r.get("year") else r["title"])
        lines.append(f"| {label} | `{r['accent']}` | `{r['glow']}` | {r['url']} |")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Bandcamp scraping
# ---------------------------------------------------------------------------

def fetch_release(url: str) -> dict:
    resp = requests.get(url, headers=HEADERS, timeout=25)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    tralbum_tag = soup.find("script", attrs={"data-tralbum": True})
    if not tralbum_tag:
        raise ValueError(f"Could not find data-tralbum metadata on {url}")

    tralbum = json.loads(tralbum_tag["data-tralbum"])
    current = tralbum.get("current") or {}

    item_type = tralbum.get("item_type") or ("track" if "/track/" in url else "album")
    item_id = tralbum["id"]
    canonical_url = (tralbum.get("url") or url).rstrip("/")
    url_tail = canonical_url.split("/")[-1]
    slug = slugify(f"{url_tail}-{item_id}")

    title = (current.get("title") or "").strip()
    artist = (tralbum.get("artist") or "").strip()
    if not artist:
        artist_el = soup.select_one("#name-section h3 a")
        if artist_el:
            artist = artist_el.get_text(strip=True)

    release_date = (
        current.get("release_date")
        or tralbum.get("album_release_date")
        or current.get("publish_date")
    )
    year, sort_ts = parse_date_info(release_date)

    about = (current.get("about") or "").replace("\r\n", "\n").strip()
    credits = (current.get("credits") or "").replace("\r\n", "\n").strip()

    tags = []
    seen_tags = set()
    for a in soup.select("a.tag"):
        t = a.get_text(strip=True)
        if t and t.lower() not in seen_tags:
            seen_tags.add(t.lower())
            tags.append(t)

    # Cover image
    cover_url = None
    og_img = soup.find("meta", property="og:image")
    if og_img and og_img.get("content"):
        cover_url = og_img["content"]
    if not cover_url:
        popup = soup.select_one("a.popupImage")
        if popup and popup.get("href"):
            cover_url = popup["href"]
    if not cover_url:
        art_img = soup.select_one("#tralbumArt img")
        if art_img and art_img.get("src"):
            cover_url = art_img["src"]

    local_cover = ""
    if cover_url:
        img_resp = requests.get(cover_url, headers=HEADERS, timeout=25)
        img_resp.raise_for_status()
        img = Image.open(BytesIO(img_resp.content)).convert("RGB")
        img.thumbnail((720, 720), RESAMPLE_LANCZOS)
        COVERS_DIR.mkdir(parents=True, exist_ok=True)
        cover_filename = f"{item_type}-{item_id}-{slugify(url_tail)}.jpg"
        out_path = COVERS_DIR / cover_filename
        img.save(out_path, "JPEG", quality=85, optimize=True)
        local_cover = f"assets/covers/{cover_filename}"

    tracks = []
    for t in tralbum.get("trackinfo") or []:
        tracks.append(
            {
                "num": t.get("track_num"),
                "title": (t.get("title") or "").strip(),
                "duration": t.get("duration") or 0,
            }
        )

    return {
        "id": item_id,
        "slug": slug,
        "item_type": item_type,
        "url": canonical_url,
        "title": title or url_tail,
        "artist": artist,
        "release_date": release_date or "",
        "year": year,
        "sort_ts": sort_ts,
        "about": about,
        "credits": credits,
        "tags": tags[:6],
        "cover": local_cover,
        "cover_remote": cover_url or "",
        "tracks": tracks,
        "accent": "#d94f56",
        "glow": "#3d5a80",
    }


# ---------------------------------------------------------------------------
# Open Graph collage (1200x630 for Facebook / Discord / iMessage previews)
# ---------------------------------------------------------------------------

def build_og_collage(releases: list[dict], out_path: Path) -> bool:
    cover_paths = [ROOT / r["cover"] for r in releases if r.get("cover") and (ROOT / r["cover"]).exists()]
    if not cover_paths:
        return False

    W, H = 1200, 630
    canvas = Image.new("RGB", (W, H), (10, 11, 15))

    n = len(cover_paths)
    if n == 1:
        cols, rows = 1, 1
    elif n == 2:
        cols, rows = 2, 1
    elif n <= 4:
        cols, rows = 2, 2
    elif n <= 6:
        cols, rows = 3, 2
    elif n <= 8:
        cols, rows = 4, 2
    else:
        cols, rows = 4, 3

    selected = cover_paths[: cols * rows]
    gap = 8
    tile_w = math.ceil((W - gap * (cols + 1)) / cols)
    tile_h = math.ceil((H - gap * (rows + 1)) / rows)

    for idx, cp in enumerate(selected):
        row = idx // cols
        col = idx % cols
        x = gap + col * (tile_w + gap)
        y = gap + row * (tile_h + gap)
        try:
            tile = Image.open(cp).convert("RGB")
            fitted = ImageOps.fit(tile, (tile_w, tile_h), method=RESAMPLE_LANCZOS)
            canvas.paste(fitted, (x, y))
        except Exception:
            continue

    # Subtle dark edge vignette so the collage feels cohesive
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for border in range(0, 70, 5):
        alpha = int(55 * (1 - border / 70))
        draw.rectangle([border, border, W - border, H - border], outline=(10, 11, 15, alpha), width=5)
    combined = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.save(out_path, "JPEG", quality=86, optimize=True)
    return True


# ---------------------------------------------------------------------------
# HTML generator (relative asset paths, embedded JSON for file:// preview)
# ---------------------------------------------------------------------------

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <title>__SITE_TITLE__</title>
  <meta name="description" content="__OG_DESC__" />
  <meta name="theme-color" content="#0a0b0f" />

  <!-- Open Graph / Social Share -->
  <meta property="og:type" content="website" />
  <meta property="og:title" content="__SITE_TITLE__" />
  <meta property="og:description" content="__OG_DESC__" />
  <meta property="og:url" content="__OG_URL__" />
  <meta property="og:image" content="__OG_IMAGE_URL__" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="__SITE_TITLE__" />
  <meta name="twitter:description" content="__OG_DESC__" />
  <meta name="twitter:image" content="__OG_IMAGE_URL__" />

  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&family=Space+Grotesk:wght@400;500;700&display=swap" rel="stylesheet" />

  <style>
    :root {
      --bg: #0a0b0f;
      --surface: #13151b;
      --surface-hover: #191c25;
      --border: rgba(255, 255, 255, 0.08);
      --border-strong: rgba(255, 255, 255, 0.16);
      --text: #f3f4f8;
      --muted: #9aa0ae;
      --hero-accent: #d94f56;
      --hero-glow: #3b6998;
      --font-sans: "Space Grotesk", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
      --radius: 14px;
    }

    *, *::before, *::after {
      box-sizing: border-box;
    }

    html, body {
      margin: 0;
      padding: 0;
      background: var(--bg);
      color: var(--text);
      font-family: var(--font-sans);
      -webkit-font-smoothing: antialiased;
      min-height: 100%;
    }

    body.modal-open {
      overflow: hidden;
    }

    /* Subtle analog grain overlay */
    body::before {
      content: "";
      position: fixed;
      inset: 0;
      pointer-events: none;
      z-index: 90;
      opacity: 0.032;
      background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 200 200' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
    }

    /* Hero */
    .hero {
      position: relative;
      overflow: hidden;
      padding: clamp(3.5rem, 9vw, 6.2rem) 1.25rem clamp(2.25rem, 5vw, 3.25rem);
      border-bottom: 1px solid var(--border);
    }

    .hero-mosaic {
      position: absolute;
      inset: -40px;
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 10px;
      opacity: 0.22;
      filter: blur(18px) saturate(1.35);
      transform: rotate(-4deg) scale(1.12);
      pointer-events: none;
    }

    .hero-mosaic img {
      width: 100%;
      aspect-ratio: 1 / 1;
      object-fit: cover;
      border-radius: 8px;
      display: block;
    }

    .hero-scrim {
      position: absolute;
      inset: 0;
      background:
        radial-gradient(circle at 18% 25%, rgba(217, 79, 86, 0.22), transparent 52%),
        radial-gradient(circle at 82% 20%, rgba(59, 105, 152, 0.22), transparent 55%),
        linear-gradient(to bottom, rgba(10, 11, 15, 0.45), rgba(10, 11, 15, 0.94) 88%, var(--bg));
      pointer-events: none;
    }

    .hero-inner {
      position: relative;
      z-index: 2;
      max-width: 1120px;
      margin: 0 auto;
    }

    .eyebrow {
      font-family: var(--font-mono);
      font-size: 0.72rem;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 0.75rem;
    }

    h1 {
      font-size: clamp(2.4rem, 7vw, 4.75rem);
      line-height: 0.98;
      letter-spacing: -0.03em;
      margin: 0 0 0.85rem;
      font-weight: 700;
    }

    .subtitle {
      color: rgba(243, 244, 248, 0.78);
      font-size: clamp(0.98rem, 2.2vw, 1.15rem);
      max-width: 48ch;
      line-height: 1.5;
      margin: 0 0 1.6rem;
    }

    .hero-actions {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.75rem;
    }

    .btn {
      appearance: none;
      border: 1px solid transparent;
      border-radius: 999px;
      padding: 0.72rem 1.25rem;
      font-family: var(--font-sans);
      font-size: 0.92rem;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      text-decoration: none;
      transition: transform 0.16s ease, background 0.16s ease, border-color 0.16s ease, box-shadow 0.2s ease;
    }

    .btn:active {
      transform: scale(0.97);
    }

    .btn-primary {
      background: var(--hero-accent);
      color: #0a0b0f;
    }

    .btn-primary:hover {
      filter: brightness(1.08);
      transform: translateY(-1px);
    }

    .btn-ghost {
      background: rgba(255, 255, 255, 0.05);
      border-color: var(--border-strong);
      color: var(--text);
    }

    .btn-ghost:hover {
      background: rgba(255, 255, 255, 0.1);
    }

    .count-pill {
      font-family: var(--font-mono);
      font-size: 0.76rem;
      color: var(--muted);
      padding: 0.35rem 0.7rem;
    }

    /* Main Content */
    .container {
      max-width: 1120px;
      margin: 0 auto;
      padding: 1.75rem 1.25rem 4rem;
    }

    .toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      margin-bottom: 1.5rem;
    }

    .filters {
      display: flex;
      gap: 0.4rem;
      flex-wrap: wrap;
    }

    .chip {
      appearance: none;
      background: transparent;
      border: 1px solid var(--border);
      color: var(--muted);
      border-radius: 999px;
      padding: 0.42rem 0.9rem;
      font-family: var(--font-mono);
      font-size: 0.74rem;
      cursor: pointer;
      transition: all 0.15s ease;
    }

    .chip:hover {
      border-color: var(--border-strong);
      color: var(--text);
    }

    .chip.active {
      background: rgba(255, 255, 255, 0.12);
      border-color: rgba(255, 255, 255, 0.32);
      color: var(--text);
    }

    /* Grid */
    .grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.9rem;
    }

    @media (min-width: 640px) {
      .grid {
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 1.15rem;
      }
    }

    @media (min-width: 960px) {
      .grid {
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 1.35rem;
      }
    }

    .card {
      position: relative;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      overflow: hidden;
      cursor: pointer;
      display: flex;
      flex-direction: column;
      text-align: left;
      padding: 0;
      color: inherit;
      font: inherit;
      transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.25s ease, background 0.2s ease;
    }

    .card:hover, .card:focus-visible {
      outline: none;
      transform: translateY(-3px);
      background: var(--surface-hover);
      border-color: var(--card-accent, var(--border-strong));
      box-shadow: 0 14px 36px -12px var(--card-glow-rgba, rgba(0, 0, 0, 0.65));
    }

    .cover-wrap {
      position: relative;
      width: 100%;
      aspect-ratio: 1 / 1;
      overflow: hidden;
      background: #0d0f14;
    }

    .cover-wrap img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.35s ease;
    }

    .card:hover .cover-wrap img {
      transform: scale(1.035);
    }

    .year-badge {
      position: absolute;
      top: 0.55rem;
      right: 0.55rem;
      font-family: var(--font-mono);
      font-size: 0.68rem;
      font-weight: 500;
      padding: 0.22rem 0.5rem;
      border-radius: 999px;
      background: rgba(10, 11, 15, 0.78);
      border: 1px solid rgba(255, 255, 255, 0.14);
      color: var(--text);
      backdrop-filter: blur(8px);
      -webkit-backdrop-filter: blur(8px);
    }

    .accent-bar {
      height: 3px;
      width: 100%;
      background: var(--card-accent, #555);
      opacity: 0.85;
    }

    .card-body {
      padding: 0.75rem 0.85rem 0.9rem;
      display: flex;
      flex-direction: column;
      gap: 0.28rem;
      flex: 1;
    }

    .card-title {
      font-size: clamp(0.88rem, 2.5vw, 0.98rem);
      font-weight: 600;
      line-height: 1.25;
      color: var(--text);
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }

    .card-meta {
      font-family: var(--font-mono);
      font-size: 0.69rem;
      color: var(--muted);
      margin-top: auto;
      padding-top: 0.2rem;
    }

    /* Footer */
    .footer {
      max-width: 1120px;
      margin: 0 auto;
      padding: 1.5rem 1.25rem 3rem;
      border-top: 1px solid var(--border);
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 0.75rem;
      font-family: var(--font-mono);
      font-size: 0.74rem;
      color: var(--muted);
    }

    .footer a {
      color: var(--text);
      text-decoration: none;
      border-bottom: 1px solid rgba(255, 255, 255, 0.24);
    }

    .footer a:hover {
      border-bottom-color: var(--text);
    }

    /* Empty state */
    .empty {
      text-align: center;
      padding: 4rem 1.5rem;
      color: var(--muted);
      border: 1px dashed var(--border-strong);
      border-radius: var(--radius);
    }

    /* Modal / Mobile bottom sheet */
    .modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 100;
      background: rgba(6, 7, 10, 0.86);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      display: none;
      align-items: flex-end;
      justify-content: center;
      padding: 0;
    }

    .modal-backdrop.open {
      display: flex;
      animation: fadeIn 0.16s ease;
    }

    @media (min-width: 820px) {
      .modal-backdrop {
        align-items: center;
        padding: 1.5rem;
      }
    }

    @keyframes fadeIn {
      from { opacity: 0; }
      to { opacity: 1; }
    }

    @keyframes slideUp {
      from { transform: translateY(20px); opacity: 0.6; }
      to { transform: translateY(0); opacity: 1; }
    }

    .modal {
      position: relative;
      width: 100%;
      max-height: 94dvh;
      max-width: 960px;
      background: #101218;
      border: 1px solid rgba(255, 255, 255, 0.12);
      border-radius: 20px 20px 0 0;
      overflow-y: auto;
      -webkit-overflow-scrolling: touch;
      animation: slideUp 0.2s ease;
      box-shadow: 0 30px 90px -20px var(--modal-glow-rgba, rgba(0, 0, 0, 0.85));
    }

    @media (min-width: 820px) {
      .modal {
        max-height: 90vh;
        border-radius: 20px;
      }
    }

    .modal-ambient {
      position: absolute;
      top: 0;
      left: 0;
      right: 0;
      height: 360px;
      pointer-events: none;
      overflow: hidden;
      opacity: 0.34;
    }

    .modal-ambient img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      filter: blur(70px) saturate(1.5);
      transform: scale(1.25);
    }

    .modal-ambient::after {
      content: "";
      position: absolute;
      inset: 0;
      background: linear-gradient(to bottom, rgba(16, 18, 24, 0.25), #101218);
    }

    .modal-topbar {
      position: sticky;
      top: 0;
      z-index: 10;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      padding: 0.85rem 1rem;
      background: rgba(16, 18, 24, 0.78);
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      border-bottom: 1px solid var(--border);
    }

    .modal-nav {
      display: flex;
      align-items: center;
      gap: 0.35rem;
    }

    .icon-btn {
      appearance: none;
      border: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.06);
      color: var(--text);
      border-radius: 999px;
      height: 36px;
      min-width: 36px;
      padding: 0 0.75rem;
      font-family: var(--font-mono);
      font-size: 0.78rem;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.3rem;
      transition: background 0.15s ease, border-color 0.15s ease;
    }

    .icon-btn:hover {
      background: rgba(255, 255, 255, 0.14);
      border-color: var(--border-strong);
    }

    .modal-grid {
      position: relative;
      z-index: 2;
      display: grid;
      grid-template-columns: 1fr;
      gap: 1.5rem;
      padding: 1.25rem 1.25rem 2.25rem;
    }

    @media (min-width: 820px) {
      .modal-grid {
        grid-template-columns: minmax(0, 380px) minmax(0, 1fr);
        gap: 2rem;
        padding: 1.75rem 1.75rem 2.25rem;
      }
    }

    .modal-cover {
      width: 100%;
      aspect-ratio: 1 / 1;
      border-radius: 12px;
      overflow: hidden;
      background: #0b0c10;
      border: 1px solid rgba(255, 255, 255, 0.1);
      box-shadow: 0 18px 46px -14px var(--modal-glow-rgba, rgba(0, 0, 0, 0.8));
      margin-bottom: 1rem;
    }

    .modal-cover img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }

    .player-shell {
      border-radius: 12px;
      overflow: hidden;
      border: 1px solid rgba(255, 255, 255, 0.1);
      background: #14161d;
    }

    .player-shell iframe {
      display: block;
      width: 100%;
      border: 0;
    }

    .modal-title {
      font-size: clamp(1.5rem, 3.8vw, 2.2rem);
      line-height: 1.08;
      letter-spacing: -0.025em;
      margin: 0 0 0.45rem;
    }

    .modal-byline {
      font-family: var(--font-mono);
      font-size: 0.78rem;
      color: var(--muted);
      margin-bottom: 1.25rem;
      line-height: 1.5;
    }

    .modal-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 0.6rem;
      margin-bottom: 0.45rem;
    }

    .app-hint {
      font-family: var(--font-mono);
      font-size: 0.7rem;
      color: var(--muted);
      margin: 0 0 1.5rem;
    }

    .tags {
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem;
      margin-bottom: 1.35rem;
    }

    .tag {
      font-family: var(--font-mono);
      font-size: 0.68rem;
      padding: 0.22rem 0.58rem;
      border-radius: 999px;
      border: 1px solid rgba(255, 255, 255, 0.12);
      background: rgba(255, 255, 255, 0.04);
      color: rgba(243, 244, 248, 0.8);
    }

    .section-block {
      margin-top: 1.35rem;
      padding-top: 1.2rem;
      border-top: 1px solid var(--border);
    }

    .section-label {
      font-family: var(--font-mono);
      font-size: 0.68rem;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--muted);
      margin: 0 0 0.6rem;
    }

    .prose {
      font-size: 0.94rem;
      line-height: 1.6;
      color: rgba(243, 244, 248, 0.88);
      word-break: break-word;
    }

    .prose p {
      margin: 0 0 0.75rem;
    }

    .prose p:last-child {
      margin-bottom: 0;
    }

    .prose a {
      color: var(--modal-accent, #f3f4f8);
      text-decoration: underline;
      text-underline-offset: 2px;
    }

    .tracklist {
      list-style: none;
      margin: 0;
      padding: 0;
      font-family: var(--font-mono);
      font-size: 0.8rem;
    }

    .tracklist li {
      display: grid;
      grid-template-columns: 2rem minmax(0, 1fr) auto;
      gap: 0.5rem;
      padding: 0.45rem 0;
      border-bottom: 1px solid rgba(255, 255, 255, 0.05);
      align-items: baseline;
    }

    .tracklist li:last-child {
      border-bottom: none;
    }

    .track-num {
      color: var(--muted);
    }

    .track-dur {
      color: var(--muted);
      font-size: 0.74rem;
    }
  </style>
</head>
<body>

  <header class="hero">
    <div class="hero-mosaic" id="hero-mosaic" aria-hidden="true"></div>
    <div class="hero-scrim" aria-hidden="true"></div>
    <div class="hero-inner">
      <div class="eyebrow" id="hero-eyebrow">ARCHIVE</div>
      <h1>__SITE_TITLE__</h1>
      <p class="subtitle">Holiday EPs &amp; singles pulled straight from Bandcamp. Click any sleeve to listen, read the liner notes, or grab it.</p>
      <div class="hero-actions">
        <button class="btn btn-primary" id="play-latest-btn" type="button">&#9654; Play Latest</button>
        <span class="count-pill" id="release-count"></span>
      </div>
    </div>
  </header>

  <main class="container">
    <div class="toolbar" id="toolbar" hidden>
      <div class="filters" role="tablist" aria-label="Filter releases">
        <button class="chip active" type="button" data-filter="all">All</button>
        <button class="chip" type="button" data-filter="album">EPs / Albums</button>
        <button class="chip" type="button" data-filter="track">Singles</button>
      </div>
    </div>

    <div class="grid" id="grid"></div>
    <div class="empty" id="empty-state" hidden>No releases found. Add Bandcamp URLs to <code>urls.txt</code> and re-run <code>python3 build.py</code>.</div>
  </main>

  <footer class="footer">
    <span>__SITE_TITLE__</span>
    <span id="footer-links"></span>
  </footer>

  <!-- Release Modal / Mobile Sheet -->
  <div class="modal-backdrop" id="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modal-title">
    <div class="modal" id="modal-panel">
      <div class="modal-ambient" aria-hidden="true"><img id="modal-ambient-img" alt="" /></div>
      <div class="modal-topbar">
        <div class="modal-nav">
          <button class="icon-btn" id="prev-btn" type="button" aria-label="Previous release">&larr; Prev</button>
          <button class="icon-btn" id="next-btn" type="button" aria-label="Next release">Next &rarr;</button>
        </div>
        <button class="icon-btn" id="close-btn" type="button" aria-label="Close">&times;</button>
      </div>
      <div class="modal-grid">
        <div>
          <div class="modal-cover"><img id="modal-cover-img" alt="" /></div>
          <div class="player-shell" id="player-shell"></div>
        </div>
        <div>
          <h2 class="modal-title" id="modal-title"></h2>
          <div class="modal-byline" id="modal-byline"></div>
          <div class="modal-actions">
            <a class="btn btn-primary" id="bc-link" target="_blank" rel="noopener">Buy / Download on Bandcamp &#8599;</a>
            <button class="btn btn-ghost" id="copy-link-btn" type="button">Copy Link</button>
          </div>
          <p class="app-hint">Links open in the Bandcamp app on mobile if installed.</p>
          <div class="tags" id="modal-tags" hidden></div>
          <div class="section-block" id="about-section" hidden>
            <h3 class="section-label">About</h3>
            <div class="prose" id="modal-about"></div>
          </div>
          <div class="section-block" id="credits-section" hidden>
            <h3 class="section-label">Credits</h3>
            <div class="prose" id="modal-credits"></div>
          </div>
          <div class="section-block" id="tracks-section" hidden>
            <h3 class="section-label">Tracklist</h3>
            <ol class="tracklist" id="modal-tracks"></ol>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script id="releases-data" type="application/json">__RELEASES_JSON__</script>
  <script>
    (function () {
      const releases = JSON.parse(document.getElementById("releases-data").textContent || "[]");
      let activeFilter = "all";
      let visibleReleases = releases.slice();
      let currentIndex = -1;

      const gridEl = document.getElementById("grid");
      const emptyEl = document.getElementById("empty-state");
      const toolbarEl = document.getElementById("toolbar");
      const heroMosaic = document.getElementById("hero-mosaic");
      const heroEyebrow = document.getElementById("hero-eyebrow");
      const countEl = document.getElementById("release-count");
      const playLatestBtn = document.getElementById("play-latest-btn");
      const footerLinks = document.getElementById("footer-links");

      const backdrop = document.getElementById("modal-backdrop");
      const panel = document.getElementById("modal-panel");
      const ambientImg = document.getElementById("modal-ambient-img");
      const coverImg = document.getElementById("modal-cover-img");
      const playerShell = document.getElementById("player-shell");
      const titleEl = document.getElementById("modal-title");
      const bylineEl = document.getElementById("modal-byline");
      const bcLink = document.getElementById("bc-link");
      const copyBtn = document.getElementById("copy-link-btn");
      const tagsEl = document.getElementById("modal-tags");
      const aboutSec = document.getElementById("about-section");
      const aboutEl = document.getElementById("modal-about");
      const creditsSec = document.getElementById("credits-section");
      const creditsEl = document.getElementById("modal-credits");
      const tracksSec = document.getElementById("tracks-section");
      const tracksEl = document.getElementById("modal-tracks");

      function hexToRgba(hex, alpha) {
        const clean = (hex || "#d94f56").replace("#", "");
        const full = clean.length === 3 ? clean.split("").map((c) => c + c).join("") : clean;
        const r = parseInt(full.slice(0, 2), 16) || 217;
        const g = parseInt(full.slice(2, 4), 16) || 79;
        const b = parseInt(full.slice(4, 6), 16) || 86;
        return `rgba(${r}, ${g}, ${b}, ${alpha})`;
      }

      function getContrastInk(hex) {
        const clean = (hex || "#d94f56").replace("#", "");
        const full = clean.length === 3 ? clean.split("").map((c) => c + c).join("") : clean;
        const r = parseInt(full.slice(0, 2), 16) || 217;
        const g = parseInt(full.slice(2, 4), 16) || 79;
        const b = parseInt(full.slice(4, 6), 16) || 86;
        const yiq = (r * 299 + g * 587 + b * 114) / 1000;
        return yiq >= 135 ? "#0a0b0f" : "#f5f6fa";
      }

      function esc(str) {
        return String(str || "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;");
      }

      function formatRichText(text) {
        const cleaned = String(text || "").trim();
        if (!cleaned) return "";
        const paragraphs = cleaned.split(/\n{2,}/);
        return paragraphs.map((p) => {
          let html = esc(p).replace(/\n/g, "<br />");
          html = html.replace(
            /(https?:\/\/[^\s<]+)/g,
            '<a href="$1" target="_blank" rel="noopener">$1</a>'
          );
          return `<p>${html}</p>`;
        }).join("");
      }

      function formatDuration(sec) {
        const total = Math.round(Number(sec) || 0);
        if (total <= 0) return "";
        const m = Math.floor(total / 60);
        const s = String(total % 60).padStart(2, "0");
        return `${m}:${s}`;
      }

      function releaseTypeLabel(r) {
        const count = (r.tracks || []).length;
        if (r.item_type === "track" || count <= 1) return "Single";
        return `${count} tracks`;
      }

      function buildEmbedIframe(r) {
        const typeKey = r.item_type === "track" ? "track" : "album";
        const trackCount = (r.tracks || []).length;
        const showTracklist = r.item_type !== "track" && trackCount > 1;
        const linkcol = (r.accent || "#d94f56").replace("#", "");
        const height = showTracklist ? 120 + Math.min(trackCount, 10) * 33 : 120;
        const iframe = document.createElement("iframe");
        iframe.style.height = `${height}px`;
        iframe.setAttribute("seamless", "");
        iframe.setAttribute("title", `${r.title} Bandcamp player`);
        iframe.src =
          `https://bandcamp.com/EmbeddedPlayer/${typeKey}=${encodeURIComponent(r.id)}` +
          `/size=large/bgcol=14161d/linkcol=${linkcol}/tracklist=${showTracklist}/artwork=none/transparent=true/`;
        return iframe;
      }

      function initHero() {
        if (!releases.length) {
          playLatestBtn.hidden = true;
          emptyEl.hidden = false;
          return;
        }
        const years = releases.map((r) => r.year).filter(Boolean);
        if (years.length) {
          const minY = Math.min(...years);
          const maxY = Math.max(...years);
          heroEyebrow.textContent = minY === maxY ? `ARCHIVE · ${maxY}` : `ARCHIVE · ${minY}–${maxY}`;
        }
        countEl.textContent = `${releases.length} release${releases.length === 1 ? "" : "s"}`;

        const latest = releases[0];
        document.documentElement.style.setProperty("--hero-accent", latest.accent || "#d94f56");
        document.documentElement.style.setProperty("--hero-glow", latest.glow || "#3b6998");
        playLatestBtn.style.background = latest.accent || "#d94f56";
        playLatestBtn.style.color = getContrastInk(latest.accent || "#d94f56");

        releases.slice(0, 8).forEach((r) => {
          if (!r.cover) return;
          const img = document.createElement("img");
          img.src = r.cover;
          img.alt = "";
          img.loading = "lazy";
          heroMosaic.appendChild(img);
        });

        // Show filter bar only if both EPs/albums and singles exist
        const hasAlbums = releases.some((r) => r.item_type !== "track" && (r.tracks || []).length > 1);
        const hasSingles = releases.some((r) => r.item_type === "track" || (r.tracks || []).length <= 1);
        if (hasAlbums && hasSingles) {
          toolbarEl.hidden = false;
        }

        const firstBandUrl = (() => {
          try {
            return new URL(releases[0].url).origin;
          } catch (_) {
            return "";
          }
        })();
        if (firstBandUrl) {
          footerLinks.innerHTML = `<a href="${esc(firstBandUrl)}" target="_blank" rel="noopener">All music on Bandcamp &#8599;</a>`;
        }
      }

      function renderGrid() {
        gridEl.innerHTML = "";
        visibleReleases = releases.filter((r) => {
          if (activeFilter === "all") return true;
          const isSingle = r.item_type === "track" || (r.tracks || []).length <= 1;
          return activeFilter === "track" ? isSingle : !isSingle;
        });

        emptyEl.hidden = visibleReleases.length > 0;

        visibleReleases.forEach((r, idx) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "card";
          btn.style.setProperty("--card-accent", r.accent || "#d94f56");
          btn.style.setProperty("--card-glow-rgba", hexToRgba(r.glow || r.accent, 0.55));
          btn.addEventListener("click", () => openModal(idx, true));

          const yearBadge = r.year ? `<span class="year-badge">${esc(r.year)}</span>` : "";
          const coverHtml = r.cover
            ? `<img src="${esc(r.cover)}" alt="${esc(r.title)} cover art" loading="lazy" />`
            : "";

          btn.innerHTML = `
            <div class="cover-wrap">
              ${coverHtml}
              ${yearBadge}
            </div>
            <div class="accent-bar"></div>
            <div class="card-body">
              <div class="card-title">${esc(r.title)}</div>
              <div class="card-meta">${esc(releaseTypeLabel(r))}</div>
            </div>
          `;
          gridEl.appendChild(btn);
        });
      }

      function openModal(idx, pushHash) {
        if (!visibleReleases.length) return;
        currentIndex = ((idx % visibleReleases.length) + visibleReleases.length) % visibleReleases.length;
        const r = visibleReleases[currentIndex];
        const accent = r.accent || "#d94f56";
        const glow = r.glow || accent;

        panel.style.setProperty("--modal-accent", accent);
        panel.style.setProperty("--modal-glow-rgba", hexToRgba(glow, 0.55));

        ambientImg.src = r.cover || "";
        coverImg.src = r.cover || "";
        coverImg.alt = `${r.title} cover art`;

        // Recreate iframe instead of mutating src so Back button isn't polluted
        playerShell.innerHTML = "";
        playerShell.appendChild(buildEmbedIframe(r));

        titleEl.textContent = r.title;
        const byParts = [];
        if (r.artist) byParts.push(r.artist);
        if (r.release_date) {
          byParts.push(r.release_date);
        } else if (r.year) {
          byParts.push(String(r.year));
        }
        byParts.push(releaseTypeLabel(r));
        bylineEl.textContent = byParts.join(" · ");

        bcLink.href = r.url;
        bcLink.style.background = accent;
        bcLink.style.color = getContrastInk(accent);

        if (r.tags && r.tags.length) {
          tagsEl.innerHTML = r.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join("");
          tagsEl.hidden = false;
        } else {
          tagsEl.hidden = true;
        }

        if (r.about) {
          aboutEl.innerHTML = formatRichText(r.about);
          aboutSec.hidden = false;
        } else {
          aboutSec.hidden = true;
        }

        if (r.credits) {
          creditsEl.innerHTML = formatRichText(r.credits);
          creditsSec.hidden = false;
        } else {
          creditsSec.hidden = true;
        }

        if (r.tracks && r.tracks.length > 1) {
          tracksEl.innerHTML = r.tracks.map((t, i) => `
            <li>
              <span class="track-num">${String(t.num || i + 1).padStart(2, "0")}</span>
              <span>${esc(t.title)}</span>
              <span class="track-dur">${esc(formatDuration(t.duration))}</span>
            </li>
          `).join("");
          tracksSec.hidden = false;
        } else {
          tracksSec.hidden = true;
        }

        copyBtn.textContent = "Copy Link";
        backdrop.classList.add("open");
        document.body.classList.add("modal-open");
        panel.scrollTop = 0;

        if (pushHash && r.slug) {
          history.replaceState(null, "", `#${r.slug}`);
        }
      }

      function closeModal() {
        backdrop.classList.remove("open");
        document.body.classList.remove("modal-open");
        playerShell.innerHTML = "";
        currentIndex = -1;
        if (window.location.hash) {
          history.replaceState(null, "", window.location.pathname + window.location.search);
        }
      }

      document.getElementById("close-btn").addEventListener("click", closeModal);
      document.getElementById("prev-btn").addEventListener("click", () => openModal(currentIndex - 1, true));
      document.getElementById("next-btn").addEventListener("click", () => openModal(currentIndex + 1, true));
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) closeModal();
      });

      playLatestBtn.addEventListener("click", () => {
        activeFilter = "all";
        document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c.dataset.filter === "all"));
        renderGrid();
        openModal(0, true);
      });

      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(window.location.href);
          copyBtn.textContent = "Copied!";
          setTimeout(() => { copyBtn.textContent = "Copy Link"; }, 1800);
        } catch (_) {
          copyBtn.textContent = "Copy failed";
        }
      });

      document.querySelectorAll(".chip").forEach((chip) => {
        chip.addEventListener("click", () => {
          activeFilter = chip.dataset.filter;
          document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c === chip));
          renderGrid();
        });
      });

      document.addEventListener("keydown", (e) => {
        if (!backdrop.classList.contains("open")) return;
        if (e.key === "Escape") closeModal();
        if (e.key === "ArrowLeft") openModal(currentIndex - 1, true);
        if (e.key === "ArrowRight") openModal(currentIndex + 1, true);
      });

      initHero();
      renderGrid();

      // Direct deep-link support (#slug)
      const initialHash = window.location.hash.replace(/^#/, "");
      if (initialHash) {
        const matchIdx = visibleReleases.findIndex((r) => r.slug === initialHash);
        if (matchIdx >= 0) openModal(matchIdx, false);
      }
    })();
  </script>
</body>
</html>
"""


def write_html(releases: list[dict], base_url: str, has_og_image: bool) -> None:
    base = base_url.rstrip("/")
    years = [r["year"] for r in releases if r.get("year")]
    if years:
        span = f"{min(years)}–{max(years)}" if min(years) != max(years) else str(min(years))
        og_desc = f"{len(releases)} holiday EPs & singles ({span}). Stream straight from Bandcamp."
    else:
        og_desc = f"{len(releases)} holiday EPs & singles. Stream straight from Bandcamp."

    # Escape </ so embedded JSON can never prematurely close the <script> tag
    safe_json = json.dumps(releases, ensure_ascii=False).replace("</", "<\\/")

    og_image_url = f"{base}/assets/og-collage.jpg" if has_og_image else ""

    html = (
        HTML_TEMPLATE
        .replace("__SITE_TITLE__", SITE_TITLE)
        .replace("__OG_DESC__", og_desc)
        .replace("__OG_URL__", f"{base}/")
        .replace("__OG_IMAGE_URL__", og_image_url)
        .replace("__RELEASES_JSON__", safe_json)
    )
    OUT_HTML.write_text(html, encoding="utf-8")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=f"Build static {SITE_TITLE} site from Bandcamp URLs.")
    parser.add_argument("--refresh", action="store_true", help="Re-scrape all URLs and re-download covers.")
    parser.add_argument("--regen-colors", action="store_true", help="Recompute all colors from artwork and overwrite colors.md.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Public base URL for og:image/og:url (e.g. https://webb.tj/xmas).")
    args = parser.parse_args()

    if not URLS_FILE.exists():
        URLS_FILE.write_text(
            "# Paste one Bandcamp album or track URL per line.\n"
            "# Example:\n"
            "# https://tjwebb.bandcamp.com/album/your-release\n",
            encoding="utf-8",
        )
        print(f"Created starter {URLS_FILE.name}. Add your Bandcamp URLs and run python3 build.py again.")
        return

    urls = [
        line.strip().rstrip("/")
        for line in URLS_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not urls:
        print(f"No URLs found in {URLS_FILE.name}. Add at least one Bandcamp URL.")
        return

    # Load existing cached releases
    cached_by_url: dict[str, dict] = {}
    if OUT_JSON.exists():
        for item in json.loads(OUT_JSON.read_text(encoding="utf-8")):
            cached_by_url[item["url"].rstrip("/")] = item

    # Fetch metadata & covers
    releases: list[dict] = []
    for url in urls:
        cached = cached_by_url.get(url)
        cover_ok = bool(cached and cached.get("cover") and (ROOT / cached["cover"]).exists())
        if cached and cover_ok and not args.refresh:
            releases.append(cached)
            continue

        try:
            print(f"Fetching {url} ...")
            releases.append(fetch_release(url))
            time.sleep(1.2)
        except Exception as exc:
            print(f"  WARN: {exc}")
            if cached:
                print("  Keeping cached metadata for this release.")
                releases.append(cached)

    # Sort newest first
    releases.sort(key=lambda r: (r.get("sort_ts") or 0.0, r.get("year") or 0, r.get("title", "")), reverse=True)

    # Read or generate colors.md
    existing_colors = {} if args.regen_colors else read_colors_md(COLORS_MD)
    for r in releases:
        key = r["url"].rstrip("/")
        if key in existing_colors:
            r["accent"], r["glow"] = existing_colors[key]
        else:
            cover_path = ROOT / r["cover"] if r.get("cover") else None
            if cover_path and cover_path.exists():
                r["accent"], r["glow"] = extract_palette(cover_path)
            else:
                r["accent"], r["glow"] = "#d94f56", "#3b6998"

    write_colors_md(COLORS_MD, releases)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(releases, indent=2, ensure_ascii=False), encoding="utf-8")

    has_og = build_og_collage(releases, OG_IMAGE_PATH)
    write_html(releases, args.base_url, has_og)

    print(
        f"Done! {len(releases)} releases -> {OUT_HTML.name}, {COLORS_MD.name}, "
        f"{OUT_JSON.relative_to(ROOT)}" + (f", {OG_IMAGE_PATH.relative_to(ROOT)}" if has_og else "")
    )


if __name__ == "__main__":
    main()
