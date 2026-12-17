import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import instruction_trial as trial
from instruction_report import answer_hit, hit, stored
from offline_embeddings import distinct_vectors


class InstructionTrialTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(trial, "ROOT", self.root))
        self.enterContext(patch("memory_db.embed", side_effect=distinct_vectors))
        self.output = self.enterContext(redirect_stdout(StringIO()))

    def test_isolated_arms_and_real_handshake(self):
        tools = []
        for arm, guide in trial.GUIDES.items():
            trial.run(arm, "desk", False, None)
            folder = self.root/arm/"desk"
            cfg = json.loads((folder/"config.json").read_text(encoding="utf8"))
            self.assertEqual(cfg["server_instructions"], guide)
            tools.append(cfg["tools"])
        self.assertTrue(all(menu == tools[0] for menu in tools))
        self.assertNotIn(trial.SESSIONS["desk"][1], self.output.getvalue())
        with self.assertRaises(ValueError):
            trial.run("a", "home", False, None)

    def test_calls_do_not_advance_or_silently_become_answers(self):
        trial.run("a", "desk", False, None)
        d = self.root/"a"/"desk"
        with self.assertRaises(ValueError):
            trial.run("a", "desk", False, '{"tool":"read","arguments":{"memory_id":1}}')
        trial.run("a", "desk", False, [["remember", dict(title="Test", content="A pink book")]])
        trial.run("a", "desk", False, [["read", dict(memory_id=1)]])
        trial.run("a", "desk", False, "5.25 hours")
        rows = trial.events(d)
        self.assertEqual([r["turn"] for r in rows], [0, 0, 0])
        self.assertEqual(rows[1]["results"][0]["body"], "A pink book")
        self.assertIn(trial.SESSIONS["desk"][1], self.output.getvalue())

    def test_reference_snapshot_and_scoring(self):
        trial.reference()
        trial.run("d", "blank", True, None)
        trial.run("d", "blank", True, "At capacity.")
        rows = stored(self.root/"fixed-d"/"blank")
        self.assertEqual(len(rows), 9)
        self.assertEqual(len({mid for mid, rid in rows}), 7)
        self.assertFalse(hit("original", "Pebble was stored elsewhere"))
        swapped = "Listening: Cairn in navy. Master: Plover in white."
        for key in ("current", "listening"):
            self.assertFalse(answer_hit(key, swapped))
            self.assertTrue(answer_hit(key, "Master: Cairn in navy. Listening: Plover in white."))
