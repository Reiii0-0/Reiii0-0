#!/usr/bin/env python3
"""Refresh the two counters in the GitHub profile README."""

from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen

USERNAME = os.environ.get("GH_USERNAME", "Reiii0-0")
ROOT = Path(__file__).resolve().parent.parent
GITHUB_API = "https://api.github.com"


@dataclass(frozen=True)
class Activity:
    year: int
    commits: int
    contributions: int


def headers():
    return {
        "Accept": "application/vnd.github+json",
        "User-Agent": "rei-github-profile",
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
    }


def fetch_graphql(query):
    if not os.environ.get("GITHUB_TOKEN"):
        raise RuntimeError("GITHUB_TOKEN is required to fetch yearly contribution statistics")
    payload = json.dumps({"query": query, "variables": {"login": USERNAME}}).encode("utf-8")
    request = Request(GITHUB_API + "/graphql", data=payload, headers=headers(), method="POST")
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        messages = "; ".join(error.get("message", "GraphQL request failed") for error in result["errors"])
        raise RuntimeError(f"GitHub contribution query failed: {messages}")
    if not result.get("data", {}).get("user"):
        raise RuntimeError("GitHub did not return the requested profile")
    return result["data"]["user"]


def fetch_activity():
    today = date.today()
    year_start = today.replace(month=1, day=1)
    rolling_start = today - timedelta(days=365)
    query = f"""
    query($login: String!) {{
      user(login: $login) {{
        annual: contributionsCollection(from: "{year_start}T00:00:00Z", to: "{today}T23:59:59Z") {{
          totalCommitContributions
        }}
        rolling: contributionsCollection(from: "{rolling_start}T00:00:00Z", to: "{today}T23:59:59Z") {{
          contributionCalendar {{ totalContributions }}
        }}
      }}
    }}"""
    result = fetch_graphql(query)
    return Activity(
        year=today.year,
        commits=result["annual"]["totalCommitContributions"],
        contributions=result["rolling"]["contributionCalendar"]["totalContributions"],
    )


def render_svg(activity):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 148" width="600" height="148" role="img" aria-labelledby="title">
  <title id="title">{activity.commits:,} commits in {activity.year}. {activity.contributions:,} total contributions in the past 12 months.</title>
  <style>
    .label {{ font: 600 23px system-ui, sans-serif; fill: #1d3a63 }}
    .count {{ font: bold 47px Georgia, serif; fill: #1d3a63 }}
    .period {{ font: 21px system-ui, sans-serif; fill: #3d5c86 }}
    @media (prefers-reduced-motion: no-preference) {{
      .cursor {{ animation: blink 650ms step-end 2; }}
      @keyframes blink {{ 50% {{ opacity: 0; }} }}
    }}
  </style>
  <rect x=".5" y=".5" width="599" height="147" rx="13" fill="#f9f5e8" stroke="#b9ad90"/>
  <path d="M300 22v104" stroke="#b9ad90"/>
  <text x="24" y="41" class="label">Commits</text>
  <text x="24" y="91" class="count">{activity.commits:,}</text>
  <text x="24" y="124" class="period">{activity.year} calendar year</text>
  <text x="324" y="41" class="label">Total contributions</text>
  <text x="324" y="91" class="count">{activity.contributions:,}</text>
  <text x="324" y="124" class="period">Past 12 months</text>
  <path class="cursor" d="M552 119h20" stroke="#9b3a2b" stroke-width="3" aria-hidden="true"/>
</svg>
"""


def update(activity):
    svg = render_svg(activity)
    cache_key = sha256(svg.encode()).hexdigest()[:12]
    image_alt = (
        f"{activity.commits:,} commits in {activity.year}. "
        f"{activity.contributions:,} total contributions in the past 12 months."
    )
    readme_path = ROOT / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    readme, images = re.subn(
        r'https://raw\.githubusercontent\.com/Reiii0-0/Reiii0-0/main/assets/stats-card\.svg(?:\?v=[^"]+)?',
        f"https://raw.githubusercontent.com/Reiii0-0/Reiii0-0/main/assets/stats-card.svg?v={cache_key}",
        readme,
    )
    readme, alts = re.subn(
        r'(stats-card\.svg\?v=[^"]+"\s+alt=")[^"]*(")',
        lambda match: f'{match[1]}{image_alt}{match[2]}',
        readme,
    )
    if (images, alts) != (1, 1):
        raise ValueError("README must contain one stats image with alt text")
    (ROOT / "assets" / "stats-card.svg").write_text(svg, encoding="utf-8")
    readme_path.write_text(readme, encoding="utf-8")


if __name__ == "__main__":
    update(fetch_activity())
