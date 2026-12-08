#!/usr/bin/env python3
"""Fetch live GitHub GraphQL stats for Reiii0-0, regenerate animated assets/stats-card.svg,
and bump the cache-busting query string in README.md so GitHub Camo refreshes immediately."""

from collections import Counter
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import re
import urllib.request

USERNAME = os.environ.get("GH_USERNAME", "Reiii0-0")
TOKEN = os.environ.get("STATS_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "stats-card.svg"
README = ROOT / "README.md"

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar { totalContributions }
      totalCommitContributions
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC) {
      totalCount
      nodes {
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""

COLORS = ["#fbf7ea", "#9ec0f0", "#d97b68", "#b7cde9", "#6d8bc0"]


def fetch_stats() -> dict:
    if not TOKEN:
        raise RuntimeError("Missing GITHUB_TOKEN or STATS_TOKEN")
    payload = json.dumps({"query": QUERY, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "reiii0-0-stats-updater",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")

    user = data["data"]["user"]
    contrib = user["contributionsCollection"]
    repos = user["repositories"]
    langs = Counter()
    for node in repos["nodes"]:
        for edge in node["languages"]["edges"]:
            langs[edge["node"]["name"]] += edge["size"]

    total_bytes = sum(langs.values()) or 1
    top5 = [(name, round(size * 100.0 / total_bytes, 1)) for name, size in langs.most_common(5)]
    now_utc = datetime.now(timezone.utc)
    return {
        "total_contributions": contrib["contributionCalendar"]["totalContributions"],
        "commits": contrib["totalCommitContributions"],
        "public_repos": repos["totalCount"],
        "top_langs": top5,
        "updated": now_utc.strftime("%b %d, %Y"),
        "cache_key": f"{contrib['contributionCalendar']['totalContributions']}-{contrib['totalCommitContributions']}-{repos['totalCount']}",
    }


def render_svg(stats: dict) -> str:
    bar_x = 468
    bar_w = 388
    langs = stats["top_langs"]
    rects = []
    cursor = bar_x
    for idx, (_, pct) in enumerate(langs):
        seg_w = max(4, round(bar_w * (pct / 100.0)))
        if idx == len(langs) - 1:
            seg_w = max(4, (bar_x + bar_w) - cursor)
        rects.append(f'    <rect x="{cursor}" y="88" width="{seg_w}" height="10" fill="{COLORS[idx % len(COLORS)]}" />')
        cursor += seg_w

    if len(langs) >= 3:
        headline_langs = f"{html.escape(langs[0][0])}, {html.escape(langs[1][0])} &amp; {html.escape(langs[2][0])}"
    else:
        headline_langs = html.escape(", ".join(n for n, _ in langs) or "Code")

    legend_coords = [
        (474, 126, 486, 606),
        (678, 126, 690, 748),
        (474, 154, 486, 562),
        (618, 154, 630, 664),
        (718, 154, 730, 804),
    ]
    legend_svg = []
    for idx, (name, pct) in enumerate(langs[:5]):
        cx, cy, tx, px = legend_coords[idx]
        col = COLORS[idx % len(COLORS)]
        short_name = html.escape(name[:16])
        legend_svg.append(
            f'  <circle cx="{cx}" cy="{cy}" r="4.5" fill="{col}" />\n'
            f'  <text x="{tx}" y="{cy + 4}" fill="#fbf7ea" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="12.5">{short_name}</text>\n'
            f'  <text x="{px}" y="{cy + 4}" fill="#d5e4f8" font-family="ui-monospace, SFMono-Regular, monospace" font-size="12">{pct:.1f}%</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 206" width="100%" role="img" aria-label="Verified GitHub activity and public language breakdown for {USERNAME}">
  <defs>
    <linearGradient id="denimBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#3c578a" />
      <stop offset="100%" stop-color="#2c4470" />
    </linearGradient>
    <linearGradient id="barSheen" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0" />
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.34" />
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0" />
    </linearGradient>
    <clipPath id="barClip">
      <rect x="{bar_x}" y="88" width="{bar_w}" height="10" rx="5" />
    </clipPath>
  </defs>

  <style>
    .live-ring {{
      transform-box: fill-box;
      transform-origin: center;
      animation: livePulse 2.8s cubic-bezier(0.23, 1, 0.32, 1) infinite;
    }}
    .sheen {{
      animation: sheenSweep 6.5s ease-in-out infinite;
    }}
    @keyframes livePulse {{
      0% {{ transform: scale(1); opacity: 0.6; }}
      70% {{ transform: scale(2.3); opacity: 0; }}
      100% {{ transform: scale(2.3); opacity: 0; }}
    }}
    @keyframes sheenSweep {{
      0%, 20% {{ transform: translateX(-140px); }}
      80%, 100% {{ transform: translateX(460px); }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .live-ring, .sheen {{ animation: none !important; }}
    }}
  </style>

  <rect x="1" y="1" width="898" height="204" rx="8" fill="url(#denimBg)" stroke="#7c98c9" stroke-opacity="0.45" stroke-width="1" />
  <rect x="11" y="11" width="878" height="184" rx="4" fill="none" stroke="#fbf7ea" stroke-opacity="0.2" stroke-width="1" stroke-dasharray="6 6" />
  <line x1="436" y1="26" x2="436" y2="180" stroke="#fbf7ea" stroke-opacity="0.22" stroke-width="1" />

  <circle cx="40" cy="38" r="3.2" fill="#9ec0f0" class="live-ring" />
  <circle cx="40" cy="38" r="3" fill="#e9f2ff" />
  <text x="52" y="42" fill="#d5e4f8" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="11" font-weight="600" letter-spacing="1.4">GITHUB ACTIVITY · LAST 12 MONTHS</text>

  <text x="36" y="102" fill="#fbf7ea" font-family="Georgia, 'Times New Roman', serif" font-size="48" font-weight="400">{stats['total_contributions']}</text>
  <text x="128" y="84" fill="#d5e4f8" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="13">contributions</text>
  <text x="128" y="102" fill="#b7cde9" font-family="ui-monospace, SFMono-Regular, monospace" font-size="12">{stats['commits']} commits · {stats['public_repos']} public repos</text>

  <line x1="36" y1="126" x2="404" y2="126" stroke="#fbf7ea" stroke-opacity="0.18" stroke-width="1" />
  <text x="36" y="150" fill="#d5e4f8" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="11" font-weight="600" letter-spacing="1">PORTFOLIO ARCHIVE</text>
  <text x="36" y="170" fill="#fbf7ea" font-family="ui-monospace, SFMono-Regular, monospace" font-size="12.5">arrete.me · projects · field notes</text>

  <text x="468" y="42" fill="#d5e4f8" font-family="ui-sans-serif, system-ui, -apple-system, sans-serif" font-size="11" font-weight="600" letter-spacing="1.4">PUBLIC REPOSITORY LANGUAGES</text>
  <text x="468" y="68" fill="#fbf7ea" font-family="Georgia, 'Times New Roman', serif" font-style="italic" font-size="20">{headline_langs}</text>

  <g clip-path="url(#barClip)">
{chr(10).join(rects)}
    <rect x="{bar_x}" y="88" width="90" height="10" fill="url(#barSheen)" class="sheen" />
  </g>

{chr(10).join(legend_svg)}

  <text x="856" y="182" text-anchor="end" fill="#b7cde9" font-family="ui-monospace, SFMono-Regular, monospace" font-size="10.5">Synced {stats['updated']} · {USERNAME}</text>
</svg>
"""


def bump_readme_cache(cache_key: str) -> None:
    if not README.exists():
        return
    txt = README.read_text(encoding="utf-8")
    updated = re.sub(
        r'(\./assets/stats-card\.svg)(?:\?v=[^"\')\s]+)?',
        rf'\1?v={cache_key}',
        txt,
    )
    if updated != txt:
        README.write_text(updated, encoding="utf-8")


if __name__ == "__main__":
    stats = fetch_stats()
    OUT.write_text(render_svg(stats), encoding="utf-8")
    bump_readme_cache(stats["cache_key"])
    print(f"Updated {OUT} ({stats['total_contributions']} contributions, {stats['commits']} commits, {stats['public_repos']} public repos)")
