# BuildControl AI

Multi-agent **Construction Project Controls, Contract RAG & Audit Intelligence Platform** built with **LangGraph**, **FastAPI**, **ChromaDB + BM25 Hybrid Search**, **SQLite**, and **Streamlit + Plotly**.

BuildControl AI separates deterministic project controls arithmetic from LLM reasoning so financial exposure (`AED at risk`) and Earned Value KPIs (`SPI`, `CPI`) are calculated exclusively in SQL/Python, while contract compliance and audit narratives are strictly grounded in retrieved FIDIC and MEP specification clauses and verified by a red-team loop.

---

## Architecture Overview

```mermaid
flowchart LR
    UI["Streamlit Dashboard (ui/dashboard.py)"] -->|"HTTP + @st.cache_data (15s)"| API["FastAPI Server (app/api.py)"]
    API -->|"SHA-256 Cache Hit"| Cache["SQLite response_cache"]
    API -->|"Cache Miss"| Sup["Supervisor Node"]
    Sup -->|"Invoice ID or 'both'"| Ctrl["Controls Agent (SQLite + Pandas)"]
    Sup -->|"Contract / Policy Q&A"| Rag["Contract Agent (Hybrid RAG + lru_cache)"]
    Ctrl -->|"Route == 'controls_agent'"| Aud["Auditor Node (Structured AuditVerdict)"]
    Ctrl -->|"Route == 'both' + Flag Queries"| Rag
    Rag --> Aud
    Aud --> Ver["Red-Team Verifier Node"]
    Ver -->|"Unfounded + retry_count <= 1"| Rag
    Ver -->|"Grounded or max 1 retry"| API
```

### Core Engines & Modules

1. **Numbers Brain ([app/controls_engine.py](app/controls_engine.py))**
   - Computes Earned Value Management metrics (`PV`, `EV`, `AC`, `SPI`, `CPI`, `schedule_variance_aed`, `cost_variance_aed`), cumulative S-curve series, billed-vs-verified site progress, and audit exposure summaries directly from SQLite (`schedule_tasks`, `invoices`, `audit_traces`).
   - Runs five deterministic invoice checks in `audit_invoice_numbers()` with zero LLM arithmetic:
     | Check | Severity | Deterministic Rule |
     | :--- | :--- | :--- |
     | `OVERBILLING_VARIANCE` | `HIGH` | `claimed_pct - actual_pct > 5.0` |
     | `DUPLICATE_INVOICE` | `HIGH` | Same `contractor`, `task_id`, `claimed_amount_aed` with `invoice_date <=` and `invoice_id <` current invoice |
     | `MISSING_QA_SIGNOFF` | `MEDIUM` | `claimed_pct > 70.0` while `qa_signed_off == 0` |
     | `UNAPPROVED_VARIATION` | `HIGH` | `variation_amount_aed > 0` while `variation_approved == 0` |
     | `TIME_BARRED_EOT_CLAIM` | `HIGH` | `eot_days_claimed > 0` while `notice_delay_days > 28` |
   - Caps total `calculated_aed_at_risk` at `claimed_amount_aed + variation_amount_aed`.

2. **Rules Brain ([app/rag_engine.py](app/rag_engine.py))**
   - `HybridRAGEngine` combines ChromaDB cosine semantic search (`alpha=0.75`, HNSW candidate pool capped at `min(len(ids), 50)`) with normalized `BM25Okapi` lexical scoring (`1 - alpha = 0.25`) over regex-tokenized text (`[a-z0-9.\-]+`), returning `top_k=6` by default.
   - Uses an instance-scoped `functools.lru_cache(maxsize=128)` keyed on whitespace/case-normalized `(query, top_k, alpha)` returning fresh `list` copies of cached `tuple` results. Calling `reset_rag()` discards the cached engine instance whenever new contracts are uploaded.

3. **Auditor Brain ([app/graph/](app/graph/))**
   - 5-node LangGraph `StateGraph` (`recursion_limit=12`) defined in [workflow.py](app/graph/workflow.py), [state.py](app/graph/state.py), [prompts.py](app/graph/prompts.py), and [nodes.py](app/graph/nodes.py):
     - **Supervisor (`supervisor_node`)**: Regex-detects `INV-\d+` to force `"both"` routes; otherwise invokes structured `RouteDecision` (`contract_agent`, `controls_agent`, or `both`).
     - **Controls Agent (`controls_agent_node`)**: Executes deterministic SQL invoice audits or fetches live portfolio KPIs and billing gaps.
     - **Contract Agent (`contract_agent_node`)**: Runs a primary query (`top_k=6`) plus targeted per-flag queries (`top_k=2` via `FLAG_QUERY_MAP` with generic domain phrasing and zero threshold leakage) when SQL controls flags are present, deduplicating citations by `clause_id`.
     - **Auditor (`auditor_node`)**: Produces a structured `AuditVerdict` (`APPROVE`, `HOLD`, `ESCALATE`, `INFO`) and hard-enforces SQL-computed `invoice_id` and `aed_at_risk` so the LLM cannot alter numeric exposure.
     - **Red-Team Verifier (`verifier_node`)**: Checks grounding (`VerifierResult`); if critical contract clauses are missing, triggers up to 1 retry back to `contract_agent` with targeted `missing_info` keywords.
   - **LLM Failover ([app/config.py](app/config.py))**: Chains Pydantic structured output across `ChatGroq` (`openai/gpt-oss-120b` -> `openai/gpt-oss-20b`) and `ChatGoogleGenerativeAI` (`gemini-3.8-flash`), or Gemini first when `LLM_PROVIDER=gemini`.

4. **Incremental Ingestion ([app/ingest.py](app/ingest.py))**
   - Extracts `.pdf` (page-by-page via `pypdf`) and `.txt` documents from `data/raw/contracts/`, splits along clause/spec headings (`CLAUSE`, `SUB-CLAUSE`, `SECTION`, `ARTICLE`, `SPEC-*`), and chunks with 900-character size and 150-character overlap.
   - Tracks file SHA-256 digests in SQLite (`ingested_files`) so unchanged files are skipped, deleted files are pruned, and only new or modified files are re-embedded into ChromaDB (`construction_contracts`).
   - Validates `data/raw/schedules.csv` (`ScheduleTask`) and `data/raw/invoices.csv` (`InvoiceRecord`) with Pydantic ([app/schemas.py](app/schemas.py)) before loading SQLite (`data/storage/buildcontrol.db`).

5. **Multi-Layer Caching**
   | Layer | Location | Mechanism & Invalidation |
   | :--- | :--- | :--- |
   | API Response Cache | [app/api.py](app/api.py) (`response_cache` table) | SHA-256 of normalized query, `invoice_id`, live SQL controls state, and `get_corpus_version()` (auto-invalidates on SQL or contract changes; bypass with `?bypass_cache=true`) |
   | RAG Retrieval Cache | [app/rag_engine.py](app/rag_engine.py) (`_cached_search`) | Instance-scoped `lru_cache(maxsize=128)`; cleared via `reset_rag()` on contract upload |
   | Dashboard Fetch Cache | [ui/dashboard.py](ui/dashboard.py) (`fetch_json`) | `@st.cache_data(ttl=15, show_spinner=False)` |

6. **Executive Dashboard ([ui/dashboard.py](ui/dashboard.py))**
   - Dark-theme Streamlit + Plotly interface featuring 5 KPI cards, portfolio filtering (`PRJ-01: DAMAC Islands Tower B`, `PRJ-02: DAMAC Digital DC-04`), batch invoice audit runner, live `.pdf` contract uploader (`/api/upload-contract`), and 4 interactive charts:
     1. **Project S-Curve** (Cumulative `PV` vs `EV` vs `AC`)
     2. **SPI & CPI Health Tracker** (with `Target = 1.0` threshold)
     3. **Billed vs. Verified Site Progress** (Claimed `%` vs SQL Verified `%`)
     4. **Audit Exposure Breakdown by Verdict** (`ESCALATE`, `HOLD`, `APPROVE`, `INFO`)

---

## Project Structure

```text
buildcontrol-ai/
├── data/
│   ├── raw/
│   │   ├── contracts/          # FIDIC conditions, MEP/DC specs, and uploaded PDFs (.txt / .pdf)
│   │   ├── schedules.csv       # Primavera P6-style tasks (PV, EV, AC, planned/actual %, QA flag)
│   │   └── invoices.csv        # Contractor invoices (valid + planted anomalies)
│   ├── storage/                # Runtime artifacts
│   │   ├── buildcontrol.db     # SQLite: schedule_tasks, invoices, audit_traces, ingested_files, response_cache
│   │   └── chroma_db/          # Persistent local ChromaDB vector store
│   └── seed_data.py            # Generates synthetic FIDIC/MEP contracts (44 clauses), 8 tasks & 6 invoices
├── app/
│   ├── config.py               # Paths, env settings, and Groq/Gemini failover LLM builders
│   ├── schemas.py              # Pydantic schemas (ScheduleTask, InvoiceRecord, Citation, AuditVerdict, etc.)
│   ├── ingest.py               # Incremental SHA-256 PDF/TXT chunking -> ChromaDB; validated CSVs -> SQLite
│   ├── rag_engine.py           # HybridRAGEngine (ChromaDB + BM25 + instance lru_cache)
│   ├── controls_engine.py      # Deterministic SQL + Pandas EVM KPIs, S-curve, and 5 invoice checks
│   ├── graph/
│   │   ├── state.py            # LangGraph TypedDict AgentState
│   │   ├── prompts.py          # Supervisor, Auditor, and Red-Team Verifier prompts
│   │   ├── nodes.py            # 5 graph nodes + targeted per-flag RAG query mapping
│   │   └── workflow.py         # StateGraph edges, retry cap (max 1), recursion_limit=12
│   └── api.py                  # FastAPI server + SQLite response cache + trace logging
├── ui/
│   └── dashboard.py            # Pure-black Streamlit + 4 Plotly charts + Audit/Q&A/Log tabs + PDF upload
├── evals/
│   ├── run_eval.py             # 7-case offline test runner (verdicts, AED exposure, P/R, citations)
│   └── run_eval1.py            # Extended split benchmark (Stage 1A/1B retrieval + Stage 2A/2B E2E & OOS traps)
├── requirements.txt            # Python 3.11+ dependencies
└── Dockerfile                  # Single-container build & startup (FastAPI :8000 + Streamlit :8501)
```

---

## Quickstart (Local)

### 1. Install Dependencies
Requires **Python 3.11+**.

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure Environment (`.env`)
Create a `.env` file in the project root with at least one LLM provider key:

```env
GROQ_API_KEY=your_groq_api_key
GOOGLE_API_KEY=your_google_api_key

# Optional overrides (defaults shown)
LLM_PROVIDER=groq
GROQ_PRIMARY_MODEL=openai/gpt-oss-120b
GROQ_FALLBACK_MODEL=openai/gpt-oss-20b
GEMINI_MODEL=gemini-3.8-flash
API_BASE_URL=http://127.0.0.1:8000
```

### 3. Seed Data & Run Ingestion
```bash
python data/seed_data.py
python -m app.ingest
```

### 4. Start API & Dashboard
```bash
# Terminal 1: FastAPI backend
uvicorn app.api:app --reload

# Terminal 2: Streamlit executive UI
streamlit run ui/dashboard.py
```
- FastAPI interactive docs: `http://127.0.0.1:8000/docs`
- Streamlit dashboard: `http://127.0.0.1:8501`

---

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Health status and active `corpus_version` hash |
| `GET` | `/api/invoices` | Lists all contractor invoices from SQLite |
| `GET` | `/api/dashboard` | Returns KPIs, S-curve, billed-vs-verified, audit exposure, and recent traces (optional `?project_id=PRJ-01\|PRJ-02`) |
| `POST` | `/api/audit` | Runs LangGraph audit/Q&A (`{"query": "...", "invoice_id": "INV-409"}`) with response caching (`?bypass_cache=true` to force fresh execution) |
| `POST` | `/api/query` | Alias for `POST /api/audit` |
| `POST` | `/api/upload-contract` | Uploads a `.pdf` or `.txt` file to `data/raw/contracts/`, runs incremental ingestion, and resets the RAG cache |

---

## Offline Evaluations

Run the standard 7-case suite:
```bash
python -m evals.run_eval
```

Run the extended split benchmark (Stage 1A/1B pure retrieval `Recall@3`/`MRR` + Stage 2A/2B blind audits, adversarial sycophancy/missing-invoice traps, multi-hop RAG, out-of-scope hallucination guard, and optional `force_majeure_hs_2012.pdf` tests):
```bash
python -m evals.run_eval1
```

---

## Docker

Build and run both FastAPI (`8000`) and Streamlit (`8501`) in a single container (note: `Dockerfile` seeds data and runs ingestion at image build time):

```bash
docker build -t buildcontrol-ai .
docker run --rm -p 8000:8000 -p 8501:8501 --env-file .env buildcontrol-ai
```
