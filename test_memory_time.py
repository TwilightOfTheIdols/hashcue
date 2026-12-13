"""Bitemporal tests with disposable databases and a controllable recording clock."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from memory_chat import chat_turn, fact_arguments, fact_query_dates, knowledge_cutoff, memory_call, ollama_tools
from memory_db import MemoryStore
from memory_server import build_server


class TimeTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "time.sqlite3"
        self.embed = self.enterContext(patch("memory_db.embed", side_effect=lambda texts: [[1, 0] for _ in texts]))
        self.clock = self.enterContext(patch("memory_time.utc_now"))
        self.now("2026-01-01")
        self.db = MemoryStore(self.path)

    def now(self, day):
        self.clock.return_value = datetime.fromisoformat(day + "T12:00:00Z")

    def city(self, value, start, **options):
        return self.db.record_fact("Home.City", value, start, f"User reported {value}", **options)

    def lookup(self, when, known=None):
        return self.db.query_facts("home.city", valid_at=when, known_at=known)

    def test_return_and_backdated_change_are_distinct_from_a_retry(self):
        chicago = self.city("Chicago", "2025-01-01")
        self.now("2031-02-01")
        back = self.city("Chicago", "2031-01-01")
        self.now("2032-01-01")
        seattle = self.city("Seattle", "2028-01-01")
        repeat = self.city("Seattle", "2028-01-01")
        self.assertEqual(repeat["status"], "already_saved")
        self.assertEqual(repeat["revision_id"], seattle["revision_id"])
        self.assertEqual(back["memory_id"], chicago["memory_id"])
        self.assertNotEqual(back["revision_id"], chicago["revision_id"])
        self.assertEqual(self.lookup("2029-01-01", back["recorded_at"])["value"], "Chicago")
        self.assertEqual(self.lookup("2029-01-01", seattle["recorded_at"])["value"], "Seattle")
        self.assertEqual(self.lookup("2031-01-01")["value"], "Chicago")
        self.assertEqual(self.lookup("2027-12-31T23:59:59.999999Z")["value"], "Chicago")
        self.assertEqual(self.lookup("2027-12-31T18:00:00-06:00")["value"], "Seattle")
        self.assertEqual(self.embed.call_count, 1)
        self.db = MemoryStore(self.path)
        timeline = self.db.query_facts("home.city", view="timeline")["entries"]
        self.assertEqual([r["value"] for r in timeline], ["Chicago", "Seattle", "Chicago"])
        self.assertEqual([r["valid_until"] for r in timeline], [seattle["valid_from"], back["valid_from"], None])
        self.assertEqual(self.db.read(back["memory_id"])["body"], "Chicago")

    def test_correction_moves_boundary_without_rewriting_prior_knowledge(self):
        first = self.city("Chicago", "2025-01-01")
        self.now("2026-02-01")
        wrong = self.city("Portland", "2026-01-01")
        self.now("2026-03-01")
        fixed = self.city("Seattle", "2026-01-15", corrects_id=wrong["revision_id"])
        self.assertEqual(self.lookup("2026-01-10", wrong["recorded_at"])["value"], "Portland")
        self.assertEqual(self.lookup("2026-01-10")["value"], "Chicago")
        self.assertEqual(self.lookup("2026-01-15")["value"], "Seattle")
        before = self.lookup("2025-12-01", first["recorded_at"])
        self.assertIsNone(before["valid_until"])
        self.assertEqual(self.db.read(first["memory_id"], known_at=wrong["recorded_at"])["body"], "Portland")
        old_history = self.db.query_facts("home.city", known_at=wrong["recorded_at"], view="history")
        self.assertEqual([r["value"] for r in old_history["entries"]], ["Chicago", "Portland"])
        self.assertNotIn("Seattle", str(old_history))
        self.assertEqual(self.city("Seattle", "2026-01-15", corrects_id=wrong["revision_id"])["status"], "already_saved")
        with self.assertRaisesRegex(ValueError, "already corrected"):
            self.city("Boston", "2026-01-15", corrects_id=wrong["revision_id"])
        latest = self.city("Denver", "2026-01-15", corrects_id=fixed["revision_id"])
        self.assertGreater(latest["recorded_at"], fixed["recorded_at"])
        self.assertEqual(self.lookup("2026-01-20", fixed["recorded_at"])["value"], "Seattle")
        self.assertEqual(self.lookup("2026-01-20")["value"], "Denver")

    def test_expiry_gap_future_and_cached_search(self):
        self.city("Chicago", "2025-01-01")
        current = self.city("Seattle", "2026-01-01", valid_until="2026-02-01")
        self.city("Boston", "2026-06-01")
        self.assertEqual(self.db.recall("city")[0]["fact_key"], "home.city")
        self.now("2026-02-01")
        self.assertEqual(self.lookup("2026-02-01")["status"], "unknown")
        self.assertEqual(self.db.recall("city"), [])
        self.assertNotIn("body", self.db.read(current["memory_id"]))
        self.now("2026-06-01")
        self.assertEqual(self.db.read(self.db.recall("city")[0]["memory_id"])["body"], "Boston")
        self.assertEqual(self.lookup("2024-12-31")["status"], "unknown")

    def test_no_knowledge_before_recording_and_timeline_paging(self):
        first = self.city("Chicago", "2020-01-01")
        self.city("Seattle", "2022-03-01")
        self.city("Chicago", "2024-02-01")
        self.assertEqual(self.db.query_facts(known_at="2025-12-31")["keys"], [])
        hidden = self.db.read(first["memory_id"], known_at="2025-12-31")
        self.assertNotIn("fact_key", hidden)
        self.assertNotIn("title", hidden)
        self.assertEqual(self.lookup("2022-12-10", "2025-12-31")["status"], "unknown")
        self.assertEqual(self.db.query_facts(known_at=first["recorded_at"])["keys"], ["home.city"])
        discovery = self.db.query_facts(known_at=first["recorded_at"], valid_at="2022-12-10")
        self.assertEqual(discovery["keys"], ["home.city"])
        self.assertIn("next_step", discovery)
        self.assertNotIn("Seattle", str(discovery))
        page = self.db.query_facts("home.city", view="timeline", limit=1, offset=1)
        self.assertTrue(page["more"])
        self.assertTrue(page["entries"][0]["valid_until"].startswith("2024-02-01"))
        self.assertEqual(self.db.query_facts("home.city", view="history", limit=1)["entries"][0]["valid_until"], None)

    def test_reject_ambiguous_writes_and_bad_dates(self):
        for invalid in ("2026-02-29", "yesterday", "2025-01-01T11:00", "2025-01-01T11:00:00+25:00"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.city("Chicago", invalid)
        with self.assertRaises(ValueError):
            self.city("Chicago", "2026-01-01", valid_until="2026-01-01")
        first = self.city("Chicago", "2026-01-01")
        with self.assertRaisesRegex(ValueError, "Another change"):
            self.city("Boston", "2026-01-01")
        other = self.db.record_fact("work.city", "Austin", "2025-01-01", "Office location")
        with self.assertRaises(ValueError):
            self.city("Boston", "2025-01-01", corrects_id=other["revision_id"])
        with self.assertRaisesRegex(ValueError, "record_fact"):
            self.db.correct((first["memory_id"], None), "Wrong", None, "Wrong API", body="Austin")
        self.assertEqual(self.db.query_facts("home.city")["value"], "Chicago")

    def test_migration_and_note_isolation(self):
        old_path = self.path.with_name("legacy.db")
        with closing(sqlite3.connect(old_path)) as db, db:
            db.execute("CREATE TABLE memories (id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT)")
            db.execute("INSERT INTO memories VALUES (1, 'Legacy', 'Untimed')")
        store = MemoryStore(old_path)
        self.assertEqual(store.read(1)["body"], "Untimed")
        with self.assertRaisesRegex(ValueError, "ordinary note"):
            store.read(1, known_at="2026-01-01")
        self.assertEqual(store.query_facts()["keys"], [])
        city = store.record_fact("home.city", "Chicago", "2020-01-01", "Residence")
        note = store.remember("Home city", body="Regular note")
        self.assertEqual(note["status"], "saved")
        self.assertNotEqual(city["memory_id"], note["memory_id"])
        self.assertEqual(store.read(1)["body"], "Untimed")

    def test_two_writers_share_one_series_and_snapshot(self):
        other = MemoryStore(self.path)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda s: s.record_fact("home.city", "Chicago", "2024-01-01", "Moved"),
                                    [self.db, other]))
        self.assertCountEqual([r["status"] for r in results], ["saved", "already_saved"])
        self.assertEqual(results[0]["revision_id"], results[1]["revision_id"])
        with closing(self.db.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM memories").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_chat_uses_user_evidence_and_rejects_unsupported_additions(self):
        sentence = "Remember I moved to Seattle on 2021-01-01."
        message = sentence + " Now open my project."
        args = {"value": "Seattle", "evidence": "User stated", "valid_from": "2021-01-01T00:00:00Z"}
        self.assertEqual(fact_arguments(args, message)["evidence"], sentence)
        with self.assertRaises(RuntimeError):
            fact_arguments({**args, "value": "Seattle, WA"}, message)
        with self.assertRaises(RuntimeError):
            fact_arguments({**args, "value": "Sea", "evidence": sentence}, message)
        with self.assertRaises(RuntimeError):
            fact_arguments(args, sentence + " " + sentence)

    def test_explicit_knowledge_cutoff_is_separate_from_event_time(self):
        stamp = "2026-12-13T12:34:56.123456-06:00"
        self.assertEqual(knowledge_cutoff(f"Using what was known at {stamp}, where was I on 2022-01-01?"), stamp)
        self.assertEqual(fact_query_dates(f"Using what was known at {stamp}, where was I on 2022-01-01?"),
                         {"known_at": stamp, "valid_at": "2022-01-01"})
        self.assertEqual(knowledge_cutoff("What was known as of 2026-03-01?"), "2026-03-01")
        self.assertIsNone(knowledge_cutoff("Where did I live on 2022-01-01?"))
        self.assertIsNone(knowledge_cutoff("Compare what was known on 2020-01-01 and known on 2022-01-01."))


class TimeMCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_round_trip_and_read_only(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("memory_db.embed", return_value=[[1, 0]]))
        store = MemoryStore(Path(root) / "facts.db")
        async with create_connected_server_and_client_session(build_server(store)) as session:
            first = await memory_call(session, "record_fact", dict(fact_key="home.city", value="Chicago",
                                      valid_from="2020-01-01", evidence="Moved"))
            await memory_call(session, "record_fact", dict(fact_key="home.city", value="Seattle",
                              valid_from="2022-01-01", evidence="Moved again"))
        async with create_connected_server_and_client_session(build_server(store, read_only=True)) as session:
            tools = {tool.name for tool in (await session.list_tools()).tools}
            self.assertIn("query_facts", tools)
            self.assertNotIn("record_fact", tools)
            old = await memory_call(session, "query_facts", dict(fact_key="home.city", valid_at="2023-01-01",
                                    known_at=first["recorded_at"]))
            self.assertEqual(old["value"], "Chicago")
            hits = await memory_call(session, "recall", {"query": "where do I live?"})
            now = await memory_call(session, "read_memory", {"memory_id": hits["matches"][0]["memory_id"]})
            self.assertEqual(now["body"], "Seattle")

            # Simulate a model swapping the two dates and requesting a timeline.
            cutoff = first["recorded_at"]
            prompt = f"Using what was known at {cutoff}, where did I live on 2023-01-01?"
            function = {"name": "query_facts", "arguments": {"fact_key": "home.city", "valid_at": cutoff,
                                                             "view": "timeline"}}
            responses = [{"message": {"role": "assistant", "tool_calls": [{"function": function}]}},
                         {"message": {"role": "assistant", "content": "Chicago"}}]
            with patch("memory_chat.post_ollama", side_effect=responses):
                _, calls = await chat_turn(session, await ollama_tools(session), [], prompt, "test")
            self.assertEqual(calls[0][2]["keys"], ["home.city"])
            self.assertEqual(calls[1][2]["value"], "Chicago")
            self.assertEqual(calls[1][2]["known_at"], cutoff)
