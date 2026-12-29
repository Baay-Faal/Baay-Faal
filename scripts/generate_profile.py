#!/usr/bin/env python3
"""Generate Editorial Patchwork SVG cards for the Baay-Faal GitHub profile README.

Uses only Python standard library modules.
Usage:
    python scripts/generate_profile.py            # Fetch live GitHub data
    python scripts/generate_profile.py --preview  # Generate using sample preview data
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import textwrap
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
ASSETS_DIR = ROOT / "assets"

SANS_FONT = "Inter, 'Segoe UI', -apple-system, BlinkMacSystemFont, Helvetica, Arial, sans-serif"
MONO_FONT = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"


def load_config() -> dict:
    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def fmt_int(n: int) -> str:
    return f"{n:,}"


def github_request(url: str, token: str | None = None, payload: dict | None = None) -> dict | list:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "baay-faal-profile-generator",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def compute_current_streak(days: list[dict]) -> int:
    """Compute current consecutive-day contribution streak ending today or yesterday."""
    if not days:
        return 0
    sorted_days = sorted(days, key=lambda d: d["date"], reverse=True)
    streak = 0
    today = dt.datetime.now(dt.timezone.utc).date()

    for idx, entry in enumerate(sorted_days):
        day_date = dt.date.fromisoformat(entry["date"])
        if idx == 0 and day_date == today and entry["contributionCount"] == 0:
            # Don't break streak if user simply hasn't committed yet today
            continue
        if entry["contributionCount"] > 0:
            streak += 1
        else:
            break
    return streak


def fetch_graphql_contributions(username: str, token: str) -> tuple[int, int] | None:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    try:
        res = github_request(
            "https://api.github.com/graphql",
            token=token,
            payload={"query": query, "variables": {"login": username}},
        )
        cal = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        total = int(cal["totalContributions"])
        days = [d for w in cal["weeks"] for d in w["contributionDays"]]
        streak = compute_current_streak(days)
        return total, streak
    except Exception as exc:
        print(f"[warn] GraphQL contributions fetch failed: {exc}", file=sys.stderr)
        return None


def fetch_github_data(username: str, config: dict) -> dict:
    token = os.environ.get("GITHUB_TOKEN") or None

    user = github_request(f"https://api.github.com/users/{username}", token=token)
    repos: list[dict] = []
    page = 1
    while page <= 5:
        batch = github_request(
            f"https://api.github.com/users/{username}/repos?per_page=100&sort=updated&page={page}",
            token=token,
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    own_repos = [r for r in repos if not r.get("fork")]
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in own_repos)
    total_forks = sum(int(r.get("forks_count", 0)) for r in own_repos)
    public_repos = int(user.get("public_repos", len(own_repos)))
    followers = int(user.get("followers", 0))

    # Languages breakdown (weighted by repository count of primary language)
    lang_counts: dict[str, int] = {}
    for repo in own_repos:
        lang = repo.get("language")
        if lang:
            lang_counts[lang] = lang_counts.get(lang, 0) + 1

    total_lang = sum(lang_counts.values()) or 1
    sorted_langs = sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
    languages = [
        {"name": name, "pct": round((count / total_lang) * 100)}
        for name, count in sorted_langs
    ]
    # Normalize percentages to sum to 100% if non-empty
    if languages:
        diff = 100 - sum(item["pct"] for item in languages)
        languages[0]["pct"] += diff

    # Select featured repos
    pinned = [name.lower() for name in config.get("pinned_repos", [])]
    overrides = {
        k.lower(): v for k, v in config.get("project_overrides", {}).items()
    }
    repo_map = {r["name"].lower(): r for r in own_repos}
    featured: list[dict] = []
    for name in pinned:
        if name in repo_map:
            featured.append(repo_map[name])
        elif name in overrides:
            ov = overrides[name]
            featured.append(
                {
                    "name": ov.get("name", name),
                    "description": ov.get("description", "Featured project on GitHub."),
                    "language": ov.get("language", "CODE"),
                    "stargazers_count": 0,
                }
            )

    if len(featured) < 3:
        ranked = sorted(
            own_repos,
            key=lambda r: (
                int(r.get("stargazers_count", 0)),
                r.get("pushed_at", ""),
            ),
            reverse=True,
        )
        seen = {r["name"].lower() for r in featured}
        for repo in ranked:
            if repo["name"].lower() not in seen:
                featured.append(repo)
                seen.add(repo["name"].lower())
            if len(featured) >= 3:
                break

    projects = []
    for r in featured[:3]:
        key = r["name"].lower()
        ov = overrides.get(key, {})
        projects.append(
            {
                "name": ov.get("name") or r["name"],
                "description": (
                    ov.get("description")
                    or r.get("description")
                    or "Open-source repository on GitHub."
                ).strip(),
                "language": (
                    ov.get("language") or r.get("language") or "CODE"
                ).upper(),
                "stars": int(r.get("stargazers_count", 0)),
            }
        )

    # Contributions via GraphQL when token is present; otherwise show public stats cleanly
    contrib = fetch_graphql_contributions(username, token) if token else None
    if contrib is not None:
        contributions, streak = contrib
        stats = [
            {"label": "CONTRIBUTIONS", "value": fmt_int(contributions), "accent": False},
            {"label": "REPOSITORIES", "value": fmt_int(public_repos), "accent": False},
            {"label": "STARS", "value": fmt_int(total_stars), "accent": True},
            {"label": "STREAK", "value": f"{streak}D", "accent": False},
        ]
    else:
        stats = [
            {"label": "REPOSITORIES", "value": fmt_int(public_repos), "accent": False},
            {"label": "STARS", "value": fmt_int(total_stars), "accent": True},
            {"label": "FORKS", "value": fmt_int(total_forks), "accent": False},
            {"label": "FOLLOWERS", "value": fmt_int(followers), "accent": False},
        ]

    return {
        "stats": stats,
        "projects": projects,
        "languages": languages or [{"name": "Code", "pct": 100}],
    }


def preview_data() -> dict:
    """Clean editorial sample data for offline local preview."""
    return {
        "stats": [
            {"label": "CONTRIBUTIONS", "value": "1,842", "accent": False},
            {"label": "REPOSITORIES", "value": "48", "accent": False},
            {"label": "STARS", "value": "624", "accent": True},
            {"label": "STREAK", "value": "94D", "accent": False},
        ],
        "projects": [
            {
                "name": "ATELIER-CLI",
                "description": "High-performance terminal toolkit and CLI design utility for developers.",
                "language": "RUST",
                "stars": 312,
            },
            {
                "name": "GRID-SYNTH",
                "description": "Generative layout and design system automation engine built for scale.",
                "language": "TYPESCRIPT",
                "stars": 194,
            },
            {
                "name": "TERRA-UI",
                "description": "Zero-runtime CSS architecture and modular component compiler.",
                "language": "GO",
                "stars": 118,
            },
        ],
        "languages": [
            {"name": "TypeScript", "pct": 42},
            {"name": "Rust", "pct": 28},
            {"name": "Go", "pct": 18},
            {"name": "CSS", "pct": 12},
        ],
    }


def render_patchwork(x0: int, y0: int, size: int, p: dict) -> str:
    """Render a refined 6x3 Swiss geometric patchwork inspired by Baay-Faal heritage."""
    c_terra = p["terracotta"]
    c_gold = p["gold"]
    c_forest = p["forest"]
    c_cream = p["text"]
    c_dark = p["charcoal"]
    c_bg = p["bg"]

    s = size
    shapes: list[str] = []

    def tile(col: int, row: int, fill: str) -> tuple[int, int]:
        tx = x0 + col * s
        ty = y0 + row * s
        shapes.append(f'<rect x="{tx}" y="{ty}" width="{s}" height="{s}" fill="{fill}"/>')
        return tx, ty

    # Row 0
    tx, ty = tile(0, 0, c_bg)
    shapes.append(f'<path d="M{tx},{ty+s} A{s},{s} 0 0 1 {tx+s},{ty} L{tx+s},{ty+s} Z" fill="{c_terra}"/>')

    tx, ty = tile(1, 0, c_gold)
    shapes.append(f'<circle cx="{tx+s//2}" cy="{ty+s//2}" r="{s//3}" fill="{c_dark}"/>')

    tx, ty = tile(2, 0, c_forest)
    shapes.append(f'<polygon points="{tx},{ty} {tx+s},{ty} {tx},{ty+s}" fill="{c_cream}"/>')

    tx, ty = tile(3, 0, c_dark)
    shapes.append(f'<path d="M{tx},{ty} A{s},{s} 0 0 1 {tx+s},{ty+s} L{tx},{ty+s} Z" fill="{c_gold}"/>')

    tx, ty = tile(4, 0, c_cream)
    shapes.append(f'<rect x="{tx}" y="{ty+s//2}" width="{s}" height="{s//2}" fill="{c_terra}"/>')

    tx, ty = tile(5, 0, c_forest)
    shapes.append(f'<circle cx="{tx+s}" cy="{ty}" r="{s}" fill="{c_dark}"/>')

    # Row 1
    tx, ty = tile(0, 1, c_forest)
    shapes.append(f'<circle cx="{tx+s//2}" cy="{ty+s//2}" r="{s//2 - 8}" fill="{c_forest}"/>')
    shapes.append(f'<polygon points="{tx},{ty} {tx+s},{ty+s} {tx},{ty+s}" fill="{c_gold}"/>')

    tx, ty = tile(1, 1, c_cream)
    shapes.append(f'<path d="M{tx+s},{ty} A{s},{s} 0 0 0 {tx},{ty+s} L{tx+s},{ty+s} Z" fill="{c_dark}"/>')

    tx, ty = tile(2, 1, c_terra)
    shapes.append(f'<circle cx="{tx+s//2}" cy="{ty+s//2}" r="{s//4}" fill="{c_cream}"/>')

    tx, ty = tile(3, 1, c_bg)
    shapes.append(f'<rect x="{tx}" y="{ty}" width="{s//2}" height="{s}" fill="{c_forest}"/>')
    shapes.append(f'<circle cx="{tx+s*3//4}" cy="{ty+s//2}" r="{s//5}" fill="{c_terra}"/>')

    tx, ty = tile(4, 1, c_gold)
    shapes.append(f'<polygon points="{tx+s},{ty} {tx+s},{ty+s} {tx},{ty+s}" fill="{c_dark}"/>')

    tx, ty = tile(5, 1, c_terra)
    shapes.append(f'<path d="M{tx},{ty} A{s},{s} 0 0 0 {tx+s},{ty+s} L{tx+s},{ty} Z" fill="{c_cream}"/>')

    # Row 2
    tx, ty = tile(0, 2, c_dark)
    shapes.append(f'<rect x="{tx+s//4}" y="{ty+s//4}" width="{s//2}" height="{s//2}" fill="{c_cream}"/>')

    tx, ty = tile(1, 2, c_gold)
    shapes.append(f'<polygon points="{tx},{ty} {tx+s},{ty} {tx+s},{ty+s}" fill="{c_forest}"/>')

    tx, ty = tile(2, 2, c_cream)
    shapes.append(f'<path d="M{tx},{ty+s} A{s},{s} 0 0 1 {tx+s},{ty} L{tx+s},{ty+s} Z" fill="{c_dark}"/>')

    tx, ty = tile(3, 2, c_terra)
    shapes.append(f'<polygon points="{tx},{ty} {tx+s},{ty+s} {tx},{ty+s}" fill="{c_gold}"/>')

    tx, ty = tile(4, 2, c_forest)
    shapes.append(f'<circle cx="{tx+s//2}" cy="{ty+s//2}" r="{s//3}" fill="{c_cream}"/>')

    tx, ty = tile(5, 2, c_dark)
    shapes.append(f'<path d="M{tx},{ty} A{s},{s} 0 0 1 {tx+s},{ty+s} L{tx},{ty+s} Z" fill="{c_terra}"/>')

    return "\n    ".join(shapes)


def generate_hero_svg(config: dict) -> str:
    p = config["palette"]
    eyebrow = esc(config.get("eyebrow", "STUDIO / OPEN SOURCE"))
    display_name = esc(config.get("display_name", "BAAY-FAAL"))
    subtitle = esc(config.get("subtitle", ""))
    badge = esc(config.get("badge", f"GITHUB / @{config.get('username', 'BAAY-FAAL').upper()}"))

    # Patchwork positioned right: 6 tiles * 72px = 432px wide, 3 * 72px = 216px tall
    patch_x, patch_y, tile_size = 736, 32, 72
    patch_w, patch_h = tile_size * 6, tile_size * 3
    patchwork = render_patchwork(patch_x, patch_y, tile_size, p)

    badge_w = max(168, len(badge) * 8 + 28)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 280" width="1200" height="280" role="img" aria-label="{display_name}">
  <defs>
    <clipPath id="patch-clip">
      <rect x="{patch_x}" y="{patch_y}" width="{patch_w}" height="{patch_h}" rx="2"/>
    </clipPath>
  </defs>

  <rect width="1200" height="280" fill="{p['bg']}"/>
  <rect x="0.5" y="0.5" width="1199" height="279" fill="none" stroke="{p['border']}"/>

  <!-- Left Editorial Typography -->
  <text x="48" y="68" fill="{p['muted']}" font-family="{MONO_FONT}" font-size="13" letter-spacing="2.4">{eyebrow}</text>

  <text x="46" y="156" fill="{p['text']}" font-family="{SANS_FONT}" font-size="88" font-weight="800" letter-spacing="-2">{display_name}</text>

  <text x="48" y="196" fill="{p['muted']}" font-family="{MONO_FONT}" font-size="12.5" letter-spacing="1.4">{subtitle}</text>

  <rect x="48" y="218" width="{badge_w}" height="30" rx="2" fill="{p['surface']}" stroke="{p['border']}"/>
  <text x="{48 + badge_w // 2}" y="237" text-anchor="middle" fill="{p['text']}" font-family="{MONO_FONT}" font-size="11.5" letter-spacing="1.6">{badge}</text>

  <!-- Right Modern Geometric Patchwork -->
  <g clip-path="url(#patch-clip)">
    {patchwork}
  </g>
  <rect x="{patch_x}" y="{patch_y}" width="{patch_w}" height="{patch_h}" rx="2" fill="none" stroke="{p['border']}"/>
</svg>
"""


def generate_stats_svg(stats: list[dict], config: dict) -> str:
    p = config["palette"]
    cols = len(stats)
    col_w = 1200 / cols

    blocks: list[str] = []
    for i, item in enumerate(stats):
        x = i * col_w
        if i > 0:
            blocks.append(f'<line x1="{x:.1f}" y1="24" x2="{x:.1f}" y2="116" stroke="{p["border"]}"/>')
        color = p["gold"] if item.get("accent") else p["text"]
        blocks.append(
            f'<text x="{x + 48:.1f}" y="52" fill="{p["muted"]}" font-family="{MONO_FONT}" font-size="12" letter-spacing="1.8">{esc(item["label"])}</text>'
        )
        blocks.append(
            f'<text x="{x + 48:.1f}" y="102" fill="{color}" font-family="{SANS_FONT}" font-size="44" font-weight="800" letter-spacing="-1">{esc(item["value"])}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 140" width="1200" height="140" role="img" aria-label="GitHub Stats">
  <rect width="1200" height="140" fill="{p['bg']}"/>
  <rect x="0.5" y="0.5" width="1199" height="139" fill="none" stroke="{p['border']}"/>
  {"".join(blocks)}
</svg>
"""


def generate_projects_svg(projects: list[dict], config: dict) -> str:
    p = config["palette"]
    dot_colors = [p["terracotta"], p["gold"], p["forest"]]

    card_w = 352
    card_h = 172
    gap = 24
    start_x = 48
    start_y = 56

    cards: list[str] = []
    for idx, proj in enumerate(projects[:3]):
        cx = start_x + idx * (card_w + gap)
        accent = dot_colors[idx % len(dot_colors)]
        title = esc(proj["name"].upper()[:22])
        lang = esc(proj["language"].upper()[:14])
        lines = textwrap.wrap(proj["description"], width=40)[:2]
        if len(proj["description"]) > 80 and lines:
            lines[-1] = lines[-1].rstrip(" .") + "…"

        desc_svg = ""
        for li, line in enumerate(lines):
            desc_svg += (
                f'<text x="{cx + 24}" y="{start_y + 98 + li * 20}" '
                f'fill="{p["muted"]}" font-family="{SANS_FONT}" font-size="13.5">{esc(line)}</text>'
            )

        pill_w = max(56, len(lang) * 8 + 20)
        cards.append(f"""
  <rect x="{cx}" y="{start_y}" width="{card_w}" height="{card_h}" rx="2" fill="{p['surface']}" stroke="{p['border']}"/>
  <text x="{cx + 24}" y="{start_y + 32}" fill="{p['muted']}" font-family="{MONO_FONT}" font-size="11.5" letter-spacing="1.2">{idx + 1:02d}</text>
  <circle cx="{cx + card_w - 28}" cy="{start_y + 28}" r="5" fill="{accent}"/>
  <text x="{cx + 24}" y="{start_y + 68}" fill="{p['text']}" font-family="{SANS_FONT}" font-size="22" font-weight="700" letter-spacing="0.3">{title}</text>
  {desc_svg}
  <rect x="{cx + 24}" y="{start_y + card_h - 42}" width="{pill_w}" height="24" rx="2" fill="none" stroke="{p['border']}"/>
  <text x="{cx + 24 + pill_w // 2}" y="{start_y + card_h - 26}" text-anchor="middle" fill="{p['muted']}" font-family="{MONO_FONT}" font-size="10.5" letter-spacing="1.2">{lang}</text>""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 264" width="1200" height="264" role="img" aria-label="Selected Work">
  <rect width="1200" height="264" fill="{p['bg']}"/>
  <rect x="0.5" y="0.5" width="1199" height="263" fill="none" stroke="{p['border']}"/>
  <text x="48" y="34" fill="{p['muted']}" font-family="{MONO_FONT}" font-size="11.5" letter-spacing="2">SELECTED WORK</text>
  {"".join(cards)}
</svg>
"""


def generate_languages_svg(languages: list[dict], config: dict) -> str:
    p = config["palette"]
    bar_colors = [p["terracotta"], p["gold"], p["forest"], p["text"], p["muted"]]

    bar_x = 48
    bar_y = 48
    bar_w = 1104
    bar_h = 16

    segments: list[str] = []
    legend: list[str] = []

    cursor_x = float(bar_x)
    legend_x = float(bar_x)

    for idx, item in enumerate(languages):
        pct = max(0, int(item["pct"]))
        if pct == 0:
            continue
        color = bar_colors[idx % len(bar_colors)]
        seg_w = bar_w - (cursor_x - bar_x) if idx == len(languages) - 1 else (bar_w * pct / 100.0)
        segments.append(
            f'<rect x="{cursor_x:.1f}" y="{bar_y}" width="{max(seg_w, 2):.1f}" height="{bar_h}" fill="{color}"/>'
        )
        cursor_x += seg_w

        label = f"{item['name']}  {pct}%"
        legend.append(f'<rect x="{legend_x:.1f}" y="82" width="9" height="9" rx="1" fill="{color}"/>')
        legend.append(
            f'<text x="{legend_x + 16:.1f}" y="91" fill="{p["muted"]}" font-family="{MONO_FONT}" font-size="12" letter-spacing="0.6">{esc(label)}</text>'
        )
        legend_x += max(130, len(label) * 8.2 + 40)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 116" width="1200" height="116" role="img" aria-label="Primary Languages and Stack">
  <defs>
    <clipPath id="bar-clip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="2"/>
    </clipPath>
  </defs>
  <rect width="1200" height="116" fill="{p['bg']}"/>
  <rect x="0.5" y="0.5" width="1199" height="115" fill="none" stroke="{p['border']}"/>

  <circle cx="52" cy="27" r="3" fill="{p['muted']}"/>
  <text x="64" y="31" fill="{p['muted']}" font-family="{MONO_FONT}" font-size="11.5" letter-spacing="2">PRIMARY LANGUAGES &amp; STACK</text>

  <g clip-path="url(#bar-clip)">
    {"".join(segments)}
  </g>

  {"".join(legend)}
</svg>
"""


def main() -> int:
    config = load_config()
    username = os.environ.get("GITHUB_USERNAME") or config.get("username", "Baay-Faal")
    use_preview = "--preview" in sys.argv

    if use_preview:
        print("[info] Generating preview SVGs with sample data...")
        data = preview_data()
    else:
        try:
            print(f"[info] Fetching live GitHub data for @{username}...")
            data = fetch_github_data(username, config)
        except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as exc:
            print(f"[warn] Live fetch failed ({exc}); falling back to preview data.", file=sys.stderr)
            data = preview_data()

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    outputs = {
        ASSETS_DIR / "hero.svg": generate_hero_svg(config),
        ASSETS_DIR / "stats.svg": generate_stats_svg(data["stats"], config),
        ASSETS_DIR / "projects.svg": generate_projects_svg(data["projects"], config),
        ASSETS_DIR / "languages.svg": generate_languages_svg(data["languages"], config),
    }

    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8")
        print(f"[ok] Wrote {path.relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
