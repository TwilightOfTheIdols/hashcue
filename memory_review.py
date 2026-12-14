"""Read-only candidate selection for proposed universal creations, under BEGIN IMMEDIATE."""
from hashlib import sha256
import json

import numpy as np

import memory_time as temporal
import memory_versions as versions
from vector_index import record_keys


# A prompt to compare records, never authorization to merge them.
REVIEW_COSINE = 0.60
MAX_CANDIDATES = 3


def suggestions(index, vector, proposal):
    title = proposal["title"]
    for rid in reversed(index.by_title.get(index.title_key(title), ())):
        yield rid, "same title"
    if proposal["part_of"] is not None and proposal["valid_from"]:
        yield proposal["part_of"], "dated parent"

    # A shared code qualifies a record, but never decides its rank.
    scores = index.scores(vector)
    codes, day = record_keys(title, title + "\n" + proposal["content"])
    shared = {i for code in codes for i in index.by_code.get(code, ())}
    eligible = shared.union(np.flatnonzero(scores >= REVIEW_COSINE))
    for i in sorted(eligible, key=lambda i: (-scores[i], index.records[i][1])):
        # Independent log entries need both a different day and different codes.
        if day and not proposal["valid_from"] and i not in shared and index.numbered_days.get(i, day) != day:
            continue
        yield index.records[i][0], "shared code" if i in shared else "similar text"


def candidates(db, index, vector, proposal):
    """Use current states only. A historical cue must not outrank the current snapshot."""
    now = versions.clock(db)
    seen = set()
    result = []
    for rid, reason in suggestions(index, vector, proposal):
        mid = versions.root(db, rid)
        # Ruling out one known identity never rules out a sibling or a shared code.
        if reason == "similar text" and mid == proposal.get("distinct_from"):
            continue
        if mid in seen:
            continue
        series = temporal.series_key(db, mid)
        if reason == "dated parent" and not (series or "").startswith("@memory/"):
            continue
        if db.execute("SELECT status FROM memories WHERE id=?", (mid,)).fetchone()[0] != "active":
            continue
        state = versions.point(db, mid, now, now)
        if not state and series and proposal["valid_from"]:
            state = versions.point(db, mid, proposal["valid_from"], now)
        if not state or (not series and state["revision_id"] != rid):
            continue
        seen.add(mid)
        item = dict(memory_id=mid, revision_id=state["revision_id"], title=state["title"][:120],
                    reason=reason)
        body = state["body"] or ""
        if body:
            item["excerpt"] = body[:160] + ("…" if len(body) > 160 else "")
        if series:
            item["valid_from"] = state["valid_from"]
            item["timeline"] = True
        result.append(item)
        if len(result) == MAX_CANDIDATES:
            break
    return result


def check(db, index, vector, proposal, separate_token, collision=None):
    matches = candidates(db, index, vector, proposal)
    if collision is not None:
        return dict(status="needs_review", memory_id=collision, candidates=matches,
                    message="Title in use. Read that ID. Reuse it for a repeat, use edit_id for a change, "
                            "or choose a distinct title for a separate record.")
    if not matches:
        if separate_token is not None:
            raise ValueError("Review expired. Retry without separate_token.")
        return None
    # Stateless acknowledgement, scoped to the proposed data, links and
    # current candidate revisions. Recompute after acquiring the write lock.
    payload = json.dumps([proposal, matches], sort_keys=True, separators=(",", ":"))
    token = sha256(payload.encode()).hexdigest()[:16]
    if separate_token == token:
        return None
    return dict(status="needs_review", candidates=matches, separate_token=token,
                message="Nothing saved. Read likely matches. Reuse the ID for a repeat. For a change, "
                        "use edit_id with expected_revision_id and keep the timeline title. "
                        "For a separate record retry unchanged with separate_token. If unsure, ask.")
