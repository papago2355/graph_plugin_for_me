# What Is Missing

> Gap analysis for turning this prototype into a valid Temporal Graph Memory Plugin.
> Update this file as items are completed (move to the bottom under "Done") or as new gaps are discovered.

**Last updated:** 2026-05-06

---

## TL;DR — Current State

The prototype proves *one half* of the plugin idea: **a chat turn can be transformed into entity/relationship graph data in the background, in real time, without disrupting the conversation UX.** The right-side graph fills itself in as you chat — that part works.

What it does **not** yet prove: **that the graph is usable as long-term memory by the AI.** The AI never reads the graph back. The graph is currently a passive visualization of extraction, not a closed memory loop. Closing that loop is the single most important next step — see Gap 1.

---

## Critical Gaps (block "real plugin" status)

### 1. The memory loop is open — AI never reads the graph

**Current state.** `/chat` payload contains only `messages`. The graph state is built by `/extract` but never sent back into `/chat`. So the AI's working memory is still just the raw chat history — exactly the baseline the PRD says we want to replace.

**Why it matters.** Without this, the "graph memory plugin" is a graph *extractor*, not a memory plugin. The PRD's success criterion ("이전 대화 맥락을 그래프 구조로 조회 가능 / 토큰 낭비 해소") is unmet.

**How to fix.**
1. Frontend: when calling `/chat`, also send `{nodes: [...], edges: [...]}` (or a top-K subset by recency × decay × relevance to current message).
2. Backend `/chat`: format that subgraph as a compact "memory ledger" block and prepend it to the system prompt:
   ```
   Facts you've already learned about this user (use naturally, don't list mechanically):
     - 이지웅 (person)
     - 이지웅 met_at 강남 카페 [어제]
   ```
3. UX proof: render a small "🧠 recalled N facts from memory" badge under the AI bubble whenever the graph was non-empty. Lets you *see* the memory being consulted.
4. Stress test: add a debug toggle that truncates the message window to the last 2 turns, forcing the AI to rely on graph memory for older facts.

**Files touched.** `server.py` (extend `ChatRequest`, modify `/chat` payload), `index.html` (`sendMessage` body, AI bubble badge).

---

### 2. No persistence — graph evaporates on refresh

**Current state.** Graph lives in browser `state.nodes` / `state.edges`. Closing the tab loses everything.

**Why it matters.** "Long-term memory across sessions" is the entire pitch. A plugin that forgets when the window closes is a chat-window UI, not memory.

**How to fix.** Wire up the SQLite layer the design doc already specifies (`storage/schema.ts` equivalent — in our Python codebase that'd be `storage.py` with `sqlite3` or `aiosqlite`). Tables: `nodes`, `edges`, `messages`. Hydrate state from DB on page load, persist on every extraction.

**Files to add.** `storage.py`, optional Alembic-style schema bootstrapping. Modify `server.py` to read/write through it.

---

### 3. No session / multi-user isolation

**Current state.** One global graph. No `session_id`. The PRD ERD has a `session_id` column on every table; the prototype ignores it.

**Why it matters.** The instant two users hit the server (or one user opens two tabs), their memories merge into the same graph. That's a privacy bug, not just a feature gap.

**How to fix.** Generate a `session_id` on first page load (UUID, store in `localStorage`), pass it on every `/chat` and `/extract` call, scope all DB reads/writes by it. Header-based or body-based both fine — body is simpler for this prototype.

---

### 4. No `/memory/query` endpoint

**Current state.** Design doc specifies `POST /memory/query` for entity/time-range subgraph retrieval. Not implemented.

**Why it matters.** External chatbots can't *consume* the memory. The plugin only works if you happen to be using *our* frontend.

**How to fix.** Add the endpoint per the design doc:
```
POST /memory/query  →  { entity, time_range, max_depth }
                  ←   { subgraph: {nodes, edges}, context_summary }
```
Implement BFS from the entity node, decay-filter, optional summarization via LLM. This becomes the "one API call" external integration story from the PRD.

---

## Important Gaps (quality / robustness)

### 5. Entity disambiguation is naive

**Current state.** Match is exact string. So `강남` and `강남 카페` and `강남역` are three separate nodes. `나` and `저` are two separate person nodes.

**Why it matters.** The graph fragments instead of consolidating. After 50 turns the visualization gets noisy and retrieval misses obvious aliases.

**How to fix (cheap).** Normalize on insert (strip, lowercase ASCII, NFC-normalize Korean). Pass aliases as part of `existing_entities` in the extract prompt and instruct the model to merge ("if the new mention refers to an existing entity, return its existing id verbatim").

**How to fix (correct).** Add embedding-based similarity check on extraction; merge above a cosine threshold.

---

### 6. Decay score is decorative, not functional

**Current state.** `calculateDecay()` runs in the renderer to fade old nodes visually. It does not influence what the AI sees, what gets retrieved, or what gets pruned.

**Why it matters.** "Temporal" is in the product name. Right now it's purely cosmetic.

**How to fix.** Once Gap 1 lands, sort/filter the memory ledger by `recency × decay`. Optionally drop nodes below a threshold from the prompt to control token cost.

---

### 7. Extraction has no validation, no retry

**Current state.** `server.py`'s `/extract` parses JSON, falls back to scanning for `{...}` if that fails, otherwise returns empty. No schema validation, no retry on malformed responses.

**Why it matters.** A malformed model response silently produces an empty turn. User sees "0 nodes, 0 edges" and assumes nothing was found, when actually the model hallucinated invalid JSON.

**How to fix.** Add a Pydantic model for the expected `{entities, edges}` shape. On validation failure, retry once with a corrective prompt ("Your previous response was not valid JSON. Return only this exact shape: ..."). Log the original response for debugging.

---

### 8. Streaming /extract for faster perceived latency

**Current state.** `/extract` is one blocking call — node ~600-3500 ms wait before anything appears.

**Why it matters.** During the wait, the chat continues but the graph looks frozen. With streaming, individual entities could pop in as the model generates them.

**How to fix.** Switch to streamed JSON output (e.g., one entity per SSE frame), incrementally append to graph. Slightly more complex parser; meaningful UX win for slow turns.

---

### 9. No tests

**Current state.** Zero test coverage.

**Why it matters.** Refactors of the extraction prompt or graph state get scary fast. Currently the only "test" is manually chatting.

**How to fix.**
- Unit: pytest tests for `/extract` JSON salvage logic, `/chat` SSE chunking, decay math.
- Integration: golden-input tests — fixed conversation transcripts, snapshot the resulting graph, fail on regression.
- Mock OpenRouter via `respx` so tests don't burn API credits.

---

## Nice-to-Haves (polish)

### 10. Plugin packaging — it's an app, not a plugin

**Current state.** A standalone web app. The PRD framing was "drop into any chatbot with one API call."

**Why it matters.** Adoption story. A demo app is cool; a `pip install` SDK or a `<script>` tag drop-in is what makes it a *plugin*.

**How to fix.**
- **Option A (simpler):** Document the REST API (`/extract`, future `/query`) clearly, deploy to Vercel as the PRD specifies, publish a one-page integration guide. Any chatbot can `POST` to it.
- **Option B (deeper):** Ship a thin SDK — `pip install graph-memory` exposing `memory.add(turn)` / `memory.query(entity)` matching the design doc's "Python SDK" alternative.
- **Option C (cooler):** Implement as MCP server (the design doc's #3 alternative) so any MCP-compatible client gets memory for free.

---

### 11. Observability (cost, latency, quality)

**Current state.** No metrics. No way to see how much the plugin is costing per turn or how often extraction fails.

**Why it matters.** First production question anyone asks: "What's this going to cost me?" Second: "How accurate is the extraction?"

**How to fix.** Log per-call: model, latency_ms, prompt_tokens, completion_tokens, entity_count, edge_count. Even just appending to a JSONL file is enough for the prototype.

---

### 12. Security / abuse surface

**Current state.** No auth on `/chat` or `/extract`. Anyone who can reach the server can burn the OpenRouter key. Fine for `localhost` only.

**Why it matters.** The moment this is deployed publicly (per design doc → Vercel), a bot will find it.

**How to fix.** API key middleware (simple bearer token), per-IP rate limit, max request size. None are exotic — `slowapi` covers it for FastAPI.

---

### 13. Visualization scaling

**Current state.** Hand-rolled force-direct-ish layout. Fine for ~30 nodes. Falls apart at ~100+ — overlapping labels, slow re-render, no zoom/pan.

**Why it matters.** Real conversations build big graphs fast. Pinch-zoom and drag would let users actually explore them.

**How to fix.** Swap to D3 force simulation (the design doc's choice) or `cytoscape.js`. Add zoom/pan + collapsible clusters by `session_id` or entity type.

---

### 14. Conversation context summarization

**Current state.** Memory ledger (once Gap 1 lands) will grow without bound. Eventually exceeds the chat model's context.

**Why it matters.** Long-running sessions break the prompt budget.

**How to fix.** Periodically summarize subgraphs into "concept clusters" (LLM-generated labels), include cluster summaries in the ledger when individual nodes get too numerous.

---

## Suggested Build Order

If you have one afternoon:
1. **Gap 1** (close the memory loop) — biggest credibility win.
2. **Gap 2** (SQLite persistence) — unlocks the "across sessions" claim.
3. **Gap 3** (`session_id` isolation) — must-have once Gap 2 ships.

If you have a week:
4. **Gap 4** (`/memory/query` endpoint) — turns it into a real plugin.
5. **Gap 5** (entity disambiguation) — graph stays clean longer.
6. **Gap 7** (extraction validation/retry) — kills the silent-failure mode.

If you're going to production:
7. **Gap 9** (tests), **Gap 11** (observability), **Gap 12** (auth/rate limit).
8. **Gap 10** (packaging) — pick A, B, or C based on target audience.

---

## Done

_(Move items here as they're completed, with date and short note on the resolution.)_

- _2026-05-06 — initial prototype: chat ⇄ extract loop, split-screen UI, decay-aware visualization, real OpenRouter calls in Korean & English._
