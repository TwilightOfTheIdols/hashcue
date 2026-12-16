import argparse
import re
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from memory_db import DEFAULT_DB, MemoryStore
from memory_people import PEOPLE_GUIDE
from memory_universal import GUIDE
from memory_safety import screen_candidates, validate_anchors


def build_server(store, http_port=8769, read_only=False, *, advanced_recall=False, people=False, people_only=False,
                 universal=False):
    if universal:
        if people or people_only or advanced_recall:
            raise ValueError("Select one tool menu.")
        server = FastMCP("HashCue", host="127.0.0.1", port=http_port, json_response=True,
                         stateless_http=True, instructions=GUIDE)
        register_universal(server, store, read_only)
        return server
    if people_only:
        server = FastMCP("HashCue people", host="127.0.0.1", port=http_port, json_response=True,
                         stateless_http=True, instructions=PEOPLE_GUIDE)
        register_people(server, store, read_only)
        return server
    server = FastMCP("Local associative memory", host="127.0.0.1", port=http_port,
                     json_response=True, stateless_http=True, instructions=(
                         "Use recall for past events. For a plan or checklist, include its identifying details "
                         "in the query or use list_memory_links on the plan. Read the original "
                         "record or section before relying on it. Search results are leads, not facts. "
                         "For a changing fact use query_facts. valid_at asks when it was true and "
                         "known_at limits the answer to what had been recorded by then. "
                         "If no read record supports the requested detail, say it is not in memory. "
                         "Link verified relationships by ID. Use "
                         "correct_memory for an explicit correction; normal reads follow the current version. "
                         "For an earlier version, pass the IDs in resolved_from to read_memory with historical=true. "
                         "Cite actual memory and section IDs."
                     ))

    def record_fact(fact_key: str, value: str, valid_from: str, evidence: str,
                    valid_until: str | None = None, corrects_id: int | None = None) -> dict[str, Any]:
        """Save one dated value for a stable key such as home.city. Use YYYY-MM-DD or an ISO timestamp with offset. Copy value and evidence verbatim from the user. A new change ends the preceding value. valid_until is exclusive. Use corrects_id only to replace a mistaken revision, including its dates. Recording time is automatic."""
        return store.record_fact(fact_key, value, valid_from, evidence,
                                 valid_until=valid_until, corrects_id=corrects_id)

    @server.tool(structured_output=True)
    def query_facts(fact_key: str | None = None, valid_at: str | None = None, known_at: str | None = None,
                    view: Literal["point", "timeline", "history"] = "point",
                    limit: int = 50, offset: int = 0) -> dict[str, Any]:
        """Read a dated fact. Omit the key to list keys. valid_at selects real-world time, known_at selects knowledge time. Use YYYY-MM-DD (midnight UTC) or ISO timestamps with offsets. By default valid_at equals known_at, which defaults to now. Timeline shows effective periods. History shows original writes including mistakes. Omit valid_at for both lists."""
        return store.query_facts(fact_key, valid_at=valid_at, known_at=known_at, view=view, limit=limit, offset=offset)

    def remember(title: str, sections: dict[str, str] | None = None, save_if_similar: bool = False,
                 description: str | None = None, body: str | None = None,
                 distinct_from_memory_id: int | None = None, distinction: str | None = None) -> dict[str, Any]:
        """Save a note. If possible_duplicate, read the closest current record. Correct it if the user updated the same fact. Only override for a genuinely different fact or event, with its reviewed ID and the factual distinction."""
        return store.remember(title, sections, save_if_similar, description=description, body=body,
                              require_distinction=True, distinct_from_memory_id=distinct_from_memory_id,
                              distinction=distinction)

    def add_cue(memory_id: int, cue: str, source: str, section_id: int | None = None) -> dict[str, Any]:
        """Add a searchable nickname to a memory or a specific section. Use IDs from recall or read_memory, and quote the user statement that supports the association in source."""
        return store.add_cue(memory_id, section_id, cue, source)

    def link_memory(source_memory_id: int, target_memory_id: int,
                    relation: Literal["part_of", "references", "derived_from"], evidence: str,
                    source_section_id: int | None = None, target_section_id: int | None = None) -> dict[str, Any]:
        """Link existing IDs, optionally down to a section. Use part_of from item to plan, references for a live link, and derived_from for a citation to the original source. Include the user statement or record evidence. Repeating the same link returns its existing ID."""
        return store.link((source_memory_id, source_section_id), relation,
                          (target_memory_id, target_section_id), evidence)

    def correct_memory(memory_id: int, title: str, evidence: str, sections: dict[str, str] | None = None,
                       section_id: int | None = None, description: str | None = None,
                       body: str | None = None) -> dict[str, Any]:
        """Save a versioned correction. Include the complete updated Markdown body if present. Supply a current description or omit it to index the updated content directly. For a section correction, pass its ID and exactly one replacement section with a unique label. Use historical=true for earlier versions."""
        return store.correct((memory_id, section_id), title, sections, evidence, description=description, body=body)

    def recall_with_options(query: str, limit: int = 5, facets: list[str] | None = None,
                            strategy: Literal["best", "overall", "combined", "fusion", "shortlist"] = "best",
                            adaptive: bool = False, include_related: bool = False, related_limit: int = 8,
                            search_backend: Literal["exact", "hnsw", "lsh"] = "exact", candidate_limit: int = 64) -> dict[str, Any]:
        """Find current saved memories. Exact checks all vectors. HNSW and LSH shortlist up to candidate_limit vectors per cue before exact reranking. Best searches sections and nicknames; overall searches whole-memory keys. Include_related adds graph context and verified plan members. Verify facts with read_memory."""
        stats = {}
        matches = store.recall(query, limit, facets, strategy, adaptive, search_backend, candidate_limit, stats)
        result = {"matches": matches}
        if search_backend != "exact":
            result["search"] = {"requested": search_backend, **stats}
        if include_related:
            result["related"] = store.related(matches, related_limit)
        return result

    def recall(query: str, facets: list[str] | None = None,
               required_anchors: list[str] | None = None) -> dict[str, Any]:
        """Search saved memories. Facets are optional distinct semantic clues (2-4). Required anchors are exact names or IDs from the question. Prioritize literal IDs like RC-17 and check all anchors in the same current record. Read a returned record before answering. No anchor match applies only to the scanned candidates."""
        anchors = validate_anchors(required_anchors)
        matches = store.recall(query, limit=10 if anchors else 5, facets=facets, primary_only=True, anchors=anchors)
        guarded = screen_candidates(store, matches, anchors)
        return {**guarded, "related": store.related(guarded["matches"])}

    server.add_tool(recall_with_options if advanced_recall else recall, name="recall", structured_output=True)

    @server.tool(structured_output=True)
    def read_memory(memory_id: int, section_id: int | None = None, historical: bool = False,
                    valid_at: str | None = None, known_at: str | None = None) -> dict[str, Any]:
        """Read a memory or section. For ordinary notes use historical=true for an original version. For dated facts only, valid_at asks when it was true and known_at limits when it was known. An unknown result supplies no value."""
        return store.read(memory_id, section_id, historical, valid_at=valid_at, known_at=known_at)

    @server.tool(structured_output=True)
    def list_memory_links(memory_id: int, section_id: int | None = None, historical: bool = False,
                          limit: int = 20) -> dict[str, Any]:
        """Browse one hop from a saved record or section. Returns incoming and outgoing relations, provenance and neighboring IDs. Live links resolve current versions. A derived_from link refers to its original version."""
        return store.links(memory_id, section_id, historical, limit)

    if not read_only:
        server.add_tool(record_fact, structured_output=True)
        server.add_tool(remember, structured_output=True)
        server.add_tool(add_cue, structured_output=True)
        server.add_tool(link_memory, structured_output=True)
        server.add_tool(correct_memory, structured_output=True)
    if people:
        register_people(server, store, read_only)
    return server


def universal_hits(store, query):
    """Shared ranking and exact identifier checks, before formatting the MCP response."""
    from memory_safety import single_query_identifier
    identifier = single_query_identifier(query, query)
    anchors = validate_anchors([identifier] if identifier else [])
    # A date is a ranking hint. A timeline may answer it without the
    # literal date appearing anywhere in the text of its primary cue.
    dates = set(re.findall(r"(?<!\w)\d{4}-\d{2}-\d{2}(?!\w)", query))
    hints = list(dates) if len(dates) == 1 and not anchors else anchors
    hits = store.recall(query, limit=10 if anchors else 5, primary_only=True, anchors=hints, permanent_ids=True)
    return screen_candidates(store, hits, anchors)["matches"]


def register_universal(server, store, read_only):
    @server.tool(structured_output=True)
    def recall(query: str, pending: bool = False, after_id: int = 0) -> dict[str, Any]:
        """Find memory IDs by meaning or exact code. pending=true lists unconfirmed items in ID order, ignoring query. Page with after_id."""
        if pending:
            return store.pending_entries(after_id=after_id)
        return {"matches": [{k: r[k] for k in ("memory_id", "title", "version", "versions", "section", "exact_nickname") if k in r}
                            for r in universal_hits(store, query)]}

    @server.tool(structured_output=True)
    def read(memory_id: int, historical: bool = False, valid_at: str | None = None,
             known_at: str | None = None, revision_id: int | None = None, history: bool = False) -> dict[str, Any]:
        """Read current content and links. Use history=true for current and past text together, including corrections. historical=true opens the original. revision_id selects one write. valid_at selects effective time and known_at limits knowledge."""
        return store.read_entry(memory_id, revision_id=revision_id, valid_at=valid_at, known_at=known_at,
                                history=history, historical=historical)

    if read_only:
        return

    @server.tool(structured_output=True)
    def remember(title: str, content: str, edit_id: int | None = None, part_of: int | None = None,
                 references: int | None = None, pending: bool = False, valid_from: str | None = None,
                 corrects_id: int | None = None, expected_revision_id: int | None = None,
                 references_revision: int | None = None, state_only: bool = False,
                 link_until: str | None = None, separate_token: str | None = None) -> dict[str, Any]:
        """Save one memory. Omit valid_from for ordinary edits. Use it for an explicit effective date. corrects_id fixes a mistaken dated state. part_of and references are live IDs. references_revision pins the target, state_only limits the reference to this revision, link_until is exclusive. Pending entries have no links. Confirm with edit_id and unchanged content only on request. needs_review means nothing saved."""
        return store.save_entry(title, content, edit_id=edit_id, part_of=part_of, references=references,
                                pending=pending, valid_from=valid_from, corrects_id=corrects_id,
                                expected_revision_id=expected_revision_id, references_revision=references_revision,
                                state_only=state_only, link_until=link_until, separate_token=separate_token)


def register_people(server, store, read_only):
    @server.tool(structured_output=True)
    def lookup_person(subject: str, property_name: Literal["home.city", "employer", "job.title"],
                      valid_at: str | None = None, known_at: str | None = None) -> dict[str, Any]:
        """Read one person's dated property. Use a full name or a role and name such as my cousin Pat. Omit dates for current. Ask if ambiguous."""
        return store.lookup_person(subject, property_name, valid_at=valid_at, known_at=known_at)

    if not read_only:
        @server.tool(structured_output=True)
        def pending_observations(after_id: int = 0, limit: int = 20) -> dict[str, Any]:
            """List unassigned observations for clarification. Continue after the last observation_id."""
            return store.pending_observations(after_id, limit)

        @server.tool(structured_output=True)
        def record_observation(subject: str, property_name: Literal["home.city", "employer", "job.title"],
                               value: str, valid_from: str, evidence: str) -> dict[str, Any]:
            """Record a dated change. Copy the subject including role, value and evidence from the user verbatim. Use YYYY-MM-DD. Full names can create people. Ambiguity stays pending without changing facts."""
            return store.record_observation(subject, property_name, value, valid_from, evidence)

        @server.tool(structured_output=True)
        def resolve_observation(observation_id: int, subject: str, clarification: str) -> dict[str, Any]:
            """Only after explicit user clarification, apply a pending observation to a known person. Quote the full name and the user clarification."""
            return store.resolve_observation(observation_id, subject, clarification)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the local memory server over MCP stdio.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--http-port", type=int, help="Serve Streamable HTTP on loopback instead of stdio.")
    parser.add_argument("--read-only", action="store_true", help="Expose only search, fact queries, reads and links.")
    parser.add_argument("--people", action="store_true", help="Enable experimental person observation and lookup tools.")
    parser.add_argument("--universal", action="store_true", help="Use remember, recall and read for all subjects.")
    parser.add_argument("--people-only", action="store_true", help="Expose only person tools, excluding generic fact writes.")
    parser.add_argument("--advanced-recall", action="store_true", help="Expose explicit recall controls for benchmarks and existing integrations.")
    args = parser.parse_args()
    server = build_server(MemoryStore(args.db), args.http_port or 8769, args.read_only,
                          advanced_recall=args.advanced_recall, people=args.people, people_only=args.people_only,
                          universal=args.universal)
    server.run(transport="streamable-http" if args.http_port else "stdio")
