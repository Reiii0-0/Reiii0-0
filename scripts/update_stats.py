#!/usr/bin/env python3
"""Refresh the animated activity card in the GitHub profile README."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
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
class LanguageStat:
    name: str
    size: int
    share: float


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
    return fetch_graphql_data(query, variables).get("user")


def fetch_graphql_data(query, variables=None):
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
    return data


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


def summarize_languages(repositories):
    sizes = {}
    for repository in repositories:
        for edge in repository["languages"]["edges"]:
            name = edge["node"]["name"]
            sizes[name] = sizes.get(name, 0) + edge["size"]

    ranked = sorted(sizes.items(), key=lambda item: item[1], reverse=True)
    total_size = sum(size for _, size in ranked)
    if not total_size:
        return ()

    selected = ranked[:5]
    if len(ranked) > 5:
        selected.append(("Other", sum(size for _, size in ranked[5:])))
    selected.sort(key=lambda item: item[1], reverse=True)

    tenths = [size * 1000 // total_size for _, size in selected]
    remainders = [size * 1000 % total_size for _, size in selected]
    undistributed_tenths = 1000 - sum(tenths)
    remainder_order = sorted(
        range(len(selected)), key=lambda item: remainders[item], reverse=True
    )
    for index in remainder_order[:undistributed_tenths]:
        tenths[index] += 1

    return tuple(
        LanguageStat(name=name, size=size, share=share_tenths / 10)
        for (name, size), share_tenths in zip(selected, tenths)
    )


def fetch_activity():
    today = datetime.now(timezone.utc).date()
    year_start = today.replace(month=1, day=1)
    rolling_start = today - timedelta(days=365)
    repo_field = """
        repos: repositories(first: 100, after: $cursor, privacy: PUBLIC, isFork: false, ownerAffiliations: [OWNER]) {
          totalCount
          pageInfo { hasNextPage endCursor }
          nodes {
            nameWithOwner
            languages(first: 100) {
              pageInfo { hasNextPage endCursor }
              edges { size node { name } }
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

    language_query = """
    query($owner: String!, $name: String!, $cursor: String) {
      repository(owner: $owner, name: $name) {
        languages(first: 100, after: $cursor) {
          pageInfo { hasNextPage endCursor }
          edges { size node { name } }
        }
      }
    }
    """
    for repository in repositories:
        language_connection = repository["languages"]
        while language_connection["pageInfo"]["hasNextPage"]:
            owner, name = repository["nameWithOwner"].split("/", 1)
            page = fetch_graphql_data(
                language_query,
                {
                    "owner": owner,
                    "name": name,
                    "cursor": language_connection["pageInfo"]["endCursor"],
                },
            )
            language_connection["edges"].extend(page["repository"]["languages"]["edges"])
            language_connection["pageInfo"] = page["repository"]["languages"]["pageInfo"]

    return Activity(
        year=today.year,
        commits=result["annual"]["totalCommitContributions"],
        contributions=calendar["totalContributions"],
        start=rolling_start,
        end=today,
        monthly_contributions=monthly_totals(calendar, rolling_start, today),
        repository_count=result["repos"]["totalCount"],
        languages=summarize_languages(repositories),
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

    language_rows = []
    leading_language = next(
        (language.name for language in activity.languages if language.name != "Other"), None
    )
    for index, language in enumerate(activity.languages):
        y = 499 + index * 38
        width = max(2, round(390 * language.share / 100))
        color = "#9b3a2b" if language.name == leading_language else "#4a68a0"
        language_rows.append(
            '    <g class="language-row">\n'
            f'      <text x="42" y="{y}" class="language-name">{escape(language.name)}</text>\n'
            f'      <rect x="190" y="{y + 20}" width="390" height="8" rx="2" class="language-track"/>\n'
            f'      <rect x="190" y="{y + 20}" width="{width}" height="8" rx="2" fill="{color}" '
            f'class="language-bar" style="animation-delay:{1040 + index * 48}ms"/>\n'
            f'      <text x="678" y="{y}" text-anchor="end" class="language-share">{language.share:.1f}%</text>\n'
            '    </g>'
        )

    if not language_rows:
        language_rows.append(
            '    <text x="42" y="513" class="footnote">No language data found in public repositories.</text>'
        )

    monthly_description = ", ".join(
        f"{month}: {count}" for month, count in activity.monthly_contributions
    )
    language_description = ", ".join(
        f"{language.name}: {language.share:.1f}%" for language in activity.languages
    )
    if not language_description:
        language_description = "No language data found in public repositories"
    description = (
        f"{activity.year} calendar-year commit contributions: {activity.commits}. "
        f"Total contributions in the rolling 12-month window: {activity.contributions}, "
        f"from {activity.start.isoformat()} through {activity.end.isoformat()}. "
        f"Monthly contribution totals: {monthly_description}. "
        f"Language share by code size across {activity.repository_count} public non-fork repositories: "
        f"{language_description}."
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 790" width="720" height="790" role="img" aria-labelledby="title description">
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
    .language-name {{ font: 17px system-ui, sans-serif; fill: #1d3a63 }}
    .language-share {{ font: 16px ui-monospace, monospace; fill: #1d3a63; font-variant-numeric: tabular-nums }}
    .language-meta {{ font: 14px system-ui, sans-serif; fill: #3d5c86 }}
    .footnote {{ font: 13px system-ui, sans-serif; fill: #3d5c86 }}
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
    @media (max-width: 460px) {{
      .language-name {{ font-size: 32px }}
      .language-share {{ font-size: 30px }}
      .language-meta {{ font-size: 24px }}
    }}
  </style>
  <rect x=".5" y=".5" width="719" height="789" fill="#f9f5e8" stroke="#d8cfb9"/>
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
  <line x1="42" y1="435" x2="678" y2="435" stroke="#b9ad90"/>
  <text x="42" y="469" class="chart-heading">Languages across my repos</text>
  <text x="678" y="467" text-anchor="end" class="language-meta">{activity.repository_count} repos · bytes</text>
{chr(10).join(language_rows)}
  <text x="42" y="752" class="footnote">Public, non-fork repositories · share by code size.</text>
</svg>
"""


def update(activity):
    svg = render_svg(activity)
    cache_key = sha256(svg.encode()).hexdigest()[:12]
    language_alt = ", ".join(
        f"{language.name} {language.share:.1f}%" for language in activity.languages
    )
    if not language_alt:
        language_alt = "No language data found"
    image_alt = (
        f"{activity.commits:,} commit contributions in {activity.year}. "
        f"{activity.contributions:,} total contributions in the past 12 months. "
        f"Monthly contribution chart included. Language share by code size across "
        f"{activity.repository_count} public, non-fork repositories: "
        f"{language_alt}."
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
