"""Deterministic test vectors for unrelated inputs, without an embedding server."""
from hashlib import sha256


def distinct_vectors(texts):
    return [[value - 127.5 for value in sha256(text.encode()).digest()] for text in texts]
