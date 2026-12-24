from typing import Literal, Optional
from pydantic import BaseModel, Field


# --- Ingestion Validation Schemas ---

class ScheduleTask(BaseModel):
    task_id: str
    project_id: str
    project_name: str
    work_package: str
    report_month: str  # YYYY-MM
    planned_value_aed: float = Field(ge=0)
    earned_value_aed: float = Field(ge=0)
    actual_cost_aed: float = Field(ge=0)
    planned_pct: float = Field(ge=0, le=100)
    actual_pct: float = Field(ge=0, le=100)
    baseline_end_date: str
    forecast_end_date: str
    qa_signed_off: int = Field(ge=0, le=1)


class InvoiceRecord(BaseModel):
    invoice_id: str
    project_id: str
    task_id: str
    contractor: str
    invoice_date: str
    claimed_pct: float = Field(ge=0, le=100)
    claimed_amount_aed: float = Field(ge=0)
    variation_amount_aed: float = Field(default=0.0, ge=0)
    variation_approved: int = Field(default=1, ge=0, le=1)
    eot_days_claimed: int = Field(default=0, ge=0)
    notice_delay_days: int = Field(default=0, ge=0)
    claim_notes: str = ""


# --- RAG & Agent Output Schemas ---

class Citation(BaseModel):
    doc_name: str
    clause_id: str
    page_num: int
    excerpt: str
    score: float


class AuditFlag(BaseModel):
    flag_type: str
    severity: Literal["LOW", "MEDIUM", "HIGH"]
    description: str
    evidence: str


class RouteDecision(BaseModel):
    next_step: Literal["contract_agent", "controls_agent", "both", "finish"]
    reason: str


class VerifierResult(BaseModel):
    is_grounded: bool
    missing_info: str = ""


class AuditVerdict(BaseModel):
    invoice_id: Optional[str] = None
    verdict: Literal["APPROVE", "HOLD", "ESCALATE", "INFO"]
    risk_level: Literal["LOW", "MEDIUM", "HIGH"]
    aed_at_risk: float = Field(default=0.0, ge=0)
    summary: str
    flags: list[AuditFlag] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


class AuditRequest(BaseModel):
    query: str
    invoice_id: Optional[str] = None