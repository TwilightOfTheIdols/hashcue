"""Measure retrieval and local chat decisions on the seeded memory MCP server."""

import argparse
import asyncio
from collections import Counter
from contextlib import closing
import json
import re
import sqlite3
import statistics
import sys
import time
import unicodedata

import numpy as np

from benchmark_evidence import evidence_trace
from memory_chat import SYSTEM, chat_turn, memory_call, ollama_tools
from memory_db import MemoryStore, unit_vector
from ollama_local import CHAT_MODEL, embed, post_ollama
from stress_client import STRESS_URL, stress_session
from stress_data import CASES, STRESS_DB, STRESS_DIR


NANO = "nemotron-3-nano:4b"
MODEL_CASES = {"montreal", "northstar", "lisbon", "dentist", "windy", "deploy", "ferry", "mural"}
RANKINGS = ("overall", "best", "facets", "combined", "fusion", "best_adaptive",
            "facets_adaptive", "combined_adaptive", "fusion_adaptive", "shortlist")
ALT_QUERIES = {
    "montreal": "Maya and I took VIA into Montréal, then stayed off Jean-Talon. When was Andre meeting us at the station?",
    "northstar": "I need the amount Jo signed off during Northstar's March nonprofit renewal. How big was our invoice credit?",
    "lisbon": "Do you know the room for Ren's Lisbon review? I remember there were spring and early summer bookings.",
    "dentist": "What check-in time replaced the old July time for my crown?",
    "windy": "Remind me when we booked the windy one.",
    "deploy": "Which version should Priya hand over for Cedar's staged invoice export? I already have the production build.",
    "song": "Blue Monday was what I had on when I put money down for a room. How much went on deposit?",
    "mural": "Was the bill for the Juniper mural supplies within Leila's limit? What's the difference?",
}
LOCAL_SYSTEM = SYSTEM + """
For a question involving two records, inspect both before answering. A nearby event in a different place or on a different date cannot supply the requested confirmation number or fact."""


def write_report(name, payload):
    (STRESS_DIR / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def fixture_info():
    with closing(sqlite3.connect(STRESS_DB)) as db:
        targets = dict(db.execute("SELECT key, memory_id FROM stress_targets"))
        count = db.execute("SELECT count(*) FROM memories").fetchone()[0]
        vectors = db.execute("SELECT count(*) FROM cues").fetchone()[0]
    return targets, count, vectors


async def benchmark_retrieval(sizes, targets, url, report, modes, expanded=False):
    rows = []
    cases = CASES + [
        (f"{name}_alternate", ALT_QUERIES[name], facets, keys, expressions, kind)
        for name, _, facets, keys, expressions, kind in CASES if expanded and name in ALT_QUERIES
    ]
    async with stress_session(url) as session:
        await memory_call(session, "recall", {"query": "Pick up time for my train", "limit": 1})
        # Rotate the order to avoid systematically favoring one strategy's request timing.
        for index, (name, query, facets, gold_keys, _, _) in enumerate(cases):
            gold = {targets[key] for key in gold_keys}
            for offset in range(len(modes)):
                mode = modes[(index + offset) % len(modes)]
                args = {"query": query, "limit": 10}
                if mode == "overall":
                    args["strategy"] = "overall"
                if mode.startswith("combined"):
                    args["strategy"] = "combined"
                if mode.startswith("fusion"):
                    args["strategy"] = "fusion"
                if mode == "shortlist":
                    args["strategy"] = "shortlist"
                if mode.startswith(("facets", "combined", "fusion", "shortlist")) and len(facets) >= 2:
                    args["facets"] = facets
                if mode.endswith("adaptive"):
                    args["adaptive"] = True
                started = time.perf_counter()
                response = await memory_call(session, "recall", args)
                elapsed = round(1000 * (time.perf_counter() - started), 1)
                matches = response["matches"]
                ranks = [position for position, match in enumerate(matches, 1) if match["memory_id"] in gold]
                rows.append({"case": name, "mode": mode, "ms": elapsed, "gold": sorted(gold),
                             "ranks": ranks, "matches": matches})

    summary = {}
    for mode in modes:
        mode_rows = [row for row in rows if row["mode"] == mode]
        scored = [row for row in mode_rows if row["gold"]]
        latency = [row["ms"] for row in mode_rows]
        summary[mode] = {
            "top1": sum(1 in row["ranks"] for row in scored),
            "any_hit_at5": sum(any(rank <= 5 for rank in row["ranks"]) for row in scored),
            "all_hits_at5": sum(sum(rank <= 5 for rank in row["ranks"]) == len(row["gold"]) for row in scored),
            "scored": len(scored), "median_ms": round(statistics.median(latency), 1),
            "p95_ms": round(statistics.quantiles(latency, n=20, method="inclusive")[-1], 1),
            "mean_returned": round(statistics.mean(len(row["matches"]) for row in mode_rows), 2),
            "alternate_top1": sum(1 in row["ranks"] for row in scored if row["case"].endswith("_alternate")),
            "alternate_scored": sum(row["case"].endswith("_alternate") for row in scored),
            "cutoffs": {
                k: {
                    "any": sum(any(rank <= k for rank in row["ranks"]) for row in scored),
                    "all": sum(sum(rank <= k for rank in row["ranks"]) == len(row["gold"]) for row in scored),
                }
                for k in (1, 3, 5, 10)
            },
        }
    write_report(report, {**sizes, "summary": summary, "cases": rows})
    print(json.dumps(summary, indent=2), flush=True)
    for name, _, _, keys, _, _ in cases:
        if keys:
            print(name, {row["mode"]: row["ranks"] for row in rows if row["case"] == name}, flush=True)


def rotate_pairs(vectors):
    rotated = vectors.copy()
    # Rotate each pair by 45 degrees. This preserves all Euclidean distances and cosine similarities.
    scale = 1 / np.sqrt(2)
    rotated[..., ::2] = (vectors[..., ::2] + vectors[..., 1::2]) * scale
    rotated[..., 1::2] = (vectors[..., 1::2] - vectors[..., ::2]) * scale
    return rotated


def axis_diagnostic(sizes, targets):
    store = MemoryStore(STRESS_DB)
    with closing(store.connect()) as connection:
        cue_ids, starts, matrix, _ = store._search_matrix(connection)
        ids = dict(connection.execute("SELECT id, memory_id FROM cues WHERE section_id IS NULL AND source IS NULL"))
    memory_ids = np.asarray([ids[cue_ids[index]] for index in starts])
    whole = matrix[starts]
    rotated = rotate_pairs(whole)
    cases = [case for case in CASES if case[3]]
    instruction = "Given a cue from a conversation, retrieve relevant saved memories."
    queries = np.asarray([
        unit_vector(vector) for vector in embed([f"Instruct: {instruction}\nQuery: {case[1]}" for case in cases])
    ], dtype="<f4")
    rows = []
    for (name, _, _, keys, _, _), query, rotated_query in zip(cases, queries, rotate_pairs(queries), strict=True):
        gold = {targets[key] for key in keys}
        original_cos = whole @ query
        rotated_cos = rotated @ rotated_query
        cosine_top = memory_ids[np.argsort(-original_cos, kind="stable")[:5]].tolist()
        rotated_top = memory_ids[np.argsort(-rotated_cos, kind="stable")[:5]].tolist()
        euclidean = np.linalg.norm(whole - query, axis=1)
        euclidean_top = memory_ids[np.argsort(euclidean, kind="stable")[:5]].tolist()

        def count_close_axes(vectors, cue, cosines):
            active = np.argsort(-np.abs(cue))[:64]
            values = vectors[:, active]
            query_values = cue[active]
            close = ((np.abs(values - query_values) <= 0.025)
                     & (np.sign(values) == np.sign(query_values))).sum(axis=1)
            return memory_ids[np.lexsort((-cosines, -close))[:5]].tolist()

        axes = count_close_axes(whole, query, original_cos)
        axes_rotated = count_close_axes(rotated, rotated_query, rotated_cos)
        rows.append({"case": name, "gold": sorted(gold), "cosine": cosine_top,
                     "euclidean": euclidean_top, "rotated_cosine": rotated_top,
                     "axis_count": axes, "rotated_axis_count": axes_rotated})
    summary = {
        "scored": len(rows),
        "same_cosine_and_euclidean_top5": sum(row["cosine"] == row["euclidean"] for row in rows),
        "same_cosine_top5_after_rotation": sum(row["cosine"] == row["rotated_cosine"] for row in rows),
        "same_axis_count_top5_after_rotation": sum(row["axis_count"] == row["rotated_axis_count"] for row in rows),
        "axis_count_any_hit_at5": sum(bool(set(row["gold"]) & set(row["axis_count"])) for row in rows),
        "rotated_axis_count_any_hit_at5": sum(bool(set(row["gold"]) & set(row["rotated_axis_count"])) for row in rows),
    }
    write_report("axes.json", {**sizes, "summary": summary, "cases": rows})
    print(json.dumps(summary, indent=2), flush=True)


def answer_matches(name, answer, expressions, kind):
    normalized = unicodedata.normalize("NFKC", answer).translate(str.maketrans({"’": "'", "‘": "'", "‐": "-"}))
    text = " ".join(normalized.split())
    if not all(re.search(pattern, text, re.IGNORECASE) for pattern in expressions):
        return False
    if kind == "clarify":
        asks = re.search(r"\?|clarify|which one|which session", text, re.IGNORECASE)
        gives_both = re.search(r"april.{0,45}tagus c", text, re.IGNORECASE) and re.search(
            r"june.{0,45}alfama 2", text, re.IGNORECASE)
        return bool(asks or gives_both)
    if kind == "missing":
        return not bool(re.search(r"\bVI-20431\b", text, re.IGNORECASE))
    wrong = {
        "montreal": r"\b(?:5:15|7:05|17:15|19:05)\b", "northstar": r"\b(?:2,?400|4,?500)\b",
        "dentist": r"\b(?:8:15|10:00)\b", "windy": r"\b(?:11:00|1:30)\b",
        "deploy": r"invoice-export-v(?:2\.8\.1|3\.0\.0)",
    }
    return not (name in wrong and re.search(wrong[name], text, re.IGNORECASE))


async def benchmark_models(sizes, targets, models, url, selected_cases, report):
    complete = {}
    async with stress_session(url) as session:
        tools = await ollama_tools(session)
        for model in models:
            print(f"\n{model}", flush=True)
            try:
                await asyncio.to_thread(post_ollama, "/api/chat", {
                    "model": model, "messages": [{"role": "user", "content": "Reply ready."}],
                    "stream": False, "think": False, "options": {"num_ctx": 4096, "num_predict": 8},
                }, timeout=45)
            except RuntimeError as error:
                complete[model] = {"error": str(error)}
                print(str(error), flush=True)
                continue
            outcomes = []
            for name, query, _, gold_keys, expressions, kind in CASES:
                if name not in selected_cases:
                    continue
                gold = {targets[key] for key in gold_keys}
                initial = [{"role": "system", "content": LOCAL_SYSTEM}]
                started = time.perf_counter()
                try:
                    answer, calls = await chat_turn(session, tools, initial, query, model, timeout=45)
                except RuntimeError as error:
                    answer, calls = str(error), []
                elapsed = round(time.perf_counter() - started, 2)
                trace = evidence_trace(calls)
                evidence = {targets["seattle"]} if name == "ferry" else gold
                grounded = trace["recalled"] and evidence.issubset(trace["read_ids"])
                matches_answer = answer_matches(name, answer, expressions, kind)
                exposed = set(trace["candidates"]) | set(trace["read_ids"]) | set(trace["historical_ids"])
                outcomes.append({"case": name, "gold": sorted(gold), "seen": sorted(exposed), **trace,
                                 "correct": matches_answer and grounded, "answer_matches": matches_answer,
                                 "grounded": grounded, "seconds": elapsed, "answer": answer, "calls": calls})
                print(f"  {name}: {'pass' if outcomes[-1]['correct'] else 'fail'} ({elapsed:.2f}s) {answer[:165]}", flush=True)
                if not calls and answer.startswith("Cannot reach Ollama"):
                    break
            call_counts = Counter(tool for row in outcomes for tool, _, _ in row["calls"])
            complete[model] = {
                "correct": sum(row["correct"] for row in outcomes), "total": len(outcomes),
                "grounded": sum(row["grounded"] for row in outcomes),
                "median_s": round(statistics.median(row["seconds"] for row in outcomes), 2),
                "tool_calls": dict(call_counts), "cases": outcomes,
            }
            write_report(report, {**sizes, "models": complete})
            print({key: value for key, value in complete[model].items() if key != "cases"}, flush=True)
            try:
                await asyncio.to_thread(post_ollama, "/api/generate", {"model": model, "keep_alive": 0}, timeout=15)
            except RuntimeError as error:
                print(f"Could not unload {model}: {error}", flush=True)
    write_report(report, {**sizes, "models": complete})


async def main(args):
    targets, episodes, vectors = fixture_info()
    sizes = {"episodes": episodes, "vectors": vectors}
    print(f"{episodes:,} episodes / {vectors:,} vectors", flush=True)
    if args.mode in {"retrieval", "all"}:
        await benchmark_retrieval(sizes, targets, args.url, args.retrieval_report,
                                  args.ranking or RANKINGS, args.expanded)
    if args.mode in {"models", "all"}:
        await benchmark_models(sizes, targets, args.model or [CHAT_MODEL, NANO], args.url,
                               set(args.case) if args.case else MODEL_CASES, args.model_report)
    if args.mode == "axes":
        await asyncio.to_thread(axis_diagnostic, sizes, targets)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", default="all", choices=("all", "retrieval", "models", "axes"))
    parser.add_argument("--model", action="append")
    parser.add_argument("--url", default=STRESS_URL)
    parser.add_argument("--retrieval-report", default="retrieval.json")
    parser.add_argument("--model-report", default="models.json")
    parser.add_argument("--case", action="append", choices=[case[0] for case in CASES])
    parser.add_argument("--expanded", action="store_true", help="Include eight alternate question wordings.")
    parser.add_argument("--ranking", action="append", choices=RANKINGS)
    asyncio.run(main(parser.parse_args()))
