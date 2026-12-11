#!/usr/bin/env python3
"""Refresh annual GitHub activity, language mix, and the profile README."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
from urllib.parse import quote
from urllib.request import Request, urlopen

USERNAME = os.environ.get("GH_USERNAME", "Reiii0-0")
ROOT = Path(__file__).resolve().parent.parent
GITHUB_API = "https://api.github.com"
PALETTE = ("#3d588c", "#4a68a0", "#294e84", "#6681ad", "#9b3a2b")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class Repository:
    name: str
    stars: int
    pushed_at: str | None


@dataclass(frozen=True)
class AnnualStats:
    year: int
    commits: int
    contributions: int
    monthly_contributions: tuple[int, ...]
    repositories: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class RollingStats:
    start: date
    end: date
    commits: int
    contributions: int
    monthly_contributions: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Snapshot:
    year: int
    repositories: tuple[Repository, ...]
    languages: tuple[tuple[str, int], ...]
    annual_stats: tuple[AnnualStats, ...]
    rolling_stats: RollingStats


def headers():
    result = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "rei-github-profile",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token := os.environ.get("GITHUB_TOKEN"):
        result["Authorization"] = f"Bearer {token}"
    return result


def fetch(path):
    with urlopen(Request(GITHUB_API + path, headers=headers()), timeout=30) as response:
        return json.load(response), response.headers.get("Link", "")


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


def annual_query(years, rolling_start, rolling_end):
    rolling_from = f"{rolling_start.isoformat()}T00:00:00Z"
    rolling_to = f"{rolling_end.isoformat()}T23:59:59Z"
    fields = [
        f'''rolling: contributionsCollection(from: "{rolling_from}", to: "{rolling_to}") {{
          totalCommitContributions
          contributionCalendar {{
            totalContributions
            weeks {{ contributionDays {{ date contributionCount }} }}
          }}
        }}'''
    ]
    for year in years:
        start = f"{year}-01-01T00:00:00Z"
        end = f"{year + 1}-01-01T00:00:00Z"
        fields.append(
            f'''year{year}: contributionsCollection(from: "{start}", to: "{end}") {{
              totalCommitContributions
              contributionCalendar {{
                totalContributions
                weeks {{ contributionDays {{ date contributionCount }} }}
              }}
              commitContributionsByRepository(maxRepositories: 100) {{
                repository {{ nameWithOwner isPrivate url }}
                contributions {{ totalCount }}
              }}
            }}'''
        )
    return "query($login: String!) { user(login: $login) { " + " ".join(fields) + " } }"


def parse_rolling_stats(data, start, end):
    calendar = data["contributionCalendar"]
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
    return RollingStats(
        start=start,
        end=end,
        commits=data["totalCommitContributions"],
        contributions=calendar["totalContributions"],
        monthly_contributions=monthly,
    )


def parse_annual_stats(year, data, include_monthly_detail):
    calendar = data["contributionCalendar"]
    months = [0] * 12
    if include_monthly_detail:
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                if day["date"].startswith(f"{year}-"):
                    month = int(day["date"][5:7]) - 1
                    months[month] += day["contributionCount"]
    if include_monthly_detail and sum(months) != calendar["totalContributions"]:
        raise RuntimeError(f"Monthly contribution totals do not match the {year} annual total")

    repositories = []
    for item in data["commitContributionsByRepository"]:
        repo = item["repository"]
        if repo and not repo["isPrivate"]:
            repositories.append((repo["nameWithOwner"], item["contributions"]["totalCount"]))
    repositories.sort(key=lambda item: (-item[1], item[0].casefold()))
    return AnnualStats(
        year=year,
        commits=data["totalCommitContributions"],
        contributions=calendar["totalContributions"],
        monthly_contributions=tuple(months) if include_monthly_detail else (),
        repositories=tuple(repositories),
    )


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

    today = date.today()
    current_year = today.year
    rolling_start = today - timedelta(days=365)
    years = range(current_year, max(2010, current_year - 2) - 1, -1)
    raw = fetch_graphql(annual_query(years, rolling_start, today))
    rolling_stats = parse_rolling_stats(raw["rolling"], rolling_start, today)
    annual_stats = tuple(
        parse_annual_stats(year, raw[f"year{year}"], year == current_year)
        for year in years
        if raw[f"year{year}"]["contributionCalendar"]["totalContributions"] or year == current_year
    )
    ranked = tuple(sorted(languages.items(), key=lambda item: (-item[1], item[0].casefold(), item[0])))
    return Snapshot(current_year, tuple(repos), ranked, annual_stats, rolling_stats)


def language_mix(snapshot):
    ranked = snapshot.languages
    displayed = list(ranked[:4])
    if len(ranked) > 4:
        displayed.append(("Other languages", sum(size for _, size in ranked[4:])))
    total = sum(size for _, size in ranked)
    return [(name, 100 * size / total) for name, size in displayed] if total else []


def current_stats(snapshot):
    return next(item for item in snapshot.annual_stats if item.year == snapshot.year)


def render_svg(snapshot):
    current = current_stats(snapshot)
    rolling = snapshot.rolling_stats
    mixes = language_mix(snapshot)
    max_month = max((count for _, count in rolling.monthly_contributions), default=1) or 1
    month_bars = []
    for index, (month, count) in enumerate(rolling.monthly_contributions):
        x = 68 + index * 46
        height = round(70 * count / max_month)
        y = 329 - height
        fill = "#294e84" if count == max_month else "#4a68a0"
        month_bars.append(
            f'    <g class="month"><title>{month}: {count} contributions</title>\n'
            f'      <rect x="{x}" y="259" width="22" height="70" rx="2" class="track"/>\n'
            f'      <rect x="{x}" y="{y}" width="22" height="{height}" rx="2" fill="{fill}" '
            f'class="month-bar" style="animation-delay:{index * 32}ms"/>\n'
            f'      <text x="{x + 11}" y="350" text-anchor="middle" class="month-label">{escape(month)}</text>\n'
            f'    </g>'
        )

    language_rows = []
    for index, (name, percent) in enumerate(mixes):
        y = 424 + index * 27
        label = name if len(name) <= 18 else f"{name[:17]}…"
        language_rows.append(
            f'    <text x="54" y="{y}" class="language">{escape(label)}</text>\n'
            f'    <rect x="248" y="{y - 11}" width="330" height="8" rx="2" class="track"/>\n'
            f'    <rect x="248" y="{y - 11}" width="{percent * 3.3:.3f}" height="8" rx="2" '
            f'fill="{PALETTE[index]}" class="slip" style="animation-delay:{index * 48}ms"/>\n'
            f'    <text x="657" y="{y}" text-anchor="end" class="number">{percent:.1f}%</text>'
        )
    if not language_rows:
        language_rows.append('    <text x="54" y="424" class="language">No language data available.</text>')

    languages_description = ", ".join(f"{name} {percent:.1f}%" for name, percent in mixes)
    monthly_description = ", ".join(f"{month}: {count}" for month, count in rolling.monthly_contributions)
    description = (
        f"{current.year} calendar-year commits: {current.commits}. "
        f"Total GitHub contributions in the rolling last 365 days: {rolling.contributions}. "
        f"Monthly contributions in that rolling period: {monthly_description}. "
        f"{len(snapshot.repositories)} public repositories, {len(snapshot.languages)} detected languages. "
        f"Language bytes: {languages_description or 'unavailable'}."
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 584" width="720" height="584" role="img" aria-labelledby="title description">
  <title id="title">GitHub activity, last 12 months</title>
  <desc id="description">{escape(description)}</desc>
  <style>
    .heading {{ font: 34px Georgia, serif; letter-spacing: -.5px; fill: #fbf7ea }}
    .eyebrow {{ font: 700 12px ui-monospace, monospace; letter-spacing: 1px; fill: #1d3a63 }}
    .hero-count {{ font: 700 58px Georgia, serif; fill: #1d3a63 }}
    .metric-label {{ font: 700 13px ui-monospace, monospace; letter-spacing: .45px; fill: #1d3a63 }}
    .secondary-count {{ font: 700 30px Georgia, serif; fill: #1d3a63 }}
    .detail {{ font: 16px system-ui, sans-serif; fill: #294e84 }}
    .month-label {{ font: 12px system-ui, sans-serif; fill: #1d3a63 }}
    .language {{ font: 16px system-ui, sans-serif; fill: #1d3a63 }}
    .number {{ font: 14px ui-monospace, monospace; fill: #1d3a63 }}
    .track {{ fill: #e1dac6 }}
    @media (prefers-reduced-motion: no-preference) {{
      .month-bar {{
        transform-box: fill-box;
        transform-origin: center bottom;
        animation: bar-rise 720ms cubic-bezier(.23, 1, .32, 1) both;
      }}
      .slip {{
        transform-box: fill-box;
        transform-origin: left center;
        animation: file-slip 680ms cubic-bezier(.23, 1, .32, 1) both;
      }}
      .hero-count {{ animation: ink-stamp 420ms cubic-bezier(.23, 1, .32, 1) both; }}
      @keyframes bar-rise {{
        from {{ transform: scaleY(.08); opacity: .45 }}
        to {{ transform: scaleY(1); opacity: 1 }}
      }}
      @keyframes file-slip {{
        from {{ transform: scaleX(.75); opacity: .55 }}
        to {{ transform: scaleX(1); opacity: 1 }}
      }}
      @keyframes ink-stamp {{
        from {{ opacity: .55; transform: translateY(-4px) }}
        to {{ opacity: 1; transform: translateY(0) }}
      }}
    }}
  </style>
  <rect x=".5" y=".5" width="719" height="583" rx="14" fill="#3d588c"/>
  <path d="M 21 18 V 566" stroke="#d5e4f8" stroke-width="1.5" stroke-dasharray="3 5" opacity=".68"/>
  <text x="48" y="52" class="heading">One record at a time.</text>
  <text x="670" y="49" text-anchor="end" class="eyebrow" style="fill:#d5e4f8">PROFILE ACTIVITY</text>
  <path d="M 32 78 H 660 L 688 106 V 566 H 32 Z" fill="#f9f5e8"/>
  <path d="M 660 78 V 106 H 688 Z" fill="#e3d9bd"/>
  <text x="54" y="108" class="eyebrow" style="fill:#9b3a2b">ROLLING WINDOW · {rolling.start.strftime('%d %b %Y')} — {rolling.end.strftime('%d %b %Y')}</text>
  <text x="54" y="174" class="hero-count">{current.commits:,}</text>
  <text x="176" y="143" class="metric-label">COMMIT CONTRIBUTIONS · {current.year}</text>
  <text x="176" y="170" class="detail">calendar year</text>
  <text x="657" y="145" text-anchor="end" class="secondary-count">{rolling.contributions:,}</text>
  <text x="657" y="170" text-anchor="end" class="metric-label">TOTAL CONTRIBUTIONS · LAST 12 MONTHS</text>
  <text x="54" y="198" class="detail">{len(snapshot.repositories)} public repos · {len(snapshot.languages)} languages detected</text>
  <line x1="54" y1="211" x2="657" y2="211" stroke="#b9ad90"/>
  <text x="54" y="237" class="eyebrow">CONTRIBUTIONS BY MONTH · LAST 12 MONTHS</text>
{chr(10).join(month_bars)}
  <line x1="54" y1="370" x2="657" y2="370" stroke="#b9ad90"/>
  <text x="54" y="395" class="eyebrow">LANGUAGE MIX · BY REPOSITORY BYTES</text>
{chr(10).join(language_rows)}
</svg>
"""


def year_link(year):
    query = f"?tab=overview&from={year}-01-01&to={year}-12-31"
    return f"https://github.com/{quote(USERNAME, safe='')}{query}"


def render_details(snapshot):
    current = current_stats(snapshot)
    rolling = snapshot.rolling_stats
    stars = sum(repo.stars for repo in snapshot.repositories)
    mix = ", ".join(f"{name} {percent:.1f}%" for name, percent in language_mix(snapshot))
    annual_rows = ["| Calendar year | Commit contributions | Total contributions |", "|---:|---:|---:|"]
    annual_rows.extend(
        f"| [{item.year}]({year_link(item.year)}) | {item.commits:,} | {item.contributions:,} |"
        for item in snapshot.annual_stats
    )
    monthly = " · ".join(
        f"{month} {count}" for month, count in rolling.monthly_contributions
    )
    lines = [
        "**By calendar year**",
        "",
        *annual_rows,
        "",
        f"**Total contributions in the last 12 months:** {rolling.contributions:,} · {rolling.start.isoformat()} to {rolling.end.isoformat()}.",
        "",
        f"**Last 12 months by month:** {monthly}",
        "",
        f"The banner's rolling total matches GitHub's profile label, 'contributions in the last year.' The table above uses calendar years, so the 2026 total can differ.",
        "",
        f"**Most commit contributions in {current.year}**",
        "",
    ]
    for full_name, count in current.repositories[:5]:
        repo_url = "https://github.com/" + "/".join(quote(part, safe="") for part in full_name.split("/", 1))
        lines.append(f"- [{full_name}]({repo_url}) · {count} commits")
    lines.extend(
        [
            "",
            f"**Public profile:** {len(snapshot.repositories)} repositories · {stars} stars received · {len(snapshot.languages)} languages.",
            "",
            f"**Language share by bytes:** {mix or 'No language data available.'}",
            "",
            "Commit figures use GitHub's yearly contribution data and may include commits credited through co-authorship. Total contributions follow GitHub's profile calendar and can include private or restricted activity; they are not all commits. Monthly bars count all contribution types.",
            "",
            "Language bytes come from public repositories owned by this account, including forks. Percentages are rounded to one decimal place.",
        ]
    )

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
