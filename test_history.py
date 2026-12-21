from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from history import compare, evolution, record, snapshot


def report(at, *, badges=None, open_count=1, stars=0, partial=False):
    return {
        "login": "example", "generated_at": at, "profile": {"badges": badges},
        "open_prs": {"count": open_count, "pulls": {"a": "https://github.com/a/b/pull/1"}},
        "merged_prs": {"count": 19, "incomplete": partial, "pulls": {}},
        "discussions": {"count": 0, "answers": []},
        "repositories": [{"name": "example/demo", "stars": stars}],
        "progress": {},
    }


class HistoryTests(unittest.TestCase):
    def test_imports_old_report_without_guessing_its_open_count(self):
        old = report("2026-12-01T12:00:00+00:00", badges={})
        del old["open_prs"]
        new = report("2026-12-02T12:00:00+00:00", badges={"quickdraw": {"name": "Quickdraw", "level": "Inicial"}})
        with TemporaryDirectory() as directory:
            rows = record(Path(directory), new, old)
            self.assertEqual(len(rows), 2)
            change = evolution(rows)["since_previous"]
            self.assertIn("quickdraw", change["new_badges"])
            self.assertIsNone(change["metrics"]["open_prs"])
            self.assertEqual(len(record(Path(directory), new, old)), 2)

    def test_recovers_last_visible_tier_after_profile_outage(self):
        rows = [
            snapshot(report("2026-12-01T00:00:00+00:00", badges={"pair": {"name": "Pair", "level": "Inicial"}})),
            snapshot(report("2026-12-02T00:00:00+00:00")),
            snapshot(report("2026-12-03T00:00:00+00:00", badges={"pair": {"name": "Pair", "level": "Bronze"}})),
        ]
        delta = evolution(rows)["since_previous"]
        self.assertEqual(delta["tier_changes"]["pair"]["after"], "Bronze")
        self.assertEqual(delta["new_badges"], {})

    def test_partial_search_cannot_report_false_merge_delta(self):
        old = snapshot(report("2026-12-01T00:00:00+00:00"))
        new = snapshot(report("2026-12-02T00:00:00+00:00", stars=3, partial=True))
        changes = compare(old, new)
        self.assertIsNone(changes["metrics"]["merged_prs"])
        self.assertEqual(changes["star_changes"]["example/demo"], 3)
