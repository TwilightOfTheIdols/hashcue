"""Score automatic runs against sentence labels, receipts and independent reader answers."""
from collections import Counter
from contextlib import closing
import json
import re
import sqlite3
import sys

from passive_read import READERS, questions
from passive_trial import DATA, POINTS, ROOT


def match(value, string):
    key = value.lower()
    clocks = dict(four="4", five="5", six="6", seven="7")
    if key in clocks:
        return bool(re.search(rf"\b({key}|{clocks[key]}|{int(clocks[key])+12})(?=\W|pm|$)", string.lower()))
    return bool(re.search(r"\b" + re.escape(key) + r"\b", string.lower()))


def audit(folder, month):
    with closing(sqlite3.connect((folder / f"{month}.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        rows = db.execute("SELECT memory_id, revision_id, body FROM entry_versions").fetchall()
        return {(m, r): b for m, r, b in rows}


def report(model):
    folder = ROOT / model
    logs = [json.loads(line) for line in (folder / "events.jsonl").read_text(encoding="utf8").splitlines()]
    assert [e["turn"] for e in logs if e.get("phase") != "review"] == list(range(len(DATA)))
    print(model, "review outcomes", Counter(e["result"]["status"] for e in logs if e.get("phase") == "review"))
    results = {e["turn"]: e["result"] for e in logs}
    total, by_kind, errors = Counter(), Counter(), Counter()
    previous = {}
    for month in POINTS:
        rows = audit(folder, month)
        assert previous.items() <= rows.items(), "Lost or mutated an earlier revision"
        previous = rows
        counts = Counter()
        for i, (m, topic, text, wanted) in enumerate(DATA):
            if not month-3 < m <= month:
                continue
            r = results[i]
            status = r["status"]
            counts["control" if not wanted else "target"] += 1
            counts[status] += 1
            if status in ("saved", "corrected", "already_saved"):
                body = rows[r["memory_id"], r["revision_id"]]
                spans = re.split(r"(?<=[.!?])\s+|\n+", text)
                assert body in spans
                counts["wanted_text" if body in [spans[k-1] for k in wanted] else "unwanted_text"] += 1
            elif wanted:
                counts["miss_"+status] += 1
        total.update(counts)
        print(month, "IDs", len({mid for mid, _ in rows}), "versions", len(rows), dict(counts))
        label = next(k for k, v in READERS.items() if v == (model, month))
        prompts = json.loads((ROOT / f"{label}.json").read_text(encoding="utf8"))
        answers = json.loads((ROOT / f"{label}_answers.json").read_text(encoding="utf8"))
        assert set(answers) == set(prompts) == set(map(str, range(len(questions(month)))))
        types = Counter()
        for i, (kind, q, gold) in enumerate(questions(month)):
            assert prompts[str(i)]["question"] == q, "Question differs from the scored run"
            records = prompts[str(i)]["current_records"]
            answer = answers[str(i)].strip()
            abstain = answer.lower().rstrip(".") == "unknown"
            grounded = gold and any(match(gold, r["current"]) for r in records)
            correct = (gold is None and abstain) or (grounded and match(gold, answer))
            if correct:
                types[kind] += 1
            else:
                errors["abstained" if abstain else "wrong"] += 1
                if "--detail" in sys.argv:
                    print("miss", month, i, gold, answer, [r['current'] for r in records])
        by_kind.update(types)
        print("reader", label, sum(types.values()), dict(types))
    print("total", dict(total), "reader", sum(by_kind.values()), dict(by_kind), dict(errors))


if __name__ == "__main__":
    for arm in ("qwen", "luna", "review"):
        if arm in sys.argv or not set(sys.argv).intersection(("qwen", "luna", "review")):
            report(arm)
