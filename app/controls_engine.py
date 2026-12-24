import sqlite3
from typing import Optional
import pandas as pd

from app.config import DB_PATH


def _query_df(sql: str, params: tuple = ()) -> pd.DataFrame:
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(sql, conn, params=params)


def get_project_kpis(project_id: Optional[str] = None) -> list[dict]:
    """Computes SPI, CPI, SV, and CV per project."""
    sql = "SELECT * FROM schedule_tasks"
    params = ()
    if project_id:
        sql += " WHERE project_id = ?"
        params = (project_id,)

    df = _query_df(sql, params)
    if df.empty:
        return []

    grouped = df.groupby(["project_id", "project_name"], as_index=False)[
        ["planned_value_aed", "earned_value_aed", "actual_cost_aed"]
    ].sum()

    results = []
    for row in grouped.to_dict(orient="records"):
        pv, ev, ac = row["planned_value_aed"], row["earned_value_aed"], row["actual_cost_aed"]
        results.append({
            "project_id": row["project_id"],
            "project_name": row["project_name"],
            "planned_value_aed": round(pv, 2),
            "earned_value_aed": round(ev, 2),
            "actual_cost_aed": round(ac, 2),
            "spi": round(ev / pv, 3) if pv else 0.0,
            "cpi": round(ev / ac, 3) if ac else 0.0,
            "schedule_variance_aed": round(ev - pv, 2),
            "cost_variance_aed": round(ev - ac, 2),
        })
    return results


def get_scurve_data(project_id: Optional[str] = None) -> list[dict]:
    """Returns monthly cumulative PV, EV, and AC for the S-Curve chart."""
    sql = "SELECT report_month, planned_value_aed, earned_value_aed, actual_cost_aed FROM schedule_tasks"
    params = ()
    if project_id:
        sql += " WHERE project_id = ?"
        params = (project_id,)

    df = _query_df(sql, params)
    if df.empty:
        return []

    monthly = df.groupby("report_month", as_index=False).sum().sort_values("report_month")
    monthly["cum_pv_aed"] = monthly["planned_value_aed"].cumsum()
    monthly["cum_ev_aed"] = monthly["earned_value_aed"].cumsum()
    monthly["cum_ac_aed"] = monthly["actual_cost_aed"].cumsum()
    return monthly[["report_month", "cum_pv_aed", "cum_ev_aed", "cum_ac_aed"]].to_dict(orient="records")


def get_billed_vs_verified() -> list[dict]:
    """Compares contractor-claimed progress % against actual SQL site progress %."""
    sql = """
        SELECT i.invoice_id, i.project_id, i.task_id, s.work_package,
               i.contractor, i.claimed_pct, s.actual_pct, i.claimed_amount_aed, s.qa_signed_off
        FROM invoices i
        JOIN schedule_tasks s ON i.task_id = s.task_id
        ORDER BY i.invoice_id
    """
    return _query_df(sql).to_dict(orient="records")


def get_audit_exposure_summary() -> list[dict]:
    """Aggregates logged AED exposure using only the latest audit per invoice_id."""
    sql = """
        SELECT verdict, COUNT(*) AS count, ROUND(SUM(aed_at_risk), 2) AS total_aed_at_risk
        FROM audit_traces
        WHERE id IN (
            SELECT MAX(id)
            FROM audit_traces
            WHERE invoice_id IS NOT NULL
            GROUP BY invoice_id
        )
        GROUP BY verdict
    """
    return _query_df(sql).to_dict(orient="records")


def list_invoices() -> list[dict]:
    return _query_df("SELECT * FROM invoices ORDER BY invoice_id").to_dict(orient="records")


def audit_invoice_numbers(invoice_id: str) -> dict:
    """Runs deterministic numeric and controls checks for one invoice."""
    inv_df = _query_df("SELECT * FROM invoices WHERE invoice_id = ?", (invoice_id,))
    if inv_df.empty:
        return {"found": False, "error": f"Invoice {invoice_id} not found in SQLite."}

    inv = inv_df.iloc[0].to_dict()
    task_df = _query_df("SELECT * FROM schedule_tasks WHERE task_id = ?", (inv["task_id"],))
    task = task_df.iloc[0].to_dict() if not task_df.empty else {}

    # Duplicate check: same contractor + task + amount under an earlier invoice
    dup_df = _query_df(
        """
        SELECT invoice_id, invoice_date FROM invoices
        WHERE contractor = ? AND task_id = ? AND claimed_amount_aed = ?
          AND (
              invoice_date < ?
              OR (invoice_date = ? AND rowid < (SELECT rowid FROM invoices WHERE invoice_id = ?))
          )
        """,
        (inv["contractor"], inv["task_id"], inv["claimed_amount_aed"], inv["invoice_date"], inv["invoice_date"], invoice_id),
    )

    checks = []
    aed_at_risk = 0.0

    # 1. Overbilling gap (>5% threshold)
    actual_pct = float(task.get("actual_pct", 0.0))
    claimed_pct = float(inv["claimed_pct"])
    progress_gap = round(claimed_pct - actual_pct, 2)
    if progress_gap > 5.0:
        overbilled_aed = round((progress_gap / 100.0) * float(task.get("planned_value_aed", 0.0)), 2)
        aed_at_risk += overbilled_aed
        checks.append({
            "check": "OVERBILLING_VARIANCE",
            "severity": "HIGH",
            "detail": f"Claimed {claimed_pct}% vs verified site progress {actual_pct}% (+{progress_gap}% gap; ~AED {overbilled_aed:,.0f} overbilled).",
        })

    # 2. Duplicate billing check
    if not dup_df.empty:
        prior_ids = dup_df["invoice_id"].tolist()
        aed_at_risk += float(inv["claimed_amount_aed"])
        checks.append({
            "check": "DUPLICATE_INVOICE",
            "severity": "HIGH",
            "detail": f"Matches existing invoice(s) {prior_ids} for same contractor, task {inv['task_id']}, and amount AED {inv['claimed_amount_aed']:,.0f}.",
        })

    # 3. QA gate check (>70% requires QA sign-off)
    if claimed_pct > 70.0 and int(task.get("qa_signed_off", 0)) == 0:
        checks.append({
            "check": "MISSING_QA_SIGNOFF",
            "severity": "MEDIUM",
            "detail": f"Claimed {claimed_pct}% (>70% gate) while qa_signed_off=0 for {task.get('work_package')}.",
        })

    # 4. Unapproved variation check
    if float(inv["variation_amount_aed"]) > 0 and int(inv["variation_approved"]) == 0:
        var_aed = float(inv["variation_amount_aed"])
        aed_at_risk += var_aed
        checks.append({
            "check": "UNAPPROVED_VARIATION",
            "severity": "HIGH",
            "detail": f"Includes AED {var_aed:,.0f} variation with variation_approved=0.",
        })

    # 5. 28-day claim notice time-bar check
    if int(inv["eot_days_claimed"]) > 0 and int(inv["notice_delay_days"]) > 28:
        checks.append({
            "check": "TIME_BARRED_EOT_CLAIM",
            "severity": "HIGH",
            "detail": f"Claimed {inv['eot_days_claimed']}-day EoT, but notice was submitted {inv['notice_delay_days']} days after event (>28-day limit).",
        })

    # Cap total exposure at invoice total + unapproved variation
    max_exposure = float(inv["claimed_amount_aed"]) + float(inv["variation_amount_aed"])
    aed_at_risk = round(min(aed_at_risk, max_exposure), 2)

    return {
        "found": True,
        "invoice": inv,
        "schedule_task": task,
        "project_kpis": get_project_kpis(inv["project_id"]),
        "deterministic_checks": checks,
        "calculated_aed_at_risk": aed_at_risk,
    }