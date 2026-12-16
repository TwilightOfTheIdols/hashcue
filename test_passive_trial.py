import unittest
from collections import Counter

from passive_read import READERS, questions
from passive_report import match
from passive_trial import DATA, POINTS, inputs


class PassiveProtocol(unittest.TestCase):
    def test_selector_coverage_and_no_label_leakage(self):
        self.assertEqual(Counter(m for m, *_ in DATA), {m: 20 for m in range(1, 13)})
        self.assertEqual(sum(bool(wanted) for _, _, _, wanted in DATA), 169)
        for quarter in range(1, 5):
            prompts = inputs(quarter)
            self.assertTrue(prompts)
            for i, numbered in prompts.items():
                month, _, text, wanted = DATA[int(i)]
                self.assertEqual((month-1)//3 + 1, quarter)
                self.assertEqual(" ".join(line[3:] for line in numbered.splitlines()), text)
                self.assertTrue(all(0 < j <= len(numbered.splitlines()) for j in wanted))

    def test_quarterly_scores_have_the_same_mix(self):
        for month in POINTS:
            self.assertEqual(Counter(k for k, _, _ in questions(month)),
                             dict(stable=6, change=11, history=2, recent=3, unknown=2))
            self.assertEqual({arm for arm, m in READERS.values() if m == month}, {"qwen", "luna", "review"})
        self.assertTrue(match("five", "5 p.m."))
        self.assertTrue(match("five", "17:00"))
        self.assertFalse(match("five", "15 cards"))
        self.assertFalse(match("14", "140"))
