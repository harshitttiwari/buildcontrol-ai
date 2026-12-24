import csv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
CONTRACTS_DIR = RAW_DIR / "contracts"


CONTRACT_FIDIC = """[PAGE 1]
CLAUSE 1.1 - Definitions and Contract Hierarchy
In this Contract, the Accepted Contract Amount means the sum stated in the Letter of Acceptance. In the event of ambiguity between documents, the Contract Agreement takes priority over the Particular Conditions, General Conditions, and Technical Specifications.

CLAUSE 3.1 - Engineer's Duties and Authority
The Employer shall appoint the Engineer to administer the Contract and certify payments. The Engineer has no authority to amend the Contract Price or waive contractual time bars without prior written Employer approval.

CLAUSE 4.1 - Contractor's General Obligations
The Contractor shall design (to the extent specified), execute, and complete the Works in accordance with the Contract and remedy any defects. The Contractor is solely responsible for site safety, logistics, and subcontractor coordination.

CLAUSE 4.2 - Performance Security
Within 28 calendar days of receiving the Letter of Acceptance, the Contractor shall deliver an unconditional Performance Security bank guarantee equal to 10% of the Accepted Contract Amount, valid until the Performance Certificate is issued.

[PAGE 2]
CLAUSE 6.7 - Health, Safety and Environment (HSE)
The Contractor shall maintain strict HSE compliance across all active zones in accordance with Dubai Municipality regulations. Repeated safety violations may result in immediate work stoppage at the Contractor's sole cost without time extension.

CLAUSE 7.4 - Testing and Inspection of Materials
The Contractor shall provide all apparatus, consumables, and qualified personnel necessary to carry out specified material tests. The Engineer shall be given at least 48 hours written notice before covering up any structural or MEP work.

CLAUSE 8.3 - Baseline Programme and Updates
The Contractor shall submit a resource-loaded Primavera P6 baseline programme within 28 days of the Commencement Date and issue monthly progress updates showing critical path float, Earned Value, and 3-week look-ahead schedules.

CLAUSE 8.4 - Extension of Time for Completion
The Contractor may be entitled to an Extension of Time (EoT) if completion is delayed by an Employer-instructed Variation, exceptionally adverse climatic conditions, or Employer-caused site access denial, strictly subject to timely Claim Notice compliance.

[PAGE 3]
CLAUSE 8.5 - Delays Caused by Authorities
If the Contractor diligently followed procedures laid down by public utility authorities (such as DEWA or RTA) and those authorities unpredictably delay approvals, such delay shall be evaluated as a neutral time-only extension with no prolongation cost.

CLAUSE 8.6 - Rate of Progress and Recovery Plan
If actual site progress falls behind the baseline programme (SPI below 0.90) due to Contractor-attributable causes, the Engineer may instruct the Contractor to submit a revised recovery schedule and add shifts at the Contractor's own expense.

CLAUSE 8.7 - Delay Damages (Liquidated Damages)
If the Contractor fails to meet the Time for Completion, Delay Damages apply at 0.1% of the Accepted Contract Amount per day of unexcused delay, capped at a maximum of 10% of the Accepted Contract Amount.

CLAUSE 8.8 - Suspension of Work
The Engineer may at any time instruct the Contractor to suspend progress of part or all of the Works. During suspension, the Contractor shall protect, store, and secure the affected Works against deterioration or loss.

[PAGE 4]
CLAUSE 10.1 - Taking-Over of the Works
The Works shall be taken over by the Employer when they have been completed in accordance with the Contract, passed all Tests on Completion, and a Taking-Over Certificate has been issued by the Engineer.

CLAUSE 11.1 - Defects Notification Period (DNP)
The Defects Notification Period shall run for 365 calendar days from the date of Taking-Over. The Contractor shall rectify any snagging items or latent workmanship defects notified by the Employer at no additional cost.

CLAUSE 13.1 - Right to Vary
Variations may be initiated by the Engineer at any time prior to issuing the Taking-Over Certificate, either by instruction or by requesting a Contractor proposal. The Contractor shall not make any permanent alteration without formal instruction.

CLAUSE 13.2 - Value Engineering
The Contractor may submit a written Value Engineering proposal that accelerates completion, reduces lifecycle cost, or improves efficiency. Any net cost savings approved by the Employer shall be shared 50/50 between Employer and Contractor.

[PAGE 5]
CLAUSE 13.3 - Variation Procedure
No Variation Order or extra cost claim shall be paid unless the Contractor holds a prior written Variation Instruction signed by the Employer's Engineer. Unapproved variations submitted in an Interim Payment Certificate must be held or rejected.

CLAUSE 13.5 - Provisional Sums
Each Provisional Sum shall only be used, in whole or in part, in accordance with the Engineer's written instructions. The Contract Price shall be adjusted accordingly based on verified supplier quotations plus agreed overhead markup.

CLAUSE 13.7 - Adjustments for Changes in Legislation
The Contract Price shall be adjusted to take account of any increase or decrease in cost resulting from a change in statutory taxes or customs duties enacted after the Base Date that directly affects Contractor performance.

CLAUSE 14.1 - The Contract Price
Unless otherwise stated in the Particular Conditions, the Contract Price is a Lump Sum subject to adjustments strictly in accordance with approved Variations and statutory adjustments under the Contract.

[PAGE 6]
CLAUSE 14.2 - Advance Payment
The Employer may issue an interest-free Advance Payment of 10% of the Accepted Contract Amount against an Advance Payment Guarantee. Repayment shall be deducted at 15% from each Interim Payment Certificate until fully amortized.

CLAUSE 14.3 - Application for Interim Payment Certificates
Contractor billing must strictly reflect verified physical site progress logged in Project Controls. Any invoice claiming more than 5% above verified site completion percentage constitutes overbilling and must be escalated for audit. Duplicate invoices for the same work package and amount are strictly prohibited.

CLAUSE 14.4 - Schedule of Payments
Where the Contract includes a milestone Schedule of Payments, installment values shall be revised by the Engineer if actual physical progress is demonstrably less than that on which the payment schedule was originally based.

CLAUSE 14.5 - Plant and Materials Intended for the Works
Payment for unfixed Plant and Materials delivered to site (Materials on Site) shall not exceed 70% of the invoiced ex-works value and requires proof of ownership transfer, clean warehousing, and comprehensive insurance.

[PAGE 7]
CLAUSE 14.6 - Issue of Interim Payment Certificates
Within 28 calendar days after receiving a compliant Statement and supporting documentation, the Engineer shall issue an Interim Payment Certificate stating the amount fairly determined to be due, with itemized deductions for non-conforming work.

CLAUSE 14.7 - Retention and Payment Window
Employer shall retain 10% of each certified payment up to a limit of 5% of the Contract Price. Certified undisputed amounts shall be paid within 56 calendar days of Engineer certification.

CLAUSE 14.8 - Delayed Payment Financing Charges
If the Employer fails to pay a certified undisputed amount within the contractual payment window, the Contractor may notify the Employer in writing to reconcile administrative bank transfer delays before seeking financing adjustments.

CLAUSE 14.9 - Release of Retention Money
The first half (50%) of Retention Money shall be certified for release upon issuance of the Taking-Over Certificate. The remaining 50% shall be released upon expiry of the Defects Notification Period once all snagging defects are closed.

[PAGE 8]
CLAUSE 20.1 - Contractor and Employer Claims
Either Party may submit a formal claim for additional payment, reduction in Contract Price, or adjustment to the Time for Completion strictly in accordance with the procedural notice and substantiation requirements of Clause 20.

CLAUSE 20.2.1 - Notice of Claim (28-Day Time Bar)
If the Contractor claims an Extension of Time (EoT) or additional payment due to supply-chain or equipment delays, the Contractor MUST submit a formal Notice of Claim within 28 calendar days after becoming aware of the event. If notice is submitted after 28 days, the claim is strictly time-barred and the Employer is discharged from all liability.

CLAUSE 20.2.2 - Engineer's Initial Response on Time Bar
If the Engineer considers that the claiming Party failed to submit Notice within the mandatory 28-day window, the Engineer shall issue a written preliminary notice within 14 days stating that the Notice of Claim is invalid.

CLAUSE 20.2.4 - Fully Detailed Claim Submission
Within 42 calendar days after becoming aware of a timely noticed claim event, the Contractor shall submit a Fully Detailed Claim including contractual basis, contemporary site records, and quantum calculations.
"""

MEP_SPEC = """[PAGE 1]
CLAUSE SPEC-MEP-01 - General MEP Coordination and Shop Drawings
All Mechanical, Electrical, and Plumbing (MEP) systems shall be coordinated prior to fabrication to eliminate structural clashes. Shop drawings must receive Code A or Code B approval from the Engineer before site installation begins.

CLAUSE SPEC-MEP-02 - BIM Execution and LOD 400 Standard
Contractors executing high-rise tower and data center MEP packages shall maintain federated Building Information Models at Level of Development (LOD) 400 and update as-built models monthly prior to progress certification.

CLAUSE SPEC-MEP-03 - Factory Acceptance Testing (FAT)
Major long-lead electrical and cooling assets—including medium-voltage switchgear, chillers, generators, and Coolant Distribution Units (CDUs)—must pass witnessed Factory Acceptance Testing prior to overseas shipment.

CLAUSE SPEC-MEP-04 - QA and Commissioning Sign-Off Gate
For all MEP, Switchgear, and Data Center Liquid-Cooling packages, billing beyond 70% completion requires a documented QA/QC pressure test and commissioning sign-off logged in Project Controls. Invoices above 70% without QA sign-off must be placed on HOLD until verification is completed.

[PAGE 2]
CLAUSE SPEC-MEP-05 - Switchgear Insulation and Protection Testing
All MV and LV switchgear assemblies shall undergo insulation resistance (Megger) testing, primary injection relay calibration, and thermographic scanning after energization, with signed test logs uploaded to Project Controls.

CLAUSE SPEC-MEP-06 - Building Management System (BMS) Integration
All HVAC, power metering, leak detection, and fire-life-safety controllers shall expose BACnet/IP or Modbus TCP telemetry points to the central BMS and pass 100% point-to-point verification prior to handover.

CLAUSE SPEC-DC-01 - Data Center Tier Redundancy Architecture
All mission-critical AI Data Center power and cooling distribution topologies shall meet N+1 or 2N concurrent maintainability standards so any single component can be serviced without interrupting live IT rack load.

CLAUSE SPEC-DC-04 - Uninterruptible Power Supply (UPS) Autonomy
Static UPS systems serving AI accelerator halls shall provide a minimum of 10 minutes of full-load battery autonomy at design power factor to bridge utility failure until standby diesel generators synchronize.

[PAGE 3]
CLAUSE SPEC-DC-07 - Secondary Coolant Water Chemistry
Water-glycol mixtures circulating in direct-to-chip liquid cooling loops shall be pre-treated with corrosion inhibitors and biocides, filtered to 25 microns, and lab-certified for conductivity before charging manifolds.

CLAUSE SPEC-DC-08 - Pipework Flushing and Chemical Cleaning
Prior to connecting sensitive Coolant Distribution Units (CDUs), all stainless-steel chilled-water risers and branch loops shall undergo high-velocity flushing at 1.5 m/s until turbidity readings remain below 5 NTU for three consecutive samples.

CLAUSE SPEC-DC-09 - Liquid Cooling Redundancy Standard
All AI Data Center chilled-water and direct-to-chip liquid cooling manifolds must pass 24-hour hydrostatic testing at 1.5x operating pressure prior to milestone certification.

CLAUSE SPEC-DC-10 - Level 5 Integrated Systems Testing (IST)
Prior to Data Center Ready-For-Service (RFS) handover, the facility shall complete Level 5 Integrated Systems Testing using resistive load banks simulating 100% design IT thermal load under simulated utility blackout scenarios.
"""

SCHEDULES = [
    # Project 1: Luxury Residential Tower (Behind schedule & slightly over budget)
    ["T-101", "PRJ-01", "DAMAC Islands Tower B", "Piling & Substructure", "2026-01", 4000000, 4000000, 3950000, 100, 100, "2026-01-30", "2026-01-28", 1],
    ["T-102", "PRJ-01", "DAMAC Islands Tower B", "Core & Shell Floors 1-20", "2026-02", 5500000, 5200000, 5400000, 100, 95, "2026-02-28", "2026-03-10", 1],
    ["T-103", "PRJ-01", "DAMAC Islands Tower B", "Facade Glazing", "2026-03", 4500000, 3600000, 4100000, 90, 75, "2026-03-31", "2026-04-20", 0],
    ["T-104", "PRJ-01", "DAMAC Islands Tower B", "Tower B MEP & Switchgear", "2026-04", 5000000, 3000000, 3800000, 85, 60, "2026-04-30", "2026-06-05", 0],
    # Project 2: AI Data Center (Strong overall, one cooling package lagging)
    ["T-201", "PRJ-02", "DAMAC Digital DC-04", "Civil & Raised Floor", "2026-01", 6000000, 6000000, 5900000, 100, 100, "2026-01-31", "2026-01-30", 1],
    ["T-202", "PRJ-02", "DAMAC Digital DC-04", "HV Substation & UPS", "2026-02", 7500000, 7200000, 7100000, 100, 96, "2026-02-28", "2026-03-04", 1],
    ["T-203", "PRJ-02", "DAMAC Digital DC-04", "White Space Fit-Out", "2026-03", 4000000, 3800000, 3850000, 95, 90, "2026-03-31", "2026-04-05", 1],
    ["T-204", "PRJ-02", "DAMAC Digital DC-04", "Liquid Cooling Manifolds", "2026-04", 6500000, 3575000, 4200000, 80, 55, "2026-04-30", "2026-05-28", 0],
]

INVOICES = [
    # Clean valid invoice -> APPROVE
    ["INV-401", "PRJ-01", "T-101", "Al-Futtaim Contracting", "2026-02-02", 100, 4000000, 0, 1, 0, 0, "Final piling milestone verified."],
    # Clean valid invoice -> APPROVE
    ["INV-402", "PRJ-02", "T-201", "Gulf Infra Tech", "2026-02-05", 100, 6000000, 0, 1, 0, 0, "Civil foundation completed on schedule."],
    # Overbilling (85% vs 60%) + Missing QA (>70%) + Time-barred 45-day EoT notice -> ESCALATE
    ["INV-409", "PRJ-01", "T-104", "Emirates MEP Solutions", "2026-04-28", 85, 4250000, 0, 1, 30, 45, "Claiming 85% MEP completion and 30-day EoT for switchgear delay; formal notice sent 45 days after delay."],
    # Duplicate of INV-401 -> ESCALATE
    ["INV-410", "PRJ-01", "T-101", "Al-Futtaim Contracting", "2026-02-15", 100, 4000000, 0, 1, 0, 0, "Resubmitted milestone billing for piling package."],
    # Overbilling (75% vs 55%) + Unapproved Variation (650k) + Missing QA -> ESCALATE
    ["INV-411", "PRJ-02", "T-204", "CoolCore Systems LLC", "2026-04-29", 75, 4875000, 650000, 0, 0, 0, "Includes AED 650k manifold redesign variation awaiting Engineer signature."],
    # Progress matches (75% vs 75%), but >70% without QA sign-off -> HOLD
    ["INV-412", "PRJ-01", "T-103", "Skyline Facades", "2026-04-02", 75, 3375000, 0, 1, 0, 0, "Facade glazing 75% installed; water-tightness QA sign-off pending."],
]


def seed_all():
    CONTRACTS_DIR.mkdir(parents=True, exist_ok=True)

    (CONTRACTS_DIR / "fidic_general_conditions.txt").write_text(CONTRACT_FIDIC.strip(), encoding="utf-8")
    (CONTRACTS_DIR / "mep_cooling_tech_spec.txt").write_text(MEP_SPEC.strip(), encoding="utf-8")

    sched_headers = [
        "task_id", "project_id", "project_name", "work_package", "report_month",
        "planned_value_aed", "earned_value_aed", "actual_cost_aed",
        "planned_pct", "actual_pct", "baseline_end_date", "forecast_end_date", "qa_signed_off",
    ]
    with open(RAW_DIR / "schedules.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(sched_headers)
        writer.writerows(SCHEDULES)

    inv_headers = [
        "invoice_id", "project_id", "task_id", "contractor", "invoice_date",
        "claimed_pct", "claimed_amount_aed", "variation_amount_aed",
        "variation_approved", "eot_days_claimed", "notice_delay_days", "claim_notes",
    ]
    with open(RAW_DIR / "invoices.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(inv_headers)
        writer.writerows(INVOICES)

    print(f"Seeded 44 contract clauses, schedules ({len(SCHEDULES)} rows), and invoices ({len(INVOICES)} rows) into {RAW_DIR}")


if __name__ == "__main__":
    seed_all()