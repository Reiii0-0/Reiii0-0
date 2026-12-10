#!/usr/bin/env python3
"""Refresh the profile card and its text equivalent from GitHub's public REST API."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

USERNAME = os.environ.get("GH_USERNAME", "Reiii0-0")
ROOT = Path(__file__).resolve().parent.parent
GITHUB_API = "https://api.github.com"
PUBLIC_COMMIT_QUERY = f"author:{USERNAME} is:public"
COLORS = ("#3d588c", "#4a68a0", "#294e84", "#6681ad", "#9b3a2b")


@dataclass(frozen=True)
class Repository:
    name: str
    stars: int
    pushed_at: str | None


@dataclass(frozen=True)
class Snapshot:
    repositories: tuple[Repository, ...]
    languages: tuple[tuple[str, int], ...]
    public_commits: int


def fetch(path):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "rei-github-profile",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    with urlopen(Request(GITHUB_API + path, headers=headers), timeout=20) as response:
        return json.load(response), response.headers.get("Link", "")


def fetch_snapshot():
    repos = []
    languages = Counter()
    user = quote(USERNAME, safe="")
    page = 1
    while True:
        response, links = fetch(f"/users/{user}/repos?type=owner&per_page=100&page={page}")
        for repo in response:
            if repo["private"]:
                continue
            repos.append(Repository(repo["name"], repo["stargazers_count"], repo["pushed_at"]))
            sizes, _ = fetch(f"/repos/{user}/{quote(repo['name'], safe='')}/languages")
            languages.update(sizes)
        if 'rel="next"' not in links:
            break
        page += 1
    ranked = tuple(sorted(languages.items(), key=lambda item: (-item[1], item[0].casefold(), item[0])))
    query = urlencode({"q": PUBLIC_COMMIT_QUERY, "per_page": 1})
    commits, _ = fetch(f"/search/commits?{query}")
    if commits["incomplete_results"]:
        raise RuntimeError("GitHub returned an incomplete public commit search")
    return Snapshot(tuple(repos), ranked, commits["total_count"])


def language_mix(snapshot):
    ranked = snapshot.languages
    displayed = list(ranked[:4])
    if len(ranked) > 4:
        displayed.append(("Other languages", sum(size for _, size in ranked[4:])))
    total = sum(size for _, size in ranked)
    return [(name, 100 * size / total) for name, size in displayed] if total else []


def render_svg(snapshot):
    mixes = language_mix(snapshot)
    rows = []
    for index, (name, percent) in enumerate(mixes):
        y = 216 + index * 32
        label = name if len(name) <= 18 else f"{name[:17]}…"
        rows.append(
            f'    <text x="52" y="{y}" class="language">{escape(label)}</text>\n'
            f'    <rect x="253" y="{y - 12}" width="242" height="9" rx="2" fill="#e1dac6"/>\n'
            f'    <rect x="253" y="{y - 12}" width="{percent * 2.42:.3f}" height="9" rx="2" '
            f'fill="{COLORS[index]}" class="slip" style="animation-delay:{index * 60}ms"/>\n'
            f'    <text x="588" y="{y}" text-anchor="end" class="number">{percent:.1f}%</text>'
        )
    if not rows:
        rows.append('    <text x="52" y="216" class="language">No language data available.</text>')
    stars = sum(repo.stars for repo in snapshot.repositories)
    description = ", ".join(f"{name} {percent:.1f}%" for name, percent in mixes)
    height = 250 + (max(1, len(mixes)) - 1) * 32
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 {height}" width="640" height="{height}" role="img" aria-labelledby="title description">
  <title id="title">The public archive</title>
  <desc id="description">{snapshot.public_commits:,} indexed public commits, {len(snapshot.repositories)} public repositories, {stars} stars received, {len(snapshot.languages)} languages. {escape(description or 'No language data available.')}</desc>
  <style>
    .heading {{ font: 38px Georgia, serif; letter-spacing: -.7px; fill: #fbf7ea }}
    .commits {{ font: 700 25px Georgia, serif; fill: #9b3a2b }}
    .stats {{ font: 20px system-ui, sans-serif; fill: #1d3a63 }}
    .label {{ font: 700 17px ui-monospace, monospace; letter-spacing: .35px; fill: #1d3a63 }}
    .language {{ font: 20px system-ui, sans-serif; fill: #1d3a63 }}
    .number {{ font: 19px ui-monospace, monospace; fill: #1d3a63 }}
    @media (prefers-reduced-motion: no-preference) {{
      .slip {{
        transform-box: fill-box;
        transform-origin: left center;
        animation: file-slip 860ms cubic-bezier(.23, 1, .32, 1) backwards;
      }}
      .commits {{
        animation: ink-stamp 420ms cubic-bezier(.23, 1, .32, 1) both;
      }}
      @keyframes ink-stamp {{
        from {{ opacity: .65; transform: translateY(-4px) }}
        to {{ opacity: 1; transform: translateY(0) }}
      }}
      @keyframes file-slip {{
        from {{ transform: scaleX(.72); opacity: .55 }}
        to {{ transform: scaleX(1); opacity: 1 }}
      }}
    }}
  </style>
  <rect x=".5" y=".5" width="639" height="{height - 1}" rx="14" fill="#3d588c" stroke="#3d588c"/>
  <path d="M 21 18 V {height - 18}" stroke="#d5e4f8" stroke-width="1.5" stroke-dasharray="3 5" opacity=".68"/>
  <path d="M 32 79 H 595 L 620 104 V {height - 17} H 32 Z" fill="#f9f5e8"/>
  <path d="M 595 79 V 104 H 620 Z" fill="#e3d9bd"/>
  <path d="M 32 79 H 595" stroke="#d5e4f8"/>
  <text x="48" y="54" class="heading">The public archive</text>
  <text x="52" y="118" class="commits">{snapshot.public_commits:,} public commits</text>
  <text x="52" y="147" class="stats">{len(snapshot.repositories)} repos · {stars} stars received · {len(snapshot.languages)} languages</text>
  <line x1="52" y1="162" x2="588" y2="162" stroke="#b9ad90"/>
  <text x="52" y="184" class="label">LANGUAGE SHARE BY BYTES</text>
{chr(10).join(rows)}
</svg>
"""


def render_details(snapshot):
    stars = sum(repo.stars for repo in snapshot.repositories)
    mix = ", ".join(f"{name} {percent:.1f}%" for name, percent in language_mix(snapshot))
    commit_url = "https://github.com/search?" + urlencode({"q": PUBLIC_COMMIT_QUERY, "type": "commits"})
    lines = [
        f"- **Public commits authored:** [{snapshot.public_commits:,}]({commit_url})",
        f"- **Public repositories:** {len(snapshot.repositories)}",
        f"- **Stars received across public repositories:** {stars}",
        f"- **Languages detected:** {len(snapshot.languages)}",
        f"- **Share of detected bytes:** {mix or 'No language data available.'}",
        "",
        "The commit count comes from GitHub Search and includes indexed commits authored by Rei "
        "on default branches of public repositories, including work in other accounts.",
        "",
        "GitHub reports these bytes for public repositories owned by this account, including forks. "
        "Percentages are rounded to one decimal place.",
    ]
    recent = sorted(
        (repo for repo in snapshot.repositories if repo.pushed_at and repo.name.casefold() != USERNAME.casefold()),
        key=lambda repo: (repo.pushed_at, repo.name.casefold()),
        reverse=True,
    )[:3]
    if recent:
        lines.extend(("", "**Recently pushed**", ""))
        for repo in recent:
            url = f"https://github.com/{quote(USERNAME, safe='')}/{quote(repo.name, safe='')}"
            lines.append(f"- [`{repo.name}`]({url}) · {repo.pushed_at[:10]}")
    return "\n".join(lines)


def update(snapshot):
    svg = render_svg(snapshot)
    cache_key = sha256(svg.encode()).hexdigest()[:12]
    readme_path = ROOT / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    readme, images = re.subn(
        r'\./assets/stats-card\.svg(?:\?v=[^"]+)?',
        f"./assets/stats-card.svg?v={cache_key}",
        readme,
    )
    readme, blocks = re.subn(
        r"(<!-- public-stats:start -->).*?(<!-- public-stats:end -->)",
        lambda match: f"{match[1]}\n\n{render_details(snapshot)}\n\n{match[2]}",
        readme,
        flags=re.S,
    )
    if (images, blocks) != (1, 1):
        raise ValueError("README must contain one stats image and one stats details block")
    (ROOT / "assets" / "stats-card.svg").write_text(svg, encoding="utf-8")
    readme_path.write_text(readme, encoding="utf-8")


if __name__ == "__main__":
    update(fetch_snapshot())
