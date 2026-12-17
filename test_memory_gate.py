import unittest
from unittest.mock import AsyncMock, Mock, patch

import memory_chat
from gate_trial import PRIMARY, choose, metrics
from memory_gate import HINT, score, state_for


class MemoryHintTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tools = [{"function": {"name": n}} for n in ("remember", "recall", "read")]
        self.history = [{"role": "system", "content": "Answer the user."}]
        self.flag = Mock(return_value=True)
        self.model = patch("memory_chat.post_ollama").start()
        self.addCleanup(patch.stopall)
        self.model.return_value = self.reply("OK")
        self.call = patch("memory_chat.memory_call", new_callable=AsyncMock).start()
        self.call.return_value = {"status": "saved", "title": "Pet", "memory_id": 7}

    @staticmethod
    def reply(text):
        return {"message": {"role": "assistant", "content": text}}

    @staticmethod
    def write():
        return {"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "remember", "arguments": {"title": "Pet", "content": "Dog named Pip"}}}]}}

    async def turn(self, text):
        return await memory_chat.gated_turn(self.flag, None, self.tools, self.history, text, "test")

    async def test_advisory_and_ephemeral(self):
        answer, calls = await self.turn("Hi")
        self.assertIn(HINT, self.model.call_args.args[1]["messages"][0]["content"])
        self.assertEqual((answer, calls), ("OK", []))
        self.call.assert_not_awaited()
        self.flag.return_value = False
        await self.turn("hello again")
        self.flag.assert_called_with("hello again", "Hi")
        self.assertNotIn(HINT, str(self.history))
        self.assertNotIn(HINT, str(self.model.call_args.args[1]["messages"]))

    async def test_actual_model_write_and_answer(self):
        self.model.side_effect = [self.write(), self.reply("Try a blue collar.")]
        answer, calls = await self.turn("My dog is Pip. Suggest a collar.")
        self.call.assert_awaited_once_with(None, "remember", {"title": "Pet", "content": "Dog named Pip"})
        self.assertIn("blue collar", answer)
        self.assertIn("ID 7", answer)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.flag.call_count, 1)
        self.assertNotIn(HINT, str(self.history))

    async def test_false_negative_does_not_disable_model(self):
        self.flag.return_value = False
        self.model.side_effect = [self.write(), self.reply("OK")]
        await self.turn("Remember my dog Pip.")
        self.call.assert_awaited_once()

    async def test_explicit_write_requires_receipt(self):
        self.model.return_value = self.reply("I saved that.")
        answer, _ = await self.turn("Remember my dog Pip.")
        self.assertEqual(answer, "No save was confirmed.")

    async def test_isolated_turns_never_reach_flag_tools_or_history(self):
        for text in ("/private remember my dog", "Don't save this", "/memory my password is 42"):
            self.model.side_effect = [self.write(), self.reply("OK")]
            await self.turn(text)
            self.assertEqual(self.model.call_args.args[1]["tools"], [])
        self.flag.assert_not_called()
        self.call.assert_not_awaited()
        self.assertEqual(len(self.history), 1)

    async def test_manual_override(self):
        await self.turn("/memory please remember my dog")
        self.flag.assert_not_called()
        self.assertEqual(self.history[1]["content"], "please remember my dog")
        self.assertEqual(self.model.call_args.args[1]["tools"], self.tools)

    async def test_classifier_failure_falls_back_to_normal_chat(self):
        self.flag.side_effect = ValueError("oversized private payload")
        with patch("sys.stderr") as stderr:
            self.assertEqual(await self.turn("hello"), ("OK", []))
        self.assertNotIn("payload", str(stderr.mock_calls))
        self.assertNotIn(HINT, str(self.model.call_args))
        self.assertEqual(self.model.call_args.args[1]["tools"], self.tools)


class GateTrialTests(unittest.TestCase):
    def test_only_current_and_optional_bounded_previous_text(self):
        engine = Mock()
        engine.decide.return_value = {"probabilities": {"true": .7}, "input_tokens": 128}
        self.assertEqual(score(engine, "new", "old", "fact"), (.7, 128))
        self.assertNotIn("old", engine.decide.call_args.args[0])
        state = state_for("new", "old" + "a"*599 + "!", "context")
        self.assertNotIn("old", state)
        self.assertIn("!", state)
        self.assertTrue(state.endswith("new"))

    def test_selection_and_errors(self):
        rows = [dict(prompt=p, score=s, label=l) for p in PRIMARY
                for s, l in ((.8, 1), (.2, 1), (.3, 0), (.01, 0))]
        self.assertEqual(choose(rows)["threshold"], .2)
        self.assertEqual(metrics(rows, "fact", .5), dict(prompt="fact", threshold=.5, tp=1,
                                                         fp=0, fn=1, tn=2, cost=3))
