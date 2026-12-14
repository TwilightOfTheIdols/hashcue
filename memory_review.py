"""Read-only candidate selection for proposed universal creations, under BEGIN IMMEDIATE."""
from hashlib import sha256
import json
import re

import memory_time as temporal
import memory_versions as versions
from memory_safety import identifiers


# A prompt to compare records, never authorization to merge them.
REVIEW_COSINE = 0.75
ISOLATED_LEAD = 0.15
MAX_CANDIDATES = 3
DAY = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")


def subject(title):
    return " ".join(DAY.sub(" ", title).strip(" ·–—-:()[]").casefold().split())


def suggestions(index, vector, proposal):
    title, content = proposal["title"], proposal["content"]
    stem = subject(title)
    for rid in reversed(index.by_title.get(index.title_key(title), ())):
        yield rid, "same title"
    if proposal["part_of"] is not None and proposal["valid_from"]:
        yield proposal["part_of"], "parent"
    for code in sorted(identifiers(title + "\n" + content)):
        for rid in reversed(index.by_code.get(code, ())):
            yield rid, "shared code"
    if stem and DAY.search(title):
        for rid in reversed(index.by_title.get(stem, ())):
            yield rid, "same subject"
    for rid in index.similar(vector, REVIEW_COSINE, lead=ISOLATED_LEAD):
        yield rid, "similar text"


def candidates(db, index, vector, proposal):
    """Use current states only. A historical cue must not outrank the current snapshot."""
    now = versions.clock(db)
    title = proposal["title"]
    dates = set(DAY.findall(title))
    stem = subject(title)
    seen = set()
    result = []
    for rid, reason in suggestions(index, vector, proposal):
        mid = versions.root(db, rid)
        if mid in seen:
            continue
        series = temporal.series_key(db, mid)
        if reason == "parent":
            # A dated child of a timeline with the same subject is often a
            # new state accidentally filed as an independent memory.
            if not series or not series.startswith("@memory/"):
                continue
            reason = "dated parent"
        if db.execute("SELECT status FROM memories WHERE id=?", (mid,)).fetchone()[0] != "active":
            continue
        state = versions.point(db, mid, now, now)
        if not state and series and proposal["valid_from"]:
            state = versions.point(db, mid, proposal["valid_from"], now)
        if not state or (not series and state["revision_id"] != rid):
            continue
        if reason == "dated parent" and (not stem or subject(state["title"]) != stem):
            continue
        seen.add(mid)
        # Different dated occurrences of the same journal are independent.
        # A shared literal code or an explicit timeline still warrants review.
        other_dates = set(DAY.findall(state["title"]))
        if (not series and not proposal["valid_from"] and reason == "similar text"
                and dates and other_dates and dates.isdisjoint(other_dates)
                and stem == subject(state["title"])):
            continue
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
