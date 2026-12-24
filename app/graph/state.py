from typing import Any, Optional, TypedDict


class AgentState(TypedDict):
    query: str
    invoice_id: Optional[str]
    route: str                      # "contract_agent" | "controls_agent" | "both"
    contract_citations: list[dict]  # Retrieved clauses from Hybrid RAG
    controls_data: dict[str, Any]   # Deterministic SQL + Python numbers
    draft_verdict: Optional[dict]   # Structured AuditVerdict JSON
    is_grounded: bool               # Set by Red-Team Verifier
    missing_info: str               # Targeted query hint if Verifier triggers retry
    retry_count: int                # Hard cap (max 1 retry)
    trace: list[str]                # Ordered log of node steps for auditability