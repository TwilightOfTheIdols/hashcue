"""Common identity and lifecycle. Specialized indexes are optional projections."""
import memory_graph as graph

GUIDE = (
    "Use remember for any subject, recall to find IDs, and read to verify content and links. "
    "For edits, recall and read first, then pass edit_id and complete updated content. "
    "Reuse the same edit_id and title for every change on a dated timeline, with valid_from. "
    "On needs_review read likely matches. For a repeat use the existing ID and stop. "
    "For a change edit that ID. Separate events or subjects may sound similar. "
    "Only retry with separate_token when distinct. Ask if unsure. "
    "For links, recall the parent first. Never guess an ID. Pending items are unconfirmed."
)


def migrate(db):
    """Caller holds BEGIN IMMEDIATE. Never call an embedding service at database open."""
    columns = {r["name"] for r in db.execute("PRAGMA table_info(memories)")}
    if "status" not in columns:
        db.execute("""ALTER TABLE memories ADD COLUMN status TEXT NOT NULL DEFAULT 'active'
                      CHECK(status IN ('active','pending','retracted'))""")
    if "created_at" not in columns:
        db.execute("ALTER TABLE memories ADD COLUMN created_at TEXT")
    db.execute("""CREATE TRIGGER IF NOT EXISTS stamp_memory AFTER INSERT ON memories
                  WHEN NEW.created_at IS NULL BEGIN
                  UPDATE memories SET created_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=NEW.id;
                  END""")
    db.execute("CREATE INDEX IF NOT EXISTS memory_status ON memories(status,id)")
    db.execute("CREATE INDEX IF NOT EXISTS memory_title ON memories(title COLLATE NOCASE)")
    for table in ("people", "pending_mentions"):
        if "memory_id" not in {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}:
            db.execute(f"ALTER TABLE {table} ADD COLUMN memory_id INTEGER REFERENCES memories(id)")
        db.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {table}_memory ON {table}(memory_id)")
    # Preserve old numeric IDs. Backfilled identities are reachable via the existing
    # indexed timelines, without creating synthetic embeddings on migration.
    for row in db.execute("SELECT * FROM people WHERE memory_id IS NULL").fetchall():
        mid = db.execute("INSERT INTO memories(title,body,created_at) VALUES (?,?,?)",
                         (row["name"], row["role"] or row["name"], row["created_at"])).lastrowid
        db.execute("UPDATE people SET memory_id=? WHERE id=?", (mid, row["id"]))
        prefix = f"@person/{row['id']}/"
        for series, key in db.execute("SELECT memory_id,fact_key FROM fact_series WHERE fact_key GLOB ?",
                                      (prefix+"*",)):
            graph.add(db, (mid, None), "references", (series, None), key[len(prefix):])
    for row in db.execute("SELECT * FROM pending_mentions WHERE memory_id IS NULL").fetchall():
        bind_pending(db, row)


def bind_pending(db, row):
    status = "retracted" if row["resolved_revision_id"] else "pending"
    mid = db.execute("INSERT INTO memories(title,body,status,created_at) VALUES (?,?,?,?)",
                     (row["subject"], row["evidence"], status, row["created_at"])).lastrowid
    db.execute("UPDATE pending_mentions SET memory_id=? WHERE id=?", (mid, row["id"]))
    return mid


def state(db, mid):
    row = db.execute("SELECT status FROM memories WHERE id=?", (mid,)).fetchone()
    if not row:
        raise ValueError(f"No such memory {mid}.")
    return row[0]


def active(db, mid):
    if state(db, mid) != "active":
        raise ValueError("Only confirmed memories can be linked, indexed or edited.")


def editable(db, mid):
    active(db, mid)
    if db.execute("SELECT 1 FROM people WHERE memory_id=?", (mid,)).fetchone():
        raise ValueError("This identity is managed by the name resolver. Edit its linked observations.")


def connect(db, mid, parent, reference, evidence, valid_from=None, recorded_at=None):
    for target, relation in ((parent, "part_of"), (reference, "references")):
        if target is not None:
            active(db, target)
            target = graph.current(db, (target, None))
            if not any(edge["relation"] == relation and direction == "outgoing" and neighbor == target
                       for edge, direction, neighbor in graph.neighbors(db, (mid, None))):
                edge = graph.add(db, (mid, None), relation, target, evidence)
                if valid_from and edge["added"]:
                    db.execute("UPDATE memory_links SET valid_from=?, created_at=coalesce(?,created_at) WHERE id=?",
                               (valid_from, recorded_at, edge["id"]))
