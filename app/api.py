import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.config import CONTRACTS_DIR, DB_PATH
from app.controls_engine import (
    audit_invoice_numbers,
    get_audit_exposure_summary,
    get_billed_vs_verified,
    get_project_kpis,
    get_scurve_data,
    list_invoices,
)
from app.graph.nodes import reset_rag
from app.graph.workflow import run_audit_workflow
from app.ingest import get_corpus_version, ingest_contracts
from app.schemas import AuditRequest

app = FastAPI(title="BuildControl AI API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _ensure_cache_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS response_cache (
            cache_key TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            response_json TEXT NOT NULL
        )
    """)


def _build_cache_key(query: str, invoice_id: str | None) -> str:
    """Hashes query + live SQL controls state + corpus version so stale data auto-invalidates."""
    detected_id = invoice_id.upper() if invoice_id else None
    if not detected_id:
        m = re.search(r"\b(INV-\d+)\b", query, re.IGNORECASE)
        if m:
            detected_id = m.group(1).upper()

    sql_state = (
        audit_invoice_numbers(detected_id)
        if detected_id
        else {"kpis": get_project_kpis(), "billing": get_billed_vs_verified()}
    )

    payload = {
        "query": " ".join(query.lower().split()),
        "invoice_id": detected_id,
        "sql_state": sql_state,
        "corpus_version": get_corpus_version(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _get_cached_response(cache_key: str) -> dict | None:
    with sqlite3.connect(DB_PATH) as conn:
        _ensure_cache_table(conn)
        row = conn.execute(
            "SELECT response_json FROM response_cache WHERE cache_key = ?", (cache_key,)
        ).fetchone()
    return json.loads(row[0]) if row else None


def _save_cached_response(cache_key: str, response: dict) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        _ensure_cache_table(conn)
        conn.execute(
            "INSERT OR REPLACE INTO response_cache (cache_key, created_at, response_json) VALUES (?, ?, ?)",
            (cache_key, datetime.now(timezone.utc).isoformat(), json.dumps(response)),
        )


def _ensure_traces_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_traces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            invoice_id TEXT,
            query TEXT NOT NULL,
            verdict TEXT NOT NULL,
            risk_level TEXT NOT NULL,
            aed_at_risk REAL NOT NULL,
            verdict_json TEXT NOT NULL
        )
    """)


def _log_trace(query: str, verdict: dict) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        _ensure_traces_table(conn)
        conn.execute(
            """
            INSERT INTO audit_traces (timestamp, invoice_id, query, verdict, risk_level, aed_at_risk, verdict_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                verdict.get("invoice_id"),
                query,
                verdict.get("verdict", "INFO"),
                verdict.get("risk_level", "LOW"),
                float(verdict.get("aed_at_risk", 0.0)),
                json.dumps(verdict),
            ),
        )


def _get_recent_traces(limit: int = 20) -> list[dict]:
    with sqlite3.connect(DB_PATH) as conn:
        _ensure_traces_table(conn)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, timestamp, invoice_id, query, verdict, risk_level, aed_at_risk FROM audit_traces ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/health")
def health():
    return {"status": "ok", "corpus_version": get_corpus_version()}


@app.get("/api/invoices")
def api_invoices():
    return {"invoices": list_invoices()}


@app.get("/api/dashboard")
def api_dashboard(project_id: str | None = None):
    return {
        "kpis": get_project_kpis(project_id),
        "scurve": get_scurve_data(project_id),
        "billed_vs_verified": get_billed_vs_verified(),
        "audit_exposure": get_audit_exposure_summary(),
        "recent_traces": _get_recent_traces(),
    }


@app.post("/api/audit")
def api_audit(req: AuditRequest, bypass_cache: bool = False):
    cache_key = _build_cache_key(req.query, req.invoice_id)

    if not bypass_cache:
        cached = _get_cached_response(cache_key)
        if cached:
            cached["cached"] = True
            cached["trace"] = ["cache -> HIT (0 LLM tokens, verified against live SQL & corpus hash)"] + cached.get("trace", [])
            return cached

    try:
        final_state = run_audit_workflow(query=req.query, invoice_id=req.invoice_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    verdict = final_state.get("draft_verdict")
    if not verdict:
        raise HTTPException(status_code=500, detail="Workflow completed without producing a verdict.")

    if verdict.get("invoice_id"):
        _log_trace(req.query, verdict)

    response = {
        "verdict": verdict,
        "trace": final_state.get("trace", []),
        "controls_data": final_state.get("controls_data", {}),
        "cached": False,
    }
    _save_cached_response(cache_key, response)
    return response


@app.post("/api/query")
def api_query(req: AuditRequest, bypass_cache: bool = False):
    return api_audit(req, bypass_cache=bypass_cache)


@app.post("/api/upload-contract")
def api_upload_contract(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith((".pdf", ".txt")):
        raise HTTPException(status_code=400, detail="Only .pdf or .txt contract files are supported.")
    CONTRACTS_DIR.mkdir(parents=True, exist_ok=True)
    dest = CONTRACTS_DIR / Path(file.filename).name
    dest.write_bytes(file.file.read())
    total_chunks = ingest_contracts()
    reset_rag()
    return {
        "filename": dest.name,
        "total_chunks_indexed": total_chunks,
        "corpus_version": get_corpus_version(),
    }