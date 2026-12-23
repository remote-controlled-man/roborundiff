import unittest

from roborundiff.compare import Episode, compare


class ReviewTest(unittest.TestCase):
    def test_coverage_counts_matched_explicit_claims_and_intersection(self):
        a = [
            Episode(k, False, "a", c)
            for k, c in zip("abcde", ["failure", None, "success", "unknown", "success"])
        ]
        b = [
            Episode(k, False, "b", c)
            for k, c in zip("abcd", ["failure", "failure", "unknown", None])
        ]
        s = compare(a, b)["summary"]
        self.assertEqual((s["baseline_claims"], s["candidate_claims"], s["both_claims"]), (2, 2, 1))
        self.assertEqual(s["claim_coverage"], {"baseline": 0.5, "candidate": 0.5, "both": 0.25})

    def test_conflict_onset_depends_on_baseline_evidence(self):
        for ok, claim, expected in (
            (False, None, "first_observed_conflict"),
            (False, "unknown", "first_observed_conflict"),
            (False, "failure", "new_conflict"),
            (False, "success", "persistent_conflict"),
            (True, None, "new_conflict"),
            (True, "unknown", "new_conflict"),
        ):
            with self.subTest(ok=ok, claim=claim):
                data = compare(
                    [Episode("tower", ok, "old", claim)],
                    [Episode("tower", False, "new", "success")],
                )
                flags = data["pairs"][0]["flags"]
                self.assertEqual(flags, (["regression"] if ok else []) + [expected])
                s = data["summary"]
                self.assertEqual(s["candidate_conflicts"], 1)
                self.assertEqual(s["new_conflicts"], int(expected == "new_conflict"))
                self.assertEqual(
                    s["first_observed_conflicts"], int(expected == "first_observed_conflict")
                )

    def test_lost_claims_remain_visible_when_total_coverage_does_not_drop(self):
        base = [
            Episode("a", False, "a", "success"),
            Episode("b", True, "b", "failure"),
            Episode("c", False, "c"),
            Episode("d", False, "d", "unknown"),
        ]
        candidate = [
            Episode("a", True, "a"),
            Episode("b", True, "b", "unknown"),
            Episode("c", False, "c", "failure"),
            Episode("d", False, "d", "failure"),
        ]
        review = compare(base, candidate)
        self.assertEqual(review["summary"]["claim_losses"], 2)
        self.assertEqual(
            [p["case_id"] for p in review["pairs"] if "claim_loss" in p["flags"]], ["a", "b"]
        )
        self.assertIn("gain", review["pairs"][0]["flags"])
        self.assertIn("baseline_conflict", review["pairs"][0]["flags"])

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
