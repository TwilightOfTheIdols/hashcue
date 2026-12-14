"""Offline integrity checks for the transfer experiments. Accuracy is measured separately."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from transfer_cases import inputs, expansion, SEPARATE
from transfer_run import condition, cue, outcome, rank, summary


class TransferChecks(unittest.TestCase):
    def test_frozen_population(self):
        archive, proposals, queries = inputs()
        self.assertEqual((len(archive), len(expansion())), (48, 1000))
        self.assertEqual([i for _,i,_ in proposals], list(range(24)))
        self.assertEqual(sum(len(labels) == 2 for _,_,labels in queries), 6)
        self.assertEqual(sum(not labels for _,_,labels in queries), 6)
        self.assertTrue(all(0 <= i < len(archive) for _,_,labels in queries for i in labels))
        self.assertTrue(set(archive).isdisjoint(SEPARATE))
        self.assertTrue(all(row not in archive for _,_,row in proposals))

    def test_completeness_is_all_targets_in_any_order(self):
        self.assertFalse(outcome([3, 7], [3, 1]))
        self.assertTrue(outcome([3, 7, 1], [1, 3]))
        self.assertIsNone(outcome([7, 1], []))
        self.assertEqual(rank(np.eye(3), np.array([.4, .8, .1]), [1, 0]), [1, 2])

    def test_unanswered_and_separate_cases_are_not_successes(self):
        row = dict(family="unknown", hits=[7], success=None, targets=[])
        distinct = dict(family="separate", hits=[], status="saved", success=None, targets=[])
        report = summary({"reads": [row], "writes": [distinct]})
        self.assertEqual(report["reads"]["successes"]["unknown_with_hits"], 1)
        self.assertEqual(report["writes"]["successes"]["separate_interrupted"], 0)

    def test_saved_labels_and_replicates(self):
        file = Path(__file__).with_name("docs") / "transfer-results.json"
        data = json.loads(file.read_text(encoding="utf-8"))
        _, proposals, questions = inputs()
        for name in ("base", "large", "reversed"):
            run = data[name]
            self.assertEqual([q["query"] for q in run["reads"]], [q for _,q,_ in questions])
            self.assertEqual([q["targets"] for q in run["reads"]], [t for _,_,t in questions])
            self.assertEqual([r["title"] for r in run["writes"]],
                             [t for _,_,(t,_) in proposals] + [t for t,_ in SEPARATE])
            for row in run["reads"] + run["writes"]:
                self.assertEqual(row["success"], outcome(row["hits"], row["targets"]))
        self.assertEqual(len(data["shuffles"]), 12)
        self.assertTrue(all(len(order) == len(proposals) for order in data["shuffles"]))


class TransferIsolation(unittest.IsolatedAsyncioTestCase):
    async def test_no_write_leaks_across_proposals_and_labels_follow_order(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        rows = [("A", "Apple"), ("B", "Banana")]
        vec = dict(zip(["A\nApple", "B\nBanana", "C\nCorn"], np.eye(3), strict=True))
        vec[cue("yellow")] = vec["B\nBanana"]
        props = [("separate", None, ("C", "Corn"))]*2
        for i, order in enumerate(([0, 1], [1, 0])):
            db = root / f"{i}.db"
            r = await condition(db, rows, order, vec, [("single", "yellow", [1])], props)
            self.assertEqual(r["reads"][0]["hits"][0], 1)
            self.assertEqual([s["status"] for s in r["writes"]], ["saved", "saved"])
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM memories").fetchone()[0], 2)
            conn.close()
