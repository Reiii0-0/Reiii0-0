#!/usr/bin/env python3
"""Refresh the animated activity card in the GitHub profile README."""

from base64 import b64encode
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
from tempfile import gettempdir
from urllib.request import Request, urlopen

from language_loc import LanguageStat, RepoSnapshot, collect_code_lines, summarize_languages


USERNAME = os.environ.get("GH_USERNAME", "Reiii0-0")
ROOT = Path(__file__).resolve().parent.parent
LOC_CACHE = Path(os.environ.get("LOC_CACHE_PATH", Path(gettempdir()) / f"{USERNAME}-profile-loc.json"))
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
    repository_count: int
    languages: tuple[LanguageStat, ...]


def headers():
    return {
        "Accept": "application/vnd.github+json",
        "User-Agent": "rei-github-profile",
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
    }


def fetch_graphql(query, variables=None):
    if not os.environ.get("GITHUB_TOKEN"):
        raise RuntimeError("GITHUB_TOKEN is required to fetch GitHub activity and language statistics")
    payload = json.dumps({"query": query, "variables": variables or {"login": USERNAME}}).encode("utf-8")
    request = Request(GITHUB_API + "/graphql", data=payload, headers=headers(), method="POST")
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        messages = "; ".join(error.get("message", "GraphQL request failed") for error in result["errors"])
        raise RuntimeError(f"GitHub GraphQL request failed: {messages}")
    data = result.get("data")
    if not data:
        raise RuntimeError("GitHub returned no data for the requested query")
    return data["user"]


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
    today = datetime.now(timezone.utc).date()
    year_start = today.replace(month=1, day=1)
    rolling_start = today - timedelta(days=365)
    repo_field = """
        repos: repositories(first: 100, after: $cursor, privacy: PUBLIC, isFork: false, ownerAffiliations: [OWNER]) {
          totalCount
          pageInfo { hasNextPage endCursor }
          nodes {
            id
            nameWithOwner
            url
            isEmpty
            defaultBranchRef {
              name
              target { ... on Commit { oid tree { oid } } }
            }
          }
        }
    """
    query = f"""
    query($login: String!, $cursor: String) {{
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
        {repo_field}
      }}
    }}"""
    result = fetch_graphql(query, {"login": USERNAME, "cursor": None})
    calendar = result["rolling"]["contributionCalendar"]
    repositories = list(result["repos"]["nodes"])
    repo_connection = result["repos"]
    repo_query = f"""
    query($login: String!, $cursor: String) {{
      user(login: $login) {{ {repo_field} }}
    }}"""
    while repo_connection["pageInfo"]["hasNextPage"]:
        page = fetch_graphql(
            repo_query,
            {"login": USERNAME, "cursor": repo_connection["pageInfo"]["endCursor"]},
        )
        repo_connection = page["repos"]
        repositories.extend(repo_connection["nodes"])

    snapshots = [RepoSnapshot.from_graphql(repository) for repository in repositories]
    repo_ids = {repo.repo_id for repo in snapshots}
    if len(repo_ids) != len(snapshots) or len(snapshots) != result["repos"]["totalCount"]:
        raise RuntimeError("Owned public repository inventory changed during pagination")
    monthly = monthly_totals(calendar, rolling_start, today)
    counts = collect_code_lines(snapshots, LOC_CACHE)

    return Activity(
        year=today.year,
        commits=result["annual"]["totalCommitContributions"],
        contributions=calendar["totalContributions"],
        start=rolling_start,
        end=today,
        monthly_contributions=monthly,
        repository_count=len(snapshots),
        languages=summarize_languages(counts),
    )


def render_svg(activity):
    max_month = max((count for _, count in activity.monthly_contributions), default=1) or 1
    month_bars = []
    for index, (month, count) in enumerate(activity.monthly_contributions):
        x = 49 + index * 50
        height = max(2, round(68 * count / max_month)) if count else 0
        y = 361 - height
        label = month.split()[0]
        fill = "#9b3a2b" if count == max_month else "#4a68a0"
        month_bars.append(
            f'    <g class="month"><title>{month}: {count} contributions</title>\n'
            f'      <rect x="{x}" y="293" width="22" height="68" rx="2" class="track"/>\n'
            f'      <rect x="{x}" y="{y}" width="22" height="{height}" rx="2" fill="{fill}" '
            f'class="month-bar" style="animation-delay:{index * 32}ms"/>\n'
            f'      <text x="{x + 11}" y="{y - 8}" text-anchor="middle" class="month-count">{count}</text>\n'
            f'      <text x="{x + 11}" y="391" text-anchor="middle" class="month-label">{escape(label)}</text>\n'
            f'    </g>'
        )

    language_rows = []
    leading_language = next(
        (language.name for language in activity.languages if language.name != "Other"), None
    )
    for index, language in enumerate(activity.languages):
        y = 534 + index * 52
        width = max(2, round(636 * language.share / 100))
        color = "#9b3a2b" if language.name == leading_language else "#4a68a0"
        language_rows.append(
            '    <g class="language-row">\n'
            f'      <text x="42" y="{y}" class="language-name">{escape(language.name)}</text>\n'
            f'      <rect x="42" y="{y + 12}" width="636" height="8" rx="2" class="language-track"/>\n'
            f'      <rect x="42" y="{y + 12}" width="{width}" height="8" rx="2" fill="{color}" '
            f'class="language-bar" style="animation-delay:{1040 + index * 48}ms"/>\n'
            f'      <text x="678" y="{y}" text-anchor="end" class="language-share">{language.share:.1f}%</text>\n'
            '    </g>'
        )

    if not language_rows:
        language_rows.append(
            '    <text x="42" y="522" class="footnote">No programming language code found in public repositories.</text>'
        )

    monthly_description = ", ".join(
        f"{month}: {count}" for month, count in activity.monthly_contributions
    )
    description = (
        f"{activity.year} calendar-year commit contributions: {activity.commits}. "
        f"Total contributions in the rolling 12-month window: {activity.contributions}, "
        f"from {activity.start.isoformat()} through {activity.end.isoformat()}. "
        f"Monthly contribution totals: {monthly_description}. "
        f"Programming languages by code lines across {activity.repository_count} public, non-fork repositories: "
        f"{describe_languages(activity.languages)}."
    )
    font = b64encode((ROOT / "assets/fonts/plus-jakarta-sans-latin.woff2").read_bytes()).decode("ascii")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 850" width="720" height="850" role="img" aria-labelledby="title description">
  <title id="title">Rei's GitHub activity archive</title>
  <desc id="description">{escape(description)}</desc>
  <style>
    @font-face {{
      font-family: 'Plus Jakarta Sans';
      src: url(data:font/woff2;base64,{font}) format('woff2');
      font-weight: 200 800;
    }}
    .heading {{ font: 700 36px 'Plus Jakarta Sans', system-ui, sans-serif; letter-spacing: -.6px; fill: #1d3a63 }}
    .period {{ font: 700 17px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #3d5c86 }}
    .count {{ font: 700 56px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #294e84; font-variant-numeric: lining-nums tabular-nums }}
    .metric-label {{ font: 700 22px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #1d3a63 }}
    .metric-detail {{ font: 700 18px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #3d5c86 }}
    .chart-heading {{ font: 700 26px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #1d3a63 }}
    .month-label {{ font: 700 15px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #1d3a63 }}
    .month-count {{ font: 700 17px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #1d3a63; font-variant-numeric: tabular-nums }}
    .language-name {{ font: 700 26px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #1d3a63 }}
    .language-share {{ font: 700 24px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #1d3a63; font-variant-numeric: tabular-nums }}
    .language-meta {{ font: 700 18px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #3d5c86 }}
    .footnote {{ font: 700 18px 'Plus Jakarta Sans', system-ui, sans-serif; fill: #3d5c86 }}
    .track, .language-track {{ fill: #e3d9bd }}
    @media (prefers-reduced-motion: no-preference) {{
      .month-bar {{
        transform-box: fill-box;
        transform-origin: center bottom;
        animation: bar-rise 640ms cubic-bezier(.23, 1, .32, 1) both;
      }}
      .language-bar {{
        transform-box: fill-box;
        transform-origin: left center;
        animation: language-fill 240ms cubic-bezier(.23, 1, .32, 1) both;
      }}
      @keyframes bar-rise {{
        from {{ transform: scaleY(.06); opacity: .55 }}
        to {{ transform: scaleY(1); opacity: 1 }}
      }}
      @keyframes language-fill {{
        from {{ transform: scaleX(.02); opacity: .55 }}
        to {{ transform: scaleX(1); opacity: 1 }}
      }}
    }}
  </style>
  <rect x=".5" y=".5" width="719" height="849" fill="#f9f5e8" stroke="#d8cfb9"/>
  <line x1="42" y1="20" x2="678" y2="20" stroke="#4a68a0" stroke-width="2"/>
  <text x="42" y="59" class="heading">Activity archive</text>
  <text x="678" y="59" text-anchor="end" class="period">{activity.start.strftime('%d %b %Y')} to {activity.end.strftime('%d %b %Y')}</text>
  <line x1="42" y1="82" x2="678" y2="82" stroke="#b9ad90"/>
  <text x="42" y="150" class="count">{activity.commits:,}</text>
  <text x="42" y="195" class="metric-label">Commit contributions</text>
  <text x="42" y="225" class="metric-detail">{activity.year} calendar year</text>
  <line x1="360" y1="110" x2="360" y2="225" stroke="#d8cfb9"/>
  <text x="382" y="150" class="count">{activity.contributions:,}</text>
  <text x="382" y="195" class="metric-label">Total contributions</text>
  <text x="382" y="225" class="metric-detail">Rolling 12 months</text>
  <g transform="translate(0 20)">
  <line x1="42" y1="223" x2="678" y2="223" stroke="#b9ad90"/>
  <text x="42" y="253" class="chart-heading">Contributions by month</text>
{chr(10).join(month_bars)}
  <line x1="42" y1="361" x2="678" y2="361" stroke="#b9ad90"/>
  <line x1="42" y1="409" x2="678" y2="409" stroke="#b9ad90"/>
  <text x="42" y="437" class="footnote">First and last months are partial.</text>
  <line x1="42" y1="453" x2="678" y2="453" stroke="#b9ad90"/>
  <text x="42" y="487" class="chart-heading">Language share</text>
  <text x="678" y="487" text-anchor="end" class="language-meta">{activity.repository_count} repos · LOC</text>
{chr(10).join(language_rows)}
  <line x1="42" y1="773" x2="678" y2="773" stroke="#b9ad90"/>
  <text x="42" y="805" class="footnote">Public repositories, excluding forks.</text>
  </g>
</svg>
"""


def describe_languages(languages):
    return ", ".join(
        f"{language.name} {language.share:.1f}%"
        for language in languages
    ) or "No programming language code found"


def update(activity):
    svg = render_svg(activity)
    cache_key = sha256(svg.encode()).hexdigest()[:12]
    image_alt = (
        f"{activity.commits:,} commit contributions in {activity.year}. "
        f"{activity.contributions:,} total contributions in the past 12 months. "
        f"Monthly contribution chart included. Programming languages by code lines across "
        f"{activity.repository_count} public, non-fork repositories: "
        f"{describe_languages(activity.languages)}."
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
        lambda match: f'{match[1]}{escape(image_alt, quote=True)}{match[2]}',
        readme,
    )
    if (images, alts) != (1, 1):
        raise ValueError("README must contain one stats image with alt text")
    (ROOT / "assets" / "stats-card.svg").write_text(svg, encoding="utf-8")
    readme_path.write_text(readme, encoding="utf-8")


if __name__ == "__main__":
    update(fetch_activity())
