# BuildControl AI — Construction Contract & Invoice Audit Engine

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-orange.svg)](https://langchain-ai.github.io/langgraph/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688.svg)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B.svg)](https://streamlit.io/)

**BuildControl AI** is a hybrid deterministic + multi-agent AI system for **construction project controls, FIDIC contract compliance, and automated contractor invoice auditing**. 

Instead of asking an LLM to do arithmetic or guess contract rules, BuildControl AI separates **deterministic financial/EVM math (SQLite)** from **two-stage legal retrieval (BM25 + Dense RRF → Cross-Encoder Reranking)**, orchestrated through a self-verifying **LangGraph** workflow with structured Pydantic outputs, 3-layer caching, and multi-provider LLM failover.

---

## System Architecture

```mermaid
flowchart TD
    UI["Streamlit Dashboard (ui/dashboard.py)"] -->|"POST /api/audit"| API["FastAPI Backend (app/api.py)"]
    UI -->|"POST /api/upload-contract"| ING["SHA-256 Incremental Ingest (app/ingest.py)"]

    API --> CACHE{"Layer 2: SQLite State-Hashed Verdict Cache"}
    CACHE -->|"Hit (0 tokens)"| UI
    CACHE -->|"Miss"| SUP["Supervisor Node (Intent & Routing)"]

    SUP -->|"Invoice / Compliance (both) or KPIs"| CTRL_NODE["Controls Agent Node"]
    SUP -->|"Policy / Clause Q&A"| RAG_NODE["Contract Agent Node"]

    CTRL_NODE --> SQL[("SQLite Project Controls (Deterministic EVM & Billing Checks)")]
    CTRL_NODE -->|"route == both (Per-Flag Queries)"| RAG_NODE
    CTRL_NODE -->|"route == controls_agent"| AUD["Auditor Node (Pydantic AuditVerdict)"]

    RAG_NODE --> RRF["Stage 1: ChromaDB Dense + BM25 (RRF k=60)"]
    RRF --> CE["Stage 2: BAAI/bge-reranker-base (Top-12 to Top-6)"]

    CE --> AUD
    AUD --> VER["Verifier Node (Citation & Grounding Check)"]
    VER -->|"Missing Clause (max 1 retry)"| RAG_NODE
    VER -->|"Grounded or max retries"| OUT["Persist Trace & Cache -> Response"]
    OUT --> UI
```

### Request, Caching & Two-Stage Retrieval Flow

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as Streamlit UI
    participant API as FastAPI + Cache
    participant Graph as LangGraph Agents
    participant SQL as SQLite Controls
    participant RAG as Hybrid RAG + Reranker
    participant LLM as Groq / Gemini Failover

    User->>UI: Submit invoice audit or contract query
    UI->>API: POST /api/audit
    API->>SQL: Hash query + SQL state + corpus_version
    alt Layer 2 Cache Hit
        API-->>UI: Cached AuditVerdict (0 LLM tokens)
    else Layer 2 Cache Miss
        API->>Graph: Invoke StateGraph (recursion_limit=12)
        Graph->>LLM: Supervisor RouteDecision (unless INV-ID regex match)
        opt Route includes Controls
            Graph->>SQL: Deterministic EVM + 5 billing checks
            SQL-->>Graph: Verified KPIs, SQL flags & AED at risk
        end
        opt Route includes Contract RAG
            Graph->>RAG: Primary + per-flag queries (Layer 3 lru_cache)
            RAG-->>Graph: Top-6 clauses via RRF (k=60) + bge-reranker-base
        end
        Graph->>LLM: Auditor drafts AuditVerdict (AED enforced from SQL)
        Graph->>LLM: Verifier checks citation grounding
        opt Missing clause and retry_count <= 1
            Graph->>RAG: Targeted re-retrieval with missing_info
            Graph->>LLM: Re-draft & re-verify AuditVerdict
        end
        Graph-->>API: Final AuditVerdict + execution trace
        API->>SQL: Log audit_traces & save response_cache
        API-->>UI: JSON AuditVerdict + trace
    end
    UI-->>User: Render verdict badge, flags, citations & charts
```

### Core Engineering Highlights

1. **Zero-LLM-Math Financial Controls:** Overbilling variance (`>5%` above verified site progress), duplicate invoice detection, QA/QC sign-off gates (`>70%` completion), unapproved variations, and EVM metrics (`CPI`, `SPI`, `AED at risk`) are computed deterministically in SQLite before the LLM ever drafts a verdict.
2. **Two-Stage Retrieval ("Retrieve Wide, Rerank Narrow"):**
   - **Stage 1:** Parallel dense retrieval (`ChromaDB` ONNX `all-MiniLM-L6-v2`) + sparse lexical retrieval (`BM25Okapi` with zero-overlap filtering so non-matching chunks don't pollute ranks), fused via **Reciprocal Rank Fusion (`k=60`)**.
   - **Stage 2:** Local **Cross-Encoder reranking (`BAAI/bge-reranker-base`)** with Sigmoid score normalization (`[0, 1]`) over the top 12 candidates, returning the top 6 clauses. Toggleable via `ENABLE_RERANKER=true/false` for low-RAM deployments.
3. **Self-Verifying LangGraph Pipeline:** A dedicated `verifier_node` audits the drafted `AuditVerdict` against retrieved excerpts and can trigger a targeted re-retrieval loop if a required clause is missing.
4. **3-Layer Zero-Dependency Caching:**
   - **Layer 1 (Ingestion):** SHA-256 file hashing in SQLite (`ingested_files`) skips unchanged contracts on restart (`0 embedded, N skipped`).
   - **Layer 2 (Verdict Cache):** SQLite `response_cache` keyed by `(query, invoice_id, corpus_state_hash)`—returns repeat audits in `<20 ms` with `0` LLM tokens and **auto-invalidates** whenever a new PDF is uploaded or SQLite data changes.
   - **Layer 3 (Micro-Cache):** In-memory `lru_cache(maxsize=128)` on `HybridRAGEngine.search()` + module-level singleton for `CrossEncoder` weights so PDF uploads never reload PyTorch models.
5. **Multi-Provider Structured-Output Failover:** Automatic fallback chain across Groq (`openai/gpt-oss-120b` → `openai/gpt-oss-20b` → `qwen/qwen3.8-27b`) and Google Gemini (`gemini-3.5-flash-lite` → `gemini-3.6-flash` → `gemini-3.8-flash`), all bound to strict Pydantic schemas (`RouteDecision`, `AuditVerdict`, `VerifierResult`).

---

## Verified Benchmarks & Ablation Studies

### 1. Retrieval Ablation Study (68-Chunk Mixed Corpus)

Measured across synthetic FIDIC/MEP clauses (`Stage 1A`) and a real-world FIDIC Force Majeure legal PDF (`force_majeure_hs_2012.pdf`, `Stage 1B`):

| Retrieval Strategy | Synthetic MRR | Real-PDF MRR | Avg Retrieval Latency |
| :--- | :---: | :---: | :---: |
| Linear Hybrid (`alpha=0.75`) | `1.000` | `0.667` | — |
| RRF Only (`k=60`) | `1.000` | `0.667` | `133.7 ms / query` |
| **RRF (`k=60`) + `bge-reranker-base`** | **`0.917`** | **`1.000` (+0.333)** | **`210.4 ms / query` (+76.7 ms)** |

> **Engineering Takeaway:** Adding the cross-encoder promoted every overlapping real-world FIDIC PDF query to **Rank #1** (`0.667` → `1.000` MRR) for just `+76.7 ms` latency overhead (and `0 ms` on cache hits). The minor synthetic dip (`1.000` → `0.917`, one query shifting Rank #1 → #2) has zero impact on E2E accuracy since `top_k=6` chunks are passed to the auditor.

---

### 2. Automated Split E2E Benchmark (`evals/run_eval1.py`)

Synthetic invoice audits and real-world PDF grounding are graded separately with zero threshold leakage in retrieval queries:

| Evaluation Suite | Metric | Verified Score |
| :--- | :--- | :---: |
| **Stage 1A — Synthetic Hybrid RAG** | Recall@3 | **100.0%** (`6/6`) |
| **Stage 1B — Real FIDIC PDF RAG** | Recall@3 / MRR (with reranker) | **100.0%** (`3/3`) / **1.000** |
| **Stage 2A — Synthetic Invoice & Adversarial E2E (14 cases)** | Verdict Exact Match | **100.0%** (`14/14`) |
| | AED at Risk Exact Match | **100.0%** (`14/14`) |
| | Blind Anomaly Precision / Recall | **100.0% / 100.0%** (`TP=4, FP=0, FN=0`) |
| | Citation Grounding | **100.0%** (`15/15`) |
| | Out-of-Scope Hallucination Guard | **100.0%** (`1/1`) |
| **Stage 2B — Real FIDIC PDF E2E (3 cases)** | PDF Document Cited | **100.0%** (`3/3`) |

---

### 3. 12× Scale Stress Test (823 Chunks — 274-Page World Bank + FIDIC PDF)

To test retrieval stability at realistic enterprise scale, the full **274-page World Bank Standard Procurement Document for Works (July 2016)** (containing harmonized FIDIC General Conditions) was uploaded via the UI, scaling the index from 68 to **823 chunks**:

| Stress Test Case | Scope / Difficulty | Result |
| :--- | :--- | :---: |
| Unbalanced / Front-Loaded Bids (ITB 38.1–38.2) | Needle-in-a-haystack (`20%` security cap, 3 actions) | **PASS** (Page 38) |
| Debriefing & Standstill Period (ITB 46.1–46.3) | Multi-condition timeline (`3` / `5` Business Days, auto-extension) | **PASS** (Pages 40–41) |
| Domestic Margin of Preference (Sec. III + ITB 33) | Cross-page synthesis (`7.5%` Group B + Page 36 footnote `>50%` / `≤10%`) | **PASS** (Pages 36 & 55) |
| Engineer Oral Instructions (FIDIC GC 3.3) | Deep legal clause (`2` + `2` working days confirmation rule) | **PASS** (Page 156) |
| Bank Loan Suspension (FIDIC GC 2.4) | Financial controls (`7`-day notice, `60`-day alternative funds proof) | **PASS** (Page 152) |
| Performance Security Rules (FIDIC GC 4.2) | Numeric thresholds (`21`-day return, `>25%` price change trigger) | **PASS** (Page 159) |
| BDS Placeholder Trap (ITB 18.1 / ITB 42) | Hallucination resistance on unfilled template blanks | **PASS** (Refused to fabricate) |
| **`INV-409` Corpus Collision Check** | Invoice audit with 755+ competing real FIDIC clauses in index | **PASS** (`ESCALATE`, `AED 1,250,000`, `3/3` clauses) |

---

## Data Provenance (Honest Disclosure)

* **Real-World Legal PDFs:** `force_majeure_hs_2012.pdf` (FIDIC Force Majeure analysis) and `SPDRequestforBidsWORKSwithoutprequalificationJuly2016.pdf` (World Bank IBRD/IDA Standard Procurement Document for Works, 274 pages).
* **Simulated ERP / Project Controls Data:** `schedules.csv` (8 tasks across 2 fictional projects) and `invoices.csv` (6 contractor invoices `INV-401`–`INV-412`) are domain-modeled synthetic datasets generated by `data/seed_data.py`, alongside synthetic FIDIC/MEP rule clauses for deterministic audit testing.

---

## Project Structure

```text
buildcontrol-ai/
├── app/
│   ├── api.py              # FastAPI endpoints (/api/audit, /api/query, /api/dashboard, /api/invoices, /api/upload-contract) + Layer 2 cache
│   ├── config.py           # Paths, env config, and multi-provider structured LLM failover chain
│   ├── controls_engine.py  # SQLite queries, EVM calculations, and deterministic 5-check invoice audit engine
│   ├── ingest.py           # SHA-256 incremental PDF/TXT chunking and ChromaDB indexing
│   ├── rag_engine.py       # Hybrid BM25 + Dense RRF (k=60) + BAAI/bge-reranker-base + Layer 3 lru_cache
│   ├── schemas.py          # Pydantic models (AuditVerdict, Citation, RouteDecision, VerifierResult)
│   └── graph/
│       ├── nodes.py        # supervisor, controls_agent, contract_agent, auditor, verifier
│       ├── prompts.py      # Isolated system prompts for Supervisor, Auditor, and Verifier
│       ├── state.py        # TypedDict AgentState
│       └── workflow.py     # Compiled LangGraph StateGraph
├── data/
│   ├── seed_data.py        # Generates simulated schedules, invoices, and base contract rules
│   ├── raw/contracts/      # Place .txt and .pdf contract documents here
│   └── storage/            # Auto-generated SQLite DB and ChromaDB persistent store (gitignored)
├── evals/
│   ├── run_eval.py         # 7-case baseline offline evaluation runner
│   └── run_eval1.py        # Split automated benchmark (Synthetic RAG/E2E + Real-PDF RAG/E2E)
├── ui/
│   └── dashboard.py        # Streamlit interactive audit runner, Q&A, Plotly charts, and live PDF uploader
├── Dockerfile              # Single-container FastAPI + Streamlit packaging
└── requirements.txt
```

---

## Quick Start

### 1. Clone & Install Dependencies

```bash
git clone https://github.com/harshitttiwari/buildcontrol-ai.git
cd buildcontrol-ai
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment (`.env`)

Create a `.env` file in the project root:

```env
LLM_PROVIDER=groq                        # "groq" or "gemini" (sets primary provider)
GROQ_API_KEY=gsk_your_groq_key
GOOGLE_API_KEY=AIza_your_gemini_key
GROQ_PRIMARY_MODEL=openai/gpt-oss-120b
GROQ_FALLBACK_MODEL=openai/gpt-oss-20b
GEMINI_MODEL=gemini-3.5-flash-lite
ENABLE_RERANKER=true                     # Set "false" for pure RRF on low-RAM hosts
```

### 3. Seed Data & Build Hybrid Index

```bash
python data/seed_data.py
python -m app.ingest
```

### 4. Run Backend & Dashboard

**Terminal 1 — FastAPI Server:**
```bash
uvicorn app.api:app --reload
```

**Terminal 2 — Streamlit UI:**
```bash
streamlit run ui/dashboard.py
```

### 5. Run Automated Benchmarks

```bash
python -m evals.run_eval1
```