"""Exercise the ANN tools and compare them with exact recall on existing stress corpora."""

import argparse
import asyncio
from contextlib import closing
import json
import sqlite3
import statistics
import time
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from mcp.shared.memory import create_connected_server_and_client_session

from holdout_data import HOLDOUT_DB, fixture
from memory_chat import memory_call
from memory_db import DEFAULT_DB, MemoryStore, QUERY_INSTRUCTION, decode_vector, encode_vector
from memory_server import build_server
from ollama_local import embed
from stress_data import CASES, STRESS_DB, STRESS_DIR


async def demo(path):
    store = MemoryStore(path)
    async with create_connected_server_and_client_session(build_server(store, advanced_recall=True)) as session:
        plan = await memory_call(session, "remember", {
            "title": "Bell House exhibit plan", "sections": {"Plan": "Plan for the Bell House radio exhibit."},
        })
        crate = await memory_call(session, "remember", {
            "title": "Bell House equipment collection", "sections": {"Pickup": "Collect the calibration meter at 14:30."},
        })
        initial = crate["memory_id"]
        section = crate["sections"][0]["section_id"]
        await memory_call(session, "link_memory", {
            "source_memory_id": initial, "source_section_id": section,
            "target_memory_id": plan["memory_id"], "relation": "part_of",
            "evidence": "Equipment collection belongs to the Bell House exhibit plan.",
        })
        warm = {}
        for backend in ("hnsw", "lsh"):
            result = await memory_call(session, "recall", {
                "query": "Bell House radio exhibit plan", "search_backend": backend,
            })
            assert result["matches"] and result["search"]["indexed_vectors"] == 4, result
            warm[backend] = result["search"]["indexed_vectors"]

        # A separate store writes through SQLite while both indexes are already warm.
        other = MemoryStore(path)
        report = other.remember("Signed insurance form for the gallery", {"Document": "The insurance signer was Leah."})
        other.add_cue(initial, section, "the cobalt trunk", "I call the equipment collection the cobalt trunk.")
        for backend in warm:
            updated = await memory_call(session, "recall", {
                "query": "When do I collect the cobalt trunk?", "search_backend": backend,
            })
            assert updated["search"]["indexed_vectors"] == warm[backend] + 3, updated
            assert updated["matches"][0]["memory_id"] == initial and updated["matches"][0]["exact_nickname"], updated
            title = await memory_call(session, "recall", {
                "query": "Signed insurance form for the gallery", "search_backend": backend, "strategy": "overall",
            })
            assert title["matches"][0]["memory_id"] == report["memory_id"], title
            assert title["search"]["indexed_vectors"] == 3, title

        correction = other.correct((initial, section), "Bell House pickup correction", {
            "Pickup": "Collect the calibration meter at 16:15.",
        }, "The shop called to move the pickup to 16:15.")
        for backend in warm:
            result = await memory_call(session, "recall", {
                "query": "When should I collect the cobalt trunk?", "strategy": "shortlist",
                "search_backend": backend, "include_related": True,
            })
            assert result["search"]["path"] == "exact_alias" and result["search"]["reranked_vectors"] == 3, result
            assert result["matches"][0]["memory_id"] == correction["memory_id"], result
            assert "16:15" in result["matches"][0]["text"], result
            assert plan["memory_id"] in {hit["memory_id"] for hit in result["related"]}, result
        print("Both indexes picked up a late alias and a new episode. Alias shortcuts followed the correction and its plan link.")


def corpus_cases(path):
    with closing(MemoryStore(path).connect()) as connection:
        keys = dict(connection.execute("SELECT key,memory_id FROM stress_targets"))
        episodes, count = connection.execute("SELECT (SELECT count(*) FROM memories), count(*) FROM cues").fetchone()
    if path == HOLDOUT_DB:
        cases = [(item.key, item.text, list(item.facets), item.gold) for item in fixture()[1]]
    else:
        cases = [(key, query, facets, gold) for key, query, facets, gold, _, _ in CASES]
    return episodes, count, [(case, query, facets, {keys[key] for key in gold}) for case, query, facets, gold in cases]


def benchmark(path, budgets=(64, 128)):
    episodes, vectors, cases = corpus_cases(path)
    store = MemoryStore(path)
    texts = list(dict.fromkeys(f"Instruct: {QUERY_INSTRUCTION}\nQuery: {text}"
                              for _, query, facets, _ in cases for text in (query, *facets)))
    cached = {}
    for start in range(0, len(texts), 32):
        batch = texts[start:start + 32]
        cached.update(zip(batch, embed(batch), strict=True))
    rows = []
    baseline = {}
    with patch("memory_db.embed", lambda texts: [cached[text] for text in texts]):
        modes = [("exact", budgets[0]), *((backend, size) for backend in ("hnsw", "lsh") for size in budgets)]
        for backend, candidate_limit in modes:
            # Build only once per index; count the initial SQLite load and construction separately.
            stats = {}
            _, query, facets, _ = cases[0]
            started = time.perf_counter()
            store.recall(query, facets=facets if len(facets) >= 2 else None, search_backend=backend,
                         candidate_limit=candidate_limit, search_stats=stats)
            cold = round(1000 * (time.perf_counter() - started), 2) if candidate_limit == budgets[0] else None
            for key, query, facets, target in cases:
                stats = {}
                started = time.perf_counter()
                results = store.recall(query, facets=facets if len(facets) >= 2 else None, search_backend=backend,
                                       candidate_limit=candidate_limit, search_stats=stats)
                elapsed = round(1000 * (time.perf_counter() - started), 3)
                found = [item["memory_id"] for item in results]
                if backend == "exact":
                    baseline[key] = found
                rows.append({"case": key, "backend": backend, "limit": candidate_limit, "matches": found,
                             "gold": sorted(target), "ms": elapsed, "stats": stats, "cold_ms": cold,
                             "exact_top5_overlap": len(set(found) & set(baseline[key])) / len(baseline[key])})
            print(f"{path.stem}: tested {backend} at {candidate_limit} candidates", flush=True)
    summary = {}
    for backend, limit in dict.fromkeys((row["backend"], row["limit"]) for row in rows):
        relevant = [row for row in rows if (row["backend"], row["limit"]) == (backend, limit)]
        known = [row for row in relevant if row["gold"]]
        summary[f"{backend}_{limit}"] = {
            "complete_at5": sum(set(row["gold"]).issubset(row["matches"]) for row in known), "answerable": len(known),
            "mean_exact_top5_overlap": round(statistics.mean(row["exact_top5_overlap"] for row in relevant), 3),
            "median_warm_ms": round(statistics.median(row["ms"] for row in relevant), 2),
            "warm_p95_ms": round(statistics.quantiles([row["ms"] for row in relevant], n=20, method="inclusive")[-1], 2),
            "median_reranked_vectors": statistics.median(row["stats"]["reranked_vectors"] for row in relevant),
            "exact_fallbacks": sum(row["stats"]["path"] == "exact_fallback" for row in relevant),
            "cold_ms": relevant[0]["cold_ms"],
        }
    print(json.dumps({"episodes": episodes, "vectors": vectors, "summary": summary}, indent=2), flush=True)
    return {"episodes": episodes, "vectors": vectors, "summary": summary, "traces": rows}


def scaled_corpus(path, episodes):
    with closing(sqlite3.connect(STRESS_DB)) as source, closing(sqlite3.connect(path)) as target:
        source.backup(target)
    store = MemoryStore(path)
    with closing(store.connect()) as connection:
        initial = connection.execute("SELECT count(*) FROM memories").fetchone()[0]
        templates = np.stack([decode_vector(row[0]) for row in connection.execute(
            """SELECT c.vector FROM cues AS c LEFT JOIN stress_targets AS t ON t.memory_id = c.memory_id
               WHERE t.memory_id IS NULL ORDER BY c.id LIMIT 1800"""
        )])
    if episodes <= initial:
        raise ValueError(f"Scale corpus must exceed the {initial} episodes in the original corpus.")
    rng = np.random.default_rng(217_009)
    with closing(store.connect()) as connection, connection:
        for start in range(initial, episodes, 256):
            end = min(start + 256, episodes)
            count = (end - start) * 3
            # Low-cost artificial distractors for throughput; the scored original records remain intact.
            base_vectors = templates[rng.integers(0, len(templates), count)]
            noise = rng.normal(0, 0.012, base_vectors.shape).astype(np.float32)
            vectors = base_vectors + noise
            vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
            for offset, index in enumerate(range(start, end)):
                title = f"Scale probe filler {index}"
                memory = connection.execute("INSERT INTO memories(title) VALUES (?)", (title,)).lastrowid
                sections = []
                for label in ("Context", "Detail"):
                    sections.append(connection.execute(
                        "INSERT INTO sections(memory_id, label, body) VALUES (?, ?, ?)", (memory, label, title),
                    ).lastrowid)
                connection.executemany(
                    "INSERT INTO cues(memory_id, section_id, cue_text, vector) VALUES (?, ?, ?, ?)",
                    ((memory, section, title, encode_vector(vector))
                     for section, vector in zip((None, *sections), vectors[offset * 3:offset * 3 + 3], strict=True)),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--benchmark", action="store_true", help="Run retrieval and timing comparisons on both stress databases.")
    modes.add_argument("--scale", type=int, metavar="EPISODES", help="Run a timing probe using synthetic vector distractors.")
    args = parser.parse_args()
    if args.benchmark:
        paths = (STRESS_DB, HOLDOUT_DB)
        if not all(path.is_file() for path in paths):
            parser.error("Build the databases with stress_data.py and holdout_data.py before benchmarking.")
        reports = {path.stem: benchmark(path) for path in paths}
        report = STRESS_DIR / "vector_index_benchmark.json"
        report.write_text(json.dumps(reports, indent=2), encoding="utf-8")
        print(f"Benchmark report: {report}")
    else:
        database = DEFAULT_DB.with_name(f".memory-demo-{uuid4().hex}.sqlite3")
        database.touch(exist_ok=False)
        try:
            if args.scale:
                if not STRESS_DB.is_file():
                    parser.error("Build the original database with stress_data.py before the scaling probe.")
                scaled_corpus(database, args.scale)
                result = benchmark(database, budgets=(64,))
                result["note"] = "Artificial distractors derived from background vectors. Use this for timing, not recall quality."
                report = STRESS_DIR / "vector_index_scale.json"
                report.write_text(json.dumps(result, indent=2), encoding="utf-8")
                print(f"Scale report: {report}")
            else:
                asyncio.run(demo(database))
        finally:
            database.unlink(missing_ok=True)
