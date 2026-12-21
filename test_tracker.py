import unittest

from tracker import AchievementCards, coauthored_prs, progress


class AchievementTests(unittest.TestCase):
    def test_visible_tier_is_separate_from_estimate(self):
        cards = AchievementCards("example")
        cards.feed("""
          <meta name="route-controller" content="profiles_achievements">
          <a href="/example?achievement=pull-shark&amp;tab=achievements">
            <img data-hovercard-type="achievement" alt="Achievement: Pull Shark">
            <span class="achievement-tier-label--bronze">x2</span>
          </a>
          <a href="/example?achievement=yolo&amp;tab=achievements">
            <img data-hovercard-type="achievement" alt="Achievement: YOLO">
          </a>
          <a href="/other?achievement=starstruck">
            <img data-hovercard-type="achievement" alt="Achievement: Starstruck">
          </a>
        """)
        self.assertTrue(cards.profile_page)
        self.assertEqual(cards.badges["yolo"]["level"], "Inicial")
        self.assertNotIn("starstruck", cards.badges)
        estimate = progress("pull-shark", 130, cards.badges)
        self.assertEqual(estimate["confirmed_visible"], "Bronze")
        self.assertEqual(estimate["estimated"], "Prata")
        self.assertEqual(estimate["next_level"]["missing_estimate"], 0)

    def test_no_public_counter_for_finishing_touch(self):
        item = progress("finishing-touch", None, {})
        self.assertIsNone(item["estimated"])
        self.assertIsNone(item["next_level"]["missing_estimate"])

    def test_coauthorship_requires_two_distinct_linked_accounts(self):
        class FakeGitHub:
            def graphql(self, query, *, id, cursor):
                accounts = {"one": ["example", "Example", None],
                            "pair": ["Example", "partner"], "private": ["example", "partner"]}
                authors = [{"user": {"login": login} if login else None} for login in accounts[id]]
                return {"node": {
                    "merged": True, "repository": {"isPrivate": id == "private"},
                    "commits": {
                        "pageInfo": {"hasNextPage": False},
                        "nodes": [{"commit": {"authors": {
                            "pageInfo": {"hasNextPage": False}, "nodes": authors
                        }}}],
                    },
                }}

        result = coauthored_prs(FakeGitHub(), "example", {"one": "a", "pair": "b", "private": "c"}, 10)
        self.assertEqual(result["pulls"], ["b"])
        self.assertEqual(result["inspected"], 3)
        self.assertTrue(result["truncated"])

    def test_highest_tier_has_no_next_milestone(self):
        self.assertIsNone(progress("starstruck", 4096, {})["next_level"])


if __name__ == "__main__":
    unittest.main()
