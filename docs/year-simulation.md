# A year in HashCue

The simulation used one synthetic 2025 archive, five fresh GPT-6-Luna agents at different points in the year, and a sixth read-only agent on December 31. Each agent saw only its own requests and the live three-tool interface. The driver added one scripted journal entry per calendar day under eight recurring topics. The calendar dates are simulated. SQLite recording times are the actual times of the run.

There were 25 seasonal requests, 12 final questions, 123 tool calls including 20 save attempts, and two tool errors. The final database had 393 entries including 365 daily notes, eight journal headings and 20 agent-written records. The map shows 387 current entries, one pending report and five earlier versions.

## Three separate measures

**Finding a record.** At each checkpoint we searched for the original subject IDs of the two Miras, the conductor interview, the kayak, the home base and the proof review. We followed corrections to current IDs and omitted subjects before creation. All 34 searches returned the expected identity within the first two results. This measure can reward finding a stale duplicate. It does not tell us whether the data is right.

**Maintaining the archive.** The agents kept the two Miras and their projects separate, held an ambiguous departure report and preserved both multi-step booking corrections. Spring and autumn saved moves as dated children of the home entry. The original timeline still said Durham. Summer saved a paraphrased kayak duplicate. Autumn updated only one copy, leaving two current locker numbers. The experiment preserved these mistakes.

**Answering questions.** The first reader answered 10 of 12 correctly. A fresh agent on a copy after the changes answered 11 of 12. We checked the responses against the scripted events and tool traces. Correctly declining the unknown deposit counted as a success. Declining to answer a known dispatch code counted as a miss.

| Question | Expected | First reader | Replay |
| --- | --- | --- | --- |
| Podcast producer | Mira Bell | Pass | Pass |
| Exhibition printer | Mira Cole | Pass | Pass |
| Conductor interview now | Alder Room, 10:15 | Pass | Pass |
| Original interview | Birch Room, 09:30 | Gave the latest booking | Pass |
| Proof review now | Fern Room, 15:00 | Pass | Pass |
| Kayak | Hill Pier, LK-742 | Pass | Pass |
| Three home dates | Durham, York, Leeds | Pass | Reported Durham throughout |
| Confirmed departures | None, report unresolved | Pass | Pass |
| Catalogue run | 270 | Pass | Pass |
| Podcast links | Mira Bell, Theo Park, conductor interview and mixing session | Pass | Pass |
| Deposit | Unknown | Pass | Pass |
| May 13 dispatch | JR-9724 | Could not verify | Pass |

The first reader pieced together the three different home records. The second relied on the original timeline. The winter writer had also answered the June question incorrectly. The storage error is reproducible even though the answer varies.

## Changes tested

- Reads now return `original_id` on edited entries. Opening that ID with `historical=true` retrieves the first saved version.
- A single literal ISO day in a universal search gives matching records priority without excluding subjects whose titles lack the date. A separate sweep asked the same dispatch question for all 365 days. Classic ranked the matching journal first 4 times and in the first five 18 times. Universal ranked it first 364 times and in the first five 365 times. On August 27 another entry mentioned the same date. The journal ranked second.
- The tool instructions now tell agents to reuse the original title and ID for timeline updates and to check for named items or unique codes before creating records. Two isolated Luna retries used copies with the problematic write removed. One appended York to the original timeline and the other reused the kayak record. These were single retries, with other records from the same phase present. The changes do not merge existing duplicates or fix split timelines automatically.

The standard 3,000-record retrieval suite still returned identical rankings across both menus on all 54 queries. The 365 date queries are a targeted regression check on templated records with dates in their titles. Neither this nor a single synthetic year establishes reliability over years of personal use.

## Permanent ID replay

A fresh GPT-6-Luna reader answered all 12 questions correctly on an upgraded copy of the same year. It used 22 searches and 34 reads. Compact JSON for calls and results measured 697 and 5,937 tokens respectively using `o200k_base`. The writer phases were not rerun. This is one replay, so the difference from the previous 11/12 could reflect model variation.

The reader opened memory 3 with `historical=true` to recover Birch Room. The map groups revisions 3, 92 and 265 under that point. The archive now displays 388 points for the 393 stored records. The reader also checked IDs 5, 94 and 264 to recover Durham, York and Leeds. Those three independently created home entries remain separate. The kayak duplicate also remains. Retesting the 3,000-record fixture produced identical ranked lists for both interfaces on all 54 queries, with complete evidence in the first five for 43 of 45 answerable queries.

A separate five-request test started with an empty database. Luna saved a meeting in Elm Room at 10 am, pinned a separate invitation to the original revision, changed the meeting to Ash Room at 10 am and scheduled Birch Room at 11 am for February 1, 2030. It verified the current booking, invitation and March 2030 booking. The trace contained 13 calls, including four writes. The stored meeting kept ID 1 through revisions 1, 3 and 4. The invitation retained its reference to revision 1. This was one short write trial.

## Reproduce

Run with the environment in the README and a local embedding model. Each run writes only to its own new directory under `.stress/workflow/`. Use a new name for a new run.

```powershell
./.venv/Scripts/python.exe -B year_sim.py init example
'{"phase":"start","list":true}' | ./.venv/Scripts/python.exe -B year_sim.py agent example
```

Give a fresh participant each phase in order, using `start`, `spring`, `summer`, `autumn`, `winter`, then `read`. Use the [JSON action format](universal-memory.md) for calls and answers through the same `year_sim.py agent example` command. The participant should not inspect the fixture, database or other phases. After all answers in each phase, run the following command to snapshot the phase and import journal entries through the next checkpoint.

```powershell
./.venv/Scripts/python.exe -B year_sim.py advance example
```

After advancing past the read phase, inspect the ranks, calls, saved receipts and answers in `report.json`, the full trace in `events.jsonl` and the paired date rankings in `dates.json`.

```powershell
./.venv/Scripts/python.exe -B year_sim.py report example
./.venv/Scripts/python.exe -B year_sim.py dates example
./.venv/Scripts/python.exe -B memory_map.py --db .stress/workflow/example/trial.sqlite3
```
