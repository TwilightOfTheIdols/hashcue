"""Offline regression coverage for edits, retrieval, and the benchmark."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmark_evidence import evidence_trace
from memory_chat import chat_tool_result
from memory_db import MemoryStore
from memory_safety import screen_candidates, validate_anchors
from memory_server import build_server


class StoreTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("memory_db.embed", side_effect=lambda texts: [[1, 0] for _ in texts]))
        self.store = MemoryStore(Path(root) / "test.sqlite3")

    def anchored(self, *values):
        anchors = validate_anchors(values)
        matches = self.store.recall("dispatch", primary_only=True, limit=10, anchors=anchors)
        return screen_candidates(self.store, matches, anchors)["matches"]

    def test_identifier_boundaries(self):
        self.store.remember("Tickets", body="RC-17.3, RC-17-A, OLD-RC-17, RC-170, RC-33.")
        self.assertFalse(self.anchored("RC-17"))
        self.assertTrue(self.anchored("rc-17.3", "RC-33"))

    def test_id_beyond_semantic_cutoff_and_cache_refresh(self):
        for i in range(11):
            self.store.remember(f"Other {i}", body="Seattle", save_if_similar=True)
        self.assertFalse(self.anchored("RC-17"))
        writer = MemoryStore(self.store.path)
        saved = writer.remember("Dispatch", {"City": "Boston", "Ticket": "RC-17."},
                                description="Shipping", save_if_similar=True)
        self.assertEqual(self.anchored("RC-17", "Boston")[0]["memory_id"], saved["memory_id"])
        self.assertFalse(self.anchored("RC-17", "Seattle"))
        writer.correct((saved["memory_id"], None), "Dispatch", {"Ticket": "RC-18"}, "Reissued")
        self.assertFalse(self.anchored("RC-17"))
        self.assertTrue(self.anchored("RC-18"))

    def test_summary_is_not_copied_to_new_body(self):
        old = self.store.remember("Job", body="RC-17", description="Ticket RC-17")["memory_id"]
        edit = self.store.correct((old, None), "Job", None, "Reissued", body="RC-18")
        self.assertNotIn("description", edit)
        self.assertFalse(self.anchored("RC-17"))
        self.assertTrue(self.anchored("RC-18"))
        self.assertEqual(self.store.read(old, historical=True)["description"], "Ticket RC-17")

    def test_sibling_collision_after_repeated_edits(self):
        trip = self.store.remember("Trip", {"Hotel": "Inn", "Flight": "Gate 7"})
        current = (trip["memory_id"], trip["sections"][0]["section_id"])
        first = self.store.correct(current, "Hotel edit", {"Lodging": "Suites"}, "Moved")
        with self.assertRaisesRegex(ValueError, "unique"):
            self.store.correct((first["memory_id"], first["section_id"]), "Update",
                               {" FLIGHT ": "Gate 4"}, "Rename")
        renamed = self.store.correct((trip["memory_id"], None), "New trip", None, "Title edit")
        self.assertEqual([s["body"] for s in renamed["sections"]], ["Suites", "Gate 7"])

    def test_legacy_label_collision_cannot_drop_a_section(self):
        trip = self.store.remember("Trip", {"Hotel": "Inn", "Flight": "Gate 7"})
        with closing(self.store.connect()) as db, db:
            # Simulate a pre-fix section edit with the same label as a sibling.
            db.execute("INSERT INTO memories(title) VALUES ('Edit')")
            db.execute("INSERT INTO sections(memory_id, label, body) VALUES (2, 'Flight', 'Gate 4')")
            db.execute("""INSERT INTO memory_links(source_memory_id, source_section_id,
                       target_memory_id, target_section_id, relation, evidence)
                       VALUES (2, 3, 1, 1, 'supersedes', 'Old edit')""")
        with self.assertRaisesRegex(ValueError, "Duplicate section labels"):
            self.store.correct((trip["memory_id"], None), "Trip edited", None, "Title edit")
        self.assertEqual([s["body"] for s in self.store.read(1)["sections"]], ["Gate 4", "Gate 7"])

    def test_section_alias_and_links_after_whole_edit_and_restart(self):
        trip = self.store.remember("Trip", {"Pickup": "4 pm"})
        plan = self.store.remember("Plan", body="Transport", save_if_similar=True)
        ref = (trip["memory_id"], trip["sections"][0]["section_id"])
        edit = self.store.correct(ref, "Pickup edit", {"Pickup": "5 pm"}, "Moved")
        version = (edit["memory_id"], edit["section_id"])
        self.store.add_cue(*version, "blue van", "Nickname")
        self.store.link(version, "part_of", (plan["memory_id"], None), "Plan includes pickup")
        self.store.correct(version, "Pickup again", {"Pickup": "5:30 pm"}, "Delayed")
        self.assertEqual(self.store.read(version[0])["sections"][0]["body"], "5:30 pm")
        final = self.store.correct((trip["memory_id"], None), "Trip", {"Pickup": "6 pm"}, "Final")
        store = MemoryStore(self.store.path)
        hit = store.recall("blue van", primary_only=True)[0]
        self.assertTrue(hit["exact_nickname"])
        self.assertEqual(hit["memory_id"], final["memory_id"])
        self.assertEqual(store.read(*version)["sections"][0]["body"], "6 pm")
        self.assertEqual(store.read(*version, historical=True)["text"], "5 pm")
        self.assertEqual(store.read(version[0])["memory_id"], final["memory_id"])
        self.assertTrue(any(edge["relation"] == "part_of" for edge in store.links(final["memory_id"])["links"]))
        with self.assertRaisesRegex(ValueError, "cycle"):
            store.link((plan["memory_id"], None), "part_of", version, "Reverse")

    def test_transitive_cycle_after_whole_correction(self):
        for name in ("Day", "Trip", "Year"):
            self.store.remember(name, body=name, save_if_similar=True)
        self.store.link((1, None), "part_of", (2, None), "Trip day")
        self.store.link((2, None), "part_of", (3, None), "Trip year")
        day = self.store.correct((1, None), "Day", None, "Moved", body="Tuesday")
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.store.link((3, None), "part_of", (day["memory_id"], None), "Reverse")

    def test_whole_edit_cannot_collapse_containment_into_a_loop(self):
        trip = self.store.remember("Trip", {"Booking": "Flight", "Plan": "Travel"})
        first, second = [s["section_id"] for s in trip["sections"]]
        self.store.link((1, first), "part_of", (1, second), "Flight in travel plan")
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.store.correct((1, None), "New Trip", None, "Title edit")
        self.assertEqual(self.store.read(1)["title"], "Trip")

    def test_two_writers_and_incremental_duplicate_index(self):
        other = MemoryStore(self.store.path)
        self.store.remember("Earlier", body="Old")
        self.store.remember("Earlier", body="Old")  # warm the first cache
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda db: db.remember("New", body="Fact", save_if_similar=True),
                                    [self.store, other]))
        self.assertCountEqual([r["status"] for r in results], ["saved", "already_saved"])
        self.assertEqual(results[0]["memory_id"], results[1]["memory_id"])
        other.remember("  Cross   writer ", body="Shared", save_if_similar=True)
        self.assertEqual(self.store.remember("CROSS WRITER", body="Shared")["status"], "already_saved")
        review = self.store.remember("Another", body="Fact")
        self.assertEqual([r["memory_id"] for r in review["similar_memories"]], [1, 2, 3])

    def test_duplicate_threshold_and_ranking_after_cache_growth(self):
        # Many identical embeddings should keep insertion order on ties.
        for i in range(65):
            self.store.remember(f"Background {i}", body="Background", save_if_similar=True)
        with patch("memory_db.embed", return_value=[[0, 1]]):
            last = self.store.remember("Distinct", body="Different vector")
            self.assertEqual(last["status"], "saved")
            similar = self.store.remember("Near", body="Review")
        self.assertEqual(similar["status"], "possible_duplicate")
        self.assertEqual([r["memory_id"] for r in similar["similar_memories"]], [last["memory_id"], 1, 2])
        self.assertEqual([r["score"] for r in similar["similar_memories"]], [1, 0, 0])


class BenchmarkTests(unittest.IsolatedAsyncioTestCase):
    async def test_ambiguous_nickname_prompts_reads_without_changing_raw_trace(self):
        hit = {"memory_id": 1, "section_id": 2, "text": "W-112", "exact_nickname": True}
        raw = {"matches": [hit, {**hit, "memory_id": 3, "section_id": 4, "text": "W-278"}]}
        shown = chat_tool_result("recall", raw)
        self.assertTrue(all("text" not in row for row in shown["matches"]))
        self.assertEqual([row["section_id"] for row in shown["matches"]], [2, 4])
        self.assertEqual(raw["matches"][0]["text"], "W-112")
        single = {"matches": [hit]}
        self.assertIs(chat_tool_result("recall", single), single)
        self.assertEqual(chat_tool_result("recall", {"error": "failed"}).get("error"), "failed")

    async def test_default_recall_contract(self):
        tools = await build_server(None, read_only=True).list_tools()
        schema = next(t.inputSchema for t in tools if t.name == "recall")
        self.assertEqual(set(schema["properties"]), {"query", "facets", "required_anchors"})
        self.assertEqual(schema["required"], ["query"])

    async def test_evidence_distinguishes_candidates_reads_and_history(self):
        trace = evidence_trace([
            ("recall", {}, {"matches": [{"memory_id": 1}], "related": [{"memory_id": 2}]}),
            ("read_memory", {}, {"error": "missing"}),
            ("read_memory", {}, {"memory_id": 2}),
            ("read_memory", {"historical": True}, {"memory_id": 3}),
        ])
        self.assertEqual(trace, {"recalled": True, "candidates": [1, 2], "read_ids": [2], "historical_ids": [3]})
        self.assertFalse(evidence_trace([("recall", {}, {"error": "failed"})])["recalled"])
