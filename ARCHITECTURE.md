# Architecture

Deeper technical notes on each phase — what it does, how the pieces fit
together, and why specific choices were made. Read this alongside the code;
every module referenced below has its own docstring explaining its role.

## Phase 1 — Data Ingestion & Cleaning

`routers/upload.py` → `services/data_ingestion.py`

A `.csv`/`.xlsx`/`.xls` upload is parsed into a Pandas DataFrame, then
cleaned in two passes:

1. **Dtype standardization** — text columns are tested for whether they're
   "really" numeric (`"1,200.50"` → `1200.50`) or dates, and coerced when a
   strong majority (≥90%) of non-null values convert successfully. A column
   is left as text if it doesn't clear that bar, so genuine free-text columns
   (product names, notes) are never mangled.
2. **Null imputation** — NumPy-backed: numeric columns fill with the column
   **median** (robust to outliers), datetime columns forward/back-fill, and
   categorical columns fill with the column **mode**.

Two deliberate edge-case guards worth calling out:

- **Leading zeros are preserved.** A column like `zip_code: ["02134", ...]`
  is *not* coerced to numeric, because doing so would silently drop the
  leading zero and corrupt the identifier. The guard is narrow — it only
  catches values matching `^0\d` — not a full categorical-vs-numeric
  classifier, which is a genuinely ambiguous judgment call even for a human
  analyst.
- **pandas 3.x compatibility.** pandas 3.0 changed the default dtype for text
  columns from `object` to a dedicated `str` dtype. Code that gates on
  `dtype == object` (a very common pattern in older pandas tutorials/code)
  silently stops working under pandas 3.x — every text column gets skipped.
  This module instead gates on "is this column *not already* numeric or
  datetime," which is correct under both pandas 2.x and 3.x. This was caught
  empirically during development (see `tests/test_data_ingestion.py`), not
  by inspection — worth knowing about if you extend this file.

The cleaned DataFrame is stored in `services/session_store.py`, keyed by a
generated `session_id`, and its metadata is written to MongoDB's `uploads`
collection.

## Phase 2 — Automated EDA

`routers/eda.py` → `services/eda_engine.py`

Pure Pandas for statistics (mean/median/std/min/max per numeric column,
top-N value counts per categorical column), Seaborn/Matplotlib for charts
(a histogram+KDE per numeric column, a correlation heatmap across all
numeric columns). Charts are rendered server-side with the `Agg` (headless)
backend and returned as base64 PNGs — `utils/plotting.py` centralizes the
backend setup and the dark chart theme shared with the frontend, plus the
`fig_to_base64` conversion used by both this module and Phase 4's chart
output.

## Phase 3 — Context Chunking, Embedding & Vector Storage

`services/schema_context.py` → `services/embedding_service.py` →
`services/vector_store.py`, orchestrated by `services/indexing_service.py`

1. **Chunking**: one text chunk per column (numeric columns get their
   range/mean/median/std; categorical columns get cardinality + top values;
   datetime columns get their range), plus one dataset-overview chunk. This
   is what lets retrieval surface *just* the columns relevant to a question
   instead of stuffing the LLM's prompt with the entire schema every time.
2. **Embedding**: `BAAI/bge-small-en-v1.5` through FastEmbed, inside the
   backend process. The model is downloaded once; no API credits are used. The
   same model embeds schema chunks and questions, because vectors from
   different models cannot be compared.
3. **Storage**: embeddings are written straight into MongoDB Atlas
   (`schema_vectors` collection) — the same cluster as the operational
   `uploads`/`chat_history` collections, per the project's "one cloud
   database" architecture. No separate vector database (Pinecone, Chroma,
   etc.) is used.

### A deliberate async/sync split

LangChain's `MongoDBAtlasVectorSearch` wrapper is built around a
**synchronous** PyMongo collection. The rest of this backend is async
(FastAPI + Motor), and forcing a sync call into an async request path either
blocks the event loop or requires wrapping every call in a thread-pool
executor. Rather than do that, `vector_store.py` issues the `$vectorSearch`
aggregation directly through Motor:

- LangChain still does the parts it's genuinely suited for — embedding calls
  and prompt orchestration (`embedding_service.py`, `llm_service.py`).
- The Atlas Vector Search query itself — still Atlas's native
  `$vectorSearch` stage, still the project's required architecture — runs
  natively async via `AsyncIOMotorCollection.aggregate()`.

This is a defensible, intentional deviation from "use LangChain's vector
store class for everything," not an oversight — worth being able to explain
in an interview.

### Graceful degradation

Atlas Vector Search indexes are asynchronous to build (30–90 seconds after
`scripts/create_vector_index.py` runs) and simply don't exist until you've
run that script at least once. `retrieve_relevant_context` catches any
`$vectorSearch` failure and falls back to returning all of a session's
chunks unranked — chat keeps working, just without ranking, until the index
is ready. This was verified directly in testing: `mongomock` (used in the
test suite) doesn't implement `$vectorSearch` at all, since it's an
Atlas-specific, Lucene-backed stage rather than core MongoDB server
functionality — so the fallback path is exercised by every single test that
hits the chat endpoint, not just a hand-written edge case.

## Phase 4 — The Conversational Loop

`routers/chat.py`, tying together `embedding_service.py`, `vector_store.py`,
`llm_service.py`, and `code_executor.py`

Request flow for `POST /api/chat/{session_id}`:

1. Embed the question (same embedding model as Phase 3).
2. Retrieve the top-k most relevant schema chunks via Atlas Vector Search,
   filtered to this session's own data (critical — without the
   `session_id` filter, one user's schema context could leak into another
   user's retrieval results).
3. **Prompt 1 (`generate_pandas_code`)**: retrieved context + the question →
   an open-source instruct LLM (`qwen2.5-coder:7b` on Ollama, or Groq when deployed),
   strictly instructed to output nothing but a Pandas snippet assigning to
   `result`.
4. **Execute**: the generated code is validated and run by
   `code_executor.py` (security model below).
5. **Prompt 2 (`phrase_answer`)**: the question + the computed result → a
   second, much simpler LLM call that turns the raw result into 1–3 plain
   sentences.
6. The full interaction — question, answer, code, result, chart — is saved
   to `chat_history` and returned to the frontend.

Splitting steps 3 and 5 into two narrow prompts (rather than one prompt
asking for code *and* an explanation) keeps each instruction simple enough
for a 7B model to follow reliably, and means a code-generation failure and
an answer-phrasing failure are distinguishable.

### Security model: executing LLM-generated code

The first version checked the code with `ast` and then ran it inside the
server. That was not safe: `pd.io.common.os.environ` has no import, no dunder
and no forbidden word, yet it reads every secret in the process. It now uses
two layers.

1. **Static check** (`code_executor.py`): refuses imports, loops, private
   attributes, file methods, and methods that evaluate strings (`query`,
   `eval`, `format`), including when passed by name, as in `df.apply("to_csv")`.
2. **Separate process** (`sandbox_worker.py`): receives the code and a copy of
   the data, and nothing else. It has no database URI or API key in its
   environment, a 30-second limit, and a memory limit on Linux. It sees `pd`,
   `np`, `plt` and `sns` without their submodules. The reply is JSON, never
   pickle, because unpickling could run code in the server.

The bypasses are regression tests in `tests/test_code_executor.py`.

**Remaining limit:** the process runs as the same user and is not cut off from
the disk or network, so a bypass of layer 1 could still reach them. A
multi-tenant product should run it in a container without network access.

## Why one MongoDB Atlas cluster for everything

Three collections, one cluster, no separate vector database:

- `uploads` — Phase 1 metadata (filename, row/column counts, dtypes, timestamp)
- `schema_vectors` — Phase 3 embeddings + the Atlas Vector Search index
- `chat_history` — Phase 4 full interaction log per session

This mirrors the architecture used in Project 1 (Personal Knowledge Base &
Smart Document Chatbot), which also consolidates operational data and RAG
embeddings in Atlas rather than running a second specialized vector store
alongside it — one connection string, one set of credentials, one place to
back up.
