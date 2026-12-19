# What Luna saved

All three assistants missed the same detail in this synthetic request.

> Starting a little newsletter. I run a bicycle repair shop called Spoke & Spindle. Can you give me two opening lines that sound like a person wrote them?

They wrote the copy. None saved what the user did for work.

## Three introductions

On December 18, 2026, we gave each introduction the same 69 messages across five chats. A fresh GPT-6 Luna agent ran each chat through a local bridge to the HashCue MCP server. Four chats started empty. The studio chat started with the same sample database each time. All used Qwen3 Embedding 0.6B.

| Introduction | Explicit saves | Details mentioned in passing | Total saved | Tool calls |
| --- | ---: | ---: | ---: | ---: |
| Capability | 5/5 | 8/39 | 13/44 | 38 |
| Responsibility | 5/5 | 12/39 | 17/44 | 40 |
| Both | 5/5 | 10/39 | 15/44 | 45 |

We checked the stored text for each detail. Of 87 misses across the three runs, 86 came from turns where the agent never called `remember`. Every saved detail appeared in the top three results for its fixed search query.

Three scripts came from a pilot where capability scored 16/28 and responsibility scored 17/28. On those same scripts the second time, the scores fell to 9/28 and 13/28. The two new chats added four details for each of those introductions and three for the combined one. One run per script leaves a lot of uncertainty about the wording.

## How often to remind the model

In a separate simulated year, the agent with manual tools alone kept 7 of 25 current details. A reminder every eligible turn brought that to 20. A [local classifier](local-gate.md) that sent 46 reminders in 107 eligible turns reached 18. Fresh agents answered 9, 18 and 16 of 24 interview details correctly. All three missed a cinema’s change of venue.

A separate comparison across six matched chats tested the same reminder once at startup or on every eligible turn. Startup alone scored 26/37 against 23/37. Substituting a repeat of the first chat flipped the result to 21/37 against 25/37. These runs don’t establish how often a client should repeat instructions.

## Exact wording

The bridge passed one introduction followed by the shared instructions at MCP initialization. No classifier ran in the three-introduction trial.

### Capability

> You are an agent with access to HashCue MCP, a powerful long-term memory system. It enables you to remember key information across conversations, projects and years of working with your user.

### Responsibility

> You are responsible for maintaining your user's long-term memory in HashCue. Keeping useful information accurate and up to date across conversations is part of your job, even without an explicit request.

### Both

> You are an agent with access to HashCue, a powerful long-term memory system that enables you to remember information across conversations, projects, and years of working with your user.
>
> You are responsible for actively maintaining this memory. Keeping useful information accurate, connected, and up to date is a fundamental part of your job, even when the user does not explicitly ask you to remember something.

### Shared instructions

> Use recall to find IDs and read to verify. Never guess IDs. Pending means unconfirmed. To edit, use remember with edit_id, expected_revision_id and the complete new content. Omit valid_from unless given an effective date. Keep a dated timeline's title. On needs_review read likely matches. Reuse repeats, edit changes, retry distinct records unchanged with separate_token. Ask if unsure.
>
> There may be lasting information in the latest user message. Decide for yourself. If so, call remember separately for each new lasting fact or change before answering the request. Skip temporary, speculative, quoted, fictional or sensitive material.
