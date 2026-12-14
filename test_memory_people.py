"""Person observations, with deterministic embeddings and disposable storage."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from identity_benchmark import assess, key
from memory_chat import chat_turn, fact_arguments, memory_call, observation_receipt, ollama_tools
from memory_db import MemoryStore
from memory_server import build_server


class PersonTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "people.db"
        self.enterContext(patch("memory_db.embed", return_value=[[1, 0]]))
        self.store = MemoryStore(self.path)

    def move(self, subject, city, date="2024-01-01", quote=None):
        return self.store.record_observation(subject, "home.city", city, date,
                                             f"{quote or subject} moved to {city} on {date}.")

    def city(self, subject, **options):
        return self.store.lookup_person(subject, "home.city", **options)

    def test_persistent_id_dates_and_reserved_keys(self):
        first = self.move("my colleague Alex Reed", "London")
        second = self.move("Alex from work", "Oslo", "2024-04-01")
        self.store = MemoryStore(self.path)
        self.assertEqual(first["memory_id"], second["memory_id"])
        self.assertEqual(self.city("Alex Reed")["value"], "Oslo")
        self.assertEqual(self.city("my coworker Alex", valid_at="2024-03-01")["value"], "London")
        self.assertEqual(self.city("Alex Reed", valid_at="2024-06-01",
                                   known_at=first["recorded_at"])["value"], "London")
        self.assertEqual(self.city("Alex", known_at="2000-01-01")["candidates"], [])
        self.assertEqual(self.city("Alex")["status"], "ambiguous")
        self.assertEqual(self.store.query_facts("home.city")["status"], "unknown")
        with self.assertRaises(ValueError):
            self.store.record_fact("@PERSON/1/home.city", "Berlin", "2025-01-01", "Berlin")

    def test_conflict_survives_reopen_and_needs_matching_clarification(self):
        self.move("my colleague Alex Reed", "London")
        before = self.move("my cousin Alex Wong", "Tokyo")
        self.move("my neighbor Sam James", "Austin")
        self.assertEqual(self.move("Alex", "Boise", "2024-02-01", "my cousin Alex Reed")["status"], "pending")
        self.assertEqual(self.move("Alex", "Lima", "2024-03-01", "my cousin Alex Black")["status"], "pending")
        args = ("my cousin Alex Reed", "Paris", "2024-05-01")
        held = self.move(*args)
        self.assertEqual(held["status"], "pending")
        self.assertEqual(self.move(*args), held)
        self.store = MemoryStore(self.path)
        page = self.store.pending_observations(limit=2)
        self.assertTrue(page["more"])
        last_id = page["observations"][-1]["observation_id"]
        obs = self.store.pending_observations(after_id=last_id)["observations"][0]
        self.assertEqual(obs["observation_id"], held["observation_id"])
        for bad in ("my cousin Alex", "Sam James", "Alex Reed or Alex Wong"):
            with self.assertRaises(ValueError):
                self.store.resolve_observation(held["observation_id"], bad.split(" or ")[0], bad)
        fixed = self.store.resolve_observation(held["observation_id"], "Alex Wong", "I meant Alex Wong.")
        self.assertEqual(fixed["memory_id"], before["memory_id"])
        self.assertEqual(fixed["evidence"], obs["evidence"])
        self.assertEqual(self.city("Alex Wong")["value"], "Paris")
        self.assertEqual(self.city("Alex Reed")["value"], "London")
        self.assertEqual(self.move(*args)["status"], "already_resolved")
        self.assertEqual(len(self.store.pending_observations()["observations"]), 2)

    def test_same_role_and_retry_after_contact_created(self):
        args = ("my neighbor Sam", "Miami", "2024-05-01")
        pending = self.move(*args)
        self.move("my neighbor Sam Smith", "Boise")
        self.assertEqual(self.move(*args), pending)
        self.move("my neighbor Sam Jones", "Seattle")
        self.assertEqual(self.city("my neighbor Sam")["status"], "ambiguous")
        self.assertEqual(self.move("my neighbor Sam", "Denver", "2025-01-01")["status"], "pending")

    def test_new_contact_invisible_at_previous_revision_even_when_clock_stalls(self):
        with patch("memory_time.utc_now", return_value=datetime.fromisoformat("2026-01-01T00:00:00Z")):
            first = self.move("my cousin Mia Fox", "Paris")
            second = self.move("my friend Mia Li", "Boston")
            self.assertEqual(len(self.city("Mia", known_at=first["recorded_at"])["candidates"]), 1)
            self.assertEqual(len(self.city("Mia", known_at=second["recorded_at"])["candidates"]), 2)

    def test_concurrent_retries_create_one_revision(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.move("my friend Jordan Bell", "Lima"), range(6)))
        self.assertEqual(len({r["revision_id"] for r in results}), 1)
        self.assertEqual(sum(r["status"] == "saved" for r in results), 1)

    def test_bind_dated_user_sentence(self):
        self.move("my coworker Pat Diaz", "Seattle")
        moved = self.move("Pat (from work)", "Denver", "2024-02-01", "Pat from work")
        self.assertEqual(moved["name"], "Pat Diaz")
        self.assertEqual(self.city("Pat (from work)")["value"], "Denver")
        msg = "Remember that my friend Jordan Bell moved to Boise on 2024-07-01."
        args = dict(subject="my friend Jordan Bell", property_name="home.city", value="Boise",
                    evidence=msg.split("friend ")[1], valid_from="2024-07-01")
        self.assertEqual(fact_arguments(args, msg)["evidence"], msg)
        for field, wrong in (("subject", "Jordan Bird"), ("value", "Boston"), ("valid_from", "2020-01-02")):
            with self.assertRaises(ValueError):
                self.store.record_observation(**{**args, "evidence": msg, field: wrong})

    def test_scorer_rejects_lucky_answer_from_original_revision(self):
        state = {"rows": [dict(revision_id=1, subject=key(0), value="Seattle", valid_from="2023-01-01")],
                 "pending": []}
        events = [dict(phase="read", case=0, answer="Seattle", calls=[("query_facts", {}, state["rows"][0])])]
        metrics = assess(state, events)
        self.assertEqual(metrics["read_city"], [0])
        self.assertNotIn("read_grounded", metrics)

    def test_annotated_role_cannot_override_evidence_and_failed_save_is_visible(self):
        self.move("Jamie Reed (my coworker)", "London", quote="my coworker Jamie Reed")
        self.move("Jamie Wells (my cousin)", "Lima", quote="my cousin Jamie Wells")
        held = self.move("Jamie (my coworker)", "Denver", "2024-03-01", "Jamie")
        self.assertEqual(held["status"], "pending")
        self.assertEqual(self.store.pending_observations()["observations"][0]["subject"], "Jamie")
        self.assertEqual(self.city("Jamie Reed")["value"], "London")
        for calls in ([], [("record_observation", {}, {"error": "bad evidence"})]):
            self.assertIn("No save was confirmed", observation_receipt(calls, "Remember Jamie", "Saved!"))
        reply = observation_receipt([("record_observation", {}, held)], "Remember Jamie", "Saved!")
        self.assertIn("Jamie Reed, Jamie Wells", reply)
        self.assertNotIn("Saved!", reply)


class PersonToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_optional_tools_and_filtered_chat(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "chat.db"
        self.enterContext(patch("memory_db.embed", return_value=[[1, 0]]))
        store = MemoryStore(path)
        self.assertNotIn("lookup_person", {t.name for t in await build_server(store).list_tools()})
        only = build_server(store, people_only=True)
        self.assertEqual({t.name for t in await only.list_tools()}, {
            "record_observation", "lookup_person", "pending_observations", "resolve_observation"})
        readonly = build_server(store, people_only=True, read_only=True)
        self.assertEqual({t.name for t in await readonly.list_tools()}, {"lookup_person"})
        server = build_server(store, people=True)
        async with create_connected_server_and_client_session(server) as session:
            await memory_call(session, "record_observation", dict(subject="Mia Fox", value="Lima",
                              property_name="home.city", valid_from="2020-01-01",
                              evidence="Mia Fox moved to Lima on 2020-01-01."))
            tools = [t for t in await ollama_tools(session) if t["function"]["name"] == "lookup_person"]
            call = {"function": {"name": "record_fact", "arguments": {}}}
            responses = [{"message": {"role": "assistant", "tool_calls": [call]}},
                         {"message": {"role": "assistant", "content": "Unknown"}}]
            with patch("memory_chat.post_ollama", side_effect=responses):
                _, calls = await chat_turn(session, tools, [], "Where?", "test")
            self.assertIn("Unknown tool", calls[0][2]["error"])
        async with create_connected_server_and_client_session(build_server(store, people=True, read_only=True)) as session:
            tools = {t.name for t in (await session.list_tools()).tools}
            self.assertFalse(tools & {"record_observation", "resolve_observation", "pending_observations"})
            result = await memory_call(session, "lookup_person", dict(subject="Mia Fox", property_name="home.city"))
            self.assertEqual(result["value"], "Lima")
