"""No weights, download, or optional training libraries needed."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

from experiments.gate.compare import calibration, challenge, select, stats
from memory_gate import LocalGate


class LocalFlagTest(unittest.TestCase):
    def gate(self, logits):
        gate = LocalGate.__new__(LocalGate)
        gate.threshold = .5
        gate.tokenizer = Mock()
        gate.cls, gate.sep = 101, 102
        gate.tokenizer.encode.return_value = SimpleNamespace(ids=list(range(260)))
        gate.session = Mock()
        gate.session.run.side_effect = [[np.array([value])] for value in logits]
        return gate

    def test_late_update_in_long_message(self):
        gate = self.gate([-4]*10 + [5])
        gate.tokenizer.encode.return_value = SimpleNamespace(ids=list(range(2411)))
        self.assertTrue(gate("current turn", "do not classify past text"))
        gate.tokenizer.encode.assert_called_once_with("current turn", add_special_tokens=False)
        self.assertEqual(gate.session.run.call_count, 11)
        windows = [call.args[1]["input_ids"][0].tolist() for call in gate.session.run.call_args_list]
        self.assertTrue(all(len(w) <= 256 for w in windows))
        self.assertEqual({i for w in windows for i in w[1:-1]}, set(range(2411)))
        args = gate.session.run.call_args.args[1]
        self.assertEqual(windows[-1][-2:], [2410, 102])
        self.assertTrue(np.all(args["attention_mask"] == 1))

    def test_exact_window_has_no_repeated_tail(self):
        for length in [0, 254, 476]:
            gate = self.gate([0] * (1 if length <= 254 else 2))
            gate.tokenizer.encode.return_value = SimpleNamespace(ids=list(range(length)))
            gate("example")
            self.assertEqual(gate.session.run.call_count, 1 if length <= 254 else 2)

    def test_score_boundary_and_nonfinite(self):
        self.assertTrue(self.gate([0, -1])("message"))
        self.assertFalse(self.gate([-3, -1000])("message"))
        with self.assertRaises(ValueError):
            self.gate([float("nan"), 1])("message")

    def test_fixture_separation(self):
        known = {text.casefold() for _, text, _ in calibration()}
        self.assertEqual(len(known), 98)
        for name in ("challenge", "blind"):
            rows = list(challenge(name))
            self.assertEqual(len(rows), 100)
            self.assertEqual(sum(y for _, _, y in rows), 50)
            for _, text, _ in rows:
                self.assertTrue(text.strip())
                self.assertNotIn(text.casefold(), known)
                known.add(text.casefold())

    def test_roc_and_weighted_selection(self):
        self.assertEqual(stats([0, 1], [.5, .5], .5)["auc"], .5)
        self.assertEqual(stats([0, 1], [.1, .9], .5)["auc"], 1.)
        result = select([0, 1, 1, 0], [.4, .2, .8, .01])
        self.assertEqual((result["fp"], result["fn"]), (1, 0))
