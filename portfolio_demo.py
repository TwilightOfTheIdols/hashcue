"""Synthetic retrieval demo for HashCue's real stdio MCP server."""
import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent
# Synthetic decisions. Similar labels and numbering are intentional.
RECORDS = [
    ("Atlas migration", "AT-17", "Seattle", "Run a read-only dry run"),
    ("Atlas migration", "AT-170", "Portland", "Ship only the schema migration"),
    ("Atlas migration", "AT-27", "Denver", "Keep the existing import path"),
    ("Harbor reporting", "HR-23", "Boston", "Publish weekly totals only"),
    ("Harbor reporting", "HR-230", "New York", "Hold until finance reviews totals"),
    ("Cedar intake", "CD-42", "Chicago", "Route exceptions to manual review"),
    ("Cedar intake", "CD-420", "Austin", "Enable suggested routing only"),
    ("Juniper rollout", "JR-63", "Seattle", "Keep the beta read-only"),
]
QUERIES = [
    ("What did we decide for the Atlas AT-17 migration?", ["AT-17"], "AT-17"),
    ("What are we shipping in migration AT-170?", ["AT-170"], "AT-170"),
    ("Which import path did we choose for AT-27?", ["AT-27"], "AT-27"),
    ("What publication cadence did HR-23 choose?", ["HR-23"], "HR-23"),
    ("What blocked the HR-230 report?", ["HR-230"], "HR-230"),
    ("How are intake exceptions handled in CD-42?", ["CD-42"], "CD-42"),
    ("Which routing mode did we select for CD-420?", ["CD-420"], "CD-420"),
    ("What was the JR-63 decision for Seattle?", ["JR-63", "Seattle"], "JR-63"),
    ("What did we decide for Atlas migration AT-71?", ["AT-71"], None),
    ("Who approved Harbor reporting HR-231?", ["HR-231"], None),
    ("Which Cedar routing policy did CD-421 choose?", ["CD-421"], None),
    ("What was the AT-17 decision for Portland?", ["AT-17", "Portland"], None),
]


async def run():
    with TemporaryDirectory(prefix="hashcue-portfolio-") as folder:
        db = Path(folder) / "synthetic.sqlite3"
        params = StdioServerParameters(
            command=sys.executable,
            args=["-B", str(ROOT / "memory_server.py"), "--db", str(db)],
            cwd=str(ROOT),
        )
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
            await session.initialize()

            async def call(name, **args):
                result = await session.call_tool(name, args)
                if result.isError:
                    raise RuntimeError(f"{name}: {result.content}")
                return result.structuredContent or json.loads(result.content[0].text)

            symbols = {}
            bodies = {}
            for project, ref, city, decision in RECORDS:
                args = dict(title=f"{project} | {ref} | {city}",
                            description=f"{city} decision for {project}, reference {ref}.",
                            body=f"Decision for {ref}: {decision}.")
                result = await call("remember", **args, save_if_similar=True)
                if result["status"] == "possible_duplicate":
                    reviewed = result["override_requires"]["distinct_from_memory_id"]
                    existing = await call("read_memory", memory_id=reviewed)
                    assert ref not in existing["title"].split(" | ")
                    result = await call("remember", **args, save_if_similar=True,
                                        distinct_from_memory_id=reviewed,
                                        distinction=f"Separate synthetic decision reference: {ref}.")
                if result["status"] != "saved":
                    raise RuntimeError(f"Could not seed synthetic decision {ref}: {result['status']}")
                symbols[result["memory_id"]] = ref
                bodies[ref] = args["body"]
            cases = []
            for query, anchors, expected in QUERIES:
                before = await call("recall", query=query)
                after = await call("recall", query=query, required_anchors=anchors)
                baseline = [symbols[item["memory_id"]] for item in before["matches"]]
                guarded = [symbols[item["memory_id"]] for item in after["matches"]]
                decision = None
                if guarded:
                    note = await call("read_memory", memory_id=after["matches"][0]["memory_id"])
                    decision = note["body"]
                cases.append(dict(query=query, anchors=anchors, expected=expected,
                                  semantic_only=baseline, anchored=guarded, saved_decision=decision,
                                  anchored_correct=(guarded == [expected] and decision == bodies[expected])
                                  if expected else not guarded and after["status"] == "no_anchor_match"))
            present = [case for case in cases if case["expected"] is not None]
            absent = [case for case in cases if case["expected"] is None]
            report = dict(
                synthetic_records=len(RECORDS), saved_queries=len(present), unsupported_queries=len(absent),
                baseline_saved_hits=sum(c["expected"] in c["semantic_only"] for c in present),
                anchored_saved_hits=sum(c["anchored_correct"] for c in present),
                baseline_unsupported_with_candidates=sum(bool(c["semantic_only"]) for c in absent),
                anchored_unsupported_with_candidates=sum(bool(c["anchored"]) for c in absent),
                cases=cases,
            )
            print(json.dumps(report, indent=2))
            if not all(c["anchored_correct"] for c in cases):
                raise SystemExit("Grounded recall regression.")


if __name__ == "__main__":
    asyncio.run(run())
