"""Append-only candidate indexes. SQLite remains the source of records and vectors."""

from collections import defaultdict
from heapq import nsmallest
import re
from threading import Lock

import numpy as np

from memory_safety import identifiers


class DuplicateIndex:
    """Incremental primary vectors, refreshed only under SQLite's write lock."""

    def __init__(self, *, universal=False):
        self.universal = universal
        self.records = []
        self.by_title = defaultdict(list)
        self.by_code = defaultdict(list)
        self.matrix = None
        self.through = 0

    @staticmethod
    def title_key(title):
        return " ".join(title.casefold().split())

    def refresh(self, connection, decode_vector):
        # Read only committed rows before this transaction inserts anything.
        # Rolled-back saves therefore never enter the cache.
        rows = connection.execute(
            """SELECT c.id, m.id, m.title, c.vector, c.cue_text FROM cues c
               JOIN memories m ON m.id = c.memory_id
               WHERE c.id > ? AND c.section_id IS NULL AND c.source IS NULL
                 AND m.status='active'
                 AND NOT EXISTS (SELECT 1 FROM fact_series f WHERE f.memory_id = c.memory_id
                                 AND (?=0 OR f.fact_key NOT LIKE '@memory/%'))
                 AND NOT EXISTS (SELECT 1 FROM people p WHERE p.memory_id = c.memory_id)
               ORDER BY c.id""", (self.through, self.universal),
        )
        for cue_id, memory_id, title, encoded, cue in rows:
            vector = decode_vector(encoded)
            n = len(self.records)
            if self.matrix is None:
                self.matrix = np.empty((64, len(vector)), dtype=np.float32)
            if vector.shape != self.matrix.shape[1:]:
                raise ValueError("Stored embedding dimensions differ.")
            if n == len(self.matrix):
                expanded = np.empty((2 * n, len(vector)), dtype=np.float32)
                expanded[:n] = self.matrix
                self.matrix = expanded
            self.matrix[n] = vector
            self.records.append((memory_id, title))
            self.by_title[self.title_key(title)].append(memory_id)
            if self.universal:
                for code in identifiers(cue):
                    if any(c.isalpha() for c in code):
                        self.by_code[code].append(memory_id)
            self.through = cue_id

    def scores(self, query):
        if not self.records:
            return np.empty(0)
        # Accumulate in double precision without allocating a double copy of the matrix.
        vectors = self.matrix[:len(self.records)]
        if len(query) != vectors.shape[1]:
            raise ValueError("Query and stored embedding dimensions differ.")
        return np.einsum("ij,j->i", vectors, query, dtype=np.float64)

    def nearest(self, query):
        scores = self.scores(query)
        order = np.argsort(-scores, kind="stable")[:3]
        return [(float(scores[i]), *self.records[i]) for i in order]

    def similar(self, query, minimum, *, lead):
        """Include a weaker match only if its score stands out from the runner-up."""
        scores = self.scores(query)
        hits = np.flatnonzero(scores >= minimum)
        if not len(hits) and len(scores) >= 2:
            first = scores.argmax()
            if scores[first] >= minimum - lead and scores[first] - np.partition(scores, -2)[-2] >= lead:
                yield self.records[first][0]
            return
        for i in hits[np.argsort(-scores[hits], kind="stable")]:
            yield self.records[i][0]


def cue_words(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


class AliasLookup:
    """Find exact cue phrases with hash lookups over query n-grams."""

    def __init__(self):
        self.exact = defaultdict(list)
        self.phrases = defaultdict(list)
        self.lengths = set()

    def add(self, key, raw_alias):
        alias = cue_words(raw_alias)
        if not alias:
            return
        self.exact[alias].append(key)
        short = alias.removeprefix("the ")
        length = len(short.split())
        if length > 1:
            self.phrases[short].append(key)
            self.lengths.add(length)

    def find(self, query):
        text = cue_words(query)
        words = text.split()
        matches = set(self.exact.get(text, ()))
        for length in self.lengths:
            for start in range(len(words) - length + 1):
                matches.update(self.phrases.get(" ".join(words[start:start + length]), ()))
        return matches


class LocalityBuckets:
    """Random-hyperplane LSH for cosine similarity, with bounded bucket probes."""

    TABLE_COUNT = 8
    BITS = 12

    def __init__(self, dimensions):
        rng = np.random.default_rng(619_411)
        self.planes = rng.standard_normal((self.TABLE_COUNT * self.BITS, dimensions), dtype=np.float32)
        self.weights = 1 << np.arange(self.BITS, dtype=np.uint16)
        self.tables = [defaultdict(list) for _ in range(self.TABLE_COUNT)]

    def signatures(self, vectors):
        signs = (vectors @ self.planes.T >= 0).reshape(-1, self.TABLE_COUNT, self.BITS)
        return signs @ self.weights

    def add(self, keys, vectors):
        for key, signatures in zip(keys, self.signatures(vectors), strict=True):
            for table, signature in zip(self.tables, signatures, strict=True):
                table[int(signature)].append(int(key))

    def search(self, vector, limit):
        votes = defaultdict(int)
        bucket_cap = min(64, limit)
        for table, code in zip(self.tables, self.signatures(vector[None, :])[0], strict=True):
            signature = int(code)
            for offset in (0, *(1 << bit for bit in range(self.BITS))):
                bucket = table.get(signature ^ offset, ())
                if len(bucket) > bucket_cap:
                    # Spread probes across an oversized bucket without scanning it.
                    bucket = [bucket[index * len(bucket) // bucket_cap] for index in range(bucket_cap)]
                weight = 2 if offset == 0 else 1
                for key in bucket:
                    votes[key] += weight
        return nsmallest(limit, votes, key=lambda key: (-votes[key], key))


class HnswCandidates:
    def __init__(self, dimensions):
        from usearch.index import Index

        self.index = Index(ndim=dimensions, metric="cos", dtype="f32", connectivity=16,
                           expansion_add=96, expansion_search=96)

    def add(self, keys, vectors):
        self.index.add(keys, vectors, threads=1)

    def search(self, vector, limit):
        self.index.expansion_search = max(96, 2 * limit)
        return self.index.search(vector, count=limit, threads=1).keys


class IndexState:
    def __init__(self, index):
        self.index = index
        self.memories = {}
        self.through = 0


class CandidateSearch:
    """Refresh only newly appended cue IDs and select a pool for SQLite hydration."""

    def __init__(self, decode_vector):
        self.decode_vector = decode_vector
        self.states = {}
        self.aliases = AliasLookup()
        self.alias_memories = {}
        self.alias_through = 0
        self.lock = Lock()

    def find(self, connection, backend, vectors, query, strategy, adaptive, limit):
        with self.lock:
            latest = connection.execute("SELECT max(id) FROM cues").fetchone()[0] or 0
            whole_only = strategy == "overall"
            key = (backend, whole_only)
            state = self.states.get(key)
            if latest < self.alias_through or (state and latest < state.through):
                # A concurrent caller indexed a newer SQLite snapshot. This snapshot can use exact search.
                return set(), {"path": "exact_fallback"}, latest

            direct = set()
            if not whole_only:
                for row in connection.execute(
                    "SELECT id, memory_id, cue_text FROM cues WHERE source IS NOT NULL AND id > ? AND id <= ? ORDER BY id",
                    (self.alias_through, latest),
                ):
                    self.aliases.add(row["id"], row["cue_text"])
                    self.alias_memories[row["id"]] = row["memory_id"]
                self.alias_through = latest
                direct = self.aliases.find(query)
                if direct and (adaptive or strategy == "shortlist"):
                    return {self.alias_memories[cue] for cue in direct}, {
                        "path": "exact_alias", "candidate_vectors": len(direct),
                    }, latest

            if state is None:
                cls = HnswCandidates if backend == "hnsw" else LocalityBuckets
                state = self.states[key] = IndexState(cls(vectors.shape[1]))

            while state.through < latest:
                # Each page finishes its read before building. Cue IDs up to latest are immutable.
                batch = connection.execute(
                    """SELECT id, memory_id, vector FROM cues WHERE id > ? AND id <= ?
                       AND (? = 0 OR (section_id IS NULL AND source IS NULL)) ORDER BY id LIMIT 512""",
                    (state.through, latest, whole_only),
                ).fetchall()
                if not batch:
                    break
                cue_ids = np.asarray([row["id"] for row in batch], dtype=np.uint64)
                try:
                    state.index.add(cue_ids, np.stack([self.decode_vector(row["vector"]) for row in batch]))
                except Exception:
                    self.states.pop(key)
                    raise
                state.memories.update((row["id"], row["memory_id"]) for row in batch)
                state.through = batch[-1]["id"]
            state.through = latest

            count = min(limit, len(state.memories))
            hits = {int(cue) for vector in vectors for cue in state.index.search(vector, count)} if count else set()
            memories = {state.memories[cue] for cue in hits}
            memories.update(self.alias_memories[cue] for cue in direct)
            return memories, {"path": backend, "indexed_vectors": len(state.memories),
                              "candidate_vectors": len(hits | direct)}, latest
