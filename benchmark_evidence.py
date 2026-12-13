"""Distinguish retrieval coverage from the records the chat model actually read."""


def evidence_trace(calls):
    candidates, reads, historical = set(), set(), set()
    recalled = False
    for tool, arguments, result in calls:
        if "error" in result:
            continue
        if tool == "recall" and "matches" in result:
            recalled = True
            for field in ("matches", "related"):
                candidates.update(item["memory_id"] for item in result.get(field, []))
        elif tool == "read_memory" and "memory_id" in result:
            bucket = historical if arguments.get("historical") else reads
            bucket.add(result["memory_id"])
    return {"recalled": recalled, "candidates": sorted(candidates), "read_ids": sorted(reads),
            "historical_ids": sorted(historical)}
