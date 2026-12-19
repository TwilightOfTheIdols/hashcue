(() => {
  if (customElements.get("hashcue-architecture")) return;

  const participants = [
    {
      name: "Chat client",
      description: "Codex or the bundled local chat decides when to save a note, recall a plan, or read a particular episode. The same database is available in a new conversation.",
      source: "memory_chat.py",
    },
    {
      name: "HashCue",
      description: "The FastMCP server accepts tool calls. MemoryStore coordinates writes, similarity search, saved nicknames, and graph traversal.",
      source: "memory_server.py · memory_db.py",
    },
    {
      name: "Ollama",
      description: "Ollama runs the Qwen3 embedding model on the same machine. The memory server sends it text and receives vectors for cosine search.",
      source: "ollama_local.py",
    },
    {
      name: "SQLite",
      description: "SQLite holds the original notes, section IDs, searchable cues, and graph links. Correction links keep older versions available for historical reads.",
      source: "memory_db.py · memory_graph.py",
    },
  ];

  const flows = {
    recall: [
      {
        from: 0, to: 1, label: "recall(query)",
        description: "The chat client asks HashCue to look for a memory. It can pass the whole question or additional clues as facets.",
        example: '{"query":"When are the Eiffel Tower tickets?"}',
      },
      {
        from: 1, to: 2, label: "Embed the question",
        description: "HashCue sends the question, with a retrieval instruction, to the same local embedding model that indexed the notes.",
        example: "POST /api/embed · qwen3-embedding:0.6b",
      },
      {
        from: 2, to: 1, label: "Query vector", reply: true,
        description: "Ollama returns one vector for the question. HashCue normalizes it before computing cosine similarity. Each optional facet has its own vector.",
        example: "1,024 numbers for the question",
      },
      {
        from: 1, to: 3, label: "Load and rank cues",
        description: "HashCue ranks one primary cue per episode and prioritizes exact saved nicknames. The exact-search path can reuse its in-process cache. HNSW and LSH are available in advanced mode.",
        example: "cues → up to five ranked episodes",
      },
      {
        from: 1, to: 3, label: "Look up related notes",
        description: "HashCue follows typed links from the top three matches. If those matches point to one leading plan, they can also pull in its members.",
        example: "Paris trip ← part_of ← Eiffel Tower visit",
      },
      {
        from: 1, to: 0, label: "Matches and related IDs", reply: true,
        description: "The response distinguishes ranked matches from notes reached by following graph links. The chat model chooses which records to read.",
        example: '{"matches":[…],"related":[…]}',
      },
      {
        from: 0, to: 1, label: "read_memory(id)",
        description: "The model asks for the evidence behind its answer. Normal reads follow corrections. A historical read uses the old ID and historical=true.",
        example: '{"memory_id":42}',
      },
      {
        from: 1, to: 0, label: "Saved note text", reply: true,
        description: "HashCue returns the Markdown body or the requested section. The chat model can now answer from the saved text.",
        example: "Summit tickets are booked for May 18 at 4 p.m.",
      },
    ],
    save: [
      {
        from: 0, to: 1, label: "remember(…)",
        description: "The model writes a short title, a search description, and the facts in a Markdown body. Optional sections can give details their own IDs.",
        example: "Title: Paris trip\nDescription: May plans with Eiffel Tower summit tickets.",
      },
      {
        from: 1, to: 2, label: "Embed the search text",
        description: "HashCue combines the title and description for one primary cue. With no description, it uses the title with the saved note text.",
        example: "Paris trip\nMay plans with Eiffel Tower summit tickets.",
      },
      {
        from: 2, to: 1, label: "Primary vector", reply: true,
        description: "The local embedding model returns a 1,024-number representation of the combined search text.",
        example: "One primary vector for this episode",
      },
      {
        from: 1, to: 3, label: "Check for duplicates",
        description: "HashCue compares the new note with saved episodes. An exact repeat reuses its ID. A close match returns candidates for the caller to inspect.",
        example: "possible_duplicate → check the existing record",
      },
      {
        from: 1, to: 3, label: "Write the memory and cue",
        description: "For a distinct episode, HashCue saves the body and its cue together. Subsequent tool calls can add a nickname, create a graph link, or save a correction.",
        example: "memories + cues → SQLite transaction",
      },
      {
        from: 1, to: 0, label: "Save status and IDs", reply: true,
        description: "The model gets the outcome. A saved episode has an ID other notes can reference. A possible duplicate only returns candidates.",
        example: '{"status":"saved","memory_id":42,…}',
      },
    ],
  };

  const template = document.createElement("template");
  template.innerHTML = `
    <style>
      :host {
        display: block;
        container-type: inline-size;
        max-width: 52rem;
        margin-block: 1.25rem 1.5rem;
        color: var(--paper, #d7d9d4);
        font-family: Georgia, "Times New Roman", serif;
        line-height: 1.65;
      }
      *, *::before, *::after { box-sizing: border-box; }
      figure, h2, p, ol, pre { margin: 0; }
      button { cursor: pointer; }
      button:focus-visible { outline: 2px solid var(--link, #b5a78d); outline-offset: 2px; }
      .flows {
        display: flex;
        gap: 1.25rem;
        margin-bottom: .8rem;
        border-bottom: 1px solid var(--edge, #373a38);
      }
      .flows button {
        margin-bottom: -1px;
        padding: .45rem 0;
        border: 0;
        border-bottom: 1px solid transparent;
        background: transparent;
        color: var(--muted, #a3a7a1);
        font: .875rem/1.35 var(--sans, Verdana, Geneva, sans-serif);
      }
      .flows button:hover { color: var(--ink, #edeee9); }
      .flows button[aria-pressed="true"] {
        border-bottom-color: var(--link, #b5a78d);
        color: var(--link, #b5a78d);
      }
      .diagram {
        padding: .6rem clamp(.4rem, 2cqi, 1rem) .45rem;
        border: 1px solid var(--edge, #373a38);
        border-radius: 3px;
        background: var(--post-surface, #20211f);
      }
      .participants, .lifelines { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
      .participants button {
        min-height: 2.65rem;
        margin-inline: .25rem;
        padding: .15rem .2rem;
        border: 1px solid var(--edge, #373a38);
        border-radius: 2px;
        background: var(--masthead, #111212);
        color: var(--ink, #edeee9);
        font: .8125rem/1.3 var(--sans, Verdana, Geneva, sans-serif);
      }
      .participants button:hover, .participants button[data-related] { border-color: var(--accent-rule, #786449); }
      .participants button[data-related], .participants button[aria-pressed="true"] { color: var(--link, #b5a78d); }
      .participants button[aria-pressed="true"] { border-color: var(--link, #b5a78d); }
      .timeline { position: relative; }
      .lifelines { position: absolute; inset: 0; pointer-events: none; }
      .lifelines span {
        width: 0;
        justify-self: center;
        border-inline-start: 1px dashed var(--edge, #373a38);
      }
      .steps { position: relative; padding: 0; list-style: none; }
      .step { position: relative; min-height: 2.5rem; }
      .step button {
        position: absolute;
        z-index: 1;
        inset-block: 0 .45rem;
        inset-inline-start: var(--center);
        transform: translateX(-50%);
        width: max-content;
        max-width: min(15rem, 48%);
        padding: 0 .25rem;
        border: 0;
        background: var(--post-surface, #20211f);
        color: var(--paper, #d7d9d4);
        font: .825rem/1.2 var(--mono, Consolas, "Liberation Mono", monospace);
      }
      .step button:hover, .step button[aria-pressed="true"] {
        color: var(--link, #b5a78d);
        text-decoration: underline;
        text-underline-offset: .17em;
      }
      .arrow {
        position: absolute;
        inset-inline-start: var(--start);
        inset-block-end: .35rem;
        width: var(--length);
        border-top: 1px solid currentColor;
        color: var(--muted, #a3a7a1);
        cursor: pointer;
      }
      .arrow::before {
        content: "";
        position: absolute;
        inset: -.35rem 0;
      }
      .arrow::after {
        content: "";
        position: absolute;
        top: -1px;
        right: 1px;
        width: .37rem;
        height: .37rem;
        border-top: 1px solid currentColor;
        border-right: 1px solid currentColor;
        transform: translateY(-50%) rotate(45deg);
      }
      [data-direction="left"] .arrow::after {
        right: auto;
        left: 1px;
        transform: translateY(-50%) rotate(225deg);
      }
      [data-reply] .arrow { border-top-style: dashed; }
      [data-selected] .arrow { color: var(--link, #b5a78d); }
      figcaption, pre, .source { font: .8125rem/1.4 var(--mono, Consolas, "Liberation Mono", monospace); }
      figcaption, .source { color: var(--muted, #a3a7a1); }
      figcaption { margin-top: .45rem; }
      .details {
        max-width: 68ch;
        margin-top: 1rem;
        padding-top: .65rem;
        border-top: 1px solid var(--edge, #373a38);
      }
      h2 { color: var(--ink, #edeee9); font-size: 1.35em; letter-spacing: -.028em; line-height: 1.16; }
      .description { margin-top: .45rem; }
      pre, .source { margin-top: .65rem; overflow-wrap: anywhere; white-space: pre-wrap; }
      @container (max-width: 29rem) {
        .participants button { margin-inline: .1rem; font-size: .7rem; }
        .step { min-height: 2.9rem; }
        .step button { font-size: .75rem; }
      }
    </style>
    <div class="flows" role="group" aria-label="Memory operation">
      <button type="button" data-flow="recall" aria-controls="sequence-steps">Recall a memory</button>
      <button type="button" data-flow="save" aria-controls="sequence-steps">Save a memory</button>
    </div>
    <figure>
      <div class="diagram">
        <div class="participants" role="group" aria-label="Sequence participants">
          ${participants.map(({ name }, index) => `
            <button type="button" data-participant="${index}" aria-controls="sequence-details" aria-pressed="false">${name}</button>
          `).join("")}
        </div>
        <div class="timeline">
          <div class="lifelines" aria-hidden="true"><span></span><span></span><span></span><span></span></div>
          <ol id="sequence-steps" class="steps" aria-label="Messages in order" role="list"></ol>
        </div>
      </div>
      <figcaption>Read from top to bottom. Select a message or participant.</figcaption>
    </figure>
    <aside id="sequence-details" class="details" aria-labelledby="detail-title" aria-live="polite" aria-atomic="true">
      <h2 id="detail-title"></h2>
      <p class="description"></p>
      <pre hidden><code></code></pre>
      <p class="source" hidden><code></code></p>
    </aside>
  `;

  class HashCueArchitecture extends HTMLElement {
    constructor() {
      super();
      this.root = this.attachShadow({ mode: "open" });
      this.root.append(template.content.cloneNode(true));
      this.details = this.root.querySelector(".details");
      this.steps = this.root.querySelector(".steps");
      this.flowButtons = this.root.querySelectorAll("[data-flow]");
      this.participantButtons = this.root.querySelectorAll("[data-participant]");

      for (const button of this.flowButtons) {
        button.addEventListener("click", () => this.selectFlow(button.dataset.flow));
      }
      for (const button of this.participantButtons) {
        button.addEventListener("click", () => this.selectParticipant(Number(button.dataset.participant)));
      }
      this.steps.addEventListener("click", event => {
        const button = event.target.closest("[data-step]")
          ?? event.target.closest(".arrow")?.parentElement.querySelector("[data-step]");
        if (button) this.selectStep(Number(button.dataset.step), true);
      });
      this.selectFlow("recall");
    }

    selectFlow(flow) {
      this.flow = flow;
      for (const button of this.flowButtons) {
        button.setAttribute("aria-pressed", String(button.dataset.flow === flow));
      }
      this.steps.replaceChildren(...flows[flow].map((step, index) => this.makeStep(step, index)));
      this.selectStep(0);
    }

    makeStep(step, index) {
      const line = document.createElement("li");
      line.className = "step";
      line.dataset.direction = step.from < step.to ? "right" : "left";
      line.toggleAttribute("data-reply", Boolean(step.reply));
      const lane = number => (number + 0.5) / participants.length * 100;
      const start = lane(Math.min(step.from, step.to));
      const end = lane(Math.max(step.from, step.to));
      line.style.setProperty("--start", `${start}%`);
      line.style.setProperty("--length", `${end - start}%`);
      line.style.setProperty("--center", `${(start + end) / 2}%`);

      const arrow = document.createElement("span");
      arrow.className = "arrow";
      arrow.setAttribute("aria-hidden", "true");
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.step = index;
      button.textContent = step.label;
      button.setAttribute("aria-label", `${step.label}, ${participants[step.from].name} to ${participants[step.to].name}`);
      button.setAttribute("aria-controls", "sequence-details");
      line.append(button, arrow);
      return line;
    }

    selectStep(index, reveal = false) {
      const step = flows[this.flow][index];
      this.markSelection(index, null, [step.from, step.to]);
      this.showDetails(step.label, step.description, step.example, null, reveal);
    }

    selectParticipant(index) {
      const participant = participants[index];
      this.markSelection(null, index, []);
      this.showDetails(participant.name, participant.description, null, participant.source, true);
    }

    markSelection(selectedStep, selectedParticipant, related) {
      for (const button of this.steps.querySelectorAll("[data-step]")) {
        const selected = Number(button.dataset.step) === selectedStep;
        button.setAttribute("aria-pressed", String(selected));
        button.parentElement.toggleAttribute("data-selected", selected);
      }
      for (const [index, button] of this.participantButtons.entries()) {
        button.setAttribute("aria-pressed", String(index === selectedParticipant));
        button.toggleAttribute("data-related", related.includes(index));
      }
    }

    showDetails(title, description, example, source, reveal) {
      this.details.querySelector("h2").textContent = title;
      this.details.querySelector(".description").textContent = description;
      const sample = this.details.querySelector("pre");
      sample.hidden = !example;
      sample.querySelector("code").textContent = example ?? "";
      const file = this.details.querySelector(".source");
      file.hidden = !source;
      file.querySelector("code").textContent = source ?? "";
      if (reveal && this.details.getBoundingClientRect().top > window.innerHeight - 140) {
        this.details.scrollIntoView({ block: "nearest" });
      }
    }
  }

  customElements.define("hashcue-architecture", HashCueArchitecture);
})();
