"""HashCue pilot: deterministic tests and a real stdio/Ollama smoke test."""
import asyncio
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from memory_db import MemoryStore
from memory_safety import screen_candidates, single_query_identifier, validate_anchors


class PilotTests(unittest.TestCase):
    def test_anchors_use_current_whole_record_and_word_boundaries(self):
        class Store:
            def read(self, memory_id):
                return {1: {"title": "Atlas-70", "body": "O’Hare"}, 2: {
                    "title": "Atlas-7", "sections": [{"label": "Venue", "body": "O’Hare"}]},
                    3: {"title": "Atlas-7", "body": "Midway"}}[memory_id]
        matches = [{"memory_id": i} for i in (1, 2, 3)]
        found = screen_candidates(Store(), matches, validate_anchors(["ATLAS-7", "O’Hare"]))
        self.assertEqual(found["matches"], [{"memory_id": 2}])
        self.assertEqual(screen_candidates(Store(), matches, validate_anchors(["ATLAS-9"]))["status"],
                         "no_anchor_match")
        self.assertEqual(screen_candidates(Store(), [], [])["status"], "no_candidates")
        self.assertEqual(screen_candidates(Store(), matches, [])["matches"], matches)

    def test_infer_only_one_exact_identifier_present_in_query(self):
        self.assertEqual(single_query_identifier("Tell me about RC-17.", "Decision for rc-17"), "RC-17")
        self.assertIsNone(single_query_identifier("Compare RC-17 and RC-18.", "RC-17"))
        self.assertIsNone(single_query_identifier("Tell me about RC-17.", "RC-170"))
        self.assertIsNone(single_query_identifier("Tell me about RC-17.3.", "RC-17"))
        self.assertIsNone(single_query_identifier("Tell me about 2026-12-02.", "2026-12-02"))

    def test_invalid_anchors(self):
        for anchors in ([" "], ["x"] * 5, ["a" * 101]):
            with self.subTest(anchors=anchors), self.assertRaises(ValueError):
                validate_anchors(anchors)

    @patch("memory_db.embed", side_effect=lambda texts: [[1, 0] for _ in texts])
    def test_duplicate_guard_requires_current_id_and_distinction(self, _):
        with TemporaryDirectory() as folder:
            store = MemoryStore(Path(folder) / "pilot.sqlite")
            old = store.remember("Atlas-7 tour", body="4 p.m.")["memory_id"]
            fixed = store.correct((old, None), "Atlas-7 tour", None, "User confirmed", body="5 p.m.")["memory_id"]
            self.assertEqual(store.read(old)["body"], "5 p.m.")
            self.assertEqual(store.read(old, historical=True)["body"], "4 p.m.")
            for kwargs in ({}, {"distinct_from_memory_id": old, "distinction": "Different event"},
                           {"distinct_from_memory_id": fixed, "distinction": " "}):
                result = store.remember("Atlas-7 tour", body="6 p.m.", save_if_similar=True,
                                        require_distinction=True, **kwargs)
                self.assertEqual(result["status"], "possible_duplicate")
                self.assertEqual(result["override_requires"]["distinct_from_memory_id"], fixed)
            retry = store.remember("Atlas-7 tour", body="4 p.m.", save_if_similar=True,
                                   require_distinction=True)
            self.assertEqual((retry["status"], retry["memory_id"]), ("already_saved", fixed))
            saved = store.remember("Atlas-7 evening tour", body="6 p.m.", save_if_similar=True,
                                   require_distinction=True, distinct_from_memory_id=fixed,
                                   distinction="Evening event is separate from the 5 p.m. tour")
            self.assertEqual(saved["status"], "saved")


async def live():
    with TemporaryDirectory() as folder:
        db = Path(folder) / "pilot.sqlite"
        store = MemoryStore(db)
        rows = [
            ("Atlas project Seattle launch", "Seattle migration project Atlas", "Delivery Atlas-7 is due May 12."),
            ("Atlas project Portland launch", "Portland migration project Atlas", "Delivery Atlas-70 is due July 23."),
            ("Crescent print batch", "Crescent edition proof schedule", "Job CR-18 is due June 8."),
            ("Crescent interactive launch", "Crescent edition client approval", "Job CR-25 is due September 3."),
            ("Orchid art packing", "Orchid exhibit packing contract", "Crate ZX-37 will be collected on August 17."),
        ]
        for title, description, body in rows:
            store.remember(title, body=body, description=description, save_if_similar=True)
        script = Path(__file__).with_name("memory_server.py")
        params = StdioServerParameters(command=sys.executable, args=["-B", str(script), "--db", str(db)])
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
            await session.initialize()

            async def call(name, **args):
                result = await session.call_tool(name, args)
                if result.isError:
                    raise AssertionError(result.content)
                return result.structuredContent or json.loads(result.content[0].text)

            report = {"present_correct_baseline_top5": 0, "present_correct_anchored": 0,
                      "absent_baseline_nonempty": 0, "absent_anchored_nonempty": 0}
            for query, anchor, expected_body in [
                ("When is the Atlas-7 deadline?", "Atlas-7", "May 12"),
                ("When does the Atlas-70 delivery land?", "Atlas-70", "July 23"),
                ("When is job CR-18 scheduled?", "CR-18", "June 8"),
                ("When did we schedule the CR-25 work?", "CR-25", "September 3"),
                ("What date is pickup for crate ZX-37?", "ZX-37", "August 17"),
                ("When is the Atlas-71 delivery?", "Atlas-71", None),
                ("When is the CR-19 proof due?", "CR-19", None),
                ("What date is pickup for crate ZX-38?", "ZX-38", None),
            ]:
                baseline = await call("recall", query=query)
                guarded = await call("recall", query=query, required_anchors=[anchor])
                if expected_body:
                    for name, result in [("baseline_top5", baseline), ("anchored", guarded)]:
                        bodies = [(await call("read_memory", memory_id=m["memory_id"])).get("body", "")
                                  for m in result["matches"]]
                        report["present_correct_" + name] += any(expected_body in body for body in bodies)
                    assert guarded["status"] == "candidates" and len(guarded["matches"]) == 1
                else:
                    report["absent_baseline_nonempty"] += bool(baseline["matches"])
                    report["absent_anchored_nonempty"] += bool(guarded["matches"])
                    assert guarded["status"] == "no_anchor_match" and not guarded["related"]

            first = await call("remember", title="Nimbus courier dispatch", description="The Nimbus courier dispatch.",
                               body="Ticket NB-66: pickup at 5 p.m.")
            duplicate = await call("remember", title="Nimbus courier dispatch", description="The Nimbus courier dispatch.",
                                   body="Ticket NB-66: pickup at 6 p.m.", save_if_similar=True)
            assert duplicate["status"] == "possible_duplicate"
            assert duplicate["override_requires"]["distinct_from_memory_id"] == first["memory_id"]
            updated = await call("correct_memory", memory_id=first["memory_id"], title=first["title"],
                                 evidence="User corrected pickup time", body="Ticket NB-66: pickup at 6 p.m.")
            assert updated["status"] == "corrected"
            assert (await call("read_memory", memory_id=first["memory_id"]))["body"].endswith("6 p.m.")
            assert (await call("read_memory", memory_id=first["memory_id"], historical=True))["body"].endswith("5 p.m.")
            report["duplicate_override_blocked_and_history_preserved"] = True
            assert report["present_correct_anchored"] == 5 and report["absent_anchored_nonempty"] == 0
            print(json.dumps(report, indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["--live"]:
        asyncio.run(live())
    else:
        unittest.main()
