"""Run a bitemporal example through HashCue's real MCP server on disposable data."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from memory_chat import memory_call, memory_session


async def demo(path):
    async with memory_session(path) as session:
        async def record(value, start, evidence, **kwargs):
            return await memory_call(session, "record_fact", {
                "fact_key": "home.city", "value": value, "valid_from": start,
                "evidence": evidence, **kwargs,
            })

        first = await record("Chicago", "2019-01-01", "I moved to Chicago in January 2019, on the first.")
        reported = await record("Seattle", "2021-05-01", "I moved to Seattle on May 1, 2021.")
        returned = await record("Chicago", "2024-08-01", "I moved back to Chicago on August 1, 2024.")
        corrected = await record("Seattle", "2021-06-01", "The move was actually June 1, 2021.",
                                 corrects_id=reported["revision_id"])
        assert first["memory_id"] == returned["memory_id"] == corrected["memory_id"]
        assert first["revision_id"] != returned["revision_id"]

    # A fresh process must reproduce the two answers using persisted data alone.
    async with memory_session(path) as session:
        async def query(**kwargs):
            return await memory_call(session, "query_facts", {"fact_key": "home.city", **kwargs})

        day = "2021-05-15"
        before = await query(valid_at=day, known_at=returned["recorded_at"])
        after = await query(valid_at=day)
        assert before["value"] == "Seattle" and after["value"] == "Chicago"
        print(f"Home on {day}, before the correction: {before['value']}")
        print(f"Home on {day}, after the correction:  {after['value']}")
        timeline = (await query(view="timeline"))["entries"]
        assert [r["value"] for r in timeline] == ["Chicago", "Seattle", "Chicago"]
        assert len((await query(view="history"))["entries"]) == 4
        print("Current timeline (end dates excluded)")
        for row in timeline:
            end = row["valid_until"][:10] if row["valid_until"] else "open"
            print(f"  {row['valid_from'][:10]} to {end:10}  {row['value']}")
        matches = await memory_call(session, "recall", {"query": "Where do I live?"})
        assert matches["matches"][0]["fact_key"] == "home.city"
        read = await memory_call(session, "read_memory", {"memory_id": first["memory_id"]})
        assert read["body"] == "Chicago"
        print(f"Normal read after restart: {read['body']}")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        asyncio.run(demo(Path(directory) / "time-demo.sqlite3"))
