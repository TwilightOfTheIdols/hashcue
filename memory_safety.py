"""Evidence filters for the agent-facing MCP, separate from vector ranking."""
import re
import unicodedata


def _bounded_id(pattern):
    # A trailing full stop is punctuation. A dot or dash followed by a word
    # character continues the identifier, as in RC-17.3 or RC-17-A.
    return rf"(?<![\w.-]){pattern}(?!\w|[.-]\w)"


_CHAT_ID = re.compile(_bounded_id(r"[A-Z]{2,10}-[0-9]{1,12}"))
_COMPOUND = re.compile(_bounded_id(r"\w+(?:[.-]\w+)+"))


def _normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def single_query_identifier(user_text, recall_query):
    """Recognize one explicit ID without guessing a project's name or a numeric value."""
    identifiers = set(_CHAT_ID.findall(user_text))
    if len(identifiers) != 1:
        return None
    identifier, = identifiers
    literal = _bounded_id(re.escape(identifier))
    return identifier if re.search(literal, recall_query, re.IGNORECASE) else None


def validate_anchors(anchors):
    if not anchors:
        return []
    if len(anchors) > 4:
        raise ValueError("Use at most four literal recall anchors.")
    cleaned = []
    for anchor in anchors:
        if len(anchor) > 100 or not any(character.isalnum() for character in anchor):
            raise ValueError("A recall anchor must be 1-100 characters and contain a letter or digit.")
        cleaned.append(_normalize(anchor))
    return list(dict.fromkeys(cleaned))


def identifiers(text):
    """Normalized compound IDs for the literal lookup and evidence check."""
    return {token for token in _COMPOUND.findall(_normalize(text)) if any(c.isdigit() for c in token)}


def _anchor_pattern(anchor):
    literal = re.escape(anchor)
    if anchor in identifiers(anchor):
        return re.compile(_bounded_id(literal))
    return re.compile(r"(?<!\w)" + literal + r"(?!\w)")


def screen_candidates(store, matches, anchors):
    """Keep candidates whose current record contains every independently supplied anchor."""
    if not matches:
        return {"status": "no_candidates", "matches": []}
    if not anchors:
        return {"status": "candidates", "matches": matches}

    patterns = [_anchor_pattern(anchor) for anchor in anchors]
    verified = []
    for match in matches:
        current = store.read(match["memory_id"])
        fields = [current.get(key) for key in ("title", "description", "body")]
        for section in current.get("sections", []):
            fields.extend(section.get(key) for key in ("label", "body"))
        haystacks = [_normalize(field) for field in fields if field]
        if all(any(pattern.search(field) for field in haystacks) for pattern in patterns):
            verified.append(match)
    return {"status": "candidates" if verified else "no_anchor_match",
            "matches": verified[:5], "candidates_checked": len(matches)}
