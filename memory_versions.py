"""Permanent identities for whole memories. Physical note IDs remain valid revision handles."""
from datetime import datetime, timedelta

import memory_time as temporal


def migrate(db):
    """Called under BEGIN IMMEDIATE after legacy schema setup. Never rewrite original records."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='note_versions'").fetchone():
        return
    if "valid_from" not in {c["name"] for c in db.execute("PRAGMA table_info(memory_links)")}:
        db.execute("ALTER TABLE memory_links ADD COLUMN valid_from TEXT")
    db.execute("""CREATE TABLE note_versions(
        revision_id INTEGER PRIMARY KEY REFERENCES memories(id),
        memory_id INTEGER NOT NULL REFERENCES memories(id),
        recorded_at TEXT NOT NULL, valid_from TEXT NOT NULL,
        corrects_id INTEGER UNIQUE REFERENCES note_versions(revision_id),
        estimated INTEGER NOT NULL DEFAULT 0)""")
    db.execute("CREATE INDEX note_period ON note_versions(memory_id,valid_from,recorded_at)")
    db.execute("CREATE INDEX note_recorded ON note_versions(recorded_at)")
    db.execute("CREATE INDEX note_writes ON note_versions(memory_id, recorded_at)")
    # These are distinct from live graph edges. Either end can be bound to
    # one immutable state. Revision numbers are scoped to their memory.
    db.execute("""CREATE TABLE state_links(
        id INTEGER PRIMARY KEY, source INTEGER NOT NULL REFERENCES memories(id),
        target INTEGER NOT NULL REFERENCES memories(id), source_revision INTEGER,
        target_revision INTEGER, recorded_at TEXT NOT NULL, valid_from TEXT NOT NULL,
        valid_until TEXT, CHECK(source<>target),
        CHECK(valid_until IS NULL OR valid_from<valid_until))""")
    db.execute("CREATE INDEX state_out ON state_links(source,target)")
    db.execute("CREATE INDEX state_in ON state_links(target)")
    db.execute("""CREATE VIEW entry_versions AS
        SELECT n.memory_id,n.revision_id,n.recorded_at,n.valid_from,NULL AS valid_until,
               n.corrects_id,m.title,m.body,n.estimated
        FROM note_versions n JOIN memories m ON m.id=n.revision_id
        UNION ALL
        SELECT f.memory_id,f.revision_id,f.recorded_at,f.valid_from,f.valid_until,
               f.corrects_id,m.title,f.value,0
        FROM fact_revisions f JOIN memories m ON m.id=f.memory_id""")
    chains = db.execute("""SELECT target_memory_id,source_memory_id FROM memory_links
                           WHERE relation='supersedes' AND target_section_id IS NULL ORDER BY id""").fetchall()
    for old, new in chains:
        parent = ensure(db, old)
        register(db, new, parent["memory_id"], previous=parent, legacy=True)


def root(db, mid):
    row = db.execute("SELECT memory_id FROM note_versions WHERE revision_id=?", (mid,)).fetchone()
    return row[0] if row else mid


def clock(db, known_at=None):
    if known_at is not None:
        return temporal.instant(known_at, "known_at")
    latest = db.execute("SELECT max(recorded_at) FROM note_versions").fetchone()[0]
    return max(temporal.snapshot(db), latest or "")


def after(stamp):
    return temporal.stamp(datetime.fromisoformat(stamp) + timedelta(microseconds=1))


def register(db, rid, mid, *, previous=None, legacy=False, valid_from=None, corrects_id=None):
    estimated = False
    if legacy:
        created = db.execute("SELECT created_at FROM memories WHERE id=?", (rid,)).fetchone()[0]
        recorded = temporal.instant(created, "created_at") if created else clock(db)
        estimated = not created
    else:
        recorded = clock(db)
    if previous and recorded <= previous["recorded_at"]:
        recorded = after(previous["recorded_at"])
        estimated = legacy
    return db.execute("""INSERT INTO note_versions
        (revision_id,memory_id,recorded_at,valid_from,corrects_id,estimated)
        VALUES(?,?,?,?,?,?) RETURNING *""",
        (rid, mid, recorded, valid_from or recorded, corrects_id, estimated)).fetchone()


def ensure(db, rid):
    row = db.execute("SELECT * FROM note_versions WHERE revision_id=?", (rid,)).fetchone()
    return row or register(db, rid, rid, legacy=True)


def latest(db, mid):
    return db.execute("""SELECT * FROM note_versions WHERE memory_id=?
                         ORDER BY recorded_at DESC LIMIT 1""", (mid,)).fetchone()


def singleton(db, mid):
    row = db.execute("SELECT title,body,created_at FROM memories WHERE id=?", (mid,)).fetchone()
    if not row:
        raise ValueError("Unknown memory ID.")
    created = temporal.instant(row["created_at"], "created_at") if row["created_at"] else None
    return dict(memory_id=mid, revision_id=mid, title=row["title"], body=row["body"],
                valid_from=created, recorded_at=created, valid_until=None, corrects_id=None, estimated=not created)


# A correction removes the erroneous transition only at/after its recording time.
# For ordinary notes the physical snapshot doubles as the revision ID.
# Probe each unique corrects_id index directly. Correlating against the union
# view makes SQLite scan the entire history again for every revision.
VISIBLE = """SELECT v.* FROM entry_versions v
    WHERE v.memory_id=?1 AND v.recorded_at<=?2
    AND NOT EXISTS (SELECT 1 FROM note_versions c WHERE c.memory_id=v.memory_id
                    AND c.corrects_id=v.revision_id AND c.recorded_at<=?2)
    AND NOT EXISTS (SELECT 1 FROM fact_revisions c WHERE c.memory_id=v.memory_id
                    AND c.corrects_id=v.revision_id AND c.recorded_at<=?2)"""


def point(db, mid, when, known, rid=None):
    """Select the effective version, or the exact immutable revision even after correction."""
    if rid is None:
        row = db.execute(VISIBLE + " AND v.valid_from<=? ORDER BY v.valid_from DESC LIMIT 1",
                         (mid, known, when)).fetchone()
        if row and row["valid_until"] and row["valid_until"] <= when:
            return None
    else:
        row = db.execute("""SELECT * FROM entry_versions WHERE memory_id=? AND revision_id=?
                            AND recorded_at<=?""", (mid, rid, known)).fetchone()
    if row:
        return dict(row)
    if temporal.series_key(db, mid) or latest(db, mid):
        return None
    record = singleton(db, mid)
    if rid not in (None, mid) or (record["recorded_at"] or "") > known:
        return None
    if rid is None and (record["valid_from"] or "") > when:
        return None
    return record


def matching_title(db, title, status, *, include_managed=False):
    """Match the effective title even if a later rename has already been scheduled."""
    now = clock(db)
    rows = db.execute("""SELECT m.id, m.body, n.memory_id, n.valid_from FROM memories m
        LEFT JOIN note_versions n ON n.revision_id=m.id
        WHERE m.title=? COLLATE NOCASE AND m.status=?
          AND (? OR (NOT EXISTS (SELECT 1 FROM pending_mentions WHERE memory_id=m.id)
                 AND NOT EXISTS (SELECT 1 FROM people WHERE memory_id=m.id)))""",
        (title, status, include_managed))
    current, upcoming = {}, {}
    selected = {}
    for row in rows:
        mid = row["memory_id"]
        if mid is None:
            current[row["id"]] = row
            continue
        if mid not in selected:
            selected[mid] = point(db, mid, now, now)
        if selected[mid] and selected[mid]["revision_id"] == row["id"]:
            current[mid] = row
        elif row["valid_from"] > now and db.execute(
                VISIBLE + " AND v.revision_id=?", (mid, now, row["id"])).fetchone():
            upcoming[mid] = row
    return list((upcoming | current).values())


def check_revision(active, expected, valid_from=None):
    if expected is not None and (not active or active["revision_id"] != expected):
        if valid_from and not active:
            raise ValueError("No state at valid_from. Check history before inserting an earlier state "
                             "without expected_revision_id.")
        if valid_from:
            raise ValueError("Revision mismatch at valid_from. Read with valid_at set to that date "
                             "and verify its revision_id before editing.")
        raise ValueError("The memory changed. Read the current revision before editing.")


def original(db, mid, known):
    first = db.execute("""SELECT revision_id FROM entry_versions WHERE memory_id=? AND recorded_at<=?
                          ORDER BY recorded_at LIMIT 1""", (mid, known)).fetchone()
    return first[0] if first else None


def position(db, mid, recorded, known, *, dated):
    """One-based write order, including mistakes and scheduled writes known at the cutoff."""
    table = "fact_revisions" if dated else "note_versions"
    ordinal, total = db.execute(f"""
        SELECT count(*) FILTER (WHERE recorded_at <= ?), count(*)
        FROM {table} WHERE memory_id = ? AND recorded_at <= ?
    """, (recorded, mid, known)).fetchone()
    # Legacy singletons have no row in either revision table.
    return {"version": ordinal if total else 1, "versions": total or 1}


def describe(db, row, known, history=False):
    mid, rid = row["memory_id"], row["revision_id"]
    args = (mid, known)
    out = {k: v for k, v in row.items() if v is not None and (k!="estimated" or v)}
    for key, order, op in (("previous", "DESC", "<"), ("next", "ASC", ">")):
        adjacent = db.execute(VISIBLE + f" AND v.valid_from {op} ? ORDER BY v.valid_from {order} LIMIT 1",
                              (*args, row["valid_from"])).fetchone()
        if adjacent:
            out[key + "_revision_id"] = adjacent["revision_id"]
            if key=="next" and (not row["valid_until"] or adjacent["valid_from"]<row["valid_until"]):
                out["valid_until"] = adjacent["valid_from"]
    out["original_revision_id"] = original(db, mid, known) or rid
    if history:
        entries = db.execute("""SELECT revision_id,valid_from,valid_until,recorded_at,corrects_id,title,body
            FROM entry_versions WHERE memory_id=? AND recorded_at<=? ORDER BY recorded_at""",
            (mid, known)).fetchall()
        out["history"] = [dict(e) for e in entries] or [{k:row[k] for k in
                          ("revision_id","valid_from","recorded_at","valid_until","corrects_id","title","body")}]
        corrections = {e["corrects_id"]: e["revision_id"] for e in entries if e["corrects_id"]}
        following = None
        for entry in sorted(out["history"], key=lambda e: e["valid_from"], reverse=True):
            if entry["revision_id"] in corrections:
                entry["corrected_by"] = corrections[entry["revision_id"]]
                continue
            if following and (not entry["valid_until"] or following < entry["valid_until"]):
                entry["valid_until"] = following
            following = entry["valid_from"]
    return out


def bind(db, mid, revision, target, target_revision, state_only, until, now):
    """Time-bounded or revision-bound reference, alongside ordinary live links."""
    target = root(db, target)
    source_revision = revision["revision_id"] if state_only else None
    start, end = temporal.interval(revision["valid_from"], until)
    if mid == target:
        raise ValueError("Cannot reference the same identity.")
    if not db.execute("SELECT 1 FROM memories WHERE id=? AND status='active'", (target,)).fetchone():
        raise ValueError("Invalid or unconfirmed target.")
    if target_revision is not None and not point(db, target, start, now, target_revision):
        raise ValueError("The cited revision does not belong to that memory.")
    args = (mid, target, source_revision, target_revision, start, end)
    if not db.execute("""SELECT 1 FROM state_links WHERE source=? AND target=? AND source_revision IS ?
                         AND target_revision IS ? AND valid_from=? AND valid_until IS ?""", args).fetchone():
        db.execute("""INSERT INTO state_links(source,target,source_revision,target_revision,valid_from,
                      valid_until,recorded_at) VALUES (?,?,?,?,?,?,?)""", (*args, now))


def relationships(db, row, when, known, limit=20):
    """Project both endpoints under a single effective/knowledge cutoff."""
    mid = row["memory_id"]
    members = "SELECT ? UNION ALL SELECT revision_id FROM note_versions WHERE memory_id=?"
    edges = db.execute(f"""SELECT * FROM memory_links WHERE relation!='supersedes' AND
        (source_memory_id IN ({members}) OR target_memory_id IN ({members})) ORDER BY id""", (mid,)*4)
    links = []

    def include(source, target, relation, source_rev=None, target_rev=None):
        outgoing = mid == source
        local, other = (source_rev, target_rev) if outgoing else (target_rev, source_rev)
        if local is not None and local != row["revision_id"]:
            return
        neighbor = target if outgoing else source
        # A pinned target is always the cited snapshot. A scoped source
        # participates in reverse lookup only while that snapshot is active.
        selected = point(db, neighbor, when, known, other if outgoing else None)
        if not selected or (not outgoing and other is not None and selected["revision_id"] != other):
            return
        result = dict(memory_id=neighbor, title=selected["title"], relation=relation,
                      direction="outgoing" if outgoing else "incoming")
        if other is not None:
            result.update(revision_id=other, pinned=True)
        if local is not None:
            result["state_only"] = True
        links.append(result)

    for edge in edges:
        created = edge["created_at"]
        if "T" not in created:
            created = created.replace(" ", "T")+".000000Z"
        if created > known or (edge["valid_from"] or created) > when:
            continue
        a, b = edge["source_memory_id"], edge["target_memory_id"]
        include(root(db, a), root(db, b), edge["relation"],
                target_rev=b if edge["relation"]=="derived_from" else None)
        if len(links)>limit:
            break
    for edge in db.execute("""SELECT * FROM state_links WHERE (source=? OR target=?) AND recorded_at<=?
                              AND valid_from<=? AND (valid_until IS NULL OR valid_until>?)""",
                           (mid, mid, known, when, when)):
        include(edge["source"],edge["target"],"references",edge["source_revision"],edge["target_revision"])
        if len(links)>limit:
            break
    return dict(links=links[:limit], more_links=len(links)>limit)
