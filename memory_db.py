from contextlib import closing
from itertools import islice
from pathlib import Path
import json
import math
import sqlite3

import numpy as np

import memory_graph as graph
import memory_people as people
import memory_review as review
import memory_time as temporal
import memory_universal as universal
import memory_versions as versions
from memory_safety import identifiers
from ollama_local import EMBEDDING_MODEL, embed
from vector_index import AliasLookup, CandidateSearch, DuplicateIndex


DEFAULT_DB = Path(__file__).resolve().parent / "memory.sqlite3"
DUPLICATE_COSINE = 0.84
FACET_CLOSE = 0.55
ADAPTIVE_SCORE_GAP = 0.06
QUERY_INSTRUCTION = "Given a cue from a conversation, retrieve relevant saved memories."
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT,
    body TEXT
);
CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY,
    memory_id INTEGER NOT NULL REFERENCES memories(id),
    label TEXT NOT NULL,
    body TEXT NOT NULL,
    UNIQUE(memory_id, label),
    UNIQUE(memory_id, id)
);
CREATE TABLE IF NOT EXISTS cues (
    id INTEGER PRIMARY KEY,
    memory_id INTEGER NOT NULL REFERENCES memories(id),
    section_id INTEGER,
    cue_text TEXT NOT NULL,
    source TEXT,
    vector TEXT NOT NULL,
    FOREIGN KEY(memory_id, section_id) REFERENCES sections(memory_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS distinct_cues
    ON cues(memory_id, ifnull(section_id, 0), cue_text COLLATE NOCASE, (source IS NULL));
CREATE INDEX IF NOT EXISTS saved_aliases_by_id ON cues(id) WHERE source IS NOT NULL;
"""


def required_text(value, label):
    value = value.strip()
    if not value:
        raise ValueError(f"{label} must contain text.")
    return value


def unit_vector(vector):
    length = math.hypot(*vector)
    if not length or not math.isfinite(length):
        raise ValueError("The embedding model returned an invalid vector.")
    return [value / length for value in vector]


def encode_vector(vector):
    return np.asarray(vector, dtype="<f4").tobytes()


def decode_vector(value):
    if isinstance(value, bytes):
        return np.frombuffer(value, dtype="<f4")
    # Databases created by the original prototype stored vectors as JSON text.
    return np.asarray(json.loads(value), dtype="<f4")


def normalized_sections(sections):
    return sorted((" ".join(label.casefold().split()), " ".join(body.split())) for label, body in sections)


def reciprocal_ranks(signal):
    ranks = np.empty(len(signal), dtype=np.int32)
    ranks[np.argsort(-signal, kind="stable")] = np.arange(1, len(signal) + 1)
    return 21 / (20 + ranks)


def prepare_record(title, sections, description=None, body=None):
    title = required_text(title, "Title")
    description = required_text(description, "Description") if description is not None else None
    body = required_text(body, "Body") if body is not None else None
    cleaned = [
        (required_text(label, "Section label"), required_text(body, "Section body"))
        for label, body in (sections or {}).items()
    ]
    if not body and not cleaned:
        raise ValueError("Provide a Markdown body or at least one section.")
    if len({label.casefold() for label, _ in cleaned}) != len(cleaned):
        raise ValueError("Use unique section labels.")
    section_texts = [f"{label}: {body}" for label, body in cleaned]
    summary = description or "\n".join(part for part in [body, *section_texts] if part)
    texts = [f"{title}\n{summary}", *section_texts]
    return title, cleaned, description, body, texts


def insert_record(connection, title, sections, description, body, texts, vectors):
    memory_id = connection.execute(
        "INSERT INTO memories(title, description, body) VALUES (?, ?, ?)", (title, description, body),
    ).lastrowid
    section_ids = [None]
    for label, body in sections:
        section_ids.append(connection.execute(
            "INSERT INTO sections(memory_id, label, body) VALUES (?, ?, ?)", (memory_id, label, body),
        ).lastrowid)
    connection.executemany(
        "INSERT INTO cues(memory_id, section_id, cue_text, vector) VALUES (?, ?, ?, ?)",
        ((memory_id, section_id, text, encode_vector(vector))
         for section_id, text, vector in zip(section_ids, texts, vectors, strict=True)),
    )
    return memory_id, section_ids[1:]


def pack_search_matrix(rows, revisions=()):
    groups = np.asarray([row["memory_id"] for row in rows])
    starts = np.r_[0, np.flatnonzero(groups[1:] != groups[:-1]) + 1]
    if revisions:
        # Each dated value competes as a primary result for the same title cue.
        # recall already deduplicates permanent IDs after ranking.
        starts = np.r_[starts, np.arange(len(rows), len(rows) + len(revisions))]
        rows.extend(revisions)
    cue_ids = [row["id"] for row in rows]
    matrix = np.stack([decode_vector(row["vector"]) for row in rows])
    aliases = AliasLookup()
    for index, row in enumerate(rows):
        if row["alias"]:
            aliases.add(index, row["alias"])
    return cue_ids, starts, matrix, aliases


class MemoryStore:
    def __init__(self, path=DEFAULT_DB):
        self.path = Path(path)
        self._search_cache = {}
        self._identifier_cache = None
        self._duplicates = DuplicateIndex()
        self._write_index = DuplicateIndex(universal=True)
        self._candidate_search = CandidateSearch(decode_vector)
        with closing(self.connect()) as connection, connection:
            connection.executescript(SCHEMA + graph.SCHEMA + temporal.SCHEMA + people.SCHEMA)
            connection.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(memories)")}
            for column in ("description", "body"):
                if column not in columns:
                    connection.execute(f"ALTER TABLE memories ADD COLUMN {column} TEXT")
            connection.execute(
                "INSERT OR IGNORE INTO settings VALUES ('embedding_model', ?)",
                (EMBEDDING_MODEL,),
            )
            saved_model = connection.execute(
                "SELECT value FROM settings WHERE name = 'embedding_model'"
            ).fetchone()[0]
            if saved_model != EMBEDDING_MODEL:
                raise ValueError(f"This database was indexed with {saved_model}.")
            universal.migrate(connection)
            versions.migrate(connection)

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def record_fact(self, fact_key, value, valid_from, evidence, *, valid_until=None, corrects_id=None):
        """Index the stable subject once. Changing values live only in the revision log."""
        key = temporal.key_for(fact_key)
        if key.startswith(("@person/", "@memory/")):
            raise ValueError("Use the original observation or memory interface for this timeline.")
        value = required_text(value, "Value")
        evidence = required_text(evidence, "Evidence")
        start, end = temporal.interval(valid_from, valid_until)
        title = " ".join(key.replace(".", " ").replace("_", " ").split())

        def lookup(db):
            return db.execute("SELECT memory_id FROM fact_series WHERE fact_key = ?", (key,)).fetchone()

        with closing(self.connect()) as db:
            existing = lookup(db)
        if existing is None:
            if corrects_id is not None:
                raise ValueError("corrects_id must identify a revision of this fact_key.")
            vector = unit_vector(embed([title])[0])
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            # A concurrent writer may have created this series during embedding.
            series = existing or lookup(db)
            if series:
                memory_id = series[0]
            else:
                memory_id, _ = insert_record(db, title, [], None, None, [title], [vector])
                db.execute("INSERT INTO fact_series(memory_id, fact_key) VALUES (?, ?)", (memory_id, key))
            return {"fact_key": key, **temporal.append(db, memory_id, value, start, end, evidence, corrects_id)}

    def query_facts(self, fact_key=None, *, valid_at=None, known_at=None, view="point", limit=50, offset=0):
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            return temporal.query(db, fact_key, valid_at, known_at, view, limit, offset)

    def lookup_person(self, subject, property_name, *, valid_at=None, known_at=None):
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            return people.lookup(db, subject, property_name, valid_at, known_at)

    def record_observation(self, subject, property_name, value, valid_from, evidence, *,
                           observation_id=None, clarification=None):
        """Resolve under the write lock and commit the subject and revision together."""
        if property_name not in people.PROPERTIES:
            raise ValueError("Unsupported person property.")
        subject = people.quoted_subject(required_text(subject, "Subject"))
        value = required_text(value, "Value")
        evidence = required_text(evidence, "Evidence")
        start = temporal.instant(valid_from, "valid_from")
        if observation_id is None and (len(valid_from) != 10 or not people.literal(evidence, valid_from)):
            raise ValueError("Copy a YYYY-MM-DD date from the evidence.")
        if not people.literal(evidence, value):
            raise ValueError("Quote the exact value in evidence.")
        source = required_text(clarification, "Clarification") if observation_id is not None else evidence
        name, roles = people.parse(subject, source)
        args = (subject, property_name, value, start, evidence)

        def lookup(db, person):
            if person:
                return db.execute("SELECT memory_id FROM fact_series WHERE fact_key=?",
                                  (people.fact_key(person, property_name),)).fetchone()

        def identify(db):
            person, candidates, new = people.resolve(db, name, roles)
            if people.shortened(name, source, person, candidates):
                return None, candidates, False
            return person, candidates, new

        with closing(self.connect()) as db:
            person, _, new = identify(db)
            title = f"{person['name'] if person else name.title()} {property_name.replace('.', ' ')}"
            needs_vector = (person or new) and not lookup(db, person)
        vector = unit_vector(embed([title])[0]) if needs_vector else None
        identity_vector = unit_vector(embed([name.title()])[0]) if new else None
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            person, candidates, new = identify(db)
            if observation_id is not None:
                row = db.execute("SELECT * FROM pending_mentions WHERE id=?", (observation_id,)).fetchone()
                if not row or row["resolved_revision_id"]:
                    raise ValueError("No open observation with that ID.")
                if (property_name, value, start, evidence) != tuple(row[k] for k in
                        ("property_name", "value", "valid_from", "evidence")):
                    raise ValueError("The pending observation does not match.")
                original, _ = people.parse(row["subject"], evidence)
                if people.literal(source, evidence):
                    raise ValueError("A separate user clarification is required.")
                if not person or person["normalized"] != name or original.split()[0] != person["first_name"]:
                    raise ValueError("Clarify with the matching person's full name.")
            else:
                previous = people.prior_pending(db, args)
                if previous:
                    return previous
            if new:
                if identity_vector is None:
                    raise ValueError("Identity changed during this write. Retry the observation.")
                person = db.execute(
                    """INSERT INTO people(name,first_name,normalized,role,created_at)
                       VALUES (?,?,?,?,?) RETURNING *""",
                    (name.title(), name.split()[0], name, roles[0] if roles else "", temporal.snapshot(db)),
                ).fetchone()
            if not person:
                receipt = people.pending(db, args, candidates)
                pending = db.execute("SELECT * FROM pending_mentions WHERE id=?",
                                     (receipt["observation_id"],)).fetchone()
                universal.bind_pending(db, pending)
                return receipt
            key = people.fact_key(person, property_name)
            series = lookup(db, person)
            if series:
                memory_id = series[0]
            else:
                if vector is None:
                    raise ValueError("Identity changed during this write. Retry the observation.")
                memory_id, _ = insert_record(db, title, [], None, None, [title], [vector])
                db.execute("INSERT INTO fact_series(memory_id, fact_key) VALUES (?, ?)", (memory_id, key))
            result = temporal.append(db, memory_id, value, start, None, evidence, None)
            if new:
                # Tie visibility to the actual revision, even under a coarse or backwards clock.
                anchor, _ = insert_record(db, person["name"], [], None, person["role"] or person["name"],
                                          [person["name"]], [identity_vector])
                db.execute("UPDATE people SET memory_id=?,created_at=? WHERE id=?",
                           (anchor, result["recorded_at"], person["id"]))
                db.execute("UPDATE memories SET created_at=? WHERE id=?", (result["recorded_at"], anchor))
            else:
                anchor = person["memory_id"]
            graph.add(db, (anchor, None), "references", (memory_id, None), property_name)
            if observation_id is not None:
                db.execute("UPDATE memories SET status='retracted' WHERE id=?", (row["memory_id"],))
                db.execute("UPDATE pending_mentions SET resolved_revision_id=?, clarification=? WHERE id=?",
                           (result["revision_id"], clarification, observation_id))
            return {"name": person["name"], "role": person["role"], "property_name": property_name, **result}

    def pending_observations(self, after_id=0, limit=20):
        if after_id < 0 or not 1 <= limit <= 100:
            raise ValueError("Use a nonnegative after_id and a limit of 1-100.")
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT id AS observation_id, subject, property_name, value, valid_from,
                                        evidence, candidates FROM pending_mentions
                                 WHERE resolved_revision_id IS NULL AND id > ? ORDER BY id LIMIT ?""",
                              (after_id, limit + 1)).fetchall()
        return {"observations": [{**dict(row), "candidates": json.loads(row["candidates"])}
                                 for row in rows[:limit]], "more": len(rows) > limit}

    def resolve_observation(self, observation_id, subject, clarification):
        clarification = required_text(clarification, "Clarification")
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM pending_mentions WHERE id=?", (observation_id,)).fetchone()
        if not row:
            raise ValueError("Unknown pending observation.")
        return self.record_observation(subject, row["property_name"], row["value"], row["valid_from"],
                                       row["evidence"], observation_id=observation_id, clarification=clarification)

    def save_entry(self, title, content, *, edit_id=None, part_of=None, references=None,
                   pending=False, valid_from=None, corrects_id=None, expected_revision_id=None,
                   references_revision=None, state_only=False, link_until=None, separate_token=None,
                   distinct_from=None):
        """Atomic title, content and links. Only an explicit edit may replace a record.

        An importer can rule out one known permanent ID with distinct_from.
        Only similarity to that identity is ignored. No relationship is stored.
        """
        title = required_text(title, "Title")
        content = required_text(content, "Content")
        start = temporal.instant(valid_from, "valid_from") if valid_from is not None else None
        if (separate_token is not None or distinct_from is not None) and (pending or edit_id is not None):
            raise ValueError("separate_token and distinct_from only apply to new memories.")
        if distinct_from is not None and type(distinct_from) is not int:
            raise ValueError("distinct_from requires a memory ID.")
        if pending and any(v is not None for v in (edit_id, part_of, references, start, corrects_id,
                                                     expected_revision_id, references_revision, link_until)):
            raise ValueError("Pending memories must be unlinked. Confirm the content before linking.")
        if expected_revision_id is not None and edit_id is None:
            raise ValueError("expected_revision_id requires edit_id.")
        scoped = state_only or references_revision is not None or link_until is not None
        if scoped and references is None:
            raise ValueError("Specify references for a scoped link.")
        if corrects_id is not None and (edit_id is None or not start):
            if edit_id is None and not start:
                raise ValueError("For an ordinary correction, retry with edit_id set to the memory_id you read. "
                                 "Omit corrects_id. Only dated changes use revision IDs.")
            raise ValueError("Fix a dated revision with edit_id, valid_from and corrects_id.")
        key = None
        if edit_id is not None:
            with closing(self.connect()) as db:
                status = universal.state(db, edit_id)
                key = temporal.series_key(db, edit_id)
                if status == "active" and key is None:
                    universal.editable(db, edit_id)
                    if db.execute("SELECT 1 FROM sections WHERE memory_id=?", (edit_id,)).fetchone():
                        raise ValueError("Use the section editor for a memory with sections.")
            if key and key.startswith("@person/"):
                raise ValueError("Use the person resolver for managed observations.")
        body_text = f"{title}\n{content}"
        new_timeline = start is not None and edit_id is None
        text = title if new_timeline else body_text
        vector = dated_vector = None
        if new_timeline:
            # Keep title-only duplicate detection. Batch both keys in one request.
            vector, value = map(unit_vector, embed([title, body_text]))
            dated_vector = encode_vector(value)
        elif key and key.startswith("@memory/"):
            dated_vector = encode_vector(unit_vector(embed([body_text])[0]))
        elif not pending and not key:
            vector = unit_vector(embed([text])[0])
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            def finish(mid, rev, outcome):
                rid = rev["revision_id"]
                source = mid if temporal.series_key(db, mid) else rid
                written = versions.clock(db) if outcome == "already_saved" else rev["recorded_at"]
                before = db.total_changes
                universal.connect(db, source, part_of, None if scoped else references, content,
                                  valid_from=rev["valid_from"], recorded_at=written)
                if scoped:
                    versions.bind(db, mid, rev, references, references_revision, state_only, link_until, written)
                # A retry may acknowledge an identical write, but a stale client
                # must never be able to change a link through the retry path.
                if outcome == "already_saved" and db.total_changes != before:
                    versions.check_revision(rev, expected_revision_id)
                return dict(status=outcome, memory_id=mid, revision_id=rid, title=title,
                            valid_from=rev["valid_from"], recorded_at=rev["recorded_at"])

            if edit_id is None:
                for target in (part_of, references, distinct_from):
                    if target is not None:
                        universal.active(db, target)
                same = versions.matching_title(db, title, "pending" if pending else "active")
                if pending:
                    mid = next((r["id"] for r in same if r["body"] == content), None)
                    if not mid:
                        mid = db.execute("INSERT INTO memories(title,body,status) VALUES (?,?,'pending')",
                                         (title, content)).lastrowid
                    return {"status": "pending", "memory_id": mid, "title": title}
                held = db.execute("""SELECT id FROM memories WHERE title=? COLLATE NOCASE
                                     AND status='pending' AND body=?""", (title, content)).fetchone()
                if held:
                    return {"status": "needs_review", "memory_id": held["id"],
                            "message": "Already pending. Confirm with edit_id only after clarification."}
                if same:
                    if len(same) != 1:
                        raise ValueError("Several memories share that title. Read before editing.")
                    old = same[0]
                    mid = old["id"]
                    series = temporal.series_key(db, mid)
                    if not series and not start and old["body"] == content and (
                            not old["valid_from"] or old["valid_from"] <= versions.clock(db)):
                        version = versions.ensure(db, mid)
                        return finish(version["memory_id"], version, "already_saved")
                    if series and start:
                        revision = temporal.at(db, mid, start, temporal.snapshot(db))
                        if revision and revision["valid_from"] == start and revision["value"] == content:
                            return finish(mid, revision, "already_saved")
                # The vector was computed outside the transaction. Refresh the
                # index here so writers that just committed are visible too.
                self._write_index.refresh(db, decode_vector)
                proposal = dict(title=title, content=content, valid_from=start, part_of=part_of,
                                references=references, references_revision=references_revision,
                                state_only=state_only, link_until=link_until)
                if distinct_from is not None:
                    proposal["distinct_from"] = distinct_from
                decision = review.check(db, self._write_index, vector, proposal, separate_token,
                                        versions.root(db, mid) if same else None)
                if decision:
                    return decision
                mid, _ = insert_record(db, title, [], None, None if start else content, [text], [vector])
                if start:
                    db.execute("INSERT INTO fact_series VALUES (?,?)", (mid, f"@memory/{mid}"))
                status = "saved"
            else:
                mid = edit_id
                row = db.execute("SELECT * FROM memories WHERE id=?", (mid,)).fetchone()
                if row["status"] == "pending":
                    if db.execute("SELECT 1 FROM pending_mentions WHERE memory_id=?", (mid,)).fetchone():
                        raise ValueError("Use resolve_observation for this identity clarification.")
                    if (title, content) != (row["title"], row["body"]) or start:
                        raise ValueError("Confirm a pending memory with its exact title and content.")
                    if versions.matching_title(db, title, "active", include_managed=True):
                        raise ValueError("A current memory already has this title. Review it before confirming.")
                    db.execute("UPDATE memories SET status='active' WHERE id=?", (mid,))
                    db.execute("INSERT INTO cues(memory_id,cue_text,vector) VALUES (?,?,?)",
                               (mid, text, encode_vector(vector)))
                    status = "confirmed"
                elif row["status"] == "active" and not key:
                    universal.editable(db, mid)
                    canonical = versions.ensure(db, mid)["memory_id"]
                    latest = versions.latest(db, canonical)
                    now = versions.clock(db)
                    active = versions.point(db, canonical, start or now, now)
                    if (active and active["title"] == title and active["body"] == content
                            and (not start or active["valid_from"] == start)
                            and (not corrects_id or active["corrects_id"] == corrects_id)):
                        return finish(canonical, active, "already_saved")
                    versions.check_revision(active, expected_revision_id, start)
                    if mid != canonical and mid != latest["revision_id"]:
                        raise ValueError("Stale revision. Read the permanent memory ID before editing.")
                    if corrects_id is not None:
                        if not db.execute(versions.VISIBLE+" AND v.revision_id=?",
                                          (canonical, now, corrects_id)).fetchone():
                            raise ValueError("That revision is missing or already corrected.")
                    if start and active and active["valid_from"] == start and corrects_id != active["revision_id"]:
                        raise ValueError("That date already has a state. Specify corrects_id to replace it.")
                    previous = latest["revision_id"]
                    if db.execute("SELECT 1 FROM sections WHERE memory_id=?", (previous,)).fetchone():
                        raise ValueError("Use the section editor for a memory with sections.")
                    rid, _ = insert_record(db, title, [], None, content, [text], [vector])
                    rev = versions.register(db, rid, canonical, previous=latest, valid_from=start,
                                            corrects_id=corrects_id)
                    graph.add(db, (rid, None), "supersedes", (previous, None), content)
                    return finish(canonical, rev, "corrected")
                elif row["status"] != "active" or not key or row["title"] != title:
                    raise ValueError("Read the current memory and preserve the timeline title.")
            if start or key:
                now = versions.clock(db)
                if not start or expected_revision_id is not None:
                    active = temporal.at(db, mid, start or now, now)
                    versions.check_revision(active, expected_revision_id, start)
                    if not start and active and active["value"] == content:
                        return finish(mid, active, "already_saved")
                revision = temporal.append(db, mid, content, start or now, None, content, corrects_id)
                if dated_vector is not None:
                    db.execute("INSERT OR IGNORE INTO revision_vectors VALUES (?,?)",
                               (revision["revision_id"], dated_vector))
                return finish(mid, revision, revision["status"])
            return finish(mid, versions.register(db, mid, mid), status)

    def read_entry(self, memory_id, *, revision_id=None, valid_at=None, known_at=None,
                   history=False, historical=False):
        """Stable public ID plus an exact state, with both axes of time applied to its links."""
        if (historical or revision_id is not None) and valid_at is not None:
            raise ValueError("Choose an exact revision or valid_at.")
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            universal.active(db, memory_id)
            mid = versions.root(db, memory_id)
            known = versions.clock(db, known_at)
            when = temporal.instant(valid_at, "valid_at") if valid_at is not None else known
            key = temporal.series_key(db, mid)
            if historical and revision_id is None:
                revision_id = versions.original(db, mid, known) if key else memory_id
            row = versions.point(db, mid, when, known, revision_id)
            if row and not row["recorded_at"] and (valid_at is not None or known_at is not None):
                return {"status": "unknown"}
            if not row:
                if history and revision_id is None:
                    first = versions.original(db, mid, known)
                    if first:
                        original = versions.point(db, mid, when, known, first)
                        return {"status": "unknown", "memory_id": mid,
                                "history": versions.describe(db, original, known, True)["history"]}
                return {"status": "unknown"}
            entry = versions.describe(db, row, known, history)
            entry.update(versions.position(db, mid, row["recorded_at"], known, dated=bool(key)))
            if not key:
                explicit = revision_id is not None or valid_at is not None or known_at is not None
                head = versions.latest(db, mid)
                exact = explicit or (head is not None and head["revision_id"] != row["revision_id"])
                raw = self._read_at(db, (row["revision_id"], None), historical=exact)
                for field in ("sections", "description"):
                    if raw.get(field):
                        entry[field] = raw[field]
                entry["original_id"] = mid
            if revision_id is not None:
                when = row["valid_from"] or known
            entry.update(versions.relationships(db, row, when, known))
            if not entry["more_links"]:
                del entry["more_links"]
            return entry

    def pending_entries(self, after_id=0, limit=20):
        if after_id < 0 or not 1 <= limit <= 100:
            raise ValueError("Use a nonnegative after_id and a limit of 1-100.")
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT id AS memory_id,title,body AS content,status FROM memories
                                 WHERE status='pending' AND id>? ORDER BY id LIMIT ?""",
                              (after_id, limit + 1)).fetchall()
        return {"pending": [dict(r) for r in rows[:limit]], "more": len(rows) > limit}

    def remember(self, title, sections=None, save_if_similar=False, *, description=None, body=None,
                 require_distinction=False, distinct_from_memory_id=None, distinction=None):
        title, cleaned, description, body, texts = prepare_record(title, sections, description, body)
        vectors = [unit_vector(vector) for vector in embed(texts)]

        with closing(self.connect()) as connection, connection:
            # Serialize the duplicate check with insertion so retries cannot race each other.
            connection.execute("BEGIN IMMEDIATE")
            self._duplicates.refresh(connection, decode_vector)
            ranked = self._duplicates.nearest(vectors[0])
            similar = [
                {"memory_id": mid, "title": name, "score": round(score, 4)}
                for score, mid, name in ranked
            ]

            proposed_sections = normalized_sections(cleaned)
            normalized_title = self._duplicates.title_key(title)
            memory_id = None
            for candidate in self._duplicates.by_title.get(normalized_title, ()):
                if connection.execute("SELECT body FROM memories WHERE id = ?", (candidate,)).fetchone()[0] != body:
                    continue
                existing_sections = connection.execute(
                    "SELECT label, body FROM sections WHERE memory_id = ?", (candidate,)
                )
                if normalized_sections(existing_sections) == proposed_sections:
                    memory_id = candidate
                    break

            status = "already_saved"
            if memory_id is None:
                if ranked and ranked[0][0] >= DUPLICATE_COSINE:
                    if not save_if_similar:
                        return {"status": "possible_duplicate", "similar_memories": similar}
                    if require_distinction:
                        closest = graph.current(connection, (ranked[0][1], None))[0]
                        if distinct_from_memory_id != closest or not (distinction or "").strip():
                            return {"status": "possible_duplicate", "similar_memories": similar,
                                    "override_requires": {"distinct_from_memory_id": closest,
                                                          "distinction": "State the factual difference after reading this record."}}
                status = "saved"
                memory_id, _ = insert_record(connection, title, cleaned, description, body, texts, vectors)
        return {"status": status, **self.read(memory_id), "similar_memories": similar}

    def add_cue(self, memory_id, section_id, cue, source):
        cue = required_text(cue, "Cue")
        source = required_text(source, "Source")
        with closing(self.connect()) as connection:
            universal.active(connection, memory_id)
            graph.describe(connection, (memory_id, section_id))

        vector = encode_vector(unit_vector(embed([cue])[0]))
        with closing(self.connect()) as connection, connection:
            added = connection.execute(
                """INSERT INTO cues(memory_id, section_id, cue_text, source, vector)
                   VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                (memory_id, section_id, cue, source, vector),
            ).rowcount == 1
        return {"memory_id": memory_id, "section_id": section_id, "cue": cue, "added": added}

    def link(self, source, relation, target, evidence):
        if relation not in graph.RELATIONS:
            raise ValueError("Use part_of, references, or derived_from. Use correct_memory for a correction.")
        evidence = required_text(evidence, "Evidence")
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            universal.active(connection, source[0])
            universal.active(connection, target[0])
            graph.describe(connection, source)
            graph.describe(connection, target)
            if relation == "derived_from" and temporal.series_key(connection, target[0]):
                raise ValueError("A changing fact is a live subject. Cite a dated note or use references.")
            return graph.add(connection, source, relation, target, evidence)

    def correct(self, previous, title, sections, evidence, *, description=None, body=None,
                part_of=None, references=None, reuse_identical=False):
        evidence = required_text(evidence, "Evidence")
        if previous[1] is not None and (body is not None or len(sections or {}) != 1):
            raise ValueError("A section correction must provide exactly one replacement section.")
        carry_sections = previous[1] is None and sections is None
        with closing(self.connect()) as connection:
            connection.execute("BEGIN")
            universal.editable(connection, previous[0])
            if temporal.series_key(connection, previous[0]):
                raise ValueError("Use record_fact for changes or corrections to a dated fact.")
            original = self._read_at(connection, previous, historical=True)
            if carry_sections:
                existing = graph.successor(connection, previous)
                inherited = (self._read_at(connection, graph.endpoint(existing, "source"), historical=True)
                             if existing else self._read_at(connection, previous, historical=False))
                if any("body" not in item for item in inherited["sections"]):
                    raise ValueError("Pass sections explicitly because a section was replaced by a whole memory.")
                sections = {item["label"]: item["body"] for item in inherited["sections"]}
                if len(sections) != len(inherited["sections"]):
                    raise ValueError("Duplicate section labels. Pass all sections explicitly with unique labels.")
            primary = connection.execute(
                "SELECT cue_text, vector FROM cues WHERE memory_id = ? AND section_id IS NULL AND source IS NULL",
                (previous[0],),
            ).fetchone()
        if previous[1] is None and original.get("body") is not None and body is None:
            raise ValueError("Include the complete Markdown body in a whole-memory correction. Update its facts and the description together.")
        # An old description may contain the fact being corrected. If omitted,
        # prepare_record indexes the new content directly.
        title, cleaned, description, body, texts = prepare_record(title, sections, description, body)
        if primary and primary["cue_text"] == texts[0]:
            vectors = [decode_vector(primary["vector"])]
            if texts[1:]:
                vectors.extend(unit_vector(vector) for vector in embed(texts[1:]))
        else:
            vectors = [unit_vector(vector) for vector in embed(texts)]
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            graph.describe(connection, previous)
            existing = graph.successor(connection, previous)
            if existing is not None:
                replacement = graph.endpoint(existing, "source")
                saved = self._read_at(connection, replacement, historical=True)
                existing_sections = ([(saved["section"], saved["text"])] if replacement[1] is not None else
                                     [(item["label"], item["body"]) for item in saved["sections"]])
                if (saved["title"] != title or saved.get("body") != body
                        or saved.get("description") != description
                        or normalized_sections(existing_sections) != normalized_sections(cleaned)):
                    raise ValueError("This version already has a correction. Read the current version before editing.")
                if reuse_identical:
                    if graph.current(connection, previous) != replacement:
                        raise ValueError("This correction has been replaced. Read the current version.")
                    universal.connect(connection, replacement[0], part_of, references, evidence)
                return {"status": "already_corrected", "correction": dict(existing),
                        **self._read_at(connection, previous, historical=False)}
            if graph.current(connection, previous) != previous:
                raise ValueError("This record has been replaced. Read the current version before editing.")
            if reuse_identical and original["title"] == title and original.get("body") == body:
                universal.connect(connection, previous[0], part_of, references, evidence)
                return {"status": "already_saved", **self._read_at(connection, previous, historical=False)}
            if previous[1] is not None:
                # Resolve siblings under the write lock, including earlier edits
                # that now live under a different memory ID.
                parent, slot = graph.section_origin(connection, previous)
                siblings = self._read_at(connection, (parent, None), historical=False)["sections"]
                for sibling in siblings:
                    original_slot = sibling.get("resolved_from", sibling)["section_id"]
                    if original_slot != slot and sibling["label"].casefold() == cleaned[0][0].casefold():
                        raise ValueError("Use unique section labels. Another section already has that label.")
            if carry_sections and self._read_at(connection, previous, historical=False)["sections"] != inherited["sections"]:
                raise ValueError("A section changed during this edit. Read the current memory and retry.")
            memory_id, section_ids = insert_record(connection, title, cleaned, description, body, texts, vectors)
            replacement = (memory_id, section_ids[0] if previous[1] is not None else None)
            link = graph.add(connection, replacement, "supersedes", previous, evidence)
            if previous[1] is None:
                prior = versions.ensure(connection, previous[0])
                versions.register(connection, memory_id, prior["memory_id"], previous=prior)
            universal.connect(connection, memory_id, part_of, references, evidence)
            return {"status": "corrected", "correction": link,
                    **self._read_at(connection, previous, historical=False)}

    def _read_at(self, connection, requested, historical, *, valid_at=None, known_at=None):
        ref = requested if historical else graph.current(connection, requested)
        result = graph.describe(connection, ref)
        key = temporal.series_key(connection, ref[0])
        if key:
            if historical:
                raise ValueError("Use query_facts with view='history' or supply valid_at and known_at.")
            fact = temporal.query(connection, key, valid_at, known_at)
            if known_at is not None and fact["status"] == "unknown":
                # A later-created subject's title and key may themselves be sensitive.
                return {"memory_id": ref[0], "status": "unknown", "valid_at": fact["valid_at"],
                        "known_at": fact["known_at"]}
            result.update(fact, sections=[])
            if "value" in fact:
                result["body"] = fact["value"]
            return result
        if valid_at is not None or known_at is not None:
            raise ValueError("Only dated facts have a timeline. This is an ordinary note.")
        if ref[1] is None:
            del result["section_id"]
            result["sections"] = []
            sections = connection.execute(
                "SELECT id AS section_id, label, body FROM sections WHERE memory_id = ? ORDER BY id", (ref[0],),
            )
            for row in sections:
                section = (ref[0], row["section_id"])
                resolved = section if historical else graph.current(connection, section)
                if resolved == section:
                    result["sections"].append(dict(row))
                    continue
                replacement = graph.describe(connection, resolved)
                updated = {**graph.ref_dict(resolved), "label": replacement.get("section", row["label"]),
                           "resolved_from": graph.ref_dict(section)}
                if resolved[1] is not None:
                    updated["body"] = replacement["text"]
                else:
                    updated["replacement_title"] = replacement["title"]
                result["sections"].append(updated)
        if requested != ref:
            result["resolved_from"] = graph.ref_dict(requested)
        return result

    def read(self, memory_id, section_id=None, historical=False, *, valid_at=None, known_at=None):
        ref = (memory_id, section_id)
        with closing(self.connect()) as connection:
            connection.execute("BEGIN")
            universal.active(connection, memory_id)
            graph.describe(connection, ref)
            if section_id is None and not historical and not temporal.series_key(connection, memory_id):
                mid = versions.root(connection, memory_id)
                if versions.latest(connection, mid):
                    known = versions.clock(connection, known_at)
                    when = temporal.instant(valid_at, "valid_at") if valid_at is not None else known
                    state = versions.point(connection, mid, when, known)
                    if not state:
                        return {"status": "unknown"}
                    if valid_at is not None or known_at is not None:
                        return versions.describe(connection, state, known)
                    if graph.successor(connection, (state["revision_id"], None)):
                        return self._read_at(connection, (state["revision_id"], None), historical=True)
            return self._read_at(connection, ref, historical, valid_at=valid_at, known_at=known_at)

    def links(self, memory_id, section_id=None, historical=False, limit=20):
        if not 1 <= limit <= 30:
            raise ValueError("Link limit must be between 1 and 30.")
        ref = (memory_id, section_id)
        with closing(self.connect()) as connection:
            connection.execute("BEGIN")
            universal.active(connection, memory_id)
            graph.describe(connection, ref)
            links = []
            current = ref if historical else graph.current(connection, ref)
            meta = {}
            if section_id is None:
                # Return a direct route to the first version, even when more
                # recent links fill the page. Whole-record edits have one parent.
                original = current[0]
                seen = set()
                while original not in seen:
                    seen.add(original)
                    older = connection.execute(
                        """SELECT target_memory_id FROM memory_links WHERE source_memory_id=?
                           AND relation='supersedes' AND source_section_id IS NULL""", (original,)).fetchone()
                    if not older:
                        break
                    original = older[0]
                if original != current[0]:
                    meta["original_id"] = original
            for edge, direction, neighbor in graph.neighbors(connection, ref, historical):
                # Inherit live relationships, but only show the immediate version
                # edge. Otherwise a long edit history crowds out the parent.
                if (not historical and edge["relation"] == "supersedes"
                        and edge["source_section_id"] is None
                        and (direction == "incoming" or edge["source_memory_id"] != current[0])):
                    continue
                if len(links) == limit:
                    return {"links": links, "truncated": True, **meta}
                result = graph.describe(connection, neighbor)
                result.pop("text", None)
                result.pop("body", None)
                item = {**dict(edge), "direction": direction, "neighbor": result}
                if edge["relation"] == "derived_from":
                    original = graph.endpoint(edge, "target")
                    current_target = graph.current(connection, original)
                    if current_target != original:
                        item["current_target"] = graph.ref_dict(current_target)
                links.append(item)
            return {"links": links, "truncated": False, **meta}

    def related(self, matches, limit=8):
        if not 1 <= limit <= 12:
            raise ValueError("Related limit must be between 1 and 12.")
        seeds = [(match["memory_id"], match.get("section_id")) for match in matches[:3]]
        seen = {(match["memory_id"], match.get("section_id")) for match in matches}
        results = []
        with closing(self.connect()) as connection:
            connection.execute("BEGIN")
            direct = [(seed, edge, direction, neighbor) for seed in seeds
                      for edge, direction, neighbor in islice(graph.neighbors(connection, seed, expandable=True), 32)]
            plans = {}
            plan_edges = {}
            for seed, edge, direction, neighbor in direct:
                if edge["relation"] == "part_of":
                    plan = neighbor if direction == "outgoing" else graph.current(connection, graph.endpoint(edge, "target"))
                    plan_edges[(edge["id"], direction, seed)] = plan
                    plans.setdefault(plan, {}).setdefault(seed[0], (seed, edge["id"] if direction == "outgoing" else None))

            def append(seed, edge, direction, neighbor, plan=None, through=None):
                if len(results) >= limit or neighbor in seen or (neighbor[0], None) in seen:
                    return
                seen.add(neighbor)
                result = self._read_at(connection, neighbor, historical=False)
                if result.get("status") == "unknown":
                    return
                if "sections" in result:
                    result["preview_sections"] = result.pop("sections")[:2]
                    for section in result["preview_sections"]:
                        if "body" in section:
                            section["body"] = section["body"][:400]
                if "text" in result:
                    result["text"] = result["text"][:400]
                if "body" in result:
                    result["body"] = result["body"][:400]
                result["via"] = {"link_id": edge["id"], "relation": edge["relation"], "direction": direction,
                                 "seed": graph.ref_dict(seed)}
                if plan is not None:
                    result["via"]["plan"] = graph.ref_dict(plan)
                if through is not None:
                    result["via"]["through_link_id"] = through
                results.append(result)

            selected_plan = None
            if plans:
                strongest = max(map(len, plans.values()))
                leading = [plan for plan, support in plans.items() if len(support) == strongest]
                if len(leading) == 1:
                    selected_plan = leading[0]
                    support = plans[selected_plan]
                    seed, through = support.get(selected_plan[0], next(iter(support.values())))
                    for edge, direction, neighbor in islice(graph.neighbors(connection, selected_plan, expandable=True), 32):
                        if edge["relation"] == "part_of" and direction == "incoming":
                            append(seed, edge, direction, neighbor, selected_plan, through)
            for seed, edge, direction, neighbor in direct:
                plan = plan_edges.get((edge["id"], direction, seed))
                if direction == "incoming" and plan is not None and plan != selected_plan:
                    continue
                append(seed, edge, direction, neighbor, plan)
        return results

    def _identifier_candidates(self, connection, anchors):
        """Prioritize exact IDs before truncation. Current records are verified separately."""
        wanted = [anchor for anchor in anchors if anchor in identifiers(anchor)]
        if not wanted:
            return set()
        # Confirming a pending entry adds a primary cue to an existing memory.
        version = connection.execute("SELECT max(id) FROM cues").fetchone()[0]
        cache = self._identifier_cache
        if cache is None or cache[0] != version:
            lookup = {}
            rows = connection.execute(
                """SELECT c.id, m.title, m.description, m.body FROM cues c
                   JOIN memories m ON m.id = c.memory_id
                   WHERE c.section_id IS NULL AND c.source IS NULL
                   UNION ALL
                   SELECT c.id, s.label, NULL, s.body FROM cues c
                   JOIN sections s ON s.memory_id = c.memory_id
                   WHERE c.section_id IS NULL AND c.source IS NULL"""
            )
            for cue_id, *fields in rows:
                for field in fields:
                    if field:
                        for token in identifiers(field):
                            lookup.setdefault(token, set()).add(cue_id)
            self._identifier_cache = (version, lookup)
        else:
            lookup = cache[1]
        return set.intersection(*(lookup.get(token, set()) for token in wanted))

    def index_revisions(self):
        """Backfill dated universal values explicitly. Opening a store stays offline."""
        with closing(self.connect()) as db:
            after = 0
            while True:
                batch = db.execute("""
                    SELECT r.revision_id, m.title, r.value FROM fact_revisions r
                    JOIN memories m ON m.id=r.memory_id
                    JOIN fact_series f ON f.memory_id=r.memory_id
                    LEFT JOIN revision_vectors v ON v.revision_id=r.revision_id
                    WHERE r.revision_id>? AND f.fact_key GLOB '@memory/*'
                      AND m.status='active' AND v.revision_id IS NULL
                    ORDER BY r.revision_id LIMIT 8""", (after,)).fetchall()
                if not batch:
                    return db.total_changes
                after = batch[-1][0]
                vectors = embed([f"{title}\n{value}" for _, title, value in batch])
                with db:
                    db.executemany("INSERT OR IGNORE INTO revision_vectors VALUES (?,?)",
                                   [(r[0], encode_vector(unit_vector(v))) for r, v in zip(batch, vectors, strict=True)])

    def _search_matrix(self, connection, primary_only=False, *, revisions=False):
        # The memory API only appends cues. A new cue ID invalidates the snapshot.
        version = connection.execute("SELECT max(id) FROM cues").fetchone()[0]
        if version is None:
            return None
        now = versions.clock(connection) if revisions else None
        if revisions:
            version = (version, connection.execute("SELECT count(*) FROM revision_vectors").fetchone()[0])
        cache_key = (primary_only, revisions)
        cached = self._search_cache.get(cache_key)
        if cached and cached[0] == version and (not cached[2] or now < cached[2]):
            return cached[1]
        rows = connection.execute(
            """SELECT id, memory_id, vector, CASE WHEN source IS NOT NULL THEN cue_text END AS alias
               FROM cues WHERE ? = 0 OR section_id IS NULL OR source IS NOT NULL
               ORDER BY memory_id, section_id IS NOT NULL OR source IS NOT NULL, id""", (primary_only,),
        ).fetchall()
        extra, expiry = [], None
        if revisions:
            for row in connection.execute("""
                SELECT c.id, v.vector, NULL AS alias, r.valid_from FROM revision_vectors v
                JOIN fact_revisions r USING(revision_id)
                JOIN cues c ON c.memory_id=r.memory_id AND c.section_id IS NULL AND c.source IS NULL
                ORDER BY r.revision_id"""):
                if row["valid_from"] <= now:
                    extra.append(row)
                elif not expiry or row["valid_from"] < expiry:
                    expiry = row["valid_from"]
        index = pack_search_matrix(rows, extra)
        self._search_cache[cache_key] = (version, index, expiry)
        return index

    def _candidate_matrix(self, connection, backend, vectors, query, strategy, adaptive, limit):
        ids, stats, snapshot = self._candidate_search.find(connection, backend, vectors, query, strategy, adaptive, limit)
        rows = []
        if ids:
            ordered = sorted(ids)
            for start in range(0, len(ordered), 500):
                batch = ordered[start:start + 500]
                placeholders = ",".join("?" for _ in batch)
                rows.extend(connection.execute(
                    f"""SELECT id, memory_id, vector, CASE WHEN source IS NOT NULL THEN cue_text END AS alias
                        FROM cues WHERE memory_id IN ({placeholders}) AND id <= ? ORDER BY memory_id, id""",
                    (*batch, snapshot),
                ))
        if not rows:
            connection.execute("BEGIN")
            index = self._search_matrix(connection)
            stats.update(path="exact_fallback")
        else:
            index = pack_search_matrix(rows)
        stats["candidate_memories"] = len(index[1]) if index else 0
        stats["reranked_vectors"] = len(index[0]) if index else 0
        return index, stats

    def recall(self, query, limit=5, facets=None, strategy="best", adaptive=False,
               search_backend="exact", candidate_limit=64, search_stats=None, *, primary_only=False,
               anchors=(), permanent_ids=False):
        query = required_text(query, "Query")
        if not 1 <= limit <= 10:
            raise ValueError("Limit must be between 1 and 10.")
        if strategy not in {"best", "overall", "combined", "fusion", "shortlist"}:
            raise ValueError("Strategy must be 'best', 'overall', 'combined', 'fusion', or 'shortlist'.")
        if search_backend not in {"exact", "hnsw", "lsh"}:
            raise ValueError("Search backend must be 'exact', 'hnsw', or 'lsh'.")
        if not 10 <= candidate_limit <= 256:
            raise ValueError("Candidate limit must be between 10 and 256 vectors per cue.")
        facets = list(dict.fromkeys(required_text(facet, "Facet") for facet in (facets or [])))
        if facets and (not 2 <= len(facets) <= 4 or strategy == "overall"):
            raise ValueError("Use two to four distinct facets with a strategy other than 'overall'.")

        with closing(self.connect()) as connection:
            if connection.execute("SELECT 1 FROM cues LIMIT 1").fetchone() is None:
                return []

        queries = [f"Instruct: {QUERY_INSTRUCTION}\nQuery: {text}" for text in [query, *facets]]
        vectors = np.asarray([unit_vector(vector) for vector in embed(queries)], dtype="<f4")
        literal_hits = set()
        with closing(self.connect()) as connection:
            if search_backend == "exact":
                connection.execute("BEGIN")
                index = self._search_matrix(connection, primary_only, revisions=primary_only and permanent_ids)
                if index is None:
                    return []
                if anchors:
                    literal_hits = self._identifier_candidates(connection, anchors)
                stats = {"path": "exact", "candidate_memories": len(index[1]), "reranked_vectors": len(index[0])}
            else:
                index, stats = self._candidate_matrix(connection, search_backend, vectors, query,
                                                      strategy, adaptive, candidate_limit)
        if search_stats is not None:
            search_stats.update(stats)
        if index is None:
            return []
        cue_ids, starts, matrix, aliases = index
        alias_keys = sorted(aliases.find(query)) if strategy != "overall" else []
        if primary_only:
            # Alias vectors participate only for a literal nickname match.
            scores = np.zeros((len(matrix), len(vectors)), dtype=np.float32)
            primary_vectors = matrix if len(starts) == len(matrix) else matrix[starts]
            scores[starts] = primary_vectors @ vectors.T
            if alias_keys:
                scores[alias_keys, 0] = matrix[alias_keys] @ vectors[0]
            maxima = scores[starts]
        else:
            scores = matrix @ vectors.T
            maxima = np.maximum.reduceat(scores, starts, axis=0)
        whole = scores[starts, 0]
        strongest = maxima[:, 0]
        ranking = whole if strategy == "overall" else strongest
        if facets:
            supports = maxima[:, 1:]
            if strategy == "combined":
                coverage = (supports >= FACET_CLOSE).mean(axis=1)
                ranking = 0.25 * whole + 0.30 * strongest + 0.30 * supports.mean(axis=1) + 0.15 * coverage
            elif strategy == "fusion":
                coverage = (supports >= FACET_CLOSE).mean(axis=1)
                support = 0.65 * supports.mean(axis=1) + 0.35 * supports.min(axis=1)
                ranking = (reciprocal_ranks(whole) + reciprocal_ranks(strongest) + reciprocal_ranks(support)) / 3
                ranking = 0.995 * ranking + 0.005 * coverage
            else:
                # Limit how much one strong cue can carry weak matches.
                ranking = 0.40 * strongest + 0.40 * supports.mean(axis=1) + 0.20 * supports.min(axis=1)
        elif strategy == "combined":
            ranking = 0.45 * whole + 0.55 * strongest
        elif strategy == "fusion":
            ranking = (reciprocal_ranks(whole) + reciprocal_ranks(strongest)) / 2

        exact = {}
        for key in alias_keys:
            group = int(np.searchsorted(starts, key, side="right")) - 1
            if group not in exact or scores[key, 0] > scores[exact[group], 0]:
                exact[group] = key
        priority = np.zeros(len(starts), dtype=np.int8)
        priority[list(exact)] = -1
        if literal_hits:
            priority[np.isin(np.asarray(cue_ids)[starts], list(literal_hits))] -= 2
        order = np.lexsort((-ranking, priority))
        preferred = order[0]
        if strategy == "shortlist":
            if exact:
                order = order[priority[order] == -1][:limit]
            else:
                fallback = np.argsort(-strongest, kind="stable")[:2]
                order = list(dict.fromkeys([preferred, *fallback]))[:limit]
        elif adaptive:
            order = order[:limit]
            if exact:
                order = order[priority[order] == -1]
            else:
                near_top = np.count_nonzero(ranking[order] >= ranking[order[0]] - ADAPTIVE_SCORE_GAP)
                order = order[:max(3, near_top)]

        with closing(self.connect()) as connection:
            connection.execute("BEGIN")
            has_corrections = connection.execute(
                "SELECT 1 FROM memory_links WHERE relation = 'supersedes' LIMIT 1"
            ).fetchone() is not None

            def fetch(index):
                return connection.execute(
                    """SELECT c.memory_id, c.section_id, c.cue_text, c.source,
                              m.title, m.description, s.label, s.body, f.fact_key,
                              n.memory_id AS identity_id, n.valid_from AS starts_at
                       FROM cues AS c JOIN memories AS m ON m.id = c.memory_id
                       LEFT JOIN note_versions AS n ON n.revision_id = c.memory_id
                       LEFT JOIN fact_series AS f ON f.memory_id = c.memory_id
                       LEFT JOIN sections AS s ON s.id = c.section_id WHERE c.id = ?""",
                    (cue_ids[index],),
                ).fetchone()

            matches = []
            seen_memories = set()
            now = versions.clock(connection)
            for group in order:
                start = starts[group]
                end = starts[group + 1] if group + 1 < len(starts) else len(cue_ids)
                # On a tie, favor the later key, normally a section or its independently added cue.
                best = start if primary_only else end - 1 - int(np.argmax(scores[start:end, 0][::-1]))
                row = fetch(start if strategy == "overall" else exact.get(group, best))
                ref = (row["memory_id"], row["section_id"])
                if row["starts_at"] and row["starts_at"] > now:
                    continue
                state = None
                if row["identity_id"] and ref[1] is None:
                    state = versions.point(connection, row["identity_id"], now, now)
                    if not state:
                        continue
                    resolved = (state["revision_id"], None)
                else:
                    resolved = graph.current(connection, ref) if has_corrections else ref
                if resolved[0] in seen_memories:
                    continue
                if row["fact_key"]:
                    state = temporal.at(connection, ref[0], now, now)
                    if state is None:
                        continue
                seen_memories.add(resolved[0])
                match = {
                    "memory_id": row["memory_id"], "title": row["title"], "score": round(float(ranking[group]), 4),
                    "matched_cue": row["cue_text"] if row["section_id"] is not None or row["source"] else row["title"],
                    "section_id": row["section_id"],
                    "matched_by": "saved_nickname" if row["source"] is not None else "semantic_similarity",
                }
                if row["fact_key"]:
                    match["fact_key"] = row["fact_key"]
                if row["section_id"] is not None:
                    match.update(section=row["label"], text=row["body"])
                if row["source"] is not None:
                    match["cue_source"] = row["source"]
                if row["description"] is not None:
                    match["description"] = row["description"]
                if resolved != ref:
                    match.pop("section", None)
                    match.pop("text", None)
                    match.pop("description", None)
                    replacement = graph.describe(connection, resolved)
                    replacement.pop("body", None)
                    match.update(replacement, resolved_from=graph.ref_dict(ref))
                    if row["source"] is None:
                        match["matched_cue"] = replacement.get("section", replacement["title"])
                if permanent_ids:
                    match["memory_id"] = versions.root(connection, resolved[0])
                    match.update(versions.position(connection, match["memory_id"],
                                                   state["recorded_at"] if state else now, now,
                                                   dated=bool(row["fact_key"])))
                if group in exact:
                    match["exact_nickname"] = True
                elif strategy == "shortlist":
                    match["selection"] = "facet_leader" if facets and group == preferred else "strongest_key"
                if strategy in {"combined", "fusion"}:
                    match["ranking_signals"] = {
                        "whole_cosine": round(float(whole[group]), 4),
                        "whole_euclidean_distance": round(math.sqrt(max(0.0, 2 - 2 * float(whole[group]))), 4),
                        "strongest_key_cosine": round(float(strongest[group]), 4),
                        "close_facets": int(np.count_nonzero(supports[group] >= FACET_CLOSE)) if facets else 0,
                        "total_facets": len(facets),
                    }
                if facets:
                    match["overall_score"] = round(float(scores[start, 0]), 4)
                    match["facet_matches"] = []
                    for column, facet in enumerate(facets, start=1):
                        key = start if primary_only else start + int(np.argmax(scores[start:end, column]))
                        evidence = fetch(key)
                        evidence_ref = (evidence["memory_id"], evidence["section_id"])
                        if evidence["identity_id"] and evidence_ref[1] is None:
                            current_ref = resolved
                        else:
                            current_ref = graph.current(connection, evidence_ref) if has_corrections else evidence_ref
                        section = evidence["label"]
                        excerpt = evidence["cue_text"] if evidence_ref[1] is not None else evidence["description"] or evidence["title"]
                        if current_ref != evidence_ref:
                            current_evidence = graph.describe(connection, current_ref)
                            section = current_evidence.get("section")
                            excerpt = current_evidence.get("text", current_evidence["title"])
                        match["facet_matches"].append({
                            "facet": facet, "score": round(float(scores[key, column]), 4),
                            "section": section, "evidence": excerpt[:160],
                        })
                matches.append(match)
                if len(matches) == limit:
                    break
            return matches
