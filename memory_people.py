"""Conservative, role-aware resolution of quoted references to people."""
import json
import re
import unicodedata

import memory_time as temporal

PEOPLE_GUIDE = (
    "For dated facts about other people use record_observation for changes and lookup_person for questions. "
    "Copy the subject with any relationship, value, date and evidence from the user. Never guess. "
    "If pending or ambiguous, ask for a full name. Resolve only after explicit clarification. "
    "Confirm a save only if a tool reports success. Never write on questions."
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    first_name TEXT NOT NULL,
    normalized TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS people_by_first ON people(first_name, role);
CREATE TABLE IF NOT EXISTS pending_mentions (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    property_name TEXT NOT NULL,
    value TEXT NOT NULL,
    valid_from TEXT NOT NULL,
    evidence TEXT NOT NULL,
    candidates TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_revision_id INTEGER REFERENCES fact_revisions(revision_id),
    clarification TEXT,
    UNIQUE(subject, property_name, value, valid_from, evidence)
);
"""

PROPERTIES = {"home.city", "employer", "job.title"}
ROLES = {
    "coworker": ("coworker", "co-worker", "colleague", "from work", "at work"),
    "cousin": ("cousin",), "friend": ("friend",), "teammate": ("teammate", "team mate"),
    "neighbor": ("neighbor", "neighbour"), "manager": ("manager", "boss"),
    "sibling": ("sibling",), "brother": ("brother",), "sister": ("sister",),
    "classmate": ("classmate",), "roommate": ("roommate",), "partner": ("partner",),
    "aunt": ("aunt",), "uncle": ("uncle",), "parent": ("parent",),
}


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def literal(text, phrase):
    return re.search(r"(?<!\w)" + re.escape(normalize(phrase)) + r"(?!\w)", normalize(text))


def role_clues(text):
    return {role for role, phrases in ROLES.items() if any(literal(text, p) for p in phrases)}


def quoted_subject(subject):
    # Models sometimes add a parenthesized role from earlier context.
    # Discard that annotation. Only the current source can supply roles.
    suffix = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", subject.strip())
    if suffix:
        role = re.sub(r"^(my|the|our|your) ", "", normalize(suffix[2]))
        if any(role in phrases for phrases in ROLES.values()):
            return suffix[1]
    return subject


def parse(subject, evidence=None):
    """Accept a name, optionally qualified by one supported relationship."""
    words = normalize(re.sub(r"[()]", " ", subject))
    quote = re.sub(r"[()]", " ", evidence) if evidence is not None else None
    if not words or len(words) > 120 or (quote is not None and not literal(quote, words)):
        raise ValueError("Copy the person's name and relationship directly from the evidence.")
    roles = role_clues(evidence if evidence is not None else subject)
    name = re.sub(r"^(my|our|the|your) ", "", words)
    for role in roles:
        for phrase in ROLES[role]:
            name = name.removeprefix(phrase + " ").removesuffix(" " + phrase)
    if not re.fullmatch(r"[^\W\d_]+(?:[-'’ ][^\W\d_]+)*", name) or len(name.split()) > 4:
        raise ValueError("Use just a name with an optional relationship.")
    if name in {"i", "me", "myself", "you", "he", "she", "they", "him", "her", "them"} or role_clues(name):
        raise ValueError("A person's name is required.")
    return name, sorted(roles)


def shortened(name, source, person, candidates):
    """Do not let a quoted first name hide a more specific or conflicting surname."""
    if any(literal(source, c["name"]) and (not person or c["name"] != person["name"]) for c in candidates):
        return True
    if person and literal(source, person["name"]):
        return False
    for match in re.finditer(r"(?<!\w)" + re.escape(name) + r"\s+([^\W\d_]+)", source, re.I):
        if match[1][0].isupper():
            return True
    return False


def resolve(db, name, roles, known=None):
    rows = db.execute(
        "SELECT * FROM people WHERE first_name=? AND created_at <= ? ORDER BY id",
        (name.split()[0], known or temporal.snapshot(db)),
    ).fetchall()
    full = " " in name
    exact = [r for r in rows if r["normalized"] == name] if full else rows
    candidates = [{"name": r["name"], "role": r["role"]} for r in rows]
    if len(roles) > 1 or (not full and not roles):
        return None, candidates, False
    if full and not exact:
        return None, candidates, True
    compatible = [r for r in exact if not roles or r["role"] == roles[0]]
    return (compatible[0] if len(compatible) == 1 else None), candidates, False


def fact_key(person, prop):
    if prop not in PROPERTIES:
        raise ValueError("Unsupported person property.")
    return f"@person/{person['id']}/{prop}"


def prior_pending(db, args):
    row = db.execute("""SELECT id, candidates, resolved_revision_id FROM pending_mentions
                        WHERE subject=? AND property_name=? AND value=? AND valid_from=? AND evidence=?""",
                     args).fetchone()
    if not row:
        return None
    if row["resolved_revision_id"]:
        return {"status": "already_resolved", "revision_id": row["resolved_revision_id"]}
    return {"status": "pending", "observation_id": row["id"], "candidates": json.loads(row["candidates"]),
            "message": "No timeline changed. Ask which person was meant."}


def pending(db, args, candidates):
    db.execute("""INSERT INTO pending_mentions(subject,property_name,value,valid_from,evidence,candidates,created_at)
                  VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
               (*args, json.dumps(candidates), temporal.snapshot(db)))
    return prior_pending(db, args)


def lookup(db, subject, prop, valid_at, known_at):
    name, roles = parse(subject)
    known = temporal.snapshot(db, known_at)
    person, candidates, _ = resolve(db, name, roles, known)
    if person is None:
        return {"status": "ambiguous" if candidates else "unknown", "candidates": candidates}
    fact = temporal.query(db, fact_key(person, prop), valid_at, known)
    fact.pop("fact_key", None)
    return {"name": person["name"], "role": person["role"], "property_name": prop, **fact}
