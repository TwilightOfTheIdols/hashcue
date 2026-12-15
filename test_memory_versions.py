"""Universal API regression tests with disposable stores and offline embeddings."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from memory_chat import memory_call
from memory_db import MemoryStore
from offline_embeddings import distinct_vectors
from memory_map import read_database
from memory_server import build_server


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "versions.sqlite3"
        self.enterContext(patch("memory_db.embed", side_effect=distinct_vectors))
        self.store = MemoryStore(self.path)
        self.write = self.store.save_entry
        self.read = self.store.read_entry

    def test_revision_ranking_keeps_current_identity_and_invalidates_cached_search(self):
        mid = self.write("Office", "Bristol", valid_from="2020-03-01")["memory_id"]
        self.write("Cafe", "next door")
        def matching(body):
            # Fix query direction so a particular revision is the strongest hit.
            with patch("memory_db.embed", return_value=distinct_vectors(["Office\n" + body])):
                return self.store.recall(body, primary_only=True, permanent_ids=True)
        self.assertEqual(matching("Bristol")[0]["score"], 1)
        other = MemoryStore(self.path)
        other.save_entry("Office", "York", edit_id=mid, valid_from="2021-01-01")
        for query in ("Bristol", "York"):
            hits = matching(query)
            self.assertEqual([r["memory_id"] for r in hits].count(mid), 1)
            self.assertEqual((hits[0]["memory_id"], hits[0]["version"], hits[0]["score"]), (mid, 2, 1))
        self.assertEqual(self.read(mid)["body"], "York")

    def test_future_vector_only_ranks_when_effective(self):
        self.write("Depot", "past", valid_from="2020-01-01")
        self.write("Depot", "future", edit_id=1, valid_from="2099-01-01")
        with patch("memory_db.embed", return_value=distinct_vectors(["Depot\nfuture"])):
            def rank():
                return self.store.recall("future", primary_only=True, permanent_ids=True)[0]["score"]
            self.assertLess(rank(), 1)
            with patch("memory_versions.clock", return_value="2100-01-01T00:00:00.000000Z"):
                self.assertEqual(rank(), 1)

    def test_legacy_indexing_is_explicit_idempotent_and_skips_other_series(self):
        self.write("Office", "Rome", valid_from="2020-01-01")
        self.store.record_fact("private.city", "Bath", "2021-01-01", "Relocated")
        with closing(self.store.connect()) as db, db:
            db.execute("DROP TABLE revision_vectors")
        with patch("memory_db.embed", side_effect=distinct_vectors) as service:
            store = MemoryStore(self.path)
            service.assert_not_called()
            self.assertEqual(store.index_revisions(), 1)
            self.assertEqual(store.index_revisions(), 0)
            service.assert_called_once_with(["Office\nRome"])

    def test_forward_backward_and_late_correction(self):
        first = self.write("Home", "London", valid_from="2020-01-01")
        mid = first["memory_id"]
        future = self.write("Home", "Tokyo", edit_id=mid, valid_from="2099-01-01")
        late = self.write("Home", "Lyon", edit_id=mid, valid_from="2024-01-01")
        fixed = self.write("Home", "Paris", edit_id=mid, valid_from="2024-01-01",
                           corrects_id=late["revision_id"])
        now = self.read(mid, history=True)
        self.assertEqual([e["body"] for e in now["history"]], ["London", "Tokyo", "Lyon", "Paris"])
        self.assertEqual(now["history"][0]["valid_until"], fixed["valid_from"])
        self.assertEqual(now["history"][2]["corrected_by"], fixed["revision_id"])
        before = self.read(mid, known_at=late["recorded_at"], history=True)["history"]
        self.assertEqual([e["body"] for e in before], ["London", "Tokyo", "Lyon"])
        self.assertNotIn("corrected_by", before[2])
        self.assertEqual(now["body"], "Paris")
        self.assertEqual(now["revision_id"], fixed["revision_id"])
        self.assertEqual(self.read(mid, revision_id=now["previous_revision_id"])["body"], "London")
        self.assertEqual(self.read(mid, revision_id=now["next_revision_id"])["body"], "Tokyo")
        self.assertEqual(self.read(mid, valid_at="2099-01-01")["previous_revision_id"], fixed["revision_id"])
        self.assertEqual(self.read(mid, known_at=future["recorded_at"])["body"], "London")
        self.assertEqual(self.read(mid, known_at=late["recorded_at"])["body"], "Lyon")
        self.assertEqual(self.read(mid, revision_id=late["revision_id"])["body"], "Lyon")
        self.assertEqual(self.read(mid, known_at="2010-01-01", history=True), {"status":"unknown"})
        self.assertEqual(self.read(mid, revision_id=future["revision_id"], known_at=first["recorded_at"]),
                         {"status":"unknown"})

    def test_dated_edit_conflicts_point_to_effective_state(self):
        first = self.write("Home", "Bath", valid_from="2021-01-01")
        mid = first["memory_id"]
        current = self.write("Home", "Wells", edit_id=mid, valid_from="2024-01-01")
        guard = current["revision_id"]
        with self.assertRaisesRegex(ValueError, "No state at valid_from"):
            self.write("Home", "York", edit_id=mid, valid_from="2020-01-01", expected_revision_id=guard)
        with self.assertRaisesRegex(ValueError, "valid_at"):
            self.write("Home", "Hull", edit_id=mid, valid_from="2022-01-01", expected_revision_id=guard)
        self.assertEqual(self.read(mid)["versions"], 2)
        self.write("Home", "York", edit_id=mid, valid_from="2020-01-01")
        past = self.read(mid, valid_at="2022-01-01")
        self.write("Home", "Hull", edit_id=mid, valid_from="2022-01-01", expected_revision_id=past["revision_id"])
        self.assertEqual(self.read(mid, valid_at="2022-02-01")["body"], "Hull")
        self.assertEqual(self.read(mid)["revision_id"], guard)

    def test_positions_follow_recording_order_and_knowledge_cutoff(self):
        # Interleaved timelines give revision IDs different from their positions.
        self.write("City", "Rome", valid_from="2020-01-01")
        mid = self.write("Desk", "Elm", valid_from="2020-01-01")["memory_id"]
        future = self.write("Desk", "Oak", edit_id=mid, valid_from="2099-01-01")
        late = self.write("Desk", "Ash", edit_id=mid, valid_from="2023-01-01")
        self.write("Desk", "Fir", edit_id=mid, valid_from="2023-01-01", corrects_id=late["revision_id"])
        for options, expected in [
            ({}, (4, 4)),
            ({"known_at": future["recorded_at"]}, (1, 2)),
            ({"valid_at": "2099-01-01"}, (2, 4)),
            ({"revision_id": late["revision_id"]}, (3, 4)),
            ({"known_at": late["recorded_at"], "history": True}, (3, 3)),
        ]:
            state = self.read(mid, **options)
            self.assertEqual((state["version"], state["versions"]), expected)
        hits = self.store.recall("Desk", permanent_ids=True)
        hit = next(h for h in hits if h["memory_id"] == mid)
        self.assertEqual((hit["version"], hit["versions"]), (4, 4))

    def test_history_keeps_each_title_and_body_even_before_first_effective_date(self):
        mid = self.write("Desk", "Elm")["memory_id"]
        self.write("Office", "Oak", edit_id=mid)
        past = self.read(mid, valid_at="2001-01-01", history=True)
        self.assertEqual(past["status"], "unknown")
        self.assertNotIn("body", past)
        self.assertEqual([(e["title"], e["body"]) for e in past["history"]],
                         [("Desk", "Elm"), ("Office", "Oak")])

    def test_history_of_unversioned_note(self):
        with closing(self.store.connect()) as db, db:
            mid = db.execute("INSERT INTO memories(title,body) VALUES ('Desk','Elm')").lastrowid
        state = self.read(mid, history=True)
        self.assertEqual((state["version"], state["versions"]), (1, 1))
        entry, = state["history"]
        self.assertEqual((entry["revision_id"], entry["title"], entry["body"]), (mid, "Desk", "Elm"))

    def test_ordinary_note_scheduling_and_search(self):
        a = self.write("Route", "West")
        mid = a["memory_id"]
        future = self.write("Tomorrow", "North", edit_id=mid, valid_from="2099-01-01")
        b = self.write("Route", "East", edit_id=mid)
        self.assertEqual(self.read(mid)["body"], "East")
        self.assertEqual(self.read(mid, known_at=a["recorded_at"])["body"], "West")
        self.assertNotIn("next_revision_id", self.read(mid, known_at=a["recorded_at"]))
        self.assertEqual(self.read(mid)["next_revision_id"], future["revision_id"])
        self.assertEqual(self.read(mid, valid_at="2099-01-01")["body"], "North")
        self.assertEqual(self.read(mid, revision_id=b["revision_id"])["previous_revision_id"], a["revision_id"])
        self.assertEqual(self.read(future["revision_id"])["memory_id"], mid)
        self.assertEqual(self.read(mid, historical=True)["body"], "West")
        self.assertEqual(len(read_database(self.path)["nodes"]), 1)
        hits = self.store.recall("route", permanent_ids=True)
        self.assertEqual([(h["memory_id"], h["title"]) for h in hits], [(mid, "Route")])

    def test_future_does_not_replace_current_or_leak_title(self):
        mid = self.write("Current", "Here")["memory_id"]
        self.write("Scheduled", "There", edit_id=mid, valid_from="2099-01-01")
        self.assertEqual(self.read(mid)["title"], "Current")
        hit = self.store.recall("Where?", permanent_ids=True)[0]
        self.assertEqual((hit["version"], hit["versions"]), (1, 2))
        self.assertNotIn("versions", self.store.recall("Where?")[0])
        self.assertEqual(self.store.recall("Where?", permanent_ids=True)[0]["title"], "Current")
        self.assertEqual(read_database(self.path)["nodes"][0]["label"], "Current")
        self.assertEqual(self.write("Current", "Here")["memory_id"], mid)
        self.assertEqual(self.write("Scheduled", "There")["status"], "needs_review")
        self.assertEqual(len(read_database(self.path)["nodes"]), 1)

    def test_atomic_version_guard(self):
        a = self.write("Schedule","One")
        mid = a["memory_id"]
        def race(body):
            try:
                self.write("Schedule", body, edit_id=mid, expected_revision_id=a["revision_id"])
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(race, ("Two","Three"))), 1)
        self.assertEqual(len(self.read(mid, history=True)["history"]), 2)

    def test_live_and_pinned_targets(self):
        home = self.write("Old home", "A")
        mid = home["memory_id"]
        event = self.write("Birthday", "Venue", references=mid, references_revision=home["revision_id"])
        live = self.write("Post", "Deliver here", references=mid)
        self.write("New home", "B", edit_id=mid)
        pinned = self.read(event["memory_id"])["links"][0]
        self.assertEqual(self.read(event["memory_id"], known_at=event["recorded_at"])["links"], [pinned])
        self.assertTrue(pinned["pinned"])
        self.assertEqual(pinned["title"], "Old home")
        self.assertEqual(self.read(mid, revision_id=pinned["revision_id"])["body"], "A")
        self.assertEqual(self.read(live["memory_id"])["links"][0]["title"], "New home")
        self.assertEqual(self.read(live["memory_id"], known_at=live["recorded_at"])["links"][0]["title"], "Old home")
        self.assertEqual(len(self.read(mid)["links"]), 1)
        with self.assertRaises(ValueError):
            self.write("Invalid", "Rollback", references=mid, references_revision=event["revision_id"])
        self.assertEqual(len(read_database(self.path)["nodes"]), 3)

    def test_retry_cannot_backdate_or_attach_a_stale_link(self):
        a = self.write("Report", "First")
        b = self.write("Source", "Published")
        mid = a["memory_id"]
        edit = self.write("Report", "Second", edit_id=mid)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.write("Report", "Second", edit_id=mid, references=b["memory_id"],
                       expected_revision_id=a["revision_id"])
        self.assertFalse(self.read(mid)["links"])
        self.write("Report", "Second", edit_id=mid, references=b["memory_id"])
        self.assertTrue(self.read(mid)["links"])
        self.assertFalse(self.read(mid, known_at=edit["recorded_at"])["links"])

    def test_state_only_reference_and_exclusive_end(self):
        other = self.write("Landlord", "Sam", valid_from="2019-01-01")
        a = self.write("Lease", "First", valid_from="2020-01-01", references=other["memory_id"],
                       state_only=True, link_until="2021-01-01")
        mid = a["memory_id"]
        self.write("Lease", "Second", valid_from="2022-01-01", edit_id=mid)
        self.assertFalse(self.read(mid)["links"])
        self.assertFalse(self.read(mid, valid_at="2021-01-01")["links"])
        self.assertTrue(self.read(mid, valid_at="2020-02-01")["links"][0]["state_only"])
        self.assertTrue(self.read(mid, revision_id=a["revision_id"])["links"])
        self.assertFalse(self.read(other["memory_id"])["links"])

    def test_reverse_state_only_link_follows_effective_source(self):
        target = self.write("Desk", "A")["memory_id"]
        src = self.write("Assignment", "First", references=target, state_only=True)
        self.assertEqual(self.read(target)["links"][0]["memory_id"], src["memory_id"])
        self.write("Assignment", "Second", edit_id=src["memory_id"])
        self.assertFalse(self.read(target)["links"])
        self.assertTrue(self.read(target, known_at=src["recorded_at"])["links"])

    def test_legacy_migration_reopens_without_embeddings(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP VIEW entry_versions")
            db.execute("DROP TABLE note_versions")
            db.execute("DROP TABLE state_links")
            db.execute("ALTER TABLE memory_links DROP COLUMN valid_from")
            db.executescript("""
                INSERT INTO memories(id,title,body) VALUES(10,'Train','Birch'),(20,'Train','Alder'),(30,'Train','Oak');
                INSERT INTO memory_links(source_memory_id,target_memory_id,relation,evidence)
                    VALUES(20,10,'supersedes','Fix'),(30,20,'supersedes','Fix again');
            """)
        with patch("memory_db.embed", side_effect=AssertionError):
            MemoryStore(self.path)
            store = MemoryStore(self.path)
            for rid,body in ((10,"Birch"),(20,"Alder"),(30,"Oak")):
                self.assertEqual(store.read_entry(rid)["memory_id"], 10)
                self.assertEqual(store.read_entry(rid, historical=True)["body"], body)
            self.assertEqual(len(store.read_entry(10, history=True)["history"]), 3)


class AgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_round_trip_and_revision_scope(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "client.sqlite3"
        self.enterContext(patch("memory_db.embed", return_value=[[1,0]]))
        async with create_connected_server_and_client_session(build_server(MemoryStore(path), universal=True)) as client:
            one = await memory_call(client, "remember", dict(title="Interview", content="Elm"))
            mid = one["memory_id"]
            two = await memory_call(client, "remember", dict(title="Interview", content="Ash", edit_id=mid))
            self.assertEqual(two["memory_id"], mid)
            self.assertNotEqual(one["revision_id"], two["revision_id"])
            query = await memory_call(client,"recall",dict(query="Interview"))
            self.assertEqual(query["matches"], [dict(memory_id=mid, title="Interview", version=2, versions=2)])
            now = await memory_call(client,"read",dict(memory_id=mid))
            self.assertEqual((now["version"], now["versions"]), (2, 2))
            self.assertNotIn("history", now)
            both = await memory_call(client, "read", dict(memory_id=mid, history=True))
            self.assertEqual([e["body"] for e in both.pop("history")], ["Elm", "Ash"])
            self.assertEqual(both, now)
            past = await memory_call(client,"read",dict(memory_id=mid,revision_id=now["previous_revision_id"]))
            self.assertEqual(past["body"],"Elm")
            self.assertEqual((past["version"], past["versions"]), (1, 2))
            self.assertEqual(past["next_revision_id"],two["revision_id"])
