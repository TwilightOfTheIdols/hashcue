"""Diagnostic third archive. Reuse Luna's original selections and review each month's collisions."""
import json
from shutil import copyfile
import sys
from unittest.mock import patch

from memory_auto import MemoryHarness
from memory_db import MemoryStore
from passive_trial import DATA, POINTS, ROOT


FOLDER = ROOT / "review"


def log(i, phase, result):
    with (FOLDER / "events.jsonl").open("a", encoding="utf8") as f:
        print(json.dumps(dict(turn=i, phase=phase, result=result)), file=f)


def stage(month, store):
    choices = json.loads((ROOT / f"selector{(month+2)//3}.json").read_text())
    queue = {}
    harness = MemoryHarness(store, "luna")
    original = store.save_entry

    def capture(title, content):
        result = original(title, content)
        if result["status"] == "needs_review":
            queue[str(i)] = dict(title=title, content=content, result=result)
        return result

    def select(route, payload):
        return {"message": {"content": json.dumps({"index": choices[str(i)]})}}

    with patch.object(store, "save_entry", capture), patch("memory_auto.post_ollama", select):
        for i, (m, _, text, _) in enumerate(DATA):
            if m == month:
                log(i, "capture", harness.capture(text))
    with (FOLDER / f"queue{month}.json").open("x", encoding="utf8") as f:
        json.dump(queue, f)
    return queue


def apply(month, store, queue):
    decisions = json.load(sys.stdin)
    if set(decisions) != set(queue):
        raise ValueError("Expected decisions for " + str(list(queue)))
    for i, item in queue.items():
        allowed = {c["memory_id"] for c in item["result"].get("candidates", [])}
        if decisions[i] not in ("new", "skip") and (type(decisions[i]) is not int or decisions[i] not in allowed):
            raise ValueError(f"Invalid decision for {i}")
    with (FOLDER / f"decisions{month}.json").open("x", encoding="utf8") as f:
        json.dump(decisions, f)
    for i, item in queue.items():
        decision, prior = decisions[i], item["result"]
        result = {"status": "skipped"}
        try:
            if decision == "new" and prior.get("separate_token"):
                result = store.save_entry(item["title"], item["content"], separate_token=prior["separate_token"])
            elif type(decision) is int:
                match = next(c for c in prior["candidates"] if c["memory_id"] == decision)
                result = store.save_entry(item["title"], item["content"], edit_id=decision,
                                          expected_revision_id=match["revision_id"])
        except ValueError as exc:
            # Decline stale decisions. Do not issue a fresh approval implicitly.
            result = {"status": "rejected", "message": str(exc)}
        log(int(i), "review", result)
    if month in POINTS:
        copyfile(store.path, FOLDER / f"{month}.sqlite3")


if __name__ == "__main__":
    mode, raw = sys.argv[1:]
    month = int(raw)
    assert 1 <= month <= 12 and mode in ("show", "apply")
    FOLDER.mkdir(exist_ok=True)
    if month > 1 and not (FOLDER / f"decisions{month-1}.json").exists():
        raise ValueError("Finish the preceding month first")
    store = MemoryStore(FOLDER / "live.sqlite3")
    path = FOLDER / f"queue{month}.json"
    queue = json.loads(path.read_text()) if path.exists() else stage(month, store)
    if mode == "apply":
        apply(month, store, queue)
        print("done", month)
    else:
        for i, item in queue.items():
            print(i, DATA[int(i)][2], "Selected:", item["content"],
                  "Matches:", [(c["memory_id"], c["excerpt"]) for c in item["result"]["candidates"]])
