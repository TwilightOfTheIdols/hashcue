"""Memory lifecycle and real MCP calls using deterministic, offline embeddings."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

import memory_db
from offline_embeddings import distinct_vectors
from memory_chat import chat_turn, entry_receipt, memory_call, ollama_tools
from memory_map import read_database
from memory_server import build_server


class Entries(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "test.sqlite3"
        self.embed = self.enterContext(patch("memory_db.embed", side_effect=distinct_vectors))
        self.store = memory_db.MemoryStore(self.path)
        self.save = self.store.save_entry

    def test_any_memory_can_be_a_parent_and_an_item(self):
        root = self.save("Zine", "July")["memory_id"]
        editor = self.save("Jules", "Editor", part_of=root)["memory_id"]
        item = self.save("Proof", "Friday", part_of=editor, references=root)["memory_id"]
        args = dict(edit_id=item, part_of=editor, expected_revision_id=item)
        updated = self.save("Proof", "Saturday", **args)
        current = updated["memory_id"]
        self.assertEqual(item, current)
        self.assertNotEqual(updated["revision_id"], current)
        self.assertEqual(self.save("Proof", "Saturday", **args)["status"], "already_saved")
        self.assertEqual(self.save("Proof", "Saturday", edit_id=current)["status"], "already_saved")
        with self.assertRaises(ValueError):
            self.save("Proof", "Sunday", **args)
        store = memory_db.MemoryStore(self.path)
        self.assertEqual(store.read(item)["body"], "Saturday")
        self.assertEqual(store.read(item, historical=True)["body"], "Friday")
        links = store.links(current)["links"]
        self.assertCountEqual([(e["relation"], e["neighbor"]["memory_id"]) for e in links],
                              [("part_of", editor), ("references", root), ("supersedes", item)])
        self.assertEqual(self.save("Proof", "Sunday")["status"], "needs_review")
        with self.assertRaises(ValueError):
            self.save("Zine", "August", edit_id=root, part_of=current)
        self.assertEqual(store.read(root)["body"], "July")
        self.assertEqual(len(read_database(self.path)["nodes"]), 3)

    def test_parallel_save_and_invalid_link_rollback(self):
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.save("Jules", "Editor"), range(6)))
        self.assertEqual(len({r["memory_id"] for r in results}), 1)
        with self.assertRaises(ValueError):
            self.save("Draft", "Review", part_of=results[0]["memory_id"], references=999)
        self.assertEqual(len(read_database(self.path)["nodes"]), 1)

    def test_live_parent_stays_visible_after_many_corrections(self):
        parent = self.save("Project", "Archive")["memory_id"]
        first = current = self.save("Schedule", "Room 0", part_of=parent)["memory_id"]
        revision = first
        for i in range(1, 101):
            previous = revision
            change = self.save("Schedule", f"Room {i}", edit_id=current)
            self.assertEqual(change["memory_id"], first)
            revision = change["revision_id"]
        db = memory_db.MemoryStore(self.path)
        self.assertEqual(db.read(first)["body"], "Room 100")
        self.assertEqual(db.read(first, historical=True)["body"], "Room 0")
        links = db.links(current, limit=2)
        self.assertEqual(links["original_id"], first)
        self.assertEqual(db.links(current, limit=1)["original_id"], first)
        self.assertFalse(links["truncated"])
        self.assertCountEqual([e["neighbor"]["memory_id"] for e in links["links"]], [previous, parent])
        self.assertEqual(db.links(parent)["links"][0]["neighbor"]["memory_id"], revision)
        self.assertEqual(db.read_entry(parent)["links"][0]["memory_id"], first)
        self.assertEqual(db.read_entry(current)["previous_revision_id"], previous)
        self.assertEqual(db.read(previous, historical=True)["body"], "Room 99")

    def test_pending_requires_explicit_confirmation_and_never_leaks(self):
        args = ("Draft", "Studio AB-101")
        mid = self.save(*args, pending=True)["memory_id"]
        self.assertEqual(self.save(*args, pending=True)["memory_id"], mid)
        self.assertEqual(self.save(*args)["status"], "needs_review")
        self.assertEqual(self.store.recall("Studio"), [])
        project = self.save("Parent", "A project")["memory_id"]
        with closing(self.store.connect()) as db:
            self.assertFalse(self.store._identifier_candidates(db, ["ab-101"]))
        for fn in (lambda: self.store.read(mid), lambda: self.store.read(mid, historical=True),
                   lambda: self.store.links(mid), lambda: self.store.add_cue(mid, None, "test", "source"),
                   lambda: self.store.link((mid, None), "references", (project, None), "source"),
                   lambda: self.store.correct((mid, None), "Draft", None, "source", body="Oops"),
                   lambda: self.save("Draft", "Changed", edit_id=mid),
                   lambda: self.save(*args, edit_id=mid, part_of=999),
                   lambda: self.save("Other", "test", references=mid)):
            with self.assertRaises(ValueError):
                fn()
        self.assertEqual(self.store.pending_entries()["pending"][0]["memory_id"], mid)
        self.assertEqual(self.save(*args, edit_id=mid, part_of=project)["status"], "confirmed")
        self.assertEqual(self.store.pending_entries()["pending"], [])
        self.assertEqual(self.store.read(mid)["body"], args[1])
        with closing(self.store.connect()) as db:
            self.assertTrue(self.store._identifier_candidates(db, ["ab-101"]))
        self.assertEqual(len(read_database(self.path)["nodes"]), 2)

    def test_optional_dates_and_bitemporal_correction(self):
        first = self.save("Base", "Oslo", valid_from="2022-04-01")
        mid = first["memory_id"]
        known = self.store.read(mid)["recorded_at"]
        self.save("Base", "Lima", edit_id=mid, valid_from="2022-05-01")
        self.save("Base", "Bern", edit_id=mid, valid_from="2022-04-01", corrects_id=first["revision_id"])
        self.assertEqual(self.store.read(mid, valid_at="2022-04-15", known_at=known)["body"], "Oslo")
        self.assertEqual(self.store.read(mid, valid_at="2022-04-15")["body"], "Bern")
        self.assertEqual(self.store.read(mid)["body"], "Lima")
        self.assertEqual(read_database(self.path)["nodes"][0]["kind"], "memory")
        with self.assertRaises(ValueError):
            self.store.record_fact(f"@memory/{mid}", "X", "2021-01-01", "X")

    def test_pending_cannot_shadow_confirmed_entry(self):
        mid = self.save("Delivery", "Monday")["memory_id"]
        held = self.save("Delivery", "Tuesday", pending=True)["memory_id"]
        with self.assertRaises(ValueError):
            self.save("Delivery", "Tuesday", edit_id=held)
        self.assertEqual(self.store.read(mid)["body"], "Monday")
        self.assertEqual(self.store.pending_entries()["pending"][0]["memory_id"], held)

    def test_mistaken_revision_id_cannot_update_an_unrelated_timeline(self):
        mid = self.save("Ticket", "Friday")["memory_id"]
        other = self.save("Base", "Oslo", valid_from="2022-01-01")
        self.assertEqual(mid, other["revision_id"])
        with self.assertRaisesRegex(ValueError, "retry with edit_id"):
            self.save("Ticket", "Saturday", corrects_id=mid)
        self.assertEqual(self.store.read(other["memory_id"])["body"], "Oslo")
        self.assertEqual(self.store.read(mid)["body"], "Friday")
        self.assertEqual(self.save("Ticket", "Saturday", edit_id=mid)["status"], "corrected")

    def test_legacy_resolver_has_single_map_node_and_closes_held_entry(self):
        move = self.store.record_observation
        move("Alex Reed", "home.city", "Paris", "2024-01-01", "Alex Reed moved to Paris on 2024-01-01.")
        move("Alex Wong", "home.city", "Lima", "2024-01-01", "Alex Wong moved to Lima on 2024-01-01.")
        report = move("Alex", "home.city", "Rome", "2024-03-01", "Alex moved to Rome on 2024-03-01.")
        held = self.store.pending_entries()["pending"][0]["memory_id"]
        nodes = read_database(self.path)["nodes"]
        self.assertEqual(len({n["memory_id"] for n in nodes}), 5)
        self.assertEqual(len(nodes), 5)
        self.store.resolve_observation(report["observation_id"], "Alex Reed", "I meant Alex Reed.")
        self.assertFalse(self.store.pending_entries()["pending"])
        self.assertEqual(len(read_database(self.path)["nodes"]), 4)
        with self.assertRaises(ValueError):
            self.store.read(held)
        self.assertEqual(self.store.lookup_person("Alex Reed", "home.city")["value"], "Rome")

    def test_legacy_backfill_is_offline_idempotent_and_preserves_ids(self):
        path = self.path.with_name("old.db")
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(memory_db.SCHEMA + memory_db.graph.SCHEMA + memory_db.temporal.SCHEMA
                             + memory_db.people.SCHEMA)
            db.execute("INSERT INTO memories(id,title) VALUES(33,'Alex Reed home city')")
            db.execute("INSERT INTO fact_series VALUES(33,'@person/4/home.city')")
            db.execute("INSERT INTO people VALUES(4,'Alex Reed','alex','alex reed','friend','2020-01-01')")
            db.execute("""INSERT INTO pending_mentions VALUES
                       (8,'Alex','home.city','Rome','2021-01-01','Alex moved to Rome','[]','2021-01-01',NULL,NULL)""")
        memory_db.MemoryStore(path)
        store = memory_db.MemoryStore(path)
        self.embed.assert_not_called()
        with closing(store.connect()) as db:
            anchor = db.execute("SELECT memory_id FROM people WHERE id=4").fetchone()[0]
            self.assertEqual(db.execute("SELECT count(*) FROM memories").fetchone()[0], 3)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(store.links(anchor)["links"][0]["neighbor"]["memory_id"], 33)
        pending = store.pending_entries()["pending"][0]
        with self.assertRaises(ValueError):
            store.save_entry("Alex", pending["content"], edit_id=pending["memory_id"])
        self.assertEqual(len(read_database(path)["nodes"]), 3)


class UniversalClient(unittest.IsolatedAsyncioTestCase):
    async def test_exact_journal_date_and_first_version(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "journal.db"
        self.enterContext(patch("memory_db.embed", side_effect=distinct_vectors))
        store = memory_db.MemoryStore(path)
        for i in range(1, 15):
            store.save_entry(f"Trip · 2025-05-{i:02d}", "Train notes")
        start = store.save_entry("Studio", "Birch")["memory_id"]
        mid = store.save_entry("Studio", "Alder", edit_id=start)["memory_id"]
        now = store.save_entry("Studio", "Cedar", edit_id=mid)["memory_id"]
        server = build_server(store, read_only=True, universal=True)
        async with create_connected_server_and_client_session(server) as client:
            hits = await memory_call(client, "recall", {"query": "Trip on 2025-05-13?"})
            self.assertEqual(hits["matches"][0]["title"], "Trip · 2025-05-13")
            # Dates are a preference. Dated subjects might not mention the literal day.
            self.assertTrue((await memory_call(client, "recall", {"query": "home on 2025-11-25?"}))["matches"])
            record = await memory_call(client, "read", {"memory_id": now})
            self.assertEqual(record["original_id"], start)
            original = await memory_call(client, "read", {"memory_id": record["original_id"], "historical": True})
            self.assertEqual(original["body"], "Birch")

    def test_successful_retry_receipt_keeps_unrelated_errors(self):
        args = {"title": "Trip", "content": "Friday"}
        calls = [("remember", {**args, "corrects_id": 2}, {"error": "Use edit_id"}),
                 ("remember", {**args, "edit_id": 2}, {"status": "corrected", "title": "Trip", "memory_id": 3}),
                 ("remember", {"title": "Other"}, {"error": "Missing content"})]
        receipt = entry_receipt(calls, True, "")
        self.assertNotIn("Use edit_id", receipt)
        self.assertIn("corrected", receipt)
        self.assertIn("Missing content", receipt)

    async def test_explicit_pending_request_and_repeated_search(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "client.db"
        self.enterContext(patch("memory_db.embed", return_value=[[1, 0]]))
        store = memory_db.MemoryStore(path)
        server = build_server(store, universal=True)

        def call(name, **args):
            return {"message": {"role": "assistant",
                                "tool_calls": [{"function": {"name": name, "arguments": args}}]}}

        async with create_connected_server_and_client_session(server) as client:
            tools = await ollama_tools(client)
            # The model omitted the flag and falsely claimed confirmation.
            responses = [call("remember", title="Trade", content="Tentative"),
                         {"message": {"role": "assistant", "content": "Confirmed!"}}]
            with patch("memory_chat.post_ollama", side_effect=responses):
                answer, calls = await chat_turn(client, tools, [], "Save this as pending. Trade is tentative.", "fake")
            self.assertTrue(calls[0][1]["pending"])
            self.assertIn("pending", answer)
            self.assertFalse(store.recall("Trade"))
            ident = store.save_entry("Code", "AB-104")["memory_id"]
            responses = [call("recall", query="AB-104"), call("recall", query="AB-104"),
                         call("read", memory_id=ident), {"message": {"role": "assistant", "content": "Code"}}]
            with patch("memory_chat.post_ollama", side_effect=responses) as post:
                _, calls = await chat_turn(client, tools, [], "What is AB-104?", "fake")
            self.assertEqual(calls[0][2]["matches"][0]["memory_id"], ident)
            self.assertEqual([t["function"]["name"] for t in post.call_args_list[2].args[1]["tools"]], ["read"])

    async def test_mcp_chat_receipts_and_read_only_reopen(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "test.db"
        self.enterContext(patch("memory_db.embed", return_value=[[1, 0]]))
        server = build_server(memory_db.MemoryStore(path), universal=True)
        async with create_connected_server_and_client_session(server) as client:
            tools = await ollama_tools(client)
            self.assertEqual({t["function"]["name"] for t in tools}, {"recall", "read", "remember"})
            response = {"message": {"role": "assistant", "content": "Saved!"}}
            with patch("memory_chat.post_ollama", return_value=response):
                answer, _ = await chat_turn(client, tools, [], "Remember the key", "fake")
                self.assertIn("No save", answer)
            saved = await memory_call(client, "remember", {"title": "Key", "content": "AB-101"})
            await memory_call(client, "remember", {"title": "Other", "content": "AB-102", "pending": True})
        server = build_server(memory_db.MemoryStore(path), read_only=True, universal=True)
        async with create_connected_server_and_client_session(server) as client:
            self.assertEqual({t["function"]["name"] for t in await ollama_tools(client)}, {"recall", "read"})
            matches = await memory_call(client, "recall", {"query": "AB-101"})
            self.assertEqual(matches["matches"][0]["memory_id"], saved["memory_id"])
            self.assertFalse((await memory_call(client, "recall", {"query": "AB-102"}))["matches"])
            self.assertEqual((await memory_call(client, "read", {"memory_id": saved["memory_id"]}))["body"], "AB-101")
