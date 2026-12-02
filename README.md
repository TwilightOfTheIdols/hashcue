# Local associative memory

This prototype gives local Ollama chat models persistent memory through an MCP server. SQLite holds the original notes, their sections, and searchable cues. A later conversation can add a cue to an existing section while preserving its original text and the statement that established the association.

## Run it

Ollama must be running on `127.0.0.1:11434`. From this project directory in PowerShell, set up the environment on a fresh checkout with the following commands.

```powershell
uv venv .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
ollama pull qwen3-embedding:0.6b
ollama pull qwen3.5:4b
```

Run the demo or start an interactive chat.

```powershell
& ./.venv/Scripts/python.exe -u demo.py
& ./.venv/Scripts/python.exe memory_chat.py
```

The demo uses temporary databases and synthetic travel details. It compares a query before the nickname exists, with the nickname embedded into the existing section, and with the nickname stored as an independent cue. Qwen adds the cue over MCP, then answers in a fresh chat after the MCP server restarts. Use `demo.py --retrieval-only` to compare the retrieval strategies without running a chat model.

The interactive chat saves to `memory.sqlite3`. Use `/new` to clear the chat history and start a fresh session against the same database. Use `--db path/to/another.sqlite3` to keep a separate set of memories. You can select an installed tool-capable Ollama model with `--model`, for example `--model qwen3.5:9b-q4_K_M`.

You can try these messages in order, entering `/new` between them.

1. “Remember my Paris trip. The Eiffel Tower summit tickets are for 4 p.m. on May 18, and I want to try buckwheat galettes.”
2. “For my Paris trip, I call the Eiffel Tower tickets ‘the windy one.’ Remember that nickname for the existing reservation.”
3. “What time was the windy one?”

## Connect another MCP client

Use stdio transport with the absolute path to `.venv/Scripts/python.exe` as the command and the absolute path to `memory_server.py` as the first argument. Append `--db` and an absolute database path if you want a separate store. The server exposes `remember`, `add_cue`, `recall`, `read_memory`, `link_memory`, `list_memory_links`, and `correct_memory`.

The prototype uses `qwen3-embedding:0.6b` for search. Save a short `title`, an optional one-sentence `description`, and a Markdown `body`. Optional `sections` give individual details their own IDs. The title and description are embedded together as the episode's primary search cue. With no description, the body and any sections supply the text after the title. Existing records keep their original whole-memory vectors and saved links. The bundled chat uses model-initiated tool calls through local Ollama. It can save an explicit alias for an episode or a section.

`remember` compares the proposed memory with existing whole-memory vectors and returns up to three candidates. An exact repeat returns the existing IDs. A cosine match of 0.84 or higher pauses the write for review. After checking the candidate, the caller can use `save_if_similar=true` to save a genuinely separate event. This threshold was picked for the prototype and can be tuned with more examples.

## Link and correct memories

In Codex, ask `local-memory` to save a plan, save the individual details, and link each detail to the plan with `part_of`. A link can target a whole memory or a specific section. `references` follows current versions and `derived_from` identifies the exact original source. `list_memory_links` shows incoming and outgoing links with their supporting evidence. When a cited source has changed, it also shows the current target so you can review any summary that copied the old detail.

Pass the full question as `recall.query`. You can also pass two to four explicit identifying clues as `facets`. Ordinary recall scores one primary vector per episode, prioritizes exact nickname matches, returns up to five matches, and inspects links from the top three. When those matches point to one leading plan, recall can also retrieve its items. Tied plans stay separate. The response includes up to eight linked details under `related`, with the relationship, starting memory, and plan ID when applicable. Use `read_memory` for the body and `list_memory_links` to browse a known plan directly.

Ask for an explicit change with `correct_memory`. For a Markdown memory, provide its complete updated body. Pass a revised description in the same call when the searchable wording should change. A body-only change with the same title and description reuses the primary vector. The replacement, its cues, and the `supersedes` link are saved in one transaction. Normal recall and reads follow corrections. To inspect an exact older record, use `read_memory` with `historical=true`.

```powershell
& ./.venv/Scripts/python.exe -u graph_demo.py
```

The graph demo uses a disposable database and compares vector search with bounded graph expansion on six overlapping checklists. It also verifies a migrated note, duplicate and invalid links, correction retries, and current and historical reads after reconnecting.

## Stress test

The stress corpus lives in `.stress/episodes.sqlite3` and uses synthetic notes. It is separate from the normal chat database. To build it and start a read-only MCP endpoint on loopback, run the following commands. Leave the server running in its own terminal during the test.

```powershell
& ./.venv/Scripts/python.exe stress_data.py --episodes 5000
& ./.venv/Scripts/python.exe memory_server.py --db .stress/episodes.sqlite3 --http-port 8769 --read-only --advanced-recall
```

From a second terminal, run the comparison or inspect individual MCP calls.

```powershell
& ./.venv/Scripts/python.exe -u stress_run.py
& ./.venv/Scripts/python.exe stress_client.py tools
& ./.venv/Scripts/python.exe stress_client.py recall 'my Montréal trip with Maya' --limit 3
```

The runner compares whole-episode vectors, the best individual key per episode, and optional facet matching. A facet is a short, explicit clue supplied by the caller, such as a person, place, date, or condition. The tool returns the best matching evidence for each facet. Combined ranking weights whole-memory similarity, strongest-key similarity, average facet similarity, and the fraction of close facets. Fusion combines the relative rankings from those views. Adaptive ranking treats the requested limit as a cap, retaining at least three leads when available, more when scores are close, and only exact nickname matches if the user reuses a saved nickname. Similarity scores rank candidates. The underlying records supply the evidence.

Results in `.stress/retrieval.json` and `.stress/models.json` include per-case rankings, calls, and answers. Install `nemotron-3-nano:4b` for the two-model run. Use `--mode retrieval --expanded` to test alternate wording and shortlist sizes, or `--mode axes` to check what happens to a raw-coordinate match count when you rotate the vector space.

`shortlist` keeps the facet leader and the two strongest ordinary matches, removing duplicates. A saved nickname restricts that shortlist to the matching aliases. Set `--ranking shortlist` to test this policy on its own.

## Vector search backends

Start the server with `--advanced-recall` to use the full recall argument list for benchmarks or existing callers that set their own options. In this mode, `recall` uses `search_backend="exact"` by default and graph expansion is opt-in with `include_related=true`. Use `search_backend="hnsw"` for the USearch graph index or `search_backend="lsh"` for random-hyperplane hash buckets. `candidate_limit` caps candidates per query or facet. The server loads all the keys from the candidate memories and applies the existing cosine and facet ranking to those keys. An exact saved nickname can bypass the vector index with `shortlist` or adaptive recall. LSH uses an exact scan if its buckets produce zero candidates.

Keep the SQLite file as the source of truth. Indexes live in the server process and build on first use. Warm indexes add only new cue IDs, and preserving those IDs lets graph links and corrections work after indexing. Install the latest project dependencies from `requirements.txt` before trying HNSW.

```powershell
& ./.venv/Scripts/python.exe -u index_demo.py
& ./.venv/Scripts/python.exe -u index_demo.py --benchmark
& ./.venv/Scripts/python.exe -u index_demo.py --scale 20000
```

The benchmark uses the existing stress and held-out databases. It reports index build time separately and compares warm search time, vectors reranked, and complete recall at five. Timings exclude embedding the query. Results go to `.stress/vector_index_benchmark.json`. The scale probe adds artificial distractor vectors to a disposable copy of the stress database and writes its timing report to `.stress/vector_index_scale.json`.

## Held-out retrieval check

The second corpus uses new synthetic episodes and questions, including similar records, updated plans, nicknames shared by two records, four-record requests, and questions with no supported answer. It is stored separately from the first stress corpus. The runner hashes the fixture and ranking code and compares the policies without changing them.

```powershell
& ./.venv/Scripts/python.exe -u holdout_data.py
& ./.venv/Scripts/python.exe -u holdout_run.py --qwen-facets
```

The second command calls the read-only MCP tools through an in-process connection. The optional Qwen pass extracts clues from the question text alone. It uses the same embedding model as the other policies. `.stress/holdout_v1_results.json` includes per-family results, comparisons at the same candidate count, and the ranked IDs for each question.

To compare normal description-based recall against full-cue ranking and test end-to-end answers, run the following command. It copies the held-out database and adds described records with known answers and near misses.

```powershell
& ./.venv/Scripts/python.exe -u retrieval_round.py --descriptions --report-name description_recall.json
```
