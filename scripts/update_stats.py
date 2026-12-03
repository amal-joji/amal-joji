import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

GRAPHQL_URL = "https://api.github.com/graphql"
START_MARKER = "<!-- GITHUB_STATS:START -->"
END_MARKER = "<!-- GITHUB_STATS:END -->"

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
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
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
            }
          }
        }
      }
    }
  }
}
"""


def fetch_github_stats(username: str, token: str) -> Dict[str, Any]:
    """Queries GitHub GraphQL API for contribution and repository metrics."""
    payload = json.dumps({"query": QUERY, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{username}-readme-stats",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
    return data["data"]["user"]


def calculate_streaks(days: List[Dict[str, Any]], today_str: str) -> Tuple[int, str, int, str]:
    """Computes (current_streak, current_range, longest_streak, longest_range) from calendar days."""
    ordered = sorted(days, key=lambda d: d["date"])
    if not ordered:
        return 0, "—", 0, "—"

    longest = 0
    longest_start = ""
    longest_end = ""
    run = 0
    run_start = ""

    for day in ordered:
        if day["contributionCount"] > 0:
            if run == 0:
                run_start = day["date"]
            run += 1
            if run >= longest:
                longest = run
                longest_start = run_start
                longest_end = day["date"]
        else:
            run = 0

    # Current streak: if today has 0 contributions so far, allow streak ending yesterday
    by_date = {d["date"]: d["contributionCount"] for d in ordered}
    dates = [d["date"] for d in ordered if d["date"] <= today_str]
    if not dates:
        return 0, "—", longest, _format_range(longest_start, longest_end)

    idx = len(dates) - 1
    if by_date.get(dates[idx], 0) == 0 and idx > 0:
        idx -= 1

    current = 0
    curr_end = dates[idx]
    curr_start = ""
    while idx >= 0 and by_date.get(dates[idx], 0) > 0:
        curr_start = dates[idx]
        current += 1
        idx -= 1

    curr_range = _format_range(curr_start, curr_end) if current > 0 else "—"
    long_range = _format_range(longest_start, longest_end) if longest > 0 else "—"
    return current, curr_range, longest, long_range


def _format_range(start_iso: str, end_iso: str) -> str:
    if not start_iso or not end_iso:
        return "—"
    start_dt = datetime.strptime(start_iso, "%Y-%m-%d")
    end_dt = datetime.strptime(end_iso, "%Y-%m-%d")
    if start_iso == end_iso:
        return start_dt.strftime("%b %d")
    return f"{start_dt.strftime('%b %d')} – {end_dt.strftime('%b %d')}"


def compute_top_languages(repos: List[Dict[str, Any]], limit: int = 5) -> List[Tuple[str, float]]:
    """Aggregates language byte sizes across owned public repositories."""
    totals: Dict[str, int] = {}
    for repo in repos:
        for edge in repo.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            totals[name] = totals.get(name, 0) + edge["size"]

    total_bytes = sum(totals.values())
    if total_bytes == 0:
        return []

    sorted_langs = sorted(totals.items(), key=lambda item: item[1], reverse=True)[:limit]
    return [(name, (size / total_bytes) * 100.0) for name, size in sorted_langs]


def render_stats_markdown(user_data: Dict[str, Any], today_utc: datetime) -> str:
    """Renders the GitHub stats and streak as clean Markdown tables."""
    contrib = user_data["contributionsCollection"]
    calendar = contrib["contributionCalendar"]
    days = [day for week in calendar["weeks"] for day in week["contributionDays"]]
    today_str = today_utc.strftime("%Y-%m-%d")

    curr_streak, curr_range, long_streak, long_range = calculate_streaks(days, today_str)
    repos = user_data["repositories"]["nodes"]
    total_stars = sum(r["stargazerCount"] for r in repos)
    top_langs = compute_top_languages(repos)

    lang_line = " · ".join(f"**{name}** `{pct:.1f}%`" for name, pct in top_langs) or "N/A"
    updated_str = today_utc.strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| Contributions (last year) | **{calendar['totalContributions']}** |",
        f"| Current Streak | **{curr_streak} days** ({curr_range}) |",
        f"| Longest Streak (last year) | **{long_streak} days** ({long_range}) |",
        f"| Commits · PRs · Issues | **{contrib['totalCommitContributions']}** · **{contrib['totalPullRequestContributions']}** · **{contrib['totalIssueContributions']}** |",
        f"| Public Stars Earned | **{total_stars}** |",
        "",
        f"**Top Languages:** {lang_line}",
        "",
        f"<sub>Auto-updated via GitHub Actions · Last synced: {updated_str}</sub>",
    ]
    return "\n".join(lines)


def update_readme(readme_path: Path, stats_md: str) -> bool:
    """Replaces the marked stats section in README.md. Returns True if content changed."""
    content = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(
        f"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}",
        re.DOTALL,
    )
    replacement = f"{START_MARKER}\n{stats_md}\n{END_MARKER}"
    if not pattern.search(content):
        raise ValueError("Stats markers not found in README.md")

    updated = pattern.sub(replacement, content, count=1)
    if updated == content:
        return False
    readme_path.write_text(updated, encoding="utf-8")
    return True


def main() -> None:
    username = os.environ.get("GITHUB_USERNAME", "amal-joji")
    token = os.environ["GITHUB_TOKEN"]
    readme_path = Path(__file__).resolve().parent.parent / "README.md"

    user_data = fetch_github_stats(username, token)
    stats_md = render_stats_markdown(user_data, datetime.now(timezone.utc))
    changed = update_readme(readme_path, stats_md)
    print("README.md updated." if changed else "README.md already up to date.")


if __name__ == "__main__":
    main()
