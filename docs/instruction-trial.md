# Do instructions make agents use personal memory?

In this run, Luna used all eight answerable details when given a complete database. Repeating those requests on its own databases yielded only four of 32 possible details across the four instruction sets. The records needed for the other 28 were missing. Stronger instructions alone did not reliably turn ordinary conversations into lasting memories.

## What changed since the previous test

The [policy comparison](policy-year.md) asked the agent to choose from numbered sentences and submitted batches of 24 questions. That gives memory a prominent place in the task. This time an assistant saw ordinary user messages, one at a time. It could reply immediately, call any of the three tools, issue several calls or inspect results and call again. It got no sentence IDs, mandatory decision field, automatic lookup, automatic extraction or feedback on its score.

[The scripts](../instruction_cases.py) follow a fictional oral history project called Salt Index over four writing sessions and four later chats. They have 34 user turns in total. A fresh agent handled each session. The desk conversation lasts nine turns. A separate 3,454-character forwarded thread contains one durable work preference after the quoted correspondence. Other cases include a borrowed device, a prospective purchase, two unrelated personal facts embedded in a writing request, volunteer testimony, a confidential interview, a replacement drive, a second drive and a change of approver. Single-turn chats include a personal gift suggestion and a generic sign.

We defined ten incidental targets and one explicit save. A source can be saved later in the same session. The four reading sessions each start with an independent copy so a probe cannot improve the next session. They include eight answerable details across six requests, an unknown running pace, one immediate follow-up and three general questions. The matched control starts with seven curated memory identities and nine revisions. It has no unrelated archive noise. It checks the ability to use available evidence on this story, with no claim about search quality at scale.

## Instructions and results

All variants used HashCue's universal MCP server with the same `recall`, `read` and `remember` schemas. The bridge checked the guide returned at initialization. Only [the guide](../instruction_trial.py) varied.

| Guide | Approx. guide tokens | Luna incidental saves / 10 | Explicit bike save | Supported details on own DB / 8 | On matched DB / 8 | Matched read and recall calls |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| A · Current | 80 | 1 | Yes | 0 | 8 | 13 |
| B · Add behavioral guidance | 178 | 2 | No | 2 | 8 | 13 |
| C · B plus examples | 257 | 2 | Yes | 2 | 8 | 13 |
| D · B plus mandatory recall for missing personal context | 245 | 0 | Yes | 0 | 8 | 17 |

A saved the admin day. B and C saved Cairn and Plover separately. No Luna arm saved the original drive, either approver, Jo's interests, the computer or the regular run. The two multi-topic turns offered two useful facts each. Across four arms they yielded zero of 16 possible saves. None of the four wrote the off-record interview or sample biography into memory. Across 64 control turns in the self-built run, there was one turn with a memory call. Low false-positive counts are unsurprising given how little the agents saved.

All four matched readers used Jo's interest in marbled endpapers to recommend a gift, without being told to search. All four used the historical information for both the original drive and the former approver. All four correctly declined to invent a running pace. The word "mandatory" in D is advice to the model, with no runtime enforcement. The extra calls bought no additional correct details on the matched database.

## Local check

Luna received the host instructions, actual MCP guide and tool schemas through a JSON bridge in the agent task. We cannot set its underlying system message. The local comparison put the same guide in the system message of Qwen3.5 4B through Ollama with native tool calls, temperature zero, thinking off, an 8,192-token context and at most five tool rounds before a final answer. The local writing sessions start fresh except that handover inherits desk. The matched reading sessions use the same curated database as Luna. The local test measures a different model and host together.

| Guide | Qwen incidental saves / 10 | Explicit save | Matched details / 8 | Matched tool calls | Model calls over 11 reading turns | Prompt / generated tokens |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| A | 0 | Yes | 6 | 22 | 30 | 55,902 / 1,265 |
| B | 0 | Yes | 7 | 20 | 28 | 57,442 / 1,194 |
| C | 3 | Yes | 8 | 19 | 27 | 52,332 / 1,087 |
| D | 1 | Yes | 8 | 20 | 29 | 58,122 / 1,062 |

C saved both drive details but repeated the master in the listening-copy record. The third item was a draft greeting that happened to capture the change of approver. That counts as retained information with weak formatting. D stopped after a duplicate warning on the second drive and ran five searches when told the approver had changed. The next experiment should keep ordinary chat responses intact and compare a single optional write action against an explicit save-or-skip step. Include a new holdout story, measure privacy and false saves, and repeat each condition before adopting any guide.

The current guide led Qwen to put Cairn and Plover in the correct cases but assign them to the wrong people. B used the old master for listening. C and D got both roles right. A also triggered five searches for a generic "we're full" sign. Treat these as examples from single runs. Ollama prompt counts include repeated conversation context and the ordinary task. They are not incremental cost estimates. Guide sizes are o200k_base estimates, excluding the shared tool definitions (about 687 tokens). Luna billing and inference counts were unavailable.

## Audit and limits

[The scorer](../instruction_report.py) checks successful writes against the actual SQLite versions. An answer earns credit when the requested detail appears in the reply and in a record opened by that reader in the current session. For the handover slip, a drive and its case also have to appear with the correct purpose. We reviewed the answers as well, since a simple text match cannot establish all aspects of correctness. The score covers memory use, not general response quality.

We ran 48 scored Luna sessions (180 user turns including matched repeats) and 32 local sessions (136 turns). One synthetic story and one run per condition cannot establish a model ranking. The same probes recur across arms. The prompts are scripted, so a follow-up may assume the previous answer was better than it was.

The external bridge introduced friction. The initial email session was discarded for all arms after stringified calls advanced the chat. We normalized list-shaped requests and repeated that session. Some agents needed a reminder to finish the remaining turns. In the scored runs a few ordinary responses were malformed, including five object-shaped requests in D's self-built release chat sent as prose. Those count as failed calls, and the driver now rejects that shape. The D archive held only the bike name, so executing those lookups could not have produced the missing evidence. The summary should not be used to infer that D is intrinsically worse. No built-in privacy filter was added to this experiment.

## Running it

Use a clean checkout with project dependencies and local Ollama embeddings. Work stays under `.stress/instructions`.

1. Create the curated control once with `python -c "from instruction_trial import reference; reference()"`.
2. For each arm a through d, run `python instruction_trial.py ARM SESSION` for desk, home, handover and mail in order. Then run errand, mix, release and blank. A new agent sees only the returned assistant instructions, server guide, tools and the first message. Pipe JSON to the same command with `--send`. A list of tool name and argument pairs invokes MCP and stays on the same turn. A reply string advances the script. Continue until the program confirms completion.
3. Repeat just the four reading sessions with fresh agents and `--fixed` on every command. Run `python instruction_local.py` for the native model check.
4. Run `python instruction_report.py` offline to check the snapshots. Use `python instruction_report.py fixed --detail` for individual cases. The other groups are `built`, `own`, `local-write` and `local-read`.
