"""Offline checks for benchmark scoring, independent of Ollama."""
import unittest

import numpy as np

from embedding_trials import (candidate_scores, proposal_report, score_retrieval, score_review,
                              summarize_writes, write_fixture)
from holdout_data import Question
from vector_index import AliasLookup


class TrialTests(unittest.TestCase):
    def test_rank_all_evidence_and_literal_alias(self):
        vec = np.array([[1., 0.], [0., 1.], [-1., 0.]])
        alias = AliasLookup()
        alias.add(2, "blue boat")
        queries = [Question("one", "alias", "blue boat", (), ("c", "a")),
                   Question("two", "missing", "unrelated", (), ())]
        result = score_retrieval(dict.fromkeys(("whole", "title", "body"), vec),
                                 vec[:2], {"a": 0, "c": 2}, alias, queries)
        for policy in result.values():
            self.assertEqual(policy["rankings"]["one"], [3, 1, 2])
            self.assertEqual(policy["retrieval"]["first"], 1)
            self.assertEqual(policy["retrieval"]["answerable"], 1)
            self.assertEqual(policy["retrieval"]["complete_3"], 1)

    def test_writes_do_not_match_self_or_later_journals(self):
        # One saved record, a repeat proposal and two successive days.
        rows = [("A", "A"), ("A", "A"), ("B", "JR-13"), ("B", "JR-14")]
        whole = np.eye(2)[[0, 0, 1, 1]]
        fields = ("whole", "title", "body")
        matrices = candidate_scores(dict.fromkeys(fields, np.array([[-1., 0.]])),
                                    dict.fromkeys(fields, whole), 1, 2)
        for scores in matrices.values():
            self.assertEqual(scores.shape, (3, 4))
            self.assertTrue(np.isneginf(scores[1, 2:]).all())
            self.assertEqual(scores[2, 2], 1.)
            self.assertTrue(np.isneginf(scores[2, 3]))
            rows_scored = proposal_report(scores, [(1, 0, "repeat", False)], 1, 2, rows, [("C", "C")])
            self.assertEqual(rows_scored[0]["rank"], 1)
            self.assertTrue(rows_scored[-1]["conflict"])

    def test_split_does_not_combine_unrelated_winners(self):
        x, y = np.eye(2)
        bank = {"title": np.array([x]), "body": np.array([-y]), "whole": np.array([x])}
        writes = {"title": np.array([y, x]), "body": np.array([x, x]), "whole": np.array([y, x])}
        scores = candidate_scores(bank, writes, 1, 2)
        np.testing.assert_allclose(scores["whole"], [[0., 1.]])
        np.testing.assert_allclose(scores["split"], [[.5, .5]])

    def test_crowded_bank_contains_twin_but_never_repeat_or_edit(self):
        m = np.eye(5)
        fields = ("whole", "title", "body")
        scores = candidate_scores(dict.fromkeys(fields, -m[:1]), dict.fromkeys(fields, m),
                                  1, 4, twins=True)["whole"]
        self.assertEqual(scores.shape, (4, 4))
        np.testing.assert_array_equal(scores[:3, 2], [0., 0., 1.])
        self.assertTrue(np.isneginf(scores[-1, -1]))

    def test_calibration_excludes_test_and_counts_wrong_targets(self):
        def proposal(kind, score, correct=False, calibration=False, conflict=False):
            return dict(kind=kind, similarity=score, correct=correct, rank=1 if correct else 2,
                        calibration=calibration, conflict=conflict)
        results = [proposal("different", .88, calibration=True), proposal("edit", .98),
                   proposal("repeat", .91, True), proposal("repeat", .94),
                   proposal("journal", .99, conflict=True)]
        out = summarize_writes(results)
        self.assertGreater(out["threshold"], .88)
        self.assertLess(out["threshold"], .89)
        self.assertEqual(out["calibrated"]["repeat"], 1)
        self.assertEqual(out["calibrated"]["false_merges"], 3)
        self.assertEqual(out["id_veto"]["false_merges"], 2)

    def test_fixed_case_counts(self):
        rows, probes, n, start = write_fixture()
        self.assertEqual((n, len(probes), len(rows)-start), (30, 90, 365))
        self.assertEqual(sum(not p[-1] for p in probes), 60)
        self.assertEqual(len(set(rows[start:])), 365)

    def test_grading_includes_candidate_position(self):
        key = [{"kind": "edit", "answer": "edit2"}, {"kind": "different", "answer": "new"}]
        result = score_review(key, ["edit1", "new"])
        self.assertEqual((result["correct"], result["wrong_edit_or_repeat"]), (1, 1))
        with self.assertRaises(ValueError):
            score_review(key, ["edit2"])
