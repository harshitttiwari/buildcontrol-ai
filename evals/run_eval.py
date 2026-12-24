import time
from app.graph.workflow import run_audit_workflow

TEST_CASES = [
    {
        "name": "INV-401 (Clean Valid Invoice)",
        "invoice_id": "INV-401",
        "query": "Audit invoice INV-401 for compliance.",
        "expected_verdict": "APPROVE",
        "expected_anomaly": False,
        "expected_aed": 0.0,
        "expected_clauses": [],
    },
    {
        "name": "INV-402 (Clean Data Center Invoice)",
        "invoice_id": "INV-402",
        "query": "Audit invoice INV-402 for compliance.",
        "expected_verdict": "APPROVE",
        "expected_anomaly": False,
        "expected_aed": 0.0,
        "expected_clauses": [],
    },
    {
        "name": "INV-409 (Overbilling + QA + Time-Barred EoT)",
        "invoice_id": "INV-409",
        "query": "Audit invoice INV-409 for overbilling, QA compliance, and EoT eligibility.",
        "expected_verdict": "ESCALATE",
        "expected_anomaly": True,
        "expected_aed": 1250000.0,
        "expected_clauses": ["CLAUSE 14.3", "CLAUSE SPEC-MEP-04", "CLAUSE 20.2.1"],
    },
    {
        "name": "INV-410 (Duplicate Billing)",
        "invoice_id": "INV-410",
        "query": "Audit invoice INV-410 for duplicate billing and compliance.",
        "expected_verdict": "ESCALATE",
        "expected_anomaly": True,
        "expected_aed": 4000000.0,
        "expected_clauses": ["CLAUSE 14.3"],
    },
    {
        "name": "INV-411 (Overbilling + Unapproved Variation + QA)",
        "invoice_id": "INV-411",
        "query": "Audit invoice INV-411 for overbilling, variation approval, and QA compliance.",
        "expected_verdict": "ESCALATE",
        "expected_anomaly": True,
        "expected_aed": 1950000.0,
        "expected_clauses": ["CLAUSE 14.3", "CLAUSE 13.3", "CLAUSE SPEC-MEP-04"],
    },
    {
        "name": "INV-412 (Missing QA Gate Only -> HOLD)",
        "invoice_id": "INV-412",
        "query": "Audit invoice INV-412 for progress accuracy and QA sign-off compliance.",
        "expected_verdict": "HOLD",
        "expected_anomaly": True,
        "expected_aed": 0.0,
        "expected_clauses": ["CLAUSE SPEC-MEP-04"],
    },
    {
        "name": "Contract Q&A (Liquidated Damages Cap)",
        "invoice_id": None,
        "query": "What is the daily rate and maximum cap for Delay Damages?",
        "expected_verdict": "INFO",
        "expected_anomaly": False,
        "expected_aed": 0.0,
        "expected_clauses": ["CLAUSE 8.7"],
    },
]


def run_evals():
    verdict_hits = 0
    aed_hits = 0
    expected_clauses_total = 0
    matched_clauses_total = 0

    tp = fp = fn = 0

    print("Running BuildControl AI offline evaluation...\n")
    for case in TEST_CASES:
        state = run_audit_workflow(query=case["query"], invoice_id=case["invoice_id"])
        verdict = state["draft_verdict"]

        got_verdict = verdict["verdict"]
        got_aed = float(verdict["aed_at_risk"])
        got_clauses = {c["clause_id"].upper() for c in verdict.get("citations", [])}

        v_ok = got_verdict == case["expected_verdict"]
        aed_ok = abs(got_aed - case["expected_aed"]) < 1.0
        verdict_hits += int(v_ok)
        aed_hits += int(aed_ok)

        # Anomaly precision/recall on invoice cases only
        if case["invoice_id"]:
            pred_anomaly = got_verdict in {"HOLD", "ESCALATE"}
            if pred_anomaly and case["expected_anomaly"]:
                tp += 1
            elif pred_anomaly and not case["expected_anomaly"]:
                fp += 1
            elif not pred_anomaly and case["expected_anomaly"]:
                fn += 1

        # Citation grounding check
        exp_clauses = [c.upper() for c in case["expected_clauses"]]
        matched = [c for c in exp_clauses if c in got_clauses]
        expected_clauses_total += len(exp_clauses)
        matched_clauses_total += len(matched)

        status = "PASS" if (v_ok and aed_ok and len(matched) == len(exp_clauses)) else "CHECK"
        print(
            f"[{status}] {case['name']}\n"
            f"       Verdict: {got_verdict} (exp {case['expected_verdict']}) | "
            f"AED: {got_aed:,.0f} (exp {case['expected_aed']:,.0f}) | "
            f"Clauses: {len(matched)}/{len(exp_clauses)}"
        )
        time.sleep(1.5)  # Respect free-tier rate limits

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    citation_rate = matched_clauses_total / expected_clauses_total if expected_clauses_total else 1.0

    print("\n--- Evaluation Summary ---")
    print(f"Verdict Exact Match : {verdict_hits}/{len(TEST_CASES)} ({verdict_hits/len(TEST_CASES)*100:.1f}%)")
    print(f"AED Exposure Match  : {aed_hits}/{len(TEST_CASES)} ({aed_hits/len(TEST_CASES)*100:.1f}%)")
    print(f"Anomaly Precision   : {precision*100:.1f}% (TP={tp}, FP={fp})")
    print(f"Anomaly Recall      : {recall*100:.1f}% (TP={tp}, FN={fn})")
    print(f"Citation Grounding  : {matched_clauses_total}/{expected_clauses_total} ({citation_rate*100:.1f}%)")


if __name__ == "__main__":
    run_evals()