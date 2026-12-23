import unittest

from roborundiff.compare import Episode, compare


class ReviewTest(unittest.TestCase):
    def test_same_score_different_claim(self):
        a = Episode("shoe", False, "a:1", claim="failure", end_reason="agent_end")
        b = Episode("shoe", False, "b:1", claim="success", end_reason="agent_end")
        review = compare([a], [b])
        self.assertEqual(review["summary"]["regressions"], 0)
        self.assertEqual(review["summary"]["new_conflicts"], 1)
        self.assertEqual(review["pairs"][0]["candidate"]["source"], "b:1")
        self.assertIn("new_conflict", review["pairs"][0]["flags"])

    def test_order_does_not_matter_and_unmatched_never_count_as_failures(self):
        a = Episode("alpha", True, "a")
        b = Episode("beta", False, "b")
        other = Episode("gamma", True, "c")
        result = compare([a, b, other], [b, a])
        self.assertEqual(result["summary"]["matched"], 2)
        self.assertEqual(result["summary"]["regressions"], 0)
        self.assertEqual(result["only_baseline"], ["gamma"])
        with self.assertRaisesRegex(ValueError, "duplicate.*alpha"):
            compare([a, a], [b])
        with self.assertRaisesRegex(ValueError, "no shared"):
            compare([a], [b])

    def test_different_conditions_and_budget_reverse_ranking(self):
        a = [
            Episode("task", True, "a", model_calls=2, conditions={"cap": 10}),
            Episode("long", False, "a", model_calls=5, conditions={"cap": 10}),
        ]
        b = [
            Episode("long", True, "b", model_calls=7, conditions={"cap": 10}),
            Episode("task", True, "b", model_calls=3, conditions={"cap": 20}),
        ]
        data = compare(a, b, 2)
        self.assertEqual(data["summary"]["candidate_success"], 2)
        self.assertEqual(data["summary"]["gains"], 1)
        self.assertEqual(data["summary"]["same_conditions"], 1)
        self.assertEqual(data["summary"]["budget"], {"limit": 2, "baseline": 1, "candidate": 0})
        self.assertEqual(data["pairs"][1]["different_fields"], ["cap"])
        with self.assertRaisesRegex(ValueError, "model_calls"):
            compare([Episode("task", True, "c")], b, 2)

    def test_missing_evidence_is_visible_and_not_counted_as_a_match(self):
        review = compare([Episode("a", False, "old")], [Episode("a", False, "new")])
        self.assertEqual(review["summary"]["same_conditions"], 0)
        self.assertEqual(review["summary"]["unknown_conditions"], 1)
        self.assertEqual(review["summary"]["baseline_claims"], 0)
        self.assertEqual(review["summary"]["candidate_conflicts"], 0)

    def test_inclusive_budget_for_pairs_with_matching_conditions(self):
        case = Episode("a", True, "old", model_calls=3, conditions={"seed": 3})
        self.assertEqual(
            compare([case], [case], 3)["summary"]["same_budget"], {"baseline": 1, "candidate": 1}
        )
