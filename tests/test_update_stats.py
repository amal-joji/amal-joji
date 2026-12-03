import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from update_stats import (  # noqa: E402
    END_MARKER,
    START_MARKER,
    calculate_streaks,
    compute_top_languages,
    render_stats_markdown,
    update_readme,
)


class TestUpdateStats(unittest.TestCase):
    def test_calculate_streaks_allows_today_zero_with_yesterday_active(self):
        days = [
            {"date": "2026-11-27", "contributionCount": 3},
            {"date": "2026-11-28", "contributionCount": 5},
            {"date": "2026-11-29", "contributionCount": 2},
            {"date": "2026-11-30", "contributionCount": 0},
            {"date": "2026-12-01", "contributionCount": 1},
            {"date": "2026-12-02", "contributionCount": 4},
            {"date": "2026-12-03", "contributionCount": 0},
        ]
        curr, curr_range, longest, long_range = calculate_streaks(days, "2026-12-03")
        self.assertEqual(curr, 2)
        self.assertEqual(curr_range, "Dec 01 – Dec 02")
        self.assertEqual(longest, 3)
        self.assertEqual(long_range, "Nov 27 – Nov 29")

    def test_compute_top_languages(self):
        repos = [
            {
                "stargazerCount": 2,
                "languages": {
                    "edges": [
                        {"size": 600, "node": {"name": "Python"}},
                        {"size": 400, "node": {"name": "JavaScript"}},
                    ]
                },
            }
        ]
        langs = compute_top_languages(repos)
        self.assertEqual(langs[0][0], "Python")
        self.assertAlmostEqual(langs[0][1], 60.0)

    def test_render_and_update_readme(self):
        user_data = {
            "contributionsCollection": {
                "totalCommitContributions": 50,
                "totalPullRequestContributions": 3,
                "totalIssueContributions": 1,
                "contributionCalendar": {
                    "totalContributions": 86,
                    "weeks": [
                        {
                            "contributionDays": [
                                {"date": "2026-12-01", "contributionCount": 2},
                                {"date": "2026-12-02", "contributionCount": 1},
                                {"date": "2026-12-03", "contributionCount": 1},
                            ]
                        }
                    ],
                },
            },
            "repositories": {
                "nodes": [
                    {
                        "stargazerCount": 4,
                        "languages": {"edges": [{"size": 1000, "node": {"name": "Python"}}]},
                    }
                ]
            },
        }
        md = render_stats_markdown(user_data, datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc))
        self.assertIn("**3 days** (Dec 01 – Dec 03)", md)
        self.assertIn("**86**", md)

        with tempfile.TemporaryDirectory() as tmp:
            readme = Path(tmp) / "README.md"
            readme.write_text(f"# Hi\n{START_MARKER}\nold\n{END_MARKER}\n", encoding="utf-8")
            self.assertTrue(update_readme(readme, md))
            self.assertIn("**Python** `100.0%`", readme.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
