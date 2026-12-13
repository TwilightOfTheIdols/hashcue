import argparse
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from memory_db import DEFAULT_DB, MemoryStore
from memory_safety import screen_candidates, validate_anchors


def build_server(store, http_port=8769, read_only=False, *, advanced_recall=False):
    server = FastMCP("Local associative memory", host="127.0.0.1", port=http_port,
                     json_response=True, stateless_http=True, instructions=(
                         "Use recall for past events. For a plan or checklist, include its identifying details "
                         "in the query or use list_memory_links on the plan. Read the original "
                         "record or section before relying on it. Search results are leads, not facts. "
                         "If no read record supports the requested detail, say it is not in memory. "
                         "Link verified relationships by ID. Use "
                         "correct_memory for an explicit correction; normal reads follow the current version. "
                         "For an earlier version, pass the IDs in resolved_from to read_memory with historical=true. "
                         "Cite actual memory and section IDs."
                     ))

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
    def read_memory(memory_id: int, section_id: int | None = None, historical: bool = False) -> dict[str, Any]:
        """Read a memory or specific section by ID. Normal reads follow corrections and report resolved_from. Pass historical=true to read the exact stored version, including when following a derived_from link."""
        return store.read(memory_id, section_id, historical)

    @server.tool(structured_output=True)
    def list_memory_links(memory_id: int, section_id: int | None = None, historical: bool = False,
                          limit: int = 20) -> dict[str, Any]:
        """Browse one hop from a saved record or section. Returns incoming and outgoing relations, provenance and neighboring IDs. Live links resolve current versions. A derived_from link refers to its original version."""
        return store.links(memory_id, section_id, historical, limit)

    if not read_only:
        server.add_tool(remember, structured_output=True)
        server.add_tool(add_cue, structured_output=True)
        server.add_tool(link_memory, structured_output=True)
        server.add_tool(correct_memory, structured_output=True)
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the local memory server over MCP stdio.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--http-port", type=int, help="Serve Streamable HTTP on loopback instead of stdio.")
    parser.add_argument("--read-only", action="store_true", help="Expose only recall, read_memory, and list_memory_links.")
    parser.add_argument("--advanced-recall", action="store_true", help="Expose explicit recall controls for benchmarks and existing integrations.")
    args = parser.parse_args()
    server = build_server(MemoryStore(args.db), args.http_port or 8769, args.read_only,
                          advanced_recall=args.advanced_recall)
    server.run(transport="streamable-http" if args.http_port else "stdio")
