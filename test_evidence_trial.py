"""Offline checks for the frozen archive and two trial interventions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from evidence_cases import ARCHIVE, CASES, populate
from evidence_trial import Evidence, GROUPS, excerpt, index_snapshot, order, previous
from memory_db import MemoryStore
from offline_embeddings import distinct_vectors


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("memory_db.embed", distinct_vectors))
        self.enterContext(patch("evidence_trial.embed", distinct_vectors))
        self.store = MemoryStore(folder / "test.sqlite3")
        self.path = folder / "index.npz"
        self.save = self.store.save_entry

    def snapshot(self):
        index_snapshot(self.store, self.path)
        return Evidence(self.store, self.path)

    def test_fixture_coverage_and_order(self):
        populate(self.store)
        ids = self.snapshot().ids
        self.assertEqual(len(ids), sum(map(len, ARCHIVE.values())))
        self.assertEqual(len(set(map(tuple, ids))), len(ids))
        self.assertEqual(len({mid for mid, rid in ids}), len(ARCHIVE))
        for label in GROUPS:
            self.assertEqual(sorted(order(label)), list(range(len(CASES))))

    def test_preview_uses_previous_effective_state_and_limits_length(self):
        first = self.save("Depot", "x" * 300, valid_from="2020-01-01")
        mid = first["memory_id"]
        self.save("Depot", "planned", edit_id=mid, valid_from="2099-01-01")
        self.save("Depot", "open", edit_id=mid, valid_from="2022-01-01")
        original = self.store.read_entry(mid)
        self.assertNotIn("previous_body", original)
        self.assertEqual(previous(self.store, original)["previous_body"], "x" * 239 + "…")
        self.assertEqual(excerpt("x" * 240), "x" * 240)
        self.assertNotIn("planned", str(self.snapshot().search("Depot")))

    def test_correction_is_marked_and_pending_is_absent(self):
        first = self.save("Dues", "wrong", valid_from="2020-01-01")
        mid = first["memory_id"]
        fixed = self.save("Dues", "right", edit_id=mid, valid_from="2020-01-01",
                          corrects_id=first["revision_id"])
        self.save("Dues rumor", "private", pending=True)
        self.assertNotIn("previous_body", previous(self.store, self.store.read_entry(mid)))
        hit, = self.snapshot().search("dues")["matches"]
        self.assertEqual(hit["current"], "right")
        self.assertEqual(hit["earlier"]["body"], "wrong")
        self.assertEqual(hit["earlier"]["corrected_by"], fixed["revision_id"])

    def test_search_finds_nonadjacent_evidence_once(self):
        mid = self.save("Shelf", "owl")["memory_id"]
        self.save("Shelf", "tin", edit_id=mid)
        self.save("Shelf", "cup", edit_id=mid)
        view = self.snapshot()
        with patch("evidence_trial.embed", return_value=distinct_vectors(["Shelf\nowl"])):
            hit, = view.search("owl")["matches"]
            plain, = view.search("owl", preview=False)["matches"]
        self.assertEqual(plain, {k: hit[k] for k in ("memory_id", "title", "version", "versions")})
        self.assertEqual(hit["memory_id"], mid)
        self.assertEqual(hit["current"], "cup")
        self.assertEqual(hit["earlier"]["body"], "owl")
        self.assertEqual(previous(self.store, self.store.read_entry(mid))["previous_body"], "tin")
