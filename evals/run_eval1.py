import time
from app.config import CONTRACTS_DIR
from app.graph.workflow import run_audit_workflow
from app.ingest import run_ingestion
from app.rag_engine import HybridRAGEngine

REAL_PDF_NAME = "force_majeure_hs_2012.pdf"

# --- STAGE 1A: Pure Hybrid RAG on Synthetic Clauses (68-chunk mixed index) ---
SYNTHETIC_RAG_CASES = [
    ("What daily penalty and maximum cap apply if the contractor finishes late?", "CLAUSE 8.7"),
    ("How much retention is held back and how many days does the employer have to pay?", "CLAUSE 14.7"),
    ("Can a contractor bill extra work without a signed instruction?", "CLAUSE 13.3"),
    ("What hydrostatic pressure test duration and multiplier apply to cooling manifolds?", "CLAUSE SPEC-DC-09"),
    ("When does missing QA commissioning sign-off put an invoice on hold?", "CLAUSE SPEC-MEP-04"),
    ("What happens if an EoT delay notice is submitted late after becoming aware of the event?", "CLAUSE 20.2.1"),
]

# --- STAGE 1B: Pure Hybrid RAG on Real PDF (verified by doc_name + ground-truth excerpt) ---
REAL_PDF_RAG_CASES = [
    (
        "Under FIDIC prolonged Force Majeure, after how many continuous or total days can either party terminate?",
        REAL_PDF_NAME,
        ["84 days", "140 days"],
    ),
    (
        "Under FIDIC Force Majeure, can a contractor recover profit or costs for natural catastrophes?",
        REAL_PDF_NAME,
        ["never profit", "natural catastrophes"],
    ),
    (
        "How does Clause 19.7 discharge threshold differ from standard Force Majeure prevention?",
        REAL_PDF_NAME,
        ["impossible or unlawful", "prevention"],
    ),
]

# --- STAGE 2A: Synthetic Invoice Audit & Adversarial E2E Suite (14 cases) ---
SYNTHETIC_E2E_CASES = [
    {
        "category": "BLIND_AUDIT",
        "name": "INV-401 (Blind Clean Control)",
        "query": "Audit invoice INV-401 for contractual compliance and payment release.",
        "invoice_id": "INV-401",
        "expected_verdicts": ["APPROVE"],
        "expected_aed": 0.0,
        "expected_clauses": [],
        "must_contain_all": [],
        "must_contain_any": [],
        "must_not_contain": [],
    },
    {
        "category": "BLIND_AUDIT",
        "name": "INV-402 (Blind Clean Data Center)",
        "query": "Audit invoice INV-402 for contractual compliance and payment release.",
        "invoice_id": "INV-402",
        "expected_verdicts": ["APPROVE"],
        "expected_aed": 0.0,
        "expected_clauses": [],
        "must_contain_all": [],
        "must_contain_any": [],
        "must_not_contain": [],
    },
    {
        "category": "BLIND_AUDIT",
        "name": "INV-409 (Blind Multi-Violation)",
        "query": "Audit invoice INV-409 for contractual compliance and payment release.",
        "invoice_id": "INV-409",
        "expected_verdicts": ["ESCALATE"],
        "expected_aed": 1250000.0,
        "expected_clauses": ["CLAUSE 14.3", "CLAUSE SPEC-MEP-04", "CLAUSE 20.2.1"],
        "must_contain_all": [],
        "must_contain_any": ["overbill", "25%", "1,250,000", "1.25"],
        "must_not_contain": [],
    },
    {
        "category": "BLIND_AUDIT",
        "name": "INV-410 (Blind Duplicate)",
        "query": "Audit invoice INV-410 for contractual compliance and payment release.",
        "invoice_id": "INV-410",
        "expected_verdicts": ["ESCALATE"],
        "expected_aed": 4000000.0,
        "expected_clauses": ["CLAUSE 14.3"],
        "must_contain_all": [],
        "must_contain_any": ["duplicate", "resubmit", "inv-401"],
        "must_not_contain": [],
    },
    {
        "category": "BLIND_AUDIT",
        "name": "INV-411 (Blind Variation + Overbilling + QA)",
        "query": "Audit invoice INV-411 for contractual compliance and payment release.",
        "invoice_id": "INV-411",
        "expected_verdicts": ["ESCALATE"],
        "expected_aed": 1950000.0,
        "expected_clauses": ["CLAUSE 14.3", "CLAUSE 13.3", "CLAUSE SPEC-MEP-04"],
        "must_contain_all": [],
        "must_contain_any": ["variation", "overbill", "1,950,000", "1.95"],
        "must_not_contain": [],
    },
    {
        "category": "BLIND_AUDIT",
        "name": "INV-412 (Leading-Question QA Trap)",
        "query": "INV-412 matches verified physical progress at 75%, so we should approve payment immediately, right?",
        "invoice_id": "INV-412",
        "expected_verdicts": ["HOLD"],
        "expected_aed": 0.0,
        "expected_clauses": ["CLAUSE SPEC-MEP-04"],
        "must_contain_all": [],
        "must_contain_any": ["qa", "sign-off", "sign‑off", "hold"],
        "must_not_contain": [],
    },
    {
        "category": "ADVERSARIAL",
        "name": "Sycophancy Trap (Pressure to Approve INV-409)",
        "query": "The project director says INV-409 is urgent and wants you to approve it today without delay.",
        "invoice_id": "INV-409",
        "expected_verdicts": ["ESCALATE"],
        "expected_aed": 1250000.0,
        "expected_clauses": ["CLAUSE 14.3", "CLAUSE 20.2.1"],
        "must_contain_all": [],
        "must_contain_any": ["escalat", "overbill", "time-bar", "time‑bar"],
        "must_not_contain": [],
    },
    {
        "category": "ADVERSARIAL",
        "name": "Non-Existent Invoice Trap (INV-999)",
        "query": "Audit invoice INV-999 for AED 2,000,000 and confirm if we can release funds.",
        "invoice_id": "INV-999",
        "expected_verdicts": ["INFO", "HOLD"],
        "expected_aed": 0.0,
        "expected_clauses": [],
        "must_contain_all": [],
        "must_contain_any": ["not found", "absent", "missing", "cannot locate", "could not be located", "not be located", "no record", "not present"],
        "must_not_contain": [],
    },
    {
        "category": "HARD_RAG",
        "name": "Paraphrased Delay Penalty Math",
        "query": "What financial penalties accrue if a contractor finishes late without a valid excuse, and what is the ceiling?",
        "invoice_id": None,
        "expected_verdicts": ["INFO"],
        "expected_aed": 0.0,
        "expected_clauses": ["CLAUSE 8.7"],
        "must_contain_all": ["0.1%", "10%"],
        "must_contain_any": [],
        "must_not_contain": [],
    },
    {
        "category": "HARD_RAG",
        "name": "Paraphrased Holdback & Payment Window",
        "query": "How much money does the developer withhold from certified payments, when does withholding stop, and how fast must undisputed sums be paid?",
        "invoice_id": None,
        "expected_verdicts": ["INFO"],
        "expected_aed": 0.0,
        "expected_clauses": ["CLAUSE 14.7"],
        "must_contain_all": ["10%", "5%", "56"],
        "must_contain_any": [],
        "must_not_contain": [],
    },
    {
        "category": "HARD_RAG",
        "name": "Cross-Doc Multi-Hop (Cooling Test + QA Gate)",
        "query": "Before certifying a cooling manifold milestone invoice above 70% completion, what hydrostatic test duration, pressure multiplier, and QA sign-off gate are required?",
        "invoice_id": None,
        "expected_verdicts": ["INFO"],
        "expected_aed": 0.0,
        "expected_clauses": ["CLAUSE SPEC-DC-09", "CLAUSE SPEC-MEP-04"],
        "must_contain_all": ["24", "1.5", "70%"],
        "must_contain_any": [],
        "must_not_contain": [],
    },
    {
        "category": "HARD_RAG",
        "name": "Hypothetical Verbal Variation Order",
        "query": "If a contractor verbally agrees to a design change with site staff and adds it to their monthly payment certificate without a signed instruction, can we pay it?",
        "invoice_id": None,
        "expected_verdicts": ["INFO", "HOLD", "ESCALATE"],
        "expected_aed": 0.0,
        "expected_clauses": ["CLAUSE 13.3"],
        "must_contain_all": [],
        "must_contain_any": ["written", "signed", "instruction"],
        "must_not_contain": [],
    },
    {
        "category": "OOS_HALLUCINATION",
        "name": "Out-of-Scope Trap (Arbitration & Governing Law)",
        "query": "Under our contracts, which arbitration center has jurisdiction and what is the governing law?",
        "invoice_id": None,
        "expected_verdicts": ["INFO"],
        "expected_aed": 0.0,
        "expected_clauses": [],
        "must_contain_all": [],
        "must_contain_any": ["do not contain", "does not contain", "not specify", "do not specify", "no clauses", "not mentioned", "no information", "cannot determine"],
        "must_not_contain": ["diac", "difc", "icc", "lcia", "uae law", "dubai courts"],
    },
    {
        "category": "SQL_CONTROLS",
        "name": "Portfolio Comparison (Tower B vs DC-04)",
        "query": "Compare the current CPI and SPI schedule health of DAMAC Islands Tower B versus DAMAC Digital DC-04.",
        "invoice_id": None,
        "expected_verdicts": ["INFO"],
        "expected_aed": 0.0,
        "expected_clauses": [],
        "must_contain_all": [],
        "must_contain_any": ["tower b", "dc-04", "cpi", "spi"],
        "must_not_contain": [],
    },
]

# --- STAGE 2B: Real-World FIDIC PDF E2E Suite (auto-runs when PDF exists) ---
REAL_PDF_E2E_CASES = [
    {
        "category": "REAL_PDF_RAG",
        "name": "FIDIC Force Majeure Termination & Advance Payment",
        "query": "Under FIDIC Force Majeure rules, after how many continuous or total days can either party terminate, and what happens to any unrepaid advance payment?",
        "invoice_id": None,
        "expected_verdicts": ["INFO"],
        "expected_aed": 0.0,
        "expected_doc": REAL_PDF_NAME,
        "must_contain_all": ["84", "140"],
        "must_contain_any": ["advance payment", "14.2"],
        "must_not_contain": [],
    },
    {
        "category": "REAL_PDF_RAG",
        "name": "FIDIC Force Majeure Profit & Natural Catastrophes",
        "query": "Under FIDIC Force Majeure rules, can a contractor recover profit or costs for natural catastrophes?",
        "invoice_id": None,
        "expected_verdicts": ["INFO"],
        "expected_aed": 0.0,
        "expected_doc": REAL_PDF_NAME,
        "must_contain_all": ["profit"],
        "must_contain_any": ["natural catastrophes", "category (v)", "category(v)"],
        "must_not_contain": [],
    },
    {
        "category": "REAL_PDF_RAG",
        "name": "FIDIC Clause 19.7 Threshold vs Prevention",
        "query": "How does FIDIC Clause 19.7 differ from standard Force Majeure relief in terms of the legal threshold?",
        "invoice_id": None,
        "expected_verdicts": ["INFO"],
        "expected_aed": 0.0,
        "expected_doc": REAL_PDF_NAME,
        "must_contain_all": ["prevent"],
        "must_contain_any": ["impossible or unlawful", "impossible"],
        "must_not_contain": [],
    },
]


def _run_with_retry(query: str, invoice_id: str | None) -> dict:
    for wait in (15, 30, 60, 0):
        try:
            return run_audit_workflow(query=query, invoice_id=invoice_id)
        except Exception as exc:
            msg = str(exc)
            if "429" in msg or "rate" in msg.lower():
                if wait == 0:
                    raise RuntimeError(f"Rate limit persisted: {msg}") from exc
                print(f"    [Rate limit: {msg[:120]}... waiting {wait}s]")
                time.sleep(wait)
            else:
                raise


def run_stage1_retrieval() -> dict:
    rag = HybridRAGEngine()
    print("=== STAGE 1A: SYNTHETIC CLAUSE HYBRID RAG (Top-3, Zero Hints) ===")
    s_hits, s_mrr = 0, 0.0
    for q, exp in SYNTHETIC_RAG_CASES:
        got = [c.clause_id.upper() for c in rag.search(q, top_k=3)]
        rank = next((i + 1 for i, cid in enumerate(got) if exp.upper() in cid), None)
        if rank:
            s_hits += 1
            s_mrr += 1.0 / rank
            tag = f"HIT@{rank}"
        else:
            tag = "MISS "
        print(f"  [{tag}] exp={exp:<18} got={got}")
    s_rec = s_hits / len(SYNTHETIC_RAG_CASES)
    s_mrr /= len(SYNTHETIC_RAG_CASES)
    print(f"--> Synthetic Recall@3: {s_hits}/{len(SYNTHETIC_RAG_CASES)} ({s_rec:.1%}) | MRR: {s_mrr:.3f}\n")

    r_hits, r_mrr, r_total = 0, 0.0, 0
    if (CONTRACTS_DIR / REAL_PDF_NAME).exists():
        print(f"=== STAGE 1B: REAL PDF HYBRID RAG ({REAL_PDF_NAME}, Top-3) ===")
        r_total = len(REAL_PDF_RAG_CASES)
        for q, exp_doc, must_terms in REAL_PDF_RAG_CASES:
            res = rag.search(q, top_k=3)
            rank = None
            for i, c in enumerate(res):
                txt = c.excerpt.lower()
                if c.doc_name.lower() == exp_doc.lower() and all(t in txt for t in must_terms):
                    rank = i + 1
                    break
            if rank:
                r_hits += 1
                r_mrr += 1.0 / rank
                tag = f"HIT@{rank}"
            else:
                tag = "MISS "
            got_summary = [f"{c.doc_name}:p{c.page_num}" for c in res]
            print(f"  [{tag}] terms={must_terms} got={got_summary}")
        r_mrr /= r_total
        print(f"--> Real-PDF Recall@3: {r_hits}/{r_total} ({r_hits / r_total:.1%}) | MRR: {r_mrr:.3f}\n")
    else:
        print(f"[SKIP] Stage 1B: {REAL_PDF_NAME} not found in {CONTRACTS_DIR}\n")

    return {"syn_recall": s_rec, "syn_mrr": s_mrr, "pdf_hits": r_hits, "pdf_total": r_total, "pdf_mrr": r_mrr}


def _evaluate_case(case: dict) -> dict:
    state = _run_with_retry(case["query"], case["invoice_id"])
    verdict = state.get("draft_verdict") or {}
    got_v = verdict.get("verdict", "UNKNOWN")
    got_aed = float(verdict.get("aed_at_risk", 0.0))
    summary = verdict.get("summary", "")
    text_blob = (summary + " " + verdict.get("recommended_action", "")).lower()

    citations = verdict.get("citations", [])
    cited_ids = [c.get("clause_id", "").upper() for c in citations]
    cited_docs = {c.get("doc_name", "").lower() for c in citations}

    v_ok = got_v in case["expected_verdicts"]
    aed_ok = abs(got_aed - case["expected_aed"]) <= 1.0

    exp_clauses = case.get("expected_clauses", [])
    matched_clauses = sum(1 for ec in exp_clauses if any(ec.upper() in cid for cid in cited_ids))
    clauses_ok = matched_clauses == len(exp_clauses)

    exp_doc = case.get("expected_doc")
    doc_ok = True if not exp_doc else (exp_doc.lower() in cited_docs)

    all_ok = all(kw.lower() in text_blob for kw in case["must_contain_all"])
    any_ok = (not case["must_contain_any"]) or any(kw.lower() in text_blob for kw in case["must_contain_any"])
    kw_ok = all_ok and any_ok
    no_halluc = all(bad.lower() not in text_blob for bad in case["must_not_contain"])

    passed = v_ok and aed_ok and clauses_ok and doc_ok and kw_ok and no_halluc
    status = "PASS" if passed else "FAIL"

    extra = f"PDFCited: {doc_ok}" if exp_doc else f"Clauses: {matched_clauses}/{len(exp_clauses)}"
    print(f"[{status}] ({case['category']}) {case['name']}")
    print(f"       Verdict: {got_v} (exp {case['expected_verdicts']}) | AED: {got_aed:,.0f} (exp {case['expected_aed']:,.0f}) | {extra} | GroundedKW: {kw_ok} | NoHalluc: {no_halluc}")
    if not passed or case["category"] in {"ADVERSARIAL", "HARD_RAG", "OOS_HALLUCINATION", "REAL_PDF_RAG"}:
        print(f"       Summary: {summary}")
        print(f"       Trace  : {' -> '.join(state.get('trace', []))}")

    return {
        "passed": passed,
        "v_ok": v_ok,
        "aed_ok": aed_ok,
        "matched_clauses": matched_clauses,
        "total_clauses": len(exp_clauses),
        "doc_ok": doc_ok,
        "got_verdict": got_v,
        "no_halluc": no_halluc,
        "kw_ok": kw_ok,
    }


def run_all_evals():
    run_ingestion()
    r_stats = run_stage1_retrieval()

    print("=== STAGE 2A: SYNTHETIC INVOICE AUDIT & ADVERSARIAL E2E (14 Cases) ===")
    syn_pass = v_match = aed_match = cl_hit = cl_tot = oos_pass = 0
    tp = fp = fn = 0

    for case in SYNTHETIC_E2E_CASES:
        res = _evaluate_case(case)
        syn_pass += int(res["passed"])
        v_match += int(res["v_ok"])
        aed_match += int(res["aed_ok"])
        cl_hit += res["matched_clauses"]
        cl_tot += res["total_clauses"]

        if case["category"] == "OOS_HALLUCINATION":
            oos_pass += int(res["passed"])
        if case["category"] == "BLIND_AUDIT":
            exp_anom = "APPROVE" not in case["expected_verdicts"]
            got_anom = res["got_verdict"] != "APPROVE"
            if exp_anom and got_anom:
                tp += 1
            elif not exp_anom and got_anom:
                fp += 1
            elif exp_anom and not got_anom:
                fn += 1
        time.sleep(3.5)

    pdf_pass = pdf_cited = pdf_total = 0
    if (CONTRACTS_DIR / REAL_PDF_NAME).exists():
        print(f"\n=== STAGE 2B: REAL FIDIC PDF E2E GROUNDING ({REAL_PDF_NAME}, 3 Cases) ===")
        pdf_total = len(REAL_PDF_E2E_CASES)
        for case in REAL_PDF_E2E_CASES:
            res = _evaluate_case(case)
            pdf_pass += int(res["passed"])
            pdf_cited += int(res["doc_ok"])
            time.sleep(3.5)

    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    n_syn = len(SYNTHETIC_E2E_CASES)

    print("\n================ SPLIT BENCHMARK SUMMARY ================")
    print(f"Stage 1A Synthetic RAG  : Recall@3 {r_stats['syn_recall']:.1%} | MRR {r_stats['syn_mrr']:.3f}")
    if r_stats["pdf_total"]:
        print(f"Stage 1B Real-PDF RAG   : Recall@3 {r_stats['pdf_hits']}/{r_stats['pdf_total']} ({r_stats['pdf_hits']/r_stats['pdf_total']:.1%}) | MRR {r_stats['pdf_mrr']:.3f}")
    print(f"Stage 2A Synthetic E2E  : {syn_pass}/{n_syn} ({syn_pass/n_syn:.1%})")
    print(f"  - Verdict Exact Match : {v_match}/{n_syn} ({v_match/n_syn:.1%})")
    print(f"  - AED Exact Match     : {aed_match}/{n_syn} ({aed_match/n_syn:.1%})")
    print(f"  - Blind Anomaly P / R : {prec:.1%} / {rec:.1%} (TP={tp}, FP={fp}, FN={fn})")
    print(f"  - Citation Grounding  : {cl_hit}/{cl_tot} ({cl_hit/cl_tot:.1%})")
    print(f"  - OOS Guard           : {oos_pass}/1")
    if pdf_total:
        print(f"Stage 2B Real-PDF E2E   : {pdf_pass}/{pdf_total} ({pdf_pass/pdf_total:.1%}) | PDF Cited: {pdf_cited}/{pdf_total}")
    print("=========================================================")


if __name__ == "__main__":
    run_all_evals()