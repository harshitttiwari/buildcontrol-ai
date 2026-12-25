import json
import re
import threading

from langchain_core.messages import HumanMessage, SystemMessage

from app.config import get_structured_llm
from app.controls_engine import audit_invoice_numbers, get_billed_vs_verified, get_project_kpis
from app.graph.prompts import AUDITOR_PROMPT, SUPERVISOR_PROMPT, VERIFIER_PROMPT
from app.graph.state import AgentState
from app.rag_engine import HybridRAGEngine
from app.schemas import AuditVerdict, RouteDecision, VerifierResult

_rag_engine: HybridRAGEngine | None = None
_rag_lock = threading.Lock()


def _get_rag() -> HybridRAGEngine:
    global _rag_engine
    with _rag_lock:
        if _rag_engine is None:
            _rag_engine = HybridRAGEngine()
        return _rag_engine


def reset_rag() -> None:
    global _rag_engine
    with _rag_lock:
        _rag_engine = None


def supervisor_node(state: AgentState) -> dict:
    query = state["query"]
    invoice_id = state.get("invoice_id")

    # Auto-detect invoice ID (e.g., INV-409) from the query if not explicitly passed
    if not invoice_id:
        match = re.search(r"\b(INV-\d+)\b", query, re.IGNORECASE)
        if match:
            invoice_id = match.group(1).upper()

    # Invoice audits always require both SQL numbers and contract rules
    if invoice_id:
        route = "both"
        reason = f"Detected invoice audit for {invoice_id}; running controls + contract checks."
    else:
        llm = get_structured_llm(RouteDecision)
        decision: RouteDecision = llm.invoke([
            SystemMessage(content=SUPERVISOR_PROMPT),
            HumanMessage(content=query),
        ])
        route = "contract_agent" if decision.next_step == "finish" else decision.next_step
        reason = decision.reason

    return {
        "invoice_id": invoice_id,
        "route": route,
        "trace": state.get("trace", []) + [f"supervisor -> {route} ({reason})"],
    }


def controls_agent_node(state: AgentState) -> dict:
    invoice_id = state.get("invoice_id")

    if invoice_id:
        data = audit_invoice_numbers(invoice_id)
        summary_log = (
            f"controls_agent -> audited {invoice_id} "
            f"({len(data.get('deterministic_checks', []))} SQL flags, "
            f"AED {data.get('calculated_aed_at_risk', 0):,.0f} at risk)"
        )
    else:
        data = {
            "project_kpis": get_project_kpis(),
            "billed_vs_verified": get_billed_vs_verified(),
        }
        summary_log = "controls_agent -> fetched live SQL project KPIs and billing gaps"

    return {
        "controls_data": data,
        "trace": state.get("trace", []) + [summary_log],
    }


FLAG_QUERY_MAP = {
    "OVERBILLING_VARIANCE": "interim payment application progress billing discrepancy overbilling",
    "DUPLICATE_INVOICE": "duplicate payment claim resubmitted invoice",
    "MISSING_QA_SIGNOFF": "quality assurance testing commissioning sign-off payment hold",
    "UNAPPROVED_VARIATION": "variation order extra work written instruction approval",
    "TIME_BARRED_EOT_CLAIM": "extension of time notice of claim time bar",
}


def contract_agent_node(state: AgentState) -> dict:
    rag = _get_rag()
    existing = {c["clause_id"]: c for c in state.get("contract_citations", [])}

    # 1. Primary query (or Verifier retry hint if on a retry pass)
    primary_query = state["missing_info"] if state.get("missing_info") else state["query"]
    for hit in rag.search(primary_query, top_k=6):
        existing[hit.clause_id] = hit.model_dump()

    # 2. Targeted per-flag retrieval so multi-violation invoices never suffer query dilution
    controls = state.get("controls_data", {})
    if controls.get("found") and not state.get("missing_info"):
        for chk in controls.get("deterministic_checks", []):
            flag_q = FLAG_QUERY_MAP.get(chk["check"], chk["check"].replace("_", " "))
            for hit in rag.search(flag_q, top_k=2):
                existing[hit.clause_id] = hit.model_dump()

    merged = list(existing.values())
    return {
        "contract_citations": merged,
        "trace": state.get("trace", []) + [f"contract_agent -> retrieved {len(merged)} clauses"],
    }


def auditor_node(state: AgentState) -> dict:
    llm = get_structured_llm(AuditVerdict)
    evidence_payload = json.dumps(
        {
            "user_query": state["query"],
            "invoice_id": state.get("invoice_id"),
            "contract_clauses": state.get("contract_citations", []),
            "sql_controls_data": state.get("controls_data", {}),
        },
        indent=2,
    )

    verdict: AuditVerdict = llm.invoke([
        SystemMessage(content=AUDITOR_PROMPT),
        HumanMessage(content=evidence_payload),
    ])

    # Hard-enforce deterministic SQL math & invoice_id so the LLM cannot alter AED exposure
    controls = state.get("controls_data", {})
    if state.get("invoice_id"):
        verdict.invoice_id = state["invoice_id"]
    if controls.get("found"):
        verdict.aed_at_risk = float(controls.get("calculated_aed_at_risk", 0.0))
    elif controls.get("found") is False:
        # Never allow unverified prompt amounts or APPROVE/ESCALATE verdicts for missing ERP records
        verdict.aed_at_risk = 0.0
        if verdict.verdict not in {"INFO", "HOLD"}:
            verdict.verdict = "HOLD"

    return {
        "draft_verdict": verdict.model_dump(),
        "trace": state.get("trace", []) + [f"auditor -> verdict={verdict.verdict}, flags={len(verdict.flags)}"],
    }


def verifier_node(state: AgentState) -> dict:
    llm = get_structured_llm(VerifierResult)

    review_payload = json.dumps(
        {
            "draft_verdict": state.get("draft_verdict"),
            "contract_clauses": state.get("contract_citations", []),
            "sql_controls_data": state.get("controls_data", {}),
        },
        indent=2,
    )

    result: VerifierResult = llm.invoke([
        SystemMessage(content=VERIFIER_PROMPT),
        HumanMessage(content=review_payload),
    ])

    retry_count = state.get("retry_count", 0)
    if not result.is_grounded:
        retry_count += 1

    status = "grounded" if result.is_grounded else f"retry needed ({result.missing_info})"
    return {
        "is_grounded": result.is_grounded,
        "missing_info": result.missing_info,
        "retry_count": retry_count,
        "trace": state.get("trace", []) + [f"verifier -> {status}"],
    }