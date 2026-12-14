"""Map snapshots preserve SQLite IDs without changing the source."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from memory_db import MemoryStore
from offline_embeddings import distinct_vectors
from memory_map import demo, page, read_database


class MapTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "sample #1.sqlite3"
        self.enterContext(patch("memory_db.embed", side_effect=distinct_vectors))

    def test_people_facts_and_unresolved_are_separate(self):
        store = MemoryStore(self.path)
        for who, value, date in [("my boss Kim Lee", "Rome", "2020-01-01"),
                                 ("Kim Lee", "Paris", "2021-01-01"),
                                 ("Kim", "Lima", "2022-01-01")]:
            store.record_observation(who, "home.city", value, date, f"{who} moved to {value} on {date}.")
        before = self.path.read_bytes()
        data = read_database(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        index = {n["id"]: n for n in data["nodes"]}
        self.assertEqual(set(index), {"m1", "p1", "u1"})
        self.assertEqual(index["m1"]["label"], "Paris")
        self.assertEqual([r["value"] for r in index["m1"]["revisions"]], ["Paris", "Rome"])
        self.assertEqual(index["p1"]["label"], "Kim Lee")
        self.assertEqual(index["u1"]["candidates"][0]["name"], "Kim Lee")
        self.assertEqual([(e["source"], e["target"]) for e in data["edges"]], [("p1", "m1")])
        store.resolve_observation(1, "Kim Lee", "I meant Kim Lee.")
        updated = read_database(self.path)
        self.assertEqual(len(updated["nodes"]), 2)
        self.assertEqual(updated["nodes"][0]["label"], "Lima")

    def test_corrected_revision_is_preserved_but_not_current(self):
        store = MemoryStore(self.path)
        original = store.record_fact("home.city", "Bruges", "2023-01-01", "Old report")
        fixed = store.record_fact("home.city", "Ghent", "2023-01-01", "Corrected report",
                                  corrects_id=original["revision_id"])
        store.record_fact("home.city", "York", "2099-01-01", "Future")
        fact = read_database(self.path)["nodes"][0]
        self.assertEqual(fact["label"], "Ghent")
        self.assertEqual(fact["current"], fixed["revision_id"])
        self.assertEqual(len(fact["revisions"]), 3)

    def test_explicit_links_sections_and_aliases(self):
        MemoryStore(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                INSERT INTO memories(id,title) VALUES (5,'Book'),(8,'Chapter');
                INSERT INTO sections VALUES (2,8,'Heading','Sample');
                INSERT INTO cues(memory_id,cue_text,source,vector) VALUES (8,'Draft','Alias source',X'FF');
                INSERT INTO memory_links(source_memory_id,source_section_id,target_memory_id,relation,evidence)
                VALUES (8,2,5,'part_of','Author note');
            """)
        data = read_database(self.path)
        book, chapter = data["nodes"]
        self.assertEqual(book["kind"], "collection")
        self.assertEqual(chapter["aliases"], [{"text": "Draft", "source": "Alias source"}])
        self.assertEqual(chapter["sections"][0]["body"], "Sample")
        edge = data["edges"][0]
        self.assertEqual((edge["source"], edge["target"], edge["sourceSection"]), ("m8", "m5", 2))
        self.assertEqual(edge["evidence"], "Author note")

    def test_legacy_and_empty_database(self):
        with self.assertRaises(FileNotFoundError):
            read_database(self.path)
        self.assertFalse(self.path.exists())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY,title TEXT)")
            self.assertEqual(read_database(self.path)["nodes"], [])
            db.execute("INSERT INTO memories VALUES (1,'Legacy')")
        self.assertEqual(read_database(self.path)["nodes"][0]["label"], "Legacy")

    def test_universal_history_keeps_live_links_and_original_citations(self):
        store = MemoryStore(self.path)
        save = store.save_entry
        parent = save("Podcast", "Trains")["memory_id"]
        first = save("Guest", "10 am", part_of=parent)["memory_id"]
        note = save("Minutes", "As originally booked")["memory_id"]
        store.link((note, None), "derived_from", (first, None), "Source")
        second = save("Guest", "11 am", edit_id=first)["memory_id"]
        current = save("Guest", "12 pm", edit_id=second)["memory_id"]
        updated = save("Podcast", "Night trains", edit_id=parent)["memory_id"]
        held = save("Rumour", "Trip postponed", pending=True)["memory_id"]
        data = read_database(self.path)
        nodes = {n["memory_id"]: n for n in data["nodes"]}
        self.assertEqual(first, current)
        self.assertEqual(updated, parent)
        self.assertEqual(len(nodes), 4)
        self.assertEqual([v["body"] for v in nodes[first]["states"]], ["10 am", "11 am", "12 pm"])
        self.assertEqual(nodes[held]["status"], "pending")
        self.assertEqual(nodes[current]["status"], "active")
        live = next(e for e in data["edges"] if e["relation"] == "part_of")
        self.assertEqual((live["source"],live["target"]), (f"m{current}",f"m{updated}"))
        self.assertEqual(nodes[current]["body"], "12 pm")
        citation = next(e for e in data["edges"] if e["relation"] == "derived_from")
        self.assertEqual(citation["target"], f"m{first}")
        self.assertEqual(citation["targetRevision"], first)
        self.assertFalse([e for e in data["edges"] if e["relation"] == "supersedes"])

    def test_html_cannot_break_out_of_data_block(self):
        data = demo()
        data["nodes"][0]["label"] = '</script><script>alert("x")</script>'
        html = page(data).decode()
        self.assertNotIn(data["nodes"][0]["label"], html)
        payload = html.split('id="data">')[1].split("</script>")[0]
        self.assertEqual(json.loads(payload), data)
        self.assertNotIn("/* SCRIPT */", html)
        self.assertEqual(set(data["positions"]), {n["id"] for n in data["nodes"]})
