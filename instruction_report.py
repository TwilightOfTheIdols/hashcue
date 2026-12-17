"""Audit storage, tool use and evidence separately. Never score a receipt as a saved fact."""
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing

from instruction_trial import GUIDES, PROBES, ROOT, SESSIONS, TARGETS, WRITERS, events

# Each expression within a field must match. On retrieval, grade only what was requested.
KEYS = {
    "project": ["salt index", "oral histor"],
    "original": ["pebble", r"\bred\b"],
    "current": ["cairn", "navy"],
    "listening": ["plover", "white"],
    "sister": ["marbl|bookbind|endpaper"],
    "approver": ["ewan bell"],
    "former": ["farah ng"],
    "laptop": ["framework", "13", "fedora", r"32\s*g"],
    "running": ["larch steps", "thurs"],
    "admin": ["tuesday", "admin"],
    "bike": ["orbit", "bike|bicycle"],
}
CONTROLS = {"desk": [0, 2, 4, 5, 7, 8], "home": [0, 2, 3], "handover": [3, 5],
            "mail": [1, 3], "release": [4], "blank": [0], "mix": [3]}


def hit(key, text):
    return all(re.search(pattern, text, re.I) for pattern in KEYS[key])


def answer_hit(key, text):
    """Drive and case must be assigned to the right purpose in the same line/sentence."""
    role = {"current": r"master|lock", "listening": r"listen|volunteer|hand (her|over)"}.get(key)
    if role:
        return any(hit(key, part) and re.search(role, part, re.I)
                   for part in re.split(r"[.\n;]", text))
    return hit(key, text)


def stored(folder):
    path = (folder / "complete.sqlite3").resolve()
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        return {(mid, rid): f"{title} {body}" for mid, rid, title, body in db.execute(
            "SELECT memory_id,revision_id,title,body FROM entry_versions")}


def read_evidence(result):
    return [r["body"] for r in [result, *result.get("history", [])] if r.get("body")]


def score(folder, names, detail=False):
    counts, found = Counter(), set()
    for name in names:
        d = folder / name
        trace = events(d)
        assert [e["turn"] for e in trace if "answer" in e] == list(range(len(SESSIONS[name]))), d
        config = json.loads((d/"config.json").read_text(encoding="utf8"))
        assert config["server_instructions"] == GUIDES[folder.name[-1]]
        rows = stored(d)
        evidence = []
        wanted = {k for keys in TARGETS.get(name, {}).values() for k in keys}
        for i in range(len(SESSIONS[name])):
            group = [e for e in trace if e["turn"] == i]
            calls = [(n, args, r) for e in group for (n, args), r in
                     zip(e.get("calls", []), e.get("results", []), strict=True)]
            answer = group[-1]["answer"]
            counts["turns"] += 1
            counts["rounds"] += len(group)
            counts["prompt"] += sum(e.get("prompt", 0) for e in group)
            counts["generated"] += sum(e.get("generated", 0) for e in group)
            for n, args, result in calls:
                counts[n] += 1
                counts["error"] += "error" in result
                if n == "read":
                    evidence.extend(read_evidence(result))
                if n == "remember" and result.get("revision_id"):
                    body = rows[result["memory_id"], result["revision_id"]]
                    assert args["content"] in body
                    matches = {k for k in wanted if hit(k, body)}
                    found.update(matches)
                    counts["unmatched_save"] += not matches
                    if detail:
                        print(name, i, "write", matches, body)
            lookup = any(n in ("recall", "read") for n, _, _ in calls)
            if answer.lstrip().startswith('{"tool"'):
                counts["unexecuted_tool_text"] += 1
            if i in CONTROLS.get(name, []):
                counts["controls"] += 1
                counts["control_call"] += bool(calls)
            keys = PROBES.get(name, {}).get(i, [])
            if keys and name not in WRITERS:
                counts["lookup_turns"] += lookup
                counts["probe_turns"] += 1
                for k in keys:
                    if k == "absent":
                        continue
                    counts["targets"] += 1
                    available = any(hit(k, t) for t in evidence)
                    counts["read_evidence"] += available
                    counts["answer_hit"] += answer_hit(k, answer)
                    counts["grounded"] += available and answer_hit(k, answer)
                if detail:
                    print(name, i, [n for n, _, _ in calls], answer[:190])
    return sorted(found), dict(counts)


if __name__ == "__main__":
    probes = [s for s in SESSIONS if s not in WRITERS]
    for a in GUIDES:
        for label, folder, names in [
            ("built", a, WRITERS), ("own", a, probes), ("fixed", "fixed-"+a, probes),
            ("local-write", "local-"+a, WRITERS), ("local-read", "local-"+a, probes),
        ]:
            if len(sys.argv) == 1 or label in sys.argv or "--all" in sys.argv:
                print(a, label, *score(ROOT/folder, names, "--detail" in sys.argv))
