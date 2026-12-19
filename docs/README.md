# HashCue docs

[Setup](../README.md) · [Universal tools](universal-memory.md) · [Classic tools](classic.md) · [Memory map](map.md)

Open [architecture.html](architecture.html) locally for an interactive diagram of the classic tools.

## Chat experiments

By default the assistant decides when to use memory. The bundled chat client also has three optional modes.

| Flag | What changes |
| --- | --- |
| [`--local-gate DIR`](local-gate.md) | A MiniLM classifier on the CPU decides when to remind the assistant to consider a save. |
| [`--memory-gate DIR`](memory-gate.md) | A local Jev-Style model makes the same decision. |
| [`--auto-memory`](automatic-memory.md) | The client looks up context and can save a sentence from the user’s message. |

## Tests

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

## Results

- [Exact project codes](portfolio-demo.md), [embedding models](embedding-trials.md) and [unfamiliar data](transfer-evaluation.md)
- [Agent workflows](universal-trials.md), [handoffs](life-results.md) and [person matching](identity-benchmark.md)
- [Recurring events](episode-results.md), [write intent](write-intent.md) and [revision search](evidence-results.md)
- [Historical answers](history-results.md), [version numbers](version-results.md) and [version labels](version-labels.md)
- [A simulated year](year-simulation.md), [automatic capture](passive-year.md) and [memory policies](policy-year.md)
- [Tool instructions](instruction-trial.md) and [Luna prompt comparisons](prompt-trials.md)
