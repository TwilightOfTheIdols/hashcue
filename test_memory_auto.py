import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from memory_auto import MemoryHarness
from memory_chat import GUIDE, auto_turn, finish_capture
from memory_db import MemoryStore


def response(content):
    return {"message": {"role": "assistant", "content": content}}


class AutomaticTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("memory_db.embed", side_effect=lambda texts: [[1, 0] for _ in texts]))
        self.answer = self.enterContext(patch("memory_chat.post_ollama", return_value=response("Here you go.")))
        self.selector = self.enterContext(patch("memory_auto.post_ollama", return_value=response('{"index":1}')))
        self.store = MemoryStore(directory / "test.sqlite3")
        self.harness = MemoryHarness(self.store, "local")
        self.history = [{"role": "system", "content": GUIDE}]

    async def turn(self, text):
        return await auto_turn(self.harness, None, [], self.history, text, "local")

    async def test_cross_session_recall_without_tools_or_context_accumulation(self):
        statement = "My studio is called Salmon House."
        _, calls = await self.turn(statement + " Suggest a slogan.")
        self.assertEqual(calls, [])
        receipt = await self.harness.flush()
        self.assertEqual(receipt["status"], "saved")
        self.assertEqual(self.store.read_entry(receipt["memory_id"])["body"], statement)
        self.history = self.history[:1]
        self.harness = MemoryHarness(MemoryStore(self.store.path), "local")
        await self.turn("Where do I work?")
        sent = self.answer.call_args.args[1]
        self.assertEqual(sent["tools"], [])
        self.assertIn("Salmon House", sent["messages"][1]["content"])
        self.assertNotIn("Salmon House", str(self.history))
        await self.harness.flush()
        self.selector.assert_called_once()
        self.assertNotIn("Here you go", str(self.selector.call_args))

    async def test_private_turn_is_isolated(self):
        self.history.append({"role": "user", "content": "Earlier topic"})
        with patch.object(self.harness, "context") as lookup:
            await self.turn("/private Remember my example details.")
            lookup.assert_not_called()
        self.assertIsNone(self.harness.task)
        self.assertNotIn("example details", str(self.history))
        self.assertNotIn("Earlier topic", str(self.answer.call_args))
        self.assertEqual(self.answer.call_args.args[1]["tools"], [])

    async def test_memory_command_only_uses_manual_path(self):
        with patch("memory_chat.chat_turn", new_callable=AsyncMock, return_value=("OK", [])) as chat:
            await self.turn("/memory Show the original details")
            self.assertEqual(chat.call_args.args[3], "Show the original details")
            self.assertIsNone(self.harness.task)

    def test_capture_never_uses_model_supplied_text_or_edits(self):
        self.selector.return_value = response('{"index":1,"edit_id":1,"content":"fake","separate_token":"fake"}')
        saved = self.harness.capture("My bicycle is red.")
        self.assertEqual(self.harness.capture("My bicycle is red.")["status"], "already_saved")
        self.assertEqual(self.harness.capture("My bicycle is blue.")["status"], "needs_review")
        self.assertEqual(self.store.read_entry(saved["memory_id"])["body"], "My bicycle is red.")
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM entry_versions").fetchone()[0], 1)

    def test_opt_out_questions_and_invalid_selections(self):
        for text in ("Don't remember this. I own a kiln.", "My password is test.", "Where do I live?", "a" * 2001,
                     "I might move soon.", "Rewrite this fictional story. I live in Tokyo."):
            self.assertEqual(self.harness.capture(text)["status"], "skipped")
        self.selector.assert_not_called()
        for index in ("0", "2", "-1", "true", '"1"'):
            self.selector.return_value = response('{"index":' + index + '}')
            self.assertEqual(self.harness.capture("My bicycle is red.")["status"], "skipped")

    async def test_capture_failure_does_not_break_next_turn(self):
        self.selector.return_value = response("bad json")
        answer, _ = await self.turn("My bicycle is red.")
        self.assertEqual(answer, "Here you go.")
        with patch("sys.stderr") as err:
            await finish_capture(self.harness)
            self.assertTrue(err.write.called)
        self.assertIsNone(self.harness.task)
        self.assertEqual(self.harness.context("bicycle"), [])

    def test_context_preserves_exact_code_filter_and_excludes_pending(self):
        self.store.save_entry("Ticket", "Booking AB-107")
        self.store.save_entry("Rumor", "Unverified", pending=True)
        self.assertEqual(self.harness.context("Booking AB-106"), [])
        self.assertEqual(len(self.harness.context("Booking AB-107")), 1)
        self.assertEqual(len(self.harness.context("Everything")), 1)

    def test_context_is_bounded_and_weak_matches_are_excluded(self):
        for i in range(3):
            args = dict(title=f"Item {i}", content="a" * 500)
            result = self.store.save_entry(**args)
            if result.get("separate_token"):
                self.store.save_entry(**args, separate_token=result["separate_token"])
        rows = self.harness.context("Everything")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(len(r["current"]) == 320 for r in rows))
        with patch("memory_db.embed", return_value=[[0, 1]]):
            self.assertEqual(self.harness.context("Unrelated"), [])

    async def test_failed_recall_still_answers(self):
        with patch.object(self.harness, "context", side_effect=TimeoutError), patch("sys.stderr"):
            answer, calls = await self.turn("Can you help?")
        self.assertTrue(answer)
        self.assertEqual(calls, [])
        await self.harness.flush()
