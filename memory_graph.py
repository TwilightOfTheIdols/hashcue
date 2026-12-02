"""Typed links and correction history for sections and whole memories."""

from collections import deque


SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_links (
    id INTEGER PRIMARY KEY,
    source_memory_id INTEGER NOT NULL REFERENCES memories(id),
    source_section_id INTEGER,
    target_memory_id INTEGER NOT NULL REFERENCES memories(id),
    target_section_id INTEGER,
    relation TEXT NOT NULL CHECK(relation IN ('part_of', 'references', 'derived_from', 'supersedes')),
    evidence TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(source_memory_id, source_section_id) REFERENCES sections(memory_id, id),
    FOREIGN KEY(target_memory_id, target_section_id) REFERENCES sections(memory_id, id),
    CHECK(source_memory_id <> target_memory_id OR ifnull(source_section_id, 0) <> ifnull(target_section_id, 0)),
    CHECK(relation <> 'supersedes' OR (source_section_id IS NULL) = (target_section_id IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS distinct_memory_links
    ON memory_links(source_memory_id, ifnull(source_section_id, 0), relation,
                    target_memory_id, ifnull(target_section_id, 0));
CREATE INDEX IF NOT EXISTS outgoing_memory_links
    ON memory_links(source_memory_id, relation, source_section_id);
CREATE INDEX IF NOT EXISTS incoming_memory_links
    ON memory_links(target_memory_id, relation, target_section_id);
CREATE UNIQUE INDEX IF NOT EXISTS single_memory_correction
    ON memory_links(target_memory_id, ifnull(target_section_id, 0)) WHERE relation = 'supersedes';
"""

RELATIONS = {"part_of", "references", "derived_from"}
Ref = tuple[int, int | None]


def ref_dict(ref: Ref):
    return {"memory_id": ref[0], "section_id": ref[1]}


def endpoint(link, side) -> Ref:
    return link[f"{side}_memory_id"], link[f"{side}_section_id"]


def describe(connection, ref):
    memory_id, section_id = ref
    if section_id is None:
        row = connection.execute("SELECT title, description, body FROM memories WHERE id = ?", (memory_id,)).fetchone()
        if row is None:
            raise ValueError(f"Memory {memory_id} does not exist.")
    else:
        row = connection.execute(
            """SELECT m.title, m.description, s.label AS section, s.body AS text
               FROM sections AS s JOIN memories AS m ON m.id = s.memory_id
               WHERE s.memory_id = ? AND s.id = ?""", ref,
        ).fetchone()
        if row is None:
            raise ValueError(f"Section {section_id} does not belong to memory {memory_id}.")
    return {**ref_dict(ref), **{key: value for key, value in dict(row).items() if value is not None}}


def successor(connection, ref):
    return connection.execute(
        """SELECT * FROM memory_links WHERE relation = 'supersedes'
           AND target_memory_id = ? AND target_section_id IS ?""", ref,
    ).fetchone()


def current(connection, ref: Ref) -> Ref:
    seen = set()
    while ref not in seen:
        seen.add(ref)
        # Replacing the whole record takes precedence over any old section, without guessing a successor section.
        link = successor(connection, (ref[0], None))
        if link is None and ref[1] is not None:
            link = successor(connection, ref)
        if link is None:
            return ref
        ref = endpoint(link, "source")
    raise ValueError("A correction cycle exists in the database.")


def add(connection, source, relation, target, evidence):
    if source == target:
        raise ValueError("A link must connect different records or sections.")
    if relation == "part_of":
        cycle = connection.execute(
            """WITH RECURSIVE ancestors(memory_id, section_id) AS (
                   SELECT ?, ? UNION
                   SELECT l.target_memory_id, l.target_section_id FROM memory_links AS l
                   JOIN ancestors AS a ON l.source_memory_id = a.memory_id AND l.source_section_id IS a.section_id
                   WHERE l.relation = 'part_of'
               ) SELECT 1 FROM ancestors WHERE memory_id = ? AND section_id IS ?""", (*target, *source),
        ).fetchone()
        if cycle:
            raise ValueError("This part_of link would create a containment cycle.")

    params = (*source, *target, relation)
    added = connection.execute(
        """INSERT INTO memory_links(source_memory_id, source_section_id, target_memory_id, target_section_id,
                                     relation, evidence) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
        (*params, evidence),
    ).rowcount == 1
    row = connection.execute(
        """SELECT * FROM memory_links WHERE source_memory_id = ? AND source_section_id IS ?
           AND target_memory_id = ? AND target_section_id IS ? AND relation = ?""", params,
    ).fetchone()
    if row is None:
        raise ValueError("That record already has a different correction.")
    return {**dict(row), "added": added}


def incident(connection, ref):
    return connection.execute(
        """SELECT * FROM memory_links WHERE
               (source_memory_id = ? AND (? IS NULL OR source_section_id IS NULL OR source_section_id = ?))
               OR (target_memory_id = ? AND (? IS NULL OR target_section_id IS NULL OR target_section_id = ?))
           ORDER BY CASE relation WHEN 'part_of' THEN 0 WHEN 'references' THEN 1 ELSE 2 END, id""",
        (ref[0], ref[1], ref[1], ref[0], ref[1], ref[1]),
    )


def origins(connection, ref, historical):
    if historical:
        yield ref
        return
    latest = current(connection, ref)
    pending = deque((latest, ref))
    seen = set()
    while pending:
        candidate = pending.popleft()
        if candidate in seen:
            continue
        seen.add(candidate)
        yield candidate
        previous = connection.execute(
            """SELECT target_memory_id, target_section_id FROM memory_links
               WHERE relation = 'supersedes' AND source_memory_id = ?
                 AND (? IS NULL OR source_section_id IS NULL OR source_section_id = ?)
               ORDER BY id""", (candidate[0], candidate[1], candidate[1]),
        )
        pending.extend(tuple(row) for row in previous)


def neighbors(connection, ref, historical=False, expandable=False):
    seen = set()
    for origin in origins(connection, ref, historical):
        for link in incident(connection, origin):
            relation = link["relation"]
            if expandable and relation not in {"part_of", "references"}:
                continue
            for direction, side, other in (("outgoing", "source", "target"), ("incoming", "target", "source")):
                local = endpoint(link, side)
                key = (link["id"], direction)
                if key in seen or local[0] != origin[0]:
                    continue
                if origin[1] is not None and local[1] not in (None, origin[1]):
                    continue
                seen.add(key)
                neighbor = endpoint(link, other)
                if not historical and relation not in {"derived_from", "supersedes"}:
                    neighbor = current(connection, neighbor)
                yield link, direction, neighbor
