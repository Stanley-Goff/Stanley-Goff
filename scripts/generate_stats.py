#!/usr/bin/env python3
"""Generate self-hosted GitHub profile SVG cards using only Python's standard library."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "").strip()
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
OUT = Path("profile")
BG = "#0D1117"
PANEL = "#161B22"
GREEN = "#39FF88"
TEXT = "#C9D1D9"
MUTED = "#8B949E"
GRID = "#30363D"

if not USERNAME or not TOKEN:
    raise SystemExit("GITHUB_USERNAME and GITHUB_TOKEN are required.")

def request_json(url: str, method: str = "GET", payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {TOKEN}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", f"{USERNAME}-profile-stats")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code in (403, 429) and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"GitHub API returned HTTP {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            if attempt == 2:
                raise RuntimeError(f"GitHub API connection failed: {exc}") from exc
            time.sleep(2 * (attempt + 1))

def get_repositories():
    repos = []
    page = 1
    while True:
        url = f"https://api.github.com/users/{urllib.parse.quote(USERNAME)}/repos?type=owner&per_page=100&page={page}&sort=updated"
        batch = request_json(url)
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return [r for r in repos if not r.get("fork") and not r.get("archived")]

def get_language_totals(repos):
    totals = {}
    for repo in repos:
        url = repo.get("languages_url")
        if not url:
            continue
        for language, size in request_json(url).items():
            totals[language] = totals.get(language, 0) + int(size)
    return dict(sorted(totals.items(), key=lambda item: item[1], reverse=True))

def get_contributions():
    end = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - dt.timedelta(days=365)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        followers { totalCount }
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays { date contributionCount }
            }
          }
        }
      }
    }
    """
    result = request_json(
        "https://api.github.com/graphql",
        method="POST",
        payload={
            "query": query,
            "variables": {
                "login": USERNAME,
                "from": start.isoformat().replace("+00:00", "Z"),
                "to": end.isoformat().replace("+00:00", "Z"),
            },
        },
    )
    if result.get("errors"):
        raise RuntimeError("GitHub GraphQL error: " + json.dumps(result["errors"]))
    user = result.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user not found: {USERNAME}")
    calendar = user["contributionsCollection"]["contributionCalendar"]
    days = []
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            days.append((day["date"], int(day["contributionCount"])))
    return user["followers"]["totalCount"], int(calendar["totalContributions"]), days

def svg_start(width, height, title):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(title)}">',
        f'<rect width="{width}" height="{height}" rx="12" fill="{BG}"/>',
        f'<text x="26" y="34" fill="{GREEN}" font-family="ui-monospace,SFMono-Regular,Consolas,monospace" font-size="15" font-weight="700">{html.escape(title)}</text>',
    ]

def write_svg(name, parts):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text("\n".join(parts + ["</svg>"]), encoding="utf-8")

def stats_svg(repo_count, stars, followers, total):
    p = svg_start(760, 190, "GITHUB // PROFILE TELEMETRY")
    metrics = [
        ("PUBLIC REPOSITORIES", str(repo_count)),
        ("STARS EARNED", str(stars)),
        ("FOLLOWERS", str(followers)),
        ("CONTRIBUTIONS · 12 MONTHS", str(total)),
    ]
    card_w = 170
    for i, (label, value) in enumerate(metrics):
        x = 22 + i * 184
        p.append(f'<rect x="{x}" y="55" width="{card_w}" height="105" rx="9" fill="{PANEL}" stroke="{GRID}"/>')
        p.append(f'<text x="{x+14}" y="82" fill="{MUTED}" font-family="Arial,sans-serif" font-size="10">{html.escape(label)}</text>')
        p.append(f'<text x="{x+14}" y="128" fill="{TEXT}" font-family="Arial,sans-serif" font-size="32" font-weight="700">{value}</text>')
    p.append(f'<text x="26" y="180" fill="{MUTED}" font-family="Arial,sans-serif" font-size="10">Updated automatically · github.com/{html.escape(USERNAME)}</text>')
    write_svg("stats.svg", p)

def languages_svg(totals):
    ranked = list(totals.items())
    items = ranked[:6]
    remainder = sum(size for _, size in ranked[6:])
    if remainder:
        items.append(("Other", remainder))
    width, height = 760, 260
    p = svg_start(width, height, "LANGUAGES // BY CODE VOLUME")
    total = sum(size for _, size in items) or 1
    colors = [GREEN, "#58A6FF", "#D2A8FF", "#F0883E", "#F778BA", "#A5D6FF", "#8B949E"]
    x, y, bar_w, bar_h = 26, 66, 708, 12
    if not items:
        p.append(f'<text x="26" y="100" fill="{TEXT}" font-family="Arial,sans-serif" font-size="14">No public repository language data available yet.</text>')
    else:
        p.append(f'<rect x="{x}" y="{y}" width="{bar_w}" height="{bar_h}" rx="6" fill="{GRID}"/>')
        offset = x
        for i, (lang, size) in enumerate(items):
            segment = bar_w * size / total
            p.append(f'<rect x="{offset:.2f}" y="{y}" width="{segment:.2f}" height="{bar_h}" fill="{colors[i % len(colors)]}"/>')
            offset += segment
        for i, (lang, size) in enumerate(items):
            row_y = 112 + i * 23
            pct = size / total * 100
            p.append(f'<circle cx="34" cy="{row_y-4}" r="4" fill="{colors[i % len(colors)]}"/>')
            p.append(f'<text x="48" y="{row_y}" fill="{TEXT}" font-family="Arial,sans-serif" font-size="13">{html.escape(lang)}</text>')
            p.append(f'<text x="730" y="{row_y}" text-anchor="end" fill="{MUTED}" font-family="Arial,sans-serif" font-size="12">{pct:.1f}%</text>')
    p.append(f'<text x="26" y="244" fill="{MUTED}" font-family="Arial,sans-serif" font-size="10">Based on language bytes in non-fork, non-archived public repositories.</text>')
    write_svg("top-languages.svg", p)

def activity_svg(days):
    width, height = 900, 230
    p = svg_start(width, height, "CONTRIBUTION ACTIVITY // LAST 12 MONTHS")
    if not days:
        p.append(f'<text x="26" y="100" fill="{TEXT}" font-family="Arial,sans-serif" font-size="14">No contribution calendar data available.</text>')
    else:
        values = [count for _, count in days]
        max_value = max(values) or 1
        left, top, plot_w, plot_h = 28, 62, 844, 112
        for j in range(4):
            yy = top + j * plot_h / 3
            p.append(f'<line x1="{left}" y1="{yy:.1f}" x2="{left+plot_w}" y2="{yy:.1f}" stroke="{GRID}" stroke-width="1"/>')
        points = []
        for i, value in enumerate(values):
            xx = left + i * plot_w / max(1, len(values)-1)
            yy = top + plot_h - (value / max_value) * plot_h
            points.append(f"{xx:.1f},{yy:.1f}")
        area = f"{left},{top+plot_h} " + " ".join(points) + f" {left+plot_w},{top+plot_h}"
        p.append(f'<polygon points="{area}" fill="{GREEN}" opacity="0.10"/>')
        p.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="{GREEN}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
        for idx in (0, len(days)//2, len(days)-1):
            date = days[idx][0]
            xx = left + idx * plot_w / max(1, len(days)-1)
            p.append(f'<text x="{xx:.1f}" y="198" text-anchor="middle" fill="{MUTED}" font-family="Arial,sans-serif" font-size="10">{html.escape(date[:7])}</text>')
        p.append(f'<text x="28" y="218" fill="{MUTED}" font-family="Arial,sans-serif" font-size="10">Daily contribution counts · maximum day: {max_value}</text>')
    write_svg("activity.svg", p)

def main():
    print(f"Collecting public GitHub data for {USERNAME}...")
    repos = get_repositories()
    followers, total, days = get_contributions()
    stars = sum(int(repo.get("stargazers_count", 0)) for repo in repos)
    languages = get_language_totals(repos)
    stats_svg(len(repos), stars, followers, total)
    languages_svg(languages)
    activity_svg(days)
    print("Generated profile/stats.svg, profile/top-languages.svg and profile/activity.svg")

if __name__ == "__main__":
    main()
