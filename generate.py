import argparse
import json
import math
import os
import urllib.error
import urllib.request
from collections import Counter
from html import escape
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)

WIDTH = 1000.0
GRID_VERTICAL_X = [52.0, 384.0, 716.0]
DIAG_SPACING = 471.4045  # ~333.3 * sqrt(2)
HAIRLINE_COLOR = "#B5B5B5"
HAIRLINE_OPACITY = "0.24"
FRAME_STROKE = "#1D1D1D"

SANS_FONT = "'Helvetica Neue', Helvetica, Arial, sans-serif"
SERIF_FONT = "Georgia, 'Times New Roman', Times, serif"

TILE_STYLES = ["spaced", "serif", "bold-sans", "thin-sans", "mono-tag", "boxed"]
TILE_MARKS = ["circle-wave", "diamond", "asterisk", "none", "angle", "none"]


def fetch_json(url: str, headers: dict | None = None, timeout: float = 10.0) -> dict | list:
    """Fetch JSON from an HTTP endpoint using standard library urllib."""
    req_headers = {"User-Agent": "angle-readme-generator", **(headers or {})}
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def format_repo_title(name: str, style: str) -> str:
    """Format a GitHub repository slug into a clean monochrome wordmark."""
    cleaned = name.replace("-", " ").replace("_", " ").strip()
    if len(cleaned) > 16:
        words = cleaned.split()
        cleaned = " ".join(words[:2]) if len(words) > 1 else cleaned[:15]
    if style in ("spaced", "bold-sans", "mono-tag", "boxed"):
        return cleaned.upper()
    return cleaned


def format_repo_subtitle(repo: dict) -> str:
    """Build a concise 1-line subtitle from language, stars, or description."""
    parts = []
    lang = repo.get("language")
    stars = int(repo.get("stargazers_count") or 0)
    desc = (repo.get("description") or "").strip()

    if desc and len(desc) <= 34:
        parts.append(desc.rstrip("."))
    if lang:
        parts.append(lang)
    if stars > 0:
        parts.append(f"★ {stars}")
    return " · ".join(parts) if parts else "Repository"


def aggregate_stack_items(repos: list[dict], base_tools: list[str]) -> list[dict]:
    """Merge live repository languages with configured tools into 6 styled items."""
    lang_counts = Counter(r["language"] for r in repos if r.get("language"))
    ordered = [lang for lang, _ in lang_counts.most_common()]
    for tool in base_tools:
        if all(tool.lower() != existing.lower() for existing in ordered):
            ordered.append(tool)
    if not any("c++" in item.lower() for item in ordered):
        ordered.insert(0, "C++ / C")

    selected = ordered[:6]
    return [
        {"label": label, "style": TILE_STYLES[i % len(TILE_STYLES)]}
        for i, label in enumerate(selected)
    ]


def sync_live_profile(cfg: dict, fetcher: Callable[..., dict | list] = fetch_json) -> dict:
    """Refresh projects, stack, and competitive stats from GitHub & Codeforces APIs."""
    updated = json.loads(json.dumps(cfg))
    username = updated["githubUsername"]

    gh_headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        gh_headers["Authorization"] = f"Bearer {token}"

    try:
        user_data = fetcher(f"https://api.github.com/users/{username}", headers=gh_headers)
        repos_data = fetcher(
            f"https://api.github.com/users/{username}/repos?sort=pushed&per_page=100",
            headers=gh_headers,
        )
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[sync] GitHub API fallback to profile.json ({exc})")
        return updated

    if isinstance(repos_data, list):
        candidates = [
            r for r in repos_data
            if not r.get("fork") and r.get("name", "").lower() != username.lower()
        ]
        # Most recently pushed repositories first so new work appears automatically
        candidates.sort(key=lambda r: r.get("pushed_at") or "", reverse=True)
        top_repos = candidates[:6]

        if top_repos:
            updated["projects"] = [
                {
                    "name": format_repo_title(repo["name"], TILE_STYLES[i % len(TILE_STYLES)]),
                    "style": TILE_STYLES[i % len(TILE_STYLES)],
                    "subtitle": format_repo_subtitle(repo),
                    "url": repo["html_url"],
                    "mark": TILE_MARKS[i % len(TILE_MARKS)],
                }
                for i, repo in enumerate(top_repos)
            ]
            updated["stackItems"] = aggregate_stack_items(
                candidates, updated.get("baseTools", [])
            )

    if isinstance(user_data, dict):
        repo_count = user_data.get("public_repos")
        for contact in updated.get("contacts", []):
            if contact.get("id") == "github" and isinstance(repo_count, int):
                contact["label"] = f"GitHub · {repo_count} Repos"

    cf_handle = updated.get("codeforcesHandle")
    if cf_handle:
        try:
            cf_data = fetcher(f"https://codeforces.com/api/user.info?handles={cf_handle}")
            if isinstance(cf_data, dict) and cf_data.get("status") == "OK":
                info = cf_data["result"][0]
                rating = info.get("rating")
                if rating:
                    for contact in updated.get("contacts", []):
                        if contact.get("id") == "codeforces":
                            contact["label"] = f"Codeforces · {rating}"
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError):
            pass

    return updated


def grid_lines_svg(w: float, h: float, x_off: float, y_off: float, clip_id: str) -> str:
    """Render continuous vertical and 45-degree diagonal architectural hairlines."""
    lines = []
    for gx in GRID_VERTICAL_X:
        lx = gx - x_off
        if -1 <= lx <= w + 1:
            lines.append(
                f'<line x1="{lx:.2f}" y1="0" x2="{lx:.2f}" y2="{h:.2f}" '
                f'stroke="{HAIRLINE_COLOR}" stroke-opacity="{HAIRLINE_OPACITY}" stroke-width="1"/>'
            )

    min_sum = x_off + y_off
    max_sum = (x_off + w) + (y_off + h)
    k_start = math.floor(min_sum / DIAG_SPACING) - 1
    k_end = math.ceil(max_sum / DIAG_SPACING) + 1

    for k in range(k_start, k_end + 1):
        c = k * DIAG_SPACING
        y1 = c - x_off - y_off
        y2 = c - (x_off + w) - y_off
        lines.append(
            f'<line x1="0" y1="{y1:.2f}" x2="{w:.2f}" y2="{y2:.2f}" '
            f'stroke="{HAIRLINE_COLOR}" stroke-opacity="{HAIRLINE_OPACITY}" stroke-width="1"/>'
        )

    return (
        f'<defs><clipPath id="{clip_id}"><rect x="0" y="0" width="{w:.2f}" height="{h:.2f}"/></clipPath></defs>'
        f'<g clip-path="url(#{clip_id})">{"".join(lines)}</g>'
    )


def angle_monogram(cx: float, cy: float, r: float, stroke_w: float = 1.35) -> str:
    """Draw a geometric 'A' monogram inside a circle."""
    top_y = cy - 0.55 * r
    bot_y = cy + 0.50 * r
    half_w = 0.44 * r
    bar_y = cy + 0.15 * r
    bar_half_w = 0.2933 * r
    return (
        f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="none" stroke="#FFFFFF" stroke-width="{stroke_w}"/>'
        f'<polyline points="{cx - half_w:.2f},{bot_y:.2f} {cx:.2f},{top_y:.2f} {cx + half_w:.2f},{bot_y:.2f}" '
        f'fill="none" stroke="#FFFFFF" stroke-width="{stroke_w}" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<line x1="{cx - bar_half_w:.2f}" y1="{bar_y:.2f}" x2="{cx + bar_half_w:.2f}" y2="{bar_y:.2f}" '
        f'stroke="#FFFFFF" stroke-width="{stroke_w}" stroke-linecap="round"/>'
    )


def build_hero_statement_svg(cfg: dict, y_off: float) -> tuple[str, float]:
    """Render kinetic cobalt/indigo hero, editorial statement, and Repositories header."""
    w = WIDTH
    hero_h = 390.0
    stmt_lines = cfg["statementLines"]
    stmt_line_h = 42.0
    stmt_top = hero_h + 88.0
    work_hdr_y = stmt_top + len(stmt_lines) * stmt_line_h + 76.0
    h = work_hdr_y + 42.0

    brand = escape(cfg["brand"].upper())
    nav_right = escape(cfg["navRight"].upper())
    ghosts = cfg.get("heroGhostTexts") or [cfg.get("heroGhostText", "Creative Systems")]
    ghost_a = escape(ghosts[0])
    ghost_b = escape(ghosts[1] if len(ghosts) > 1 else ghosts[0])
    work_heading = escape(cfg["workHeading"].upper())

    char_count = max(len(cfg["brand"]), 1)
    letter_spacing = 12.0
    font_size = 28.0
    approx_text_w = char_count * (font_size * 0.62) + (char_count - 1) * letter_spacing
    monogram_r = 16.0
    gap = 20.0
    total_lockup_w = (monogram_r * 2) + gap + approx_text_w
    start_x = (w - total_lockup_w) / 2.0
    center_y = hero_h / 2.0 + 4.0
    mono_cx = start_x + monogram_r

    top_r = 9.5
    top_x = 52.0 + top_r + 14.0
    top_y = 44.0

    grid = grid_lines_svg(w, h, 0.0, y_off, "clip-hero-stmt")

    stmt_nodes = []
    for i, line in enumerate(stmt_lines):
        y = stmt_top + (i + 0.75) * stmt_line_h
        delay = i * 0.9
        stmt_nodes.append(
            f'<text x="500" y="{y:.1f}" text-anchor="middle" fill="#FFFFFF" font-family="{SERIF_FONT}" font-size="27" font-weight="400" letter-spacing="0.2">'
            f'{escape(line)}'
            f'<animate attributeName="fill-opacity" values="0.78;1;0.78" dur="4.5s" begin="{delay:.1f}s" repeatCount="indefinite"/>'
            f'</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="100%" role="img" aria-label="{brand} profile hero">
  <defs>
    <linearGradient id="bg-indigo" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#5880D4">
        <animate attributeName="stop-color" values="#5880D4;#142152;#395BA8;#5880D4" dur="9s" repeatCount="indefinite"/>
      </stop>
      <stop offset="50%" stop-color="#22367A">
        <animate attributeName="stop-color" values="#22367A;#4C73C4;#111B45;#22367A" dur="9s" repeatCount="indefinite"/>
      </stop>
      <stop offset="100%" stop-color="#070C26">
        <animate attributeName="stop-color" values="#070C26;#1E3173;#0B143B;#070C26" dur="9s" repeatCount="indefinite"/>
      </stop>
    </linearGradient>
    <linearGradient id="rail-glint" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#7EA6F8" stop-opacity="0"/>
      <stop offset="50%" stop-color="#FFFFFF" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#7EA6F8" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="sweep-beam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0"/>
      <stop offset="50%" stop-color="#7EA6F8" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </linearGradient>
    <filter id="atmos-blur" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="58"/>
    </filter>
    <clipPath id="clip-hero-shader">
      <rect x="0" y="0" width="{w:.0f}" height="{hero_h:.0f}"/>
    </clipPath>
  </defs>

  <rect x="0" y="0" width="{w:.0f}" height="{h:.0f}" fill="#000000"/>

  <g clip-path="url(#clip-hero-shader)">
    <rect x="0" y="0" width="{w:.0f}" height="{hero_h:.0f}" fill="url(#bg-indigo)"/>
    <g filter="url(#atmos-blur)">
      <ellipse cx="220" cy="200" rx="340" ry="220" fill="#6D94E3" opacity="0.82">
        <animate attributeName="cx" values="160;840;160" dur="10s" repeatCount="indefinite"/>
        <animate attributeName="cy" values="230;110;230" dur="10s" repeatCount="indefinite"/>
      </ellipse>
      <ellipse cx="780" cy="110" rx="300" ry="185" fill="#070D2B" opacity="0.9">
        <animate attributeName="cx" values="840;180;840" dur="12s" repeatCount="indefinite"/>
        <animate attributeName="cy" values="95;260;95" dur="12s" repeatCount="indefinite"/>
      </ellipse>
      <ellipse cx="620" cy="310" rx="280" ry="155" fill="#4B72C4" opacity="0.72">
        <animate attributeName="cx" values="760;260;760" dur="8s" repeatCount="indefinite"/>
        <animate attributeName="ry" values="145;210;145" dur="8s" repeatCount="indefinite"/>
      </ellipse>
    </g>

    <!-- Rotating wireframe contours -->
    <g>
      <ellipse cx="520" cy="200" rx="460" ry="150" fill="none" stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="1" stroke-dasharray="10 8" transform="rotate(-12 520 200)">
        <animateTransform attributeName="transform" type="rotate" values="-14 520 200;4 520 200;-14 520 200" dur="11s" repeatCount="indefinite"/>
      </ellipse>
      <ellipse cx="480" cy="210" rx="340" ry="105" fill="none" stroke="#FFFFFF" stroke-opacity="0.13" stroke-width="1" transform="rotate(8 480 210)">
        <animateTransform attributeName="transform" type="rotate" values="12 480 210;-8 480 210;12 480 210" dur="13s" repeatCount="indefinite"/>
      </ellipse>
    </g>

    <!-- Cross-fading ghost display typography -->
    <text x="500" y="232" text-anchor="middle" fill="#FFFFFF" fill-opacity="0.11" font-family="{SERIF_FONT}" font-size="90" letter-spacing="2">
      {ghost_a}
      <animate attributeName="fill-opacity" values="0.13;0.01;0.13" dur="7s" repeatCount="indefinite"/>
    </text>
    <text x="500" y="232" text-anchor="middle" fill="#FFFFFF" fill-opacity="0.01" font-family="{SERIF_FONT}" font-size="90" letter-spacing="2">
      {ghost_b}
      <animate attributeName="fill-opacity" values="0.01;0.13;0.01" dur="7s" repeatCount="indefinite"/>
    </text>

    <!-- Horizon transition light sweep -->
    <rect x="-260" y="{hero_h - 1.5:.1f}" width="260" height="2" fill="url(#sweep-beam)">
      <animate attributeName="x" values="-260;1000" dur="4.2s" repeatCount="indefinite"/>
    </rect>
  </g>

  {grid}

  <!-- Kinetic light pulses gliding along all 3 vertical architectural lines -->
  <rect x="51.4" y="-130" width="1.4" height="130" fill="url(#rail-glint)">
    <animate attributeName="y" values="-130;760" dur="4.5s" begin="0s" repeatCount="indefinite"/>
  </rect>
  <rect x="383.4" y="-130" width="1.4" height="130" fill="url(#rail-glint)">
    <animate attributeName="y" values="-130;760" dur="5.2s" begin="1.4s" repeatCount="indefinite"/>
  </rect>
  <rect x="715.4" y="-130" width="1.4" height="130" fill="url(#rail-glint)">
    <animate attributeName="y" values="-130;760" dur="4.8s" begin="2.8s" repeatCount="indefinite"/>
  </rect>

  <!-- Top Navigation Bar -->
  <g>
    {angle_monogram(top_x, top_y, top_r, 1.15)}
    <text x="{top_x + top_r + 14:.1f}" y="{top_y + 4.5:.1f}" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="12.5" font-weight="300" letter-spacing="5.5">{brand}</text>
    <circle cx="814" cy="{top_y:.1f}" r="3" fill="#7EA6F8">
      <animate attributeName="opacity" values="1;0.25;1" dur="2.2s" repeatCount="indefinite"/>
    </circle>
    <text x="948" y="{top_y + 4:.1f}" text-anchor="end" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="11.5" font-weight="400" letter-spacing="2">{nav_right}</text>
  </g>

  <!-- Centered Hero Wordmark with rotating orbital ring -->
  <g>
    <circle cx="{mono_cx:.2f}" cy="{center_y:.2f}" r="23" fill="none" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="0.9" stroke-dasharray="22 14 6 14">
      <animateTransform attributeName="transform" type="rotate" from="0 {mono_cx:.2f} {center_y:.2f}" to="360 {mono_cx:.2f} {center_y:.2f}" dur="12s" repeatCount="indefinite"/>
    </circle>
    {angle_monogram(mono_cx, center_y, monogram_r, 1.4)}
    <text x="{start_x + monogram_r * 2 + gap:.1f}" y="{center_y + 10:.1f}" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="{font_size:.0f}" font-weight="300" letter-spacing="{letter_spacing:.0f}">{brand}</text>
  </g>

  <!-- Editorial Statement -->
  {"".join(stmt_nodes)}
  <rect x="440" y="{stmt_top + len(stmt_lines) * stmt_line_h + 14:.1f}" width="120" height="1" fill="url(#sweep-beam)">
    <animate attributeName="width" values="40;180;40" dur="5s" repeatCount="indefinite"/>
    <animate attributeName="x" values="480;410;480" dur="5s" repeatCount="indefinite"/>
  </rect>

  <!-- Repositories Heading -->
  <text x="500" y="{work_hdr_y:.1f}" text-anchor="middle" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="31" font-weight="400" letter-spacing="4.5">{work_heading}</text>
  <rect x="0.5" y="0.5" width="{w - 1:.0f}" height="{h - 1:.0f}" fill="none" stroke="{FRAME_STROKE}" stroke-width="1"/>
</svg>'''
    return svg, y_off + h


def render_brand_mark(mark: str, cx: float, cy: float) -> str:
    if mark == "circle-wave":
        return (
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="9" fill="none" stroke="#FFFFFF" stroke-width="1.3"/>'
            f'<path d="M{cx-4.5:.1f},{cy:.1f} Q{cx-1.5:.1f},{cy-5:.1f} {cx:.1f},{cy:.1f} T{cx+4.5:.1f},{cy:.1f}" fill="none" stroke="#FFFFFF" stroke-width="1.2"/>'
        )
    if mark == "diamond":
        return (
            f'<polygon points="{cx:.1f},{cy-9:.1f} {cx+9:.1f},{cy:.1f} {cx:.1f},{cy+9:.1f} {cx-9:.1f},{cy:.1f}" '
            f'fill="none" stroke="#FFFFFF" stroke-width="1.3"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2" fill="#FFFFFF"/>'
        )
    if mark == "angle":
        return angle_monogram(cx, cy, 9.5, 1.3)
    if mark == "asterisk":
        segs = []
        for deg in (0, 60, 120):
            r = 8.5
            dx = r * math.cos(math.radians(deg))
            dy = r * math.sin(math.radians(deg))
            segs.append(
                f'<line x1="{cx-dx:.1f}" y1="{cy-dy:.1f}" x2="{cx+dx:.1f}" y2="{cy+dy:.1f}" stroke="#FFFFFF" stroke-width="1.6"/>'
            )
        return "".join(segs)
    return ""


def render_styled_wordmark(label: str, style: str, cx: float, cy: float, mark: str = "none") -> str:
    txt = escape(label)
    if style == "boxed":
        box_w = max(86.0, len(label) * 12.2 + 28.0)
        box_h = 34.0
        return (
            f'<rect x="{cx - box_w/2:.1f}" y="{cy - box_h/2 - 5:.1f}" width="{box_w:.1f}" height="{box_h:.1f}" fill="#E8E8E8"/>'
            f'<text x="{cx:.1f}" y="{cy + 2:.1f}" text-anchor="middle" fill="#000000" font-family="{SANS_FONT}" font-size="14" font-weight="700" letter-spacing="3.5">{txt}</text>'
        )

    mark_svg = ""
    text_x = cx
    anchor = "middle"
    if mark != "none":
        est_w = len(label) * 11.2
        mark_x = cx - est_w / 2.0 - 12.0
        mark_svg = render_brand_mark(mark, mark_x, cy - 5.0)
        text_x = mark_x + 18.0
        anchor = "start"

    if style == "spaced":
        text_el = f'<text x="{text_x:.1f}" y="{cy:.1f}" text-anchor="{anchor}" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="15.5" font-weight="400" letter-spacing="5">{txt.upper()}</text>'
    elif style == "serif":
        text_el = f'<text x="{text_x:.1f}" y="{cy + 1:.1f}" text-anchor="{anchor}" fill="#FFFFFF" font-family="{SERIF_FONT}" font-size="22" font-weight="700" letter-spacing="-0.3">{txt}</text>'
    elif style == "bold-sans":
        text_el = f'<text x="{text_x:.1f}" y="{cy:.1f}" text-anchor="{anchor}" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="16.5" font-weight="700" letter-spacing="1.0">{txt}</text>'
    elif style == "thin-sans":
        text_el = f'<text x="{text_x:.1f}" y="{cy + 1:.1f}" text-anchor="{anchor}" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="20" font-weight="200" letter-spacing="2.5">{txt}</text>'
    elif style == "mono-tag":
        text_el = f'<text x="{text_x:.1f}" y="{cy:.1f}" text-anchor="{anchor}" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="16" font-weight="600" letter-spacing="1.5">{txt}</text>'
    else:
        text_el = f'<text x="{text_x:.1f}" y="{cy:.1f}" text-anchor="{anchor}" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="17" font-weight="400" letter-spacing="2">{txt}</text>'

    return mark_svg + text_el


def build_project_tile_svg(proj: dict, col: int, y_off: float, idx: int) -> str:
    w = 328.0
    h = 136.0
    x_off = col * 336.0
    grid = grid_lines_svg(w, h, x_off, y_off, f"clip-proj-{idx}")
    cx = w / 2.0
    cy = 60.0
    wordmark = render_styled_wordmark(proj["name"], proj.get("style", "spaced"), cx, cy, proj.get("mark", "none"))
    subtitle = escape(proj.get("subtitle", ""))
    delay = idx * 0.75

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="100%" role="img" aria-label="{escape(proj['name'])}">
  <defs>
    <radialGradient id="tile-glow-{idx}" cx="50%" cy="50%" r="65%">
      <stop offset="0%" stop-color="#4B72C4" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="tile-scan-{idx}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#4B72C4" stop-opacity="0"/>
      <stop offset="50%" stop-color="#FFFFFF" stop-opacity="0.75"/>
      <stop offset="100%" stop-color="#4B72C4" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="clip-tile-frame-{idx}">
      <rect x="0" y="0" width="{w:.0f}" height="{h:.0f}"/>
    </clipPath>
  </defs>
  <rect x="0" y="0" width="{w:.0f}" height="{h:.0f}" fill="#000000"/>
  <g clip-path="url(#clip-tile-frame-{idx})">
    <circle cx="0" cy="0" r="150" fill="url(#tile-glow-{idx})">
      <animate attributeName="cx" values="40;288;40" dur="8s" begin="{delay:.2f}s" repeatCount="indefinite"/>
      <animate attributeName="cy" values="20;116;20" dur="8s" begin="{delay:.2f}s" repeatCount="indefinite"/>
    </circle>
    {grid}
    <rect x="-140" y="{h - 2:.0f}" width="140" height="1.5" fill="url(#tile-scan-{idx})">
      <animate attributeName="x" values="-140;328" dur="4.5s" begin="{delay:.2f}s" repeatCount="indefinite"/>
    </rect>
  </g>
  <circle cx="308" cy="18" r="2.2" fill="#7EA6F8">
    <animate attributeName="opacity" values="0.2;1;0.2" dur="2.6s" begin="{delay:.2f}s" repeatCount="indefinite"/>
  </circle>
  {wordmark}
  <text x="{cx:.1f}" y="{cy + 31:.1f}" text-anchor="middle" fill="#8A8A8A" font-family="{SERIF_FONT}" font-size="11.5" letter-spacing="0.2">{subtitle}</text>
  <rect x="0.5" y="0.5" width="{w - 1:.0f}" height="{h - 1:.0f}" fill="none" stroke="{FRAME_STROKE}" stroke-width="1"/>
</svg>'''


def build_stack_svg(cfg: dict, y_off: float) -> tuple[str, float]:
    w = WIDTH
    items = cfg["stackItems"]
    rows = math.ceil(len(items) / 3)
    row_h = 92.0
    stack_hdr_y = 76.0
    stack_start_y = 148.0
    h = stack_start_y + rows * row_h + 18.0

    grid = grid_lines_svg(w, h, 0.0, y_off, "clip-stack")
    stack_heading = escape(cfg["stackHeading"].upper())

    nodes = []
    col_centers = [166.67, 500.0, 833.33]
    for i, item in enumerate(items):
        r = i // 3
        c = i % 3
        cx = col_centers[c]
        cy = stack_start_y + r * row_h
        delay = i * 0.65
        wm = render_styled_wordmark(item["label"], item.get("style", "spaced"), cx, cy, "none")
        nodes.append(
            f'<g>{wm}'
            f'<animate attributeName="opacity" values="0.55;1;0.55" dur="4.2s" begin="{delay:.2f}s" repeatCount="indefinite"/>'
            f'</g>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="100%" role="img" aria-label="Languages and tools">
  <defs>
    <linearGradient id="stack-glint" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#7EA6F8" stop-opacity="0"/>
      <stop offset="50%" stop-color="#FFFFFF" stop-opacity="0.75"/>
      <stop offset="100%" stop-color="#7EA6F8" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <rect x="0" y="0" width="{w:.0f}" height="{h:.0f}" fill="#000000"/>
  {grid}
  <rect x="51.4" y="-90" width="1.2" height="90" fill="url(#stack-glint)">
    <animate attributeName="y" values="-90;{h:.0f}" dur="4.5s" begin="0.8s" repeatCount="indefinite"/>
  </rect>
  <rect x="715.4" y="-90" width="1.2" height="90" fill="url(#stack-glint)">
    <animate attributeName="y" values="-90;{h:.0f}" dur="4.8s" begin="2.1s" repeatCount="indefinite"/>
  </rect>
  <text x="500" y="{stack_hdr_y:.1f}" text-anchor="middle" fill="#FFFFFF" font-family="{SANS_FONT}" font-size="31" font-weight="400" letter-spacing="4.5">{stack_heading}</text>
  {"".join(nodes)}
  <rect x="0.5" y="0.5" width="{w - 1:.0f}" height="{h - 1:.0f}" fill="none" stroke="{FRAME_STROKE}" stroke-width="1"/>
</svg>'''
    return svg, y_off + h


def build_contact_tile_svg(label: str, col: int, y_off: float, clip_id: str, pill: bool = False) -> str:
    w = 328.0
    h = 84.0
    x_off = col * 336.0
    grid = grid_lines_svg(w, h, x_off, y_off, clip_id)
    cx = w / 2.0
    cy = h / 2.0
    txt = escape(label)

    if pill:
        pill_w = max(132.0, len(label) * 7.5 + 48.0)
        pill_h = 40.0
        content = (
            f'<rect x="{cx - pill_w/2 - 4:.1f}" y="{cy - pill_h/2 - 4:.1f}" width="{pill_w + 8:.1f}" height="{pill_h + 8:.1f}" rx="24" fill="none" stroke="#7EA6F8" stroke-width="1.2">'
            f'<animate attributeName="stroke-opacity" values="0.15;0.9;0.15" dur="2.8s" repeatCount="indefinite"/>'
            f'</rect>'
            f'<rect x="{cx - pill_w/2:.1f}" y="{cy - pill_h/2:.1f}" width="{pill_w:.1f}" height="{pill_h:.1f}" rx="20" fill="#FFFFFF"/>'
            f'<text x="{cx:.1f}" y="{cy + 4.5:.1f}" text-anchor="middle" fill="#000000" font-family="{SERIF_FONT}" font-size="14" font-weight="400">{txt}</text>'
        )
    else:
        delay = col * 0.7
        content = (
            f'<text x="{cx:.1f}" y="{cy + 5:.1f}" text-anchor="middle" fill="#FFFFFF" font-family="{SERIF_FONT}" font-size="16" text-decoration="underline" letter-spacing="0.2">{txt}'
            f'<animate attributeName="fill-opacity" values="0.72;1;0.72" dur="3.6s" begin="{delay:.1f}s" repeatCount="indefinite"/>'
            f'</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="100%" role="img" aria-label="{txt}">
  <rect x="0" y="0" width="{w:.0f}" height="{h:.0f}" fill="#000000"/>
  {grid}
  {content}
  <rect x="0.5" y="0.5" width="{w - 1:.0f}" height="{h - 1:.0f}" fill="none" stroke="{FRAME_STROKE}" stroke-width="1"/>
</svg>'''


def render_all(cfg: dict) -> None:
    """Write all SVG assets and README.md from the resolved profile configuration."""
    for old_svg in ASSETS.glob("*.svg"):
        old_svg.unlink()

    y_off = 0.0

    hero_svg, y_off = build_hero_statement_svg(cfg, y_off)
    (ASSETS / "hero.svg").write_text(hero_svg, encoding="utf-8")

    projects = cfg["projects"]
    project_rows = []
    for row_start in range(0, len(projects), 3):
        row_items = projects[row_start:row_start + 3]
        row_links = []
        for col, proj in enumerate(row_items):
            idx = row_start + col
            tile_svg = build_project_tile_svg(proj, col, y_off, idx)
            fname = f"project-{idx + 1}.svg"
            (ASSETS / fname).write_text(tile_svg, encoding="utf-8")
            row_links.append((fname, proj["name"], proj["url"]))
        project_rows.append(row_links)
        y_off += 144.0

    stack_svg, y_off = build_stack_svg(cfg, y_off)
    (ASSETS / "stack.svg").write_text(stack_svg, encoding="utf-8")

    contacts = cfg["contacts"]
    contact_links = []
    for col, c in enumerate(contacts[:3]):
        fname = f"contact-{c['id']}.svg"
        (ASSETS / fname).write_text(
            build_contact_tile_svg(c["label"], col, y_off, f"clip-c-{c['id']}", pill=bool(c.get("pill"))),
            encoding="utf-8",
        )
        contact_links.append((fname, c["label"], c["url"]))

    row_blocks = []
    for row in project_rows:
        tiles = " ".join(
            f'<a href="{escape(url)}"><img src="./assets/{fname}" width="32.8%" alt="{escape(name)}"/></a>'
            for fname, name, url in row
        )
        row_blocks.append(f'<p align="center">\n  {tiles}\n</p>')

    contact_tiles = " ".join(
        f'<a href="{escape(url)}"><img src="./assets/{fname}" width="32.8%" alt="{escape(label)}"/></a>'
        for fname, label, url in contact_links
    )

    username = escape(cfg["githubUsername"])
    readme = (
        f'<p align="center">\n'
        f'  <a href="https://github.com/{username}"><img src="./assets/hero.svg" width="100%" alt="{escape(cfg["brand"])}"/></a>\n'
        f'</p>\n\n'
        + "\n\n".join(row_blocks) + "\n\n"
        f'<p align="center">\n'
        f'  <img src="./assets/stack.svg" width="100%" alt="Languages and tools"/>\n'
        f'</p>\n\n'
        f'<p align="center">\n'
        f'  {contact_tiles}\n'
        f'</p>\n'
    )

    (ROOT / "README.md").write_text(readme, encoding="utf-8")
    print(f"Generated {len(list(ASSETS.glob('*.svg')))} SVG assets and README.md in {ROOT}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate angle.co-style GitHub Profile README.")
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Fetch live repositories, languages, and Codeforces rating before rendering.",
    )
    args = parser.parse_args()

    cfg = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    if args.sync or os.environ.get("SYNC_LIVE") == "1":
        cfg = sync_live_profile(cfg)
    render_all(cfg)


if __name__ == "__main__":
    main()
