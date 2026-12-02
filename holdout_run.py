"""Evaluate frozen retrieval policies on new questions and new episode data."""

import argparse
import asyncio
from contextlib import closing
import hashlib
import json
from pathlib import Path
import statistics
import sys
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from holdout_data import HOLDOUT_DB, fixture
from memory_chat import memory_call
from memory_db import MemoryStore
from memory_server import build_server
from ollama_local import CHAT_MODEL, EMBEDDING_MODEL, embed, post_ollama
from stress_data import STRESS_DIR


REPORT = STRESS_DIR / "holdout_v1_results.json"
LIMIT = 10
POLICIES = {
    "overall": ("overall", False, "none"),
    "best_key": ("best", False, "none"),
    "best_adaptive": ("best", True, "none"),
    "facets_labeled": ("best", False, "labeled"),
    "combined_labeled": ("combined", False, "labeled"),
    "fusion_labeled": ("fusion", False, "labeled"),
    "shortlist_labeled": ("shortlist", False, "labeled"),
    "shortlist_no_facets": ("shortlist", False, "none"),
}
AUTO_POLICIES = {
    "facets_qwen": ("best", False, "qwen"),
    "shortlist_qwen": ("shortlist", False, "qwen"),
}


def frozen_files():
    root = Path(__file__).resolve().parent
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in ("memory_db.py", "memory_server.py", "ollama_local.py", "holdout_data.py", "stress_data.py")}


def qwen_facets(questions):
    schema = {
        "type": "object", "required": ["questions"],
        "properties": {"questions": {"type": "array", "items": {
            "type": "object", "required": ["id", "facets"],
            "properties": {"id": {"type": "string"}, "facets": {"type": "array", "maxItems": 4,
                                                                 "items": {"type": "string"}}},
        }}},
    }
    system = ("For each supplied search question, extract two to four short, distinct phrases that would help "
              "a search tool locate a matching record. Copy each phrase verbatim from that question. Combine "
              "related words when useful. Focus on differentiating names, dates, statuses or requested details. "
              "Return an empty list for a question with only one meaningful clue. Return every input id once.")
    results = {}
    failures = []
    for start in range(0, len(questions), 6):
        batch = questions[start:start + 6]
        sources = {question.key: question.text for question in batch}
        try:
            response = post_ollama("/api/chat", {
                "model": CHAT_MODEL, "format": schema, "stream": False, "think": False,
                "keep_alive": "30s", "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 800},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(sources)}],
            }, timeout=60)
            rows = json.loads(response["message"]["content"])["questions"]
            for row in rows:
                key = row.get("id")
                if key not in sources:
                    continue
                source = sources[key].casefold()
                phrases = list(dict.fromkeys(
                    phrase.strip() for phrase in row["facets"] if phrase.strip() and phrase.strip().casefold() in source
                ))
                results[key] = phrases[:4] if len(phrases) >= 2 else []
        except (RuntimeError, ValueError, KeyError, TypeError, AttributeError) as error:
            failures.append({"input_ids": list(sources), "error": str(error)})
        print(f"Qwen facets: processed {start + len(batch)}/{len(questions)} questions", flush=True)
    return results, failures


def metrics(rows, cap=None):
    answered = [row for row in rows if row["gold"]]
    cutoffs = (1, 2, 3, 5, 10)
    if cap is not None:
        budgets = cap
    else:
        budgets = {row["id"]: len(row["matches"]) for row in answered}
    hits = [(set(row["gold"]), [m["memory_id"] for m in row["matches"]]) for row in answered]
    return {
        "answerable": len(answered),
        "top1": sum(bool(found and found[0] in gold) for gold, found in hits),
        "all_at_k": {str(k): sum(gold.issubset(found[:k]) for gold, found in hits) for k in cutoffs},
        "complete_at_budget": sum(gold.issubset(found[:budgets[row["id"]]])
                                  for row, (gold, found) in zip(answered, hits, strict=True)),
        "mean_returned": round(statistics.mean(len(row["matches"]) for row in rows), 2),
    }


def summarize(rows_by_policy):
    shortlist_budgets = {row["id"]: len(row["matches"]) for row in rows_by_policy["shortlist_labeled"]}
    result = {}
    for policy, rows in rows_by_policy.items():
        core = [row for row in rows if 0 < len(row["gold"]) <= 3]
        missed = [row for row in rows if not row["gold"]]
        known_scores = [row["matches"][0]["score"] for row in rows if row["gold"] and row["matches"]]
        absent_scores = [row["matches"][0]["score"] for row in missed if row["matches"]]
        result[policy] = {
            **metrics(rows), "one_to_three_records": metrics(core),
            "complete_at_labeled_shortlist_budget": metrics(rows, shortlist_budgets)["complete_at_budget"],
            "groups": {family: metrics([row for row in rows if row["family"] == family])
                       for family in sorted({row["family"] for row in rows}) if family != "missing"},
            "missing_cases_with_results": sum(bool(row["matches"]) for row in missed),
            "missing_case_count": len(missed),
            "answerable_top_score_median": round(statistics.median(known_scores), 4),
            "missing_top_score_median": round(statistics.median(absent_scores), 4),
            "missing_above_answerable_top_score_min": sum(score >= min(known_scores) for score in absent_scores),
        }
    return result


async def evaluate(args):
    if not HOLDOUT_DB.is_file():
        raise FileNotFoundError("Build the new corpus with holdout_data.py before scoring it.")
    before = frozen_files()
    episodes, questions = fixture()
    store = MemoryStore(HOLDOUT_DB)
    with closing(store.connect()) as connection:
        targets = dict(connection.execute("SELECT key,memory_id FROM stress_targets"))
        size, = connection.execute("SELECT count(*) FROM memories").fetchone()
        vector_count, = connection.execute("SELECT count(*) FROM cues").fetchone()
        fingerprint, = connection.execute("SELECT value FROM settings WHERE name='holdout_fingerprint'").fetchone()
    source_digest = hashlib.sha256(Path(__file__).with_name("holdout_data.py").read_bytes() + str(size).encode()).hexdigest()
    if targets.keys() != {key for key, *_ in episodes} or fingerprint != source_digest:
        raise RuntimeError("Finish building the corpus with its original fixture before measuring it.")

    auto, auto_errors = await asyncio.to_thread(qwen_facets, questions) if args.qwen_facets else ({}, [])
    policies = {**POLICIES, **(AUTO_POLICIES if args.qwen_facets else {})}
    cached = {}

    def memoized_embed(inputs):
        uncached = list(dict.fromkeys(item for item in inputs if item not in cached))
        if uncached:
            cached.update(zip(uncached, embed(uncached), strict=True))
        return [cached[item] for item in inputs]

    rows = {policy: [] for policy in policies}
    with patch("memory_db.embed", memoized_embed):
        async with create_connected_server_and_client_session(build_server(store, read_only=True, advanced_recall=True)) as session:
            for idx, question in enumerate(questions, 1):
                for policy, (strategy, adaptive, facet_source) in policies.items():
                    facets = question.facets if facet_source == "labeled" else auto.get(question.key) if facet_source == "qwen" else None
                    response = await memory_call(session, "recall", {
                        "query": question.text, "limit": LIMIT, "strategy": strategy,
                        "adaptive": adaptive, "facets": list(facets) if facets else None,
                    })
                    matches = [{key: match[key] for key in ("memory_id", "title", "score", "selection", "exact_nickname")
                                if key in match} for match in response["matches"]]
                    rows[policy].append({"id": question.key, "family": question.family, "query": question.text,
                                         "facets": facets, "gold": [targets[key] for key in question.gold],
                                         "matches": matches})
                if idx % 9 == 0:
                    print(f"MCP retrieval: {idx}/{len(questions)} questions across {len(policies)} policies", flush=True)

    if before != frozen_files():
        raise RuntimeError("The ranker, embedding code, or fixture changed during evaluation.")
    summary = summarize(rows)
    report = {"episodes": size, "vectors": vector_count, "questions": len(questions), "ranker_files": before,
              "fixture_fingerprint": fingerprint, "embedding_model": EMBEDDING_MODEL, "query_limit": LIMIT,
              "qwen_facets": {"model": CHAT_MODEL, "requested": args.qwen_facets,
                               "with_usable_facets": sum(bool(phrases) for phrases in auto.values()),
                               "processed": len(auto), "errors": auto_errors}, "summary": summary, "traces": rows}
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{size:,} episodes, {vector_count:,} vectors, {len(questions)} fresh questions")
    for policy, entry in summary.items():
        print(f"{policy:21s} first {entry['top1']:2d}/{entry['answerable']}  "
              f"all@3 {entry['all_at_k']['3']:2d}  all@5 {entry['all_at_k']['5']:2d}  "
              f"complete {entry['complete_at_budget']:2d}  avg returned {entry['mean_returned']:.2f}")
    print(f"\nReport: {REPORT}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qwen-facets", action="store_true", help="Also compare clues extracted blindly by the local chat model.")
    asyncio.run(evaluate(parser.parse_args()))
