#!/usr/bin/env python3
"""Refresh the animated activity card in the GitHub profile README."""

from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen

USERNAME = os.environ.get("GH_USERNAME", "Reiii0-0")
ROOT = Path(__file__).resolve().parent.parent
GITHUB_API = "https://api.github.com"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class Activity:
    year: int
    commits: int
    contributions: int
    start: date
    end: date
    monthly_contributions: tuple[tuple[str, int], ...]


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


def monthly_totals(calendar, start, end):
    month_values = {}
    labels = {}
    cursor = date(start.year, start.month, 1)
    last_month = date(end.year, end.month, 1)
    while cursor <= last_month:
        key = cursor.strftime("%Y-%m")
        month_values[key] = 0
        if cursor.month == start.month and cursor.year == start.year:
            labels[key] = f"{MONTHS[cursor.month - 1]} '{cursor.year % 100:02d}"
        elif cursor.month == end.month and cursor.year == end.year:
            labels[key] = f"{MONTHS[cursor.month - 1]} '{cursor.year % 100:02d}"
        else:
            labels[key] = MONTHS[cursor.month - 1]
        cursor = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)

    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            day_date = date.fromisoformat(day["date"])
            if start <= day_date <= end:
                month_values[day_date.strftime("%Y-%m")] += day["contributionCount"]
    monthly = tuple((labels[key], value) for key, value in month_values.items())
    if sum(value for _, value in monthly) != calendar["totalContributions"]:
        raise RuntimeError("Rolling monthly contribution totals do not match GitHub's profile total")
    return monthly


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
          contributionCalendar {{
            totalContributions
            weeks {{ contributionDays {{ date contributionCount }} }}
          }}
        }}
      }}
    }}"""
    result = fetch_graphql(query)
    calendar = result["rolling"]["contributionCalendar"]
    return Activity(
        year=today.year,
        commits=result["annual"]["totalCommitContributions"],
        contributions=calendar["totalContributions"],
        start=rolling_start,
        end=today,
        monthly_contributions=monthly_totals(calendar, rolling_start, today),
    )


def render_svg(activity):
    max_month = max((count for _, count in activity.monthly_contributions), default=1) or 1
    month_bars = []
    for index, (month, count) in enumerate(activity.monthly_contributions):
        x = 49 + index * 48
        height = max(2, round(68 * count / max_month)) if count else 0
        y = 338 - height
        label = month.replace("'", "’")
        fill = "#9b3a2b" if count == max_month else "#4a68a0"
        month_bars.append(
            f'    <g class="month"><title>{month}: {count} contributions</title>\n'
            f'      <rect x="{x}" y="270" width="22" height="68" rx="2" class="track"/>\n'
            f'      <rect x="{x}" y="{y}" width="22" height="{height}" rx="2" fill="{fill}" '
            f'class="month-bar" style="animation-delay:{index * 32}ms"/>\n'
            f'      <text x="{x + 11}" y="{max(258, y - 8)}" text-anchor="middle" class="month-count">{count}</text>\n'
            f'      <text x="{x + 11}" y="366" text-anchor="middle" class="month-label">{escape(label)}</text>\n'
            f'    </g>'
        )

    monthly_description = ", ".join(f"{month}: {count}" for month, count in activity.monthly_contributions)
    description = (
        f"{activity.year} calendar-year commit contributions: {activity.commits}. "
        f"Total contributions in the rolling 12-month window: {activity.contributions}, "
        f"from {activity.start.isoformat()} through {activity.end.isoformat()}. "
        f"Monthly totals: {monthly_description}."
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 430" width="720" height="430" role="img" aria-labelledby="title description">
  <title id="title">Rei's GitHub activity archive</title>
  <desc id="description">{escape(description)}</desc>
  <style>
    .heading {{ font: 34px Georgia, serif; letter-spacing: -.6px; fill: #1d3a63 }}
    .period {{ font: italic 15px Georgia, serif; fill: #3d5c86 }}
    .count {{ font: 700 48px Georgia, serif; fill: #294e84; font-variant-numeric: lining-nums tabular-nums }}
    .metric-label {{ font: 600 16px system-ui, sans-serif; fill: #1d3a63 }}
    .metric-detail {{ font: 14px system-ui, sans-serif; fill: #3d5c86 }}
    .chart-heading {{ font: italic 22px Georgia, serif; fill: #1d3a63 }}
    .month-label {{ font: 12px system-ui, sans-serif; fill: #1d3a63 }}
    .month-count {{ font: 12px ui-monospace, monospace; fill: #1d3a63; font-variant-numeric: tabular-nums }}
    .footnote {{ font: 13px system-ui, sans-serif; fill: #3d5c86 }}
    .track {{ fill: #e3d9bd }}
    @media (prefers-reduced-motion: no-preference) {{
      .month-bar {{
        transform-box: fill-box;
        transform-origin: center bottom;
        animation: bar-rise 640ms cubic-bezier(.23, 1, .32, 1) both;
      }}
      @keyframes bar-rise {{
        from {{ transform: scaleY(.06); opacity: .55 }}
        to {{ transform: scaleY(1); opacity: 1 }}
      }}
    }}
  </style>
  <rect x=".5" y=".5" width="719" height="429" fill="#f9f5e8" stroke="#d8cfb9"/>
  <line x1="32" y1="20" x2="688" y2="20" stroke="#4a68a0" stroke-width="2"/>
  <text x="42" y="59" class="heading">Activity archive</text>
  <text x="676" y="55" text-anchor="end" class="period">{activity.start.strftime('%d %b %Y')} to {activity.end.strftime('%d %b %Y')}</text>
  <line x1="42" y1="82" x2="678" y2="82" stroke="#b9ad90"/>
  <text x="42" y="157" class="count">{activity.commits:,}</text>
  <text x="158" y="132" class="metric-label">Commit contributions</text>
  <text x="158" y="157" class="metric-detail">{activity.year} calendar year</text>
  <line x1="352" y1="108" x2="352" y2="174" stroke="#d8cfb9"/>
  <text x="380" y="157" class="count">{activity.contributions:,}</text>
  <text x="509" y="132" class="metric-label">Total contributions</text>
  <text x="509" y="157" class="metric-detail">Rolling 12 months</text>
  <line x1="42" y1="192" x2="678" y2="192" stroke="#b9ad90"/>
  <text x="42" y="226" class="chart-heading">Contributions by month</text>
  <text x="678" y="224" text-anchor="end" class="metric-detail">First and last months are partial</text>
{chr(10).join(month_bars)}
  <line x1="42" y1="385" x2="678" y2="385" stroke="#b9ad90"/>
  <text x="42" y="411" class="footnote">Monthly totals follow GitHub's profile contribution calendar.</text>
</svg>
"""


def update(activity):
    svg = render_svg(activity)
    cache_key = sha256(svg.encode()).hexdigest()[:12]
    image_alt = (
        f"{activity.commits:,} commits in {activity.year}. "
        f"{activity.contributions:,} total contributions in the past 12 months. Monthly contribution chart."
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
