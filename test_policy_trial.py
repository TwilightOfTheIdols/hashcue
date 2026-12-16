import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from policy_read import search
from policy_report import identity, multi_topic
from policy_trial import DATA, load, messages, writer


class PolicyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("memory_db.embed", side_effect=lambda texts: [[1, 0] for _ in texts]))
        self.enterContext(redirect_stdout(StringIO()))

    def test_input_coverage(self):
        for month in range(1, 13):
            labels, turns = messages(month)
            self.assertEqual(len(turns), 8)
            self.assertEqual(" ".join(labels.values()),
                             " ".join(t for _, _, t, _ in DATA[20*(month-1):20*month]))
        self.assertEqual(identity("14a"), identity("220a"))
        self.assertNotEqual(identity("214a"), identity("232a"))
        self.assertNotEqual(identity("26a"), identity("134a"))
        self.assertEqual(identity("34b"), identity("140a"))
        self.assertEqual(multi_topic(set(range(240))), (48, 48))
        self.assertEqual(multi_topic({1, 2}), (0, 48))
        self.assertEqual(multi_topic({1, 2, 3}), (1, 48))

    async def test_required_decisions_and_no_out_of_batch_writes(self):
        finish = dict(finish=True, answers=["OK"]*8)
        with self.assertRaises(ValueError):
            await writer(self.folder, "elm", 1, finish)
        with self.assertRaises(ValueError):
            await writer(self.folder, "oak", 1, {"save": ["20a"]})
        await writer(self.folder, "elm", 1, dict(finish, decisions=["none"]*8))
        self.assertTrue((self.folder / "done2").exists())

    async def test_blocked_write_and_selective_history(self):
        await writer(self.folder, "ash", 1, dict(save=["0a", "2a"], finish=True))
        self.assertFalse((self.folder / "done2").exists())
        actions = load(self.folder, 1)[0]["results"]
        with self.assertRaises(ValueError):
            await writer(self.folder, "ash", 1, dict(resolve={"2a": 1000}))
        await writer(self.folder, "ash", 1, dict(resolve={"2a": actions["0a"]["memory_id"]}, finish=True))
        trace = await search(self.folder / "live.sqlite3", [None, "dog", "*dog"])
        self.assertEqual([len(r) for r in trace["evidence"]], [0, 1, 1])
        self.assertEqual([len(r[0]) for r in trace["evidence"][1:]], [1, 2])
