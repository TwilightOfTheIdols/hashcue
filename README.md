# HashCue

Local memory for AI assistants. HashCue saves notes in SQLite, finds them by meaning, and follows links between related memories. Corrections retain the original version.

## Try it

With Python 3.12+, uv, and Ollama installed, start Ollama and run these commands in PowerShell.

```powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
ollama pull qwen3-embedding:0.6b
ollama pull qwen3.5:4b
& ./.venv/Scripts/python.exe memory_chat.py
```

Say “Remember that my Eiffel Tower tickets are at 4 p.m.” Type `/new`, then ask “When are my tickets?”

## Connect an MCP client

Use stdio with the absolute path to the virtual environment’s Python executable as the command and the absolute path to `memory_server.py` as its first argument. Add `--db` and a database path to choose where memories are saved.

The server uses the embedding model. The chat model download is for the bundled chat demo.

## Grounding and corrections

- Pass optional `required_anchors` to `recall` for exact IDs from the question.
  HashCue prioritizes literal compound IDs before checking up to ten candidates.
  For example, `RC-17` matches `RC-17.` at the end of a sentence and excludes
  `RC-17.3`, `RC-17-A` and `OLD-RC-17`. All anchors must occur in the same
  current record. A missing match only rules out the candidates checked.
  Use facets for paraphrased clues. Read the record before using it as a source.
  The bundled chat forwards a single explicit identifier such as RC-17 when
  it appears in both the user question and the model's recall query.
- For possible_duplicate, read the closest current record and correct it if
  the new fact replaces it. For distinct events, retry with save_if_similar=true,
  distinct_from_memory_id, and a factual distinction.
- For whole-memory corrections, pass the full updated body and a fresh description
  if you want a compact search summary. Omitting the description indexes the
  updated content directly. Omitting sections carries forward current sections.
  Each section label must remain unique within its parent, ignoring case.
- Old nicknames and live links follow a whole-memory replacement even when
  attached to intermediate section edits. Use `historical=true` with the old
  IDs to retrieve the exact earlier version. Corrections that would collapse
  a containment path into a cycle are rejected.

## Verification

Run the offline tests followed by the live stdio smoke test.

    ./.venv/Scripts/python.exe -B -m unittest discover -v
    ./.venv/Scripts/python.exe -B test_memory_safety.py --live

The live test uses local Ollama and a disposable database. To run the larger
synthetic benchmark, build the corpus with `holdout_data.py` once, then run
`retrieval_round.py --retrieval-only`. Omit the flag to test chat answers too.
The answer report lists candidate IDs, records actually read, historical
reads, and answer matches separately. A passing chat case requires both the
expected answer and reads of the required evidence.

The in-memory indexes assume append-only writes through HashCue. Restart the
server after replacing the SQLite file or making manual changes outside the API.

## Portfolio demo

[Run the synthetic recall demo and see the measured results](docs/portfolio-demo.md).
