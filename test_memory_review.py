"""Universal write review using controlled vector collisions and actual MCP calls."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from memory_db import MemoryStore
from memory_server import build_server
from memory_chat import entry_receipt, memory_call


def vectors(texts):
    # All ordinary examples point in one direction. Unrelated examples
    # exercise ID and timeline evidence with zero cosine similarity.
    return [[0, 1] if t.startswith("Other") else [1, 0] for t in texts]


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "review.db"
        self.embed = self.enterContext(patch("memory_db.embed", side_effect=vectors))
        self.store = MemoryStore(self.path)
        self.save = self.store.save_entry

    def count(self):
        with closing(self.store.connect()) as db:
            return tuple(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                         for table in ("memories", "note_versions", "cues", "memory_links", "state_links"))

    def test_paraphrase_returns_current_preview_no_write_and_no_extra_embedding(self):
        old = self.save("Kayak", "Locker LK-381")
        mid = old["memory_id"]
        new = self.save("Lark kayak", "Bay 2 " + "x"*300, edit_id=mid)
        before = self.count()
        self.embed.reset_mock()
        r = self.save("Boat", "My boat is in bay two")
        self.assertEqual(r["status"], "needs_review")
        self.assertNotIn("memory_id", r)
        self.assertEqual(len(r["candidates"]), 1)
        hit = r["candidates"][0]
        self.assertEqual((hit["memory_id"], hit["revision_id"]), (mid,new["revision_id"]))
        self.assertLessEqual(len(hit["excerpt"]), 161)
        self.assertNotIn("LK-381", str(r))
        self.assertEqual(self.count(), before)
        self.embed.assert_called_once_with(["Boat\nMy boat is in bay two"])

    def test_distinct_retry_binds_payload_links_and_current_revision(self):
        first = self.save("June", "Piano")
        mid = first["memory_id"]
        proposal = dict(title="Jude", content="Piano", references=mid)
        review = self.save(**proposal)
        token = review["separate_token"]
        for change in (dict(content="Music"), dict(references=None), dict(valid_from="2024-01-01")):
            other = self.save(**(proposal | change), separate_token=token)
            self.assertEqual(other["status"], "needs_review")
            self.assertNotEqual(token, other["separate_token"])
        newer = MemoryStore(self.path).save_entry("June", "Piano at 2", edit_id=mid)
        again = self.save(**proposal, separate_token=token)
        self.assertEqual(again["status"], "needs_review")
        self.assertEqual(again["candidates"][0]["revision_id"], newer["revision_id"])
        self.assertNotEqual(again["separate_token"], token)
        self.assertEqual(self.count(), (2,2,2,1,0))
        saved = self.save(**proposal, separate_token=again["separate_token"])
        self.assertEqual(saved["status"], "saved")
        self.assertNotEqual(saved["memory_id"], mid)
        self.assertEqual(self.save(**proposal, separate_token=again["separate_token"])["status"], "already_saved")
        self.assertEqual(self.store.read_entry(saved["memory_id"])["links"][0]["memory_id"], mid)
        self.assertEqual(self.count(), (3,3,3,2,0))
        for opts in (dict(pending=True),dict(edit_id=mid)):
            with self.assertRaises(ValueError):
                self.save("June", "Lesson", separate_token=token, **opts)

    def test_timeline_child_and_change_keep_one_subject(self):
        first = self.save("Other home", "Durham", valid_from="2025-01-01")
        mid = first["memory_id"]
        r = self.save("Other home · 2025-03-17", "York", part_of=mid, valid_from="2025-03-17")
        self.assertEqual(r["status"], "needs_review")
        match = r["candidates"][0]
        self.assertTrue(match["timeline"])
        self.assertEqual((match["memory_id"], match["excerpt"]), (mid,"Durham"))
        self.save(match["title"], "York", edit_id=mid, valid_from="2025-03-17",
                  expected_revision_id=match["revision_id"])
        self.assertEqual(self.store.read_entry(mid, valid_at="2025-03-01")["body"], "Durham")
        self.assertEqual(self.store.read_entry(mid)["body"], "York")
        self.assertEqual(self.count(), (1,0,1,0,0))

    def test_code_overrides_low_similarity_and_shared_date_alone_does_not(self):
        old = self.save("Parcel", "Reference AX-991 shipped 2025-02-01.")
        review = self.save("Other delivery", "The code is ax-991.")
        self.assertEqual(review["candidates"][0]["reason"], "shared code")
        self.assertEqual(review["candidates"][0]["memory_id"], old["memory_id"])
        self.assertEqual(self.save("Other delivery", "Shipped 2025-02-01.")["status"], "saved")

    def test_independent_dates_and_repeated_dispatch(self):
        a = self.save("Log · 2025-02-01", "Dispatch JR-119")
        b = self.save("Log · 2025-02-02", "Dispatch JR-120")
        self.assertEqual(b["status"], "saved")
        r = self.save("Log · 2025-02-03", "Dispatch JR-119")
        self.assertEqual([c["memory_id"] for c in r["candidates"]], [a["memory_id"]])

    def test_distinct_from_excludes_only_the_named_identity(self):
        root = self.save("Garden", "Pruning")["memory_id"]
        self.save("Garden log", "Pruning and watering", edit_id=root)
        opts = dict(part_of=root, distinct_from=root)
        first = self.save("Monday", "Pruned", **opts)
        self.assertEqual(first["status"], "saved")
        self.assertEqual(self.save("Monday", "Pruned", **opts)["status"], "already_saved")
        before = self.count()
        review = self.save("Thursday", "Pruned", **opts)
        self.assertEqual([c["memory_id"] for c in review["candidates"]], [first["memory_id"]])
        token = review["separate_token"]
        changed = self.save("Thursday", "Pruned", part_of=root, separate_token=token)
        self.assertEqual(changed["status"], "needs_review")
        self.assertEqual(self.count(), before)
        self.assertEqual(self.save("Thursday", "Pruned", separate_token=token, **opts)["status"], "saved")

    def test_distinct_from_keeps_stronger_evidence_and_rejects_invalid_use(self):
        mid = self.save("Studio", "Locker AX-123", valid_from="2025-01-01")["memory_id"]
        collision = self.save("Studio", "Changed", distinct_from=mid)
        self.assertEqual(collision["status"], "needs_review")
        self.assertNotIn("separate_token", collision)
        move = self.save("Studio move", "New space", valid_from="2025-10-02", part_of=mid, distinct_from=mid)
        self.assertEqual(move["candidates"][0]["reason"], "dated parent")
        parcel = self.save("Other parcel", "Reference BX-123")["memory_id"]
        shared = self.save("Pickup", "Code BX-123", distinct_from=parcel)
        self.assertIn((parcel, "shared code"), [(m["memory_id"],m["reason"]) for m in shared["candidates"]])
        held = self.save("Rumour", "Unconfirmed", pending=True)["memory_id"]
        for opts in (dict(pending=True, distinct_from=mid), dict(edit_id=mid, distinct_from=mid), dict(distinct_from=True),
                     dict(distinct_from=held), dict(distinct_from=999)):
            with self.assertRaises(ValueError):
                self.save("Example", "Details", **opts)

    def test_fixture_can_acknowledge_independent_journal_entries(self):
        from year_sim import import_journal_item
        topic = import_journal_item(self.store, "Log", "Topic")
        self.embed.reset_mock()
        first = import_journal_item(self.store, "Day one", "Visit", topic)
        self.embed.assert_called_once()
        self.assertNotEqual(first, topic)
        self.assertEqual(first, import_journal_item(self.store, "Day one", "Visit", topic))
        self.assertEqual(self.count(), (2,2,2,1,0))
        with self.assertRaises(ValueError):
            import_journal_item(self.store, "Day one", "Changed", topic)

    def test_moderate_matches_survive_competition(self):
        self.embed.side_effect = lambda texts: [[1, 0, 0] if t.startswith("A") else [0, 1, 0] for t in texts]
        first = self.save("Atlas", "Project")
        self.save("Beta", "Other")
        with patch("memory_db.embed", return_value=[[.65, .1, .75]]):
            match = self.save("Change", "Updated")
        self.assertEqual(match["candidates"][0]["memory_id"], first["memory_id"])
        with patch("memory_db.embed", return_value=[[.65, .65, .4]]):
            review = self.save("Note", "Ambiguous")
            self.assertEqual([r["title"] for r in review["candidates"]], ["Atlas", "Beta"])
        with patch("memory_db.embed", return_value=[[.5, .5, .7]]):
            self.assertEqual(self.save("Note", "Separate")["status"], "saved")

    def test_date_change_alone_does_not_hide_a_move(self):
        first = self.save("Rehearsal 2027-01-01", "Main hall")
        review = self.save("Rehearsal 2027-01-08", "Rescheduled in the main hall")
        self.assertEqual(review["candidates"][0]["memory_id"], first["memory_id"])

    def test_code_collisions_rank_by_similarity_then_title(self):
        first = self.save("Stage", "Cue PX-58")
        for title in ("Other D", "Other A", "Other C", "Other B"):
            token = self.save(title, "PX-58")["separate_token"]
            self.save(title, "PX-58", separate_token=token)
        hits = self.save("Lights", "PX-58")["candidates"]
        self.assertEqual(hits[0]["memory_id"], first["memory_id"])
        self.assertEqual([hit["title"] for hit in hits[1:]], ["Other A", "Other B"])

    def test_future_pending_and_explicit_edits(self):
        self.save("Rumour", "Kite", pending=True)
        self.save("Schedule", "Kite", valid_from="2099-01-01")
        self.assertEqual(self.save("Confirmed", "Kite")["status"], "saved")
        self.assertEqual(self.save("Confirmed", "Kite")["status"], "already_saved")
        same = self.save("Confirmed", "Something changed")
        self.assertNotIn("separate_token", same)
        self.assertEqual([r["title"] for r in same["candidates"]], ["Confirmed"])
        self.assertNotIn("Rumour", str(same))

    def test_concurrent_creates_are_serialized_and_candidates_are_bounded(self):
        stores = [MemoryStore(self.path) for _ in range(2)]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda i: stores[i].save_entry(f"Booking {i}", "11am"), range(2)))
        self.assertCountEqual([r["status"] for r in results], ["saved", "needs_review"])
        self.assertEqual(self.count(), (1,1,1,0,0))
        for i in range(5):
            args = (f"Booking {i+2}", "11am")
            r = self.save(*args)
            self.assertLessEqual(len(r["candidates"]), 3)
            self.assertEqual(self.save(*args, separate_token=r["separate_token"])["status"], "saved")
        self.assertEqual(len(self.save("More", "Another")["candidates"]), 3)

    def test_chat_receipt_handles_review_without_claiming_a_save(self):
        review = self.save("Trip", "Rail")
        r = self.save("Journey", "Train")
        calls = [("remember", {}, r)]
        self.assertIn("No save", entry_receipt(calls, True, "Saved!"))
        calls.append(("read", {}, self.store.read_entry(review["memory_id"])))
        self.assertIn("No new save", entry_receipt(calls, True, "Saved!"))
        edited = self.save("Trip", "Flight", edit_id=review["memory_id"])
        calls.append(("remember", {"edit_id": review["memory_id"]}, edited))
        self.assertNotIn("No new save", entry_receipt(calls, True, "Saved!"))


class ReviewToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_no_prior_lookup_and_stateless_retry(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "trial.db"
        self.enterContext(patch("memory_db.embed", side_effect=vectors))
        server = build_server(MemoryStore(path), universal=True)
        args = dict(title="Jude", content="Piano at five")
        async with create_connected_server_and_client_session(server) as client:
            first = await memory_call(client, "remember", dict(title="June",content="Piano at five"))
            review = await memory_call(client, "remember", args)
            self.assertEqual(review["candidates"][0]["memory_id"], first["memory_id"])
        reopened = build_server(MemoryStore(path), universal=True)
        async with create_connected_server_and_client_session(reopened) as client:
            saved = await memory_call(client, "remember", dict(args, separate_token=review["separate_token"]))
            self.assertEqual(saved["status"], "saved")
            self.assertNotEqual(saved["memory_id"], first["memory_id"])

    async def test_import_exclusion_is_not_an_agent_override(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "distinct.db"
        self.enterContext(patch("memory_db.embed", side_effect=vectors))
        async with create_connected_server_and_client_session(build_server(MemoryStore(path), universal=True)) as client:
            root = await memory_call(client, "remember", dict(title="Series", content="Film"))
            mid = root["memory_id"]
            tools = (await client.list_tools()).tools
            schema = next(t.inputSchema for t in tools if t.name == "remember")
            self.assertNotIn("distinct_from", schema["properties"])
            review = await memory_call(client, "remember", dict(title="Friday", content="Film", part_of=mid))
            self.assertEqual(review["candidates"][0]["memory_id"], mid)
