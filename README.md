# DataPilot — Conversational AI Data Analyst

Upload a spreadsheet. Get instant automated EDA. Then ask questions about your
data in plain English and get answers computed live by an open-source LLM
writing and running real Pandas code — not a canned summary.

This is a companion project to **Project 1 (Personal Knowledge Base & Smart
Document Chatbot)** and **Project 2 (Developer Code Explainer & Architecture
Visualizer)**, reusing the same FastAPI + MongoDB Atlas + LangChain +
Hugging Face foundation, applied to structured tabular data instead of
documents or source code.

## How it works

```
 ┌─────────────┐   1. upload    ┌──────────────────────────────────────┐
 │   React UI   │ ─────────────▶│              FastAPI                  │
 │ (Upload /    │                │  ┌────────────────────────────────┐  │
 │  Dashboard / │   2. EDA       │  │ Phase 1  Ingest & clean         │  │
 │  Chat)       │◀───────────────│  │          (Pandas + NumPy)       │  │
 │              │                │  ├────────────────────────────────┤  │
 │              │   4. ask a     │  │ Phase 2  Automated EDA          │  │
 │              │      question  │  │          (Seaborn + Matplotlib) │  │
 │              │ ─────────────▶│  ├────────────────────────────────┤  │
 │              │                │  │ Phase 3  Chunk + embed schema   │  │
 │              │   5. answer +  │  │          (FastEmbed)            │  │
 │              │  code + chart  │  ├────────────────────────────────┤  │
 │              │◀───────────────│  │ Phase 4  Retrieve + LLM codegen │  │
 └─────────────┘                │  │          + sandboxed execution  │  │
                                 │  └────────────────────────────────┘  │
                                 └───────────────┬────────────────────┘
                                                  │
                                                  ▼
                                   ┌──────────────────────────┐
                                   │      MongoDB Atlas         │
                                   │  • uploads (metadata)       │
                                   │  • schema_vectors (Atlas    │
                                   │    Vector Search index)     │
                                   │  • chat_history             │
                                   └──────────────────────────┘
```

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the full phase-by-phase design,
the reasoning behind each technical choice, and the code-execution security
model.

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | Plain HTML/CSS/JS + React 19 (Vite as the JSX build step only — no TypeScript, no CSS framework) |
| Backend | FastAPI (async), Motor (async MongoDB driver) |
| Data processing | Pandas, NumPy |
| Visualization | Seaborn, Matplotlib (server-rendered → base64 PNG) |
| Orchestration | LangChain (`langchain-core`, `langchain-openai`) |
| Embeddings | FastEmbed, inside the backend — `BAAI/bge-small-en-v1.5` (Hugging Face model, no API) |
| LLM | Any OpenAI-compatible endpoint — Ollama (`qwen2.5-coder:7b`) locally, Groq or Hugging Face when deployed |
| Database | MongoDB Atlas — operational data **and** native Vector Search in one cluster |
| Tests | Pytest, `mongomock-motor` (52 tests, no live credentials required) |

## Project structure

```
datapilot/
├── backend/
│   ├── app/
│   │   ├── main.py                    FastAPI app + router wiring + lifespan
│   │   ├── config.py                  Settings (env vars, all with safe defaults)
│   │   ├── database.py                MongoDB Atlas connection (Motor)
│   │   ├── models/schemas.py          Every request/response Pydantic model
│   │   ├── routers/                   upload.py · eda.py · chat.py · sessions.py
│   │   ├── services/
│   │   │   ├── data_ingestion.py      Phase 1 — parsing + cleaning
│   │   │   ├── eda_engine.py          Phase 2 — stats + charts
│   │   │   ├── schema_context.py      Phase 3 — text chunking
│   │   │   ├── embedding_service.py   Phase 3 — local embeddings (FastEmbed)
│   │   │   ├── vector_store.py        Phase 3/4 — Atlas Vector Search
│   │   │   ├── indexing_service.py    Phase 3 — orchestrates the three above
│   │   │   ├── llm_service.py         Phase 4 — LLM prompts via LangChain
│   │   │   ├── code_executor.py       Phase 4 — static check + isolated process
│   │   │   ├── sandbox_worker.py      Phase 4 — the isolated process itself
│   │   │   └── session_store.py       In-memory session_id -> DataFrame
│   │   └── utils/                     plotting.py (shared chart theme), logger.py
│   ├── scripts/create_vector_index.py One-time Atlas Vector Search index setup
│   ├── tests/                         52 pytest tests, fully mocked (no live deps)
│   ├── requirements.txt
│   ├── .env.example
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── pages/                     UploadPage · DashboardPage · ChatPage
│   │   ├── components/
│   │   │   ├── layout/Sidebar.jsx
│   │   │   ├── upload/FileDropzone.jsx        native HTML5 drag-and-drop
│   │   │   ├── dashboard/             StatsSummaryTable · ChartCard
│   │   │   └── chat/                  MessageBubble · ChatInput · ResultCard
│   │   ├── icons/Icons.jsx            hand-written inline SVG icon set
│   │   ├── api/client.js              fetch-based API wrapper, JSDoc-typed
│   │   └── index.css                  hand-written plain CSS (design tokens as CSS custom properties)
│   ├── package.json                   react + react-dom + vite only
│   └── Dockerfile / nginx.conf
├── sample_data/sample_sales_data.csv  Try the app immediately with this
├── docker-compose.yml
└── README.md / ARCHITECTURE.md
```

## Setup

### 1. MongoDB Atlas

1. Create a free cluster at [mongodb.com/atlas](https://www.mongodb.com/atlas).
2. Add your IP to the cluster's Network Access list (or `0.0.0.0/0` for local dev).
3. Grab your connection string (Connect → Drivers).

### 2. Language model (free)

**On your computer, with no usage limit:** install [Ollama](https://ollama.com), then run

```bash
ollama pull qwen2.5-coder:7b    # 4.7 GB; use qwen2.5-coder:3b (1.9 GB) on a small laptop
```

Block A in `.env.example` already points at it. If the backend runs in Docker,
use `http://host.docker.internal:11434/v1` instead of `localhost`.

**For the deployed site:** create a free key at [console.groq.com](https://console.groq.com)
and use block B. Groq has a daily limit per model, so several models are listed
and the backend moves to the next one when a model is rate limited.

**With Hugging Face instead:** create a token at
[huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) with
permission to call Inference Providers, and use block C. Requests use the
credits on your Hugging Face account.

### 3. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# edit .env: MONGODB_URI, and one of the three LLM blocks

python scripts/create_vector_index.py   # one-time Atlas Vector Search index setup
python run.py                           # http://localhost:8000  (docs at /docs)
```

Chat still works even before the vector index finishes building — retrieval
falls back to using all of a session's schema chunks unranked until Atlas
reports the index ready (usually well under two minutes).

### 4. Frontend

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173
```

### 5. Try it

Upload `sample_data/sample_sales_data.csv`, watch the dashboard populate,
then ask something like *"Which region had the highest total revenue?"* or
*"What's the average customer rating for Widget A?"*

### Docker (both services at once)

```bash
cp backend/.env.example backend/.env   # fill in your real values first
docker compose up --build
```

## Running the tests

```bash
cd backend
pytest -v
```

All 52 tests run against a mocked MongoDB (`mongomock-motor`) and mocked
model calls, so they pass with zero configuration — including a
parametrized adversarial suite in `tests/test_code_executor.py` that throws
imports, `eval`/`exec`, a classic `().__class__.__base__.__subclasses__()`
sandbox-escape, file access, and infinite loops at the executor and asserts
every one is rejected before anything runs.

## API reference

| Method | Path | Phase | Purpose |
|---|---|---|---|
| `POST` | `/api/upload` | 1 | Upload a CSV/XLSX; returns `session_id` + column metadata |
| `GET` | `/api/eda/{session_id}` | 2 | Stats summary + distribution/correlation charts |
| `POST` | `/api/chat/{session_id}` | 4 | Ask a question; returns answer, code, result, chart |
| `GET` | `/api/sessions/{session_id}/history` | — | Full chat history for a session |
| `GET` | `/api/health` | — | Liveness check |

Full interactive docs (Swagger UI) are auto-generated by FastAPI at
`/docs` once the backend is running.

## Known limitations & what a production version would change

Documented here deliberately, rather than hidden — these are the trade-offs
made to keep the project focused and honest about its scope:

- **In-memory DataFrame store** (`session_store.py`): sessions live in one
  process's memory, so they don't survive a restart and don't scale across
  multiple workers. A production version would use Redis or a per-session
  Parquet file referenced from MongoDB.
- **Synchronous indexing**: Phase 3 embedding runs inline during the upload
  request. A production version would move it to a background task so
  upload responses stay fast regardless of embedding-API latency.
- **Code execution sandbox**: generated code passes a static `ast` check, then
  runs in a separate process with no access to this server's environment
  variables, a 30-second limit, and a memory limit on Linux. It is not full
  isolation: the process runs as the same user. A multi-tenant product should
  use a container without network access.

## Credits

Built as Project 3 in a portfolio series: Personal Knowledge Base & Smart
Document Chatbot (RAG) → Developer Code Explainer & Architecture Visualizer
(multi-step LLM chaining) → DataPilot (autonomous conversational data
analyst).
