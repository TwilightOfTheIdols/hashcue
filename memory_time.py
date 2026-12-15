"""Bitemporal, single-valued facts. All persisted instants sort lexically in UTC."""

from datetime import UTC, date, datetime, timedelta
import re
import unicodedata


SCHEMA = """
CREATE TABLE IF NOT EXISTS fact_series (
    memory_id INTEGER PRIMARY KEY REFERENCES memories(id),
    fact_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS fact_revisions (
    revision_id INTEGER PRIMARY KEY,
    memory_id INTEGER NOT NULL REFERENCES fact_series(memory_id),
    value TEXT NOT NULL,
    valid_from TEXT NOT NULL,
    valid_until TEXT,
    recorded_at TEXT NOT NULL UNIQUE,
    evidence TEXT NOT NULL,
    corrects_id INTEGER UNIQUE REFERENCES fact_revisions(revision_id),
    CHECK(valid_until IS NULL OR valid_until > valid_from)
);
CREATE INDEX IF NOT EXISTS fact_by_series_time
    ON fact_revisions(memory_id, valid_from, recorded_at);
CREATE TABLE IF NOT EXISTS revision_vectors (
    revision_id INTEGER PRIMARY KEY REFERENCES fact_revisions(revision_id),
    vector BLOB NOT NULL
);
"""


def key_for(text):
    key = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    if not key or len(key) > 160 or not any(c.isalnum() for c in key):
        raise ValueError("Use a stable fact_key of 1-160 characters, including a letter or digit.")
    return key


def stamp(instant):
    return instant.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def utc_now():
    return datetime.now(UTC)


def instant(text, field):
    """Dates mean midnight UTC. Local timestamps without an offset are ambiguous."""
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return stamp(datetime.combine(date.fromisoformat(text), datetime.min.time(), UTC))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:[0-5]\d)", text):
            raise ValueError
        return stamp(datetime.fromisoformat(text))
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{field} must be YYYY-MM-DD or an ISO timestamp with Z or a UTC offset.") from exc


def interval(valid_from, valid_until):
    start = instant(valid_from, "valid_from")
    end = instant(valid_until, "valid_until") if valid_until is not None else None
    if end is not None and end <= start:
        raise ValueError("valid_until must be later than valid_from (the end is exclusive).")
    return start, end


def snapshot(db, known_at=None):
    if known_at is not None:
        return instant(known_at, "known_at")
    # A coarse or backwards system clock must not hide a committed revision.
    last = db.execute("SELECT max(recorded_at) FROM fact_revisions").fetchone()[0]
    return max(stamp(utc_now()), last or "")


def series_key(db, memory_id):
    row = db.execute("SELECT fact_key FROM fact_series WHERE memory_id = ?", (memory_id,)).fetchone()
    return row[0] if row else None


# Remove only revisions superseded *by this knowledge cutoff*. Then order
# effective changes. A correction can move a transition to a different date.
VISIBLE = """
    SELECT r.* FROM fact_revisions r
    WHERE r.memory_id = ? AND r.recorded_at <= ?
      AND NOT EXISTS (SELECT 1 FROM fact_revisions replacement
                      WHERE replacement.corrects_id = r.revision_id AND replacement.recorded_at <= ?)
"""


def append(db, memory_id, value, start, end, evidence, corrects_id):
    """Called under BEGIN IMMEDIATE. All revisions, including mistakes, are immutable."""
    if corrects_id is not None:
        original = db.execute("SELECT memory_id FROM fact_revisions WHERE revision_id = ?", (corrects_id,)).fetchone()
        if not original or original[0] != memory_id:
            raise ValueError("corrects_id must identify a revision of this fact_key.")
        replacement = db.execute("SELECT * FROM fact_revisions WHERE corrects_id = ?", (corrects_id,)).fetchone()
        if replacement:
            if (replacement["valid_from"], replacement["valid_until"], replacement["value"]) == (start, end, value):
                return {"status": "already_saved", **dict(replacement)}
            raise ValueError("This revision was already corrected. Read the timeline before editing.")

    last = db.execute("SELECT max(recorded_at) FROM fact_revisions").fetchone()[0]
    now = utc_now()
    if last and stamp(now) <= last:
        now = datetime.fromisoformat(last) + timedelta(microseconds=1)
    recorded = stamp(now)
    existing = db.execute(VISIBLE + " AND r.valid_from = ?", (memory_id, recorded, recorded, start)).fetchone()
    if existing and existing["revision_id"] != corrects_id:
        if corrects_id is None and (existing["value"], existing["valid_until"]) == (value, end):
            return {"status": "already_saved", **dict(existing)}
        raise ValueError(f"Another change starts there. Review revision {existing['revision_id']} before correcting it.")

    row = db.execute(
        """INSERT INTO fact_revisions(memory_id, value, valid_from, valid_until, recorded_at, evidence, corrects_id)
           VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *""",
        (memory_id, value, start, end, recorded, evidence, corrects_id),
    ).fetchone()
    return {"status": "corrected" if corrects_id is not None else "saved", **dict(row)}


def at(db, memory_id, when, known):
    # Check expiry AFTER choosing the latest start. An expired fact must never
    # bring back an older, open-ended value.
    args = (memory_id, known, known)
    row = db.execute(VISIBLE + " AND r.valid_from <= ? ORDER BY r.valid_from DESC LIMIT 1",
                     (*args, when)).fetchone()
    if not row or (row["valid_until"] and row["valid_until"] <= when):
        return None
    following = db.execute(VISIBLE + " AND r.valid_from > ? ORDER BY r.valid_from LIMIT 1",
                           (*args, when)).fetchone()
    return effective(row, following["valid_from"] if following else None)


def effective(row, next_start):
    result = dict(row)
    if next_start and (not result["valid_until"] or result["valid_until"] > next_start):
        result["valid_until"] = next_start
    return result


def query(db, fact_key, valid_at=None, known_at=None, view="point", limit=50, offset=0):
    if view not in ("point", "timeline", "history"):
        raise ValueError("Choose point, timeline or history.")
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("Use limit 1-100 and a nonnegative offset.")
    known = snapshot(db, known_at)
    result = {"known_at": known, "view": view}
    if fact_key is None:
        rows = db.execute(
            """SELECT s.fact_key FROM fact_series s WHERE EXISTS (
                 SELECT 1 FROM fact_revisions r WHERE r.memory_id = s.memory_id AND r.recorded_at <= ?)
               ORDER BY s.fact_key LIMIT ? OFFSET ?""", (known, limit + 1, offset)).fetchall()
        discovery = {"known_at": known, "view": "keys", "keys": [r[0] for r in rows[:limit]],
                     "more": len(rows) > limit}
        if valid_at is not None or view != "point":
            discovery["next_step"] = "Choose a relevant fact_key and repeat query_facts with that key and the same dates."
            if valid_at is not None:
                discovery["requested_valid_at"] = instant(valid_at, "valid_at")
        return discovery

    if valid_at is not None and view != "point":
        raise ValueError("valid_at applies only to a point query.")
    key = key_for(fact_key)
    series = db.execute("SELECT memory_id FROM fact_series WHERE fact_key = ?", (key,)).fetchone()
    result["fact_key"] = key
    if view == "point":
        when = instant(valid_at, "valid_at") if valid_at is not None else known
        row = at(db, series[0], when, known) if series else None
        return {**result, "valid_at": when, "status": "found" if row else "unknown", **(row or {})}

    rows = []
    if series:
        if view == "history":
            rows = db.execute(
                """SELECT * FROM fact_revisions WHERE memory_id = ? AND recorded_at <= ?
                   ORDER BY recorded_at LIMIT ? OFFSET ?""", (series[0], known, limit + 1, offset)).fetchall()
        else:
            rows = db.execute(VISIBLE + " ORDER BY r.valid_from LIMIT ? OFFSET ?",
                              (series[0], known, known, limit + 1, offset)).fetchall()
    entries = []
    for i, row in enumerate(rows[:limit]):
        next_start = rows[i + 1]["valid_from"] if i + 1 < len(rows) else None
        entries.append(effective(row, next_start) if view == "timeline" else dict(row))
    return {**result, "entries": entries, "more": len(rows) > limit}
