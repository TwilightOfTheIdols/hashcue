import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


OLLAMA_URL = "http://127.0.0.1:11434"
CHAT_MODEL = "qwen3.5:4b"
EMBEDDING_MODEL = "qwen3-embedding:0.6b"


def post_ollama(path, payload, timeout=120):
    request = Request(
        OLLAMA_URL + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama {path} returned {error.code}: {detail}") from error
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"Cannot reach Ollama at {OLLAMA_URL}: {error}") from error


def embed(texts):
    return post_ollama(
        "/api/embed",
        {"model": EMBEDDING_MODEL, "input": texts, "truncate": False, "options": {"num_ctx": 2048}},
    )["embeddings"]
