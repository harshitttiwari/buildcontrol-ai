import os
import time
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

API_BASE = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="BuildControl AI", layout="wide")

# Minimal pure-black theme
st.markdown(
    """
    <style>
        .stApp, header[data-testid="stHeader"] { background-color: #000000; color: #F3F4F6; }
        section[data-testid="stSidebar"] { background-color: #09090B; border-right: 1px solid #1F2937; }
        div[data-testid="stMetric"] {
            background-color: #0B0F17;
            border: 1px solid #1F2937;
            padding: 14px 16px;
            border-radius: 10px;
        }
        .badge {
            display: inline-block;
            padding: 4px 12px;
            border-radius: 6px;
            font-weight: 700;
            font-size: 0.95rem;
            letter-spacing: 0.03em;
        }
        .badge-ESCALATE { background: #450A0A; color: #F87171; border: 1px solid #EF4444; }
        .badge-HOLD     { background: #451A03; color: #FBBF24; border: 1px solid #F59E0B; }
        .badge-APPROVE  { background: #052E16; color: #34D399; border: 1px solid #10B981; }
        .badge-INFO     { background: #082F49; color: #38BDF8; border: 1px solid #0EA5E9; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _dark_layout(fig: go.Figure, title: str, y_title: str = "", category_x: bool = False) -> go.Figure:
    """Applies consistent pure-black styling with proper title/legend spacing."""
    fig.update_layout(
        title=dict(text=title, x=0.0, y=0.96, font=dict(size=15, color="#F3F4F6")),
        template="plotly_dark",
        paper_bgcolor="#000000",
        plot_bgcolor="#0A0A0A",
        margin=dict(l=48, r=20, t=88, b=42),
        yaxis_title=y_title,
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.03,
            xanchor="left",
            x=0.0,
            font=dict(size=12),
        ),
        height=360,
    )
    fig.update_yaxes(gridcolor="#1F2937", zerolinecolor="#374151")
    fig.update_xaxes(showgrid=False)
    if category_x:
        fig.update_xaxes(type="category")
    return fig

@st.cache_data(ttl=15, show_spinner=False)
def fetch_json(endpoint: str, params: dict | None = None) -> dict:
    resp = requests.get(f"{API_BASE}{endpoint}", params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


def post_audit(query: str, invoice_id: str | None = None) -> dict:
    resp = requests.post(
        f"{API_BASE}/api/audit",
        json={"query": query, "invoice_id": invoice_id},
        timeout=90,
    )
    if not resp.ok:
        raise RuntimeError(f"API {resp.status_code}: {resp.text}")
    return resp.json()


# --- Sidebar ---
st.sidebar.title("BuildControl AI")
st.sidebar.caption("Project Controls • Contract RAG • Audit Agent")

project_options = {
    "All Projects": None,
    "PRJ-01: DAMAC Islands Tower B": "PRJ-01",
    "PRJ-02: DAMAC Digital DC-04": "PRJ-02",
}
selected_label = st.sidebar.selectbox("Portfolio Scope", list(project_options.keys()))
selected_project = project_options[selected_label]

try:
    dash = fetch_json("/api/dashboard", params={"project_id": selected_project} if selected_project else None)
    invoices = fetch_json("/api/invoices")["invoices"]
except Exception as exc:
    st.error(f"FastAPI unreachable at {API_BASE}. Start it with `uvicorn app.api:app --reload`.\n\n{exc}")
    st.stop()

st.sidebar.divider()
if st.sidebar.button("Run Batch Audit (All 6 Invoices)"):
    bar = st.sidebar.progress(0)
    for idx, inv in enumerate(invoices, start=1):
        inv_id = inv["invoice_id"]
        post_audit(
            f"Audit invoice {inv_id} for overbilling, duplicate billing, QA sign-off, variations, and EoT time bars.",
            inv_id,
        )
        bar.progress(idx / len(invoices))
        time.sleep(1.0)
    fetch_json.clear()
    st.sidebar.success("Batch audit complete.")
    st.rerun()

st.sidebar.divider()
uploaded_pdf = st.sidebar.file_uploader("Upload Real Contract PDF", type=["pdf"])
if uploaded_pdf and st.sidebar.button("Ingest PDF into RAG"):
    with st.spinner("Extracting, chunking & indexing PDF..."):
        r = requests.post(
            f"{API_BASE}/api/upload-contract",
            files={"file": (uploaded_pdf.name, uploaded_pdf.getvalue(), "application/pdf")},
            timeout=120,
        )
        r.raise_for_status()
        res = r.json()
    fetch_json.clear()
    st.sidebar.success(f"Indexed {res['filename']} ({res['total_chunks_indexed']} total chunks).")

# --- Header & Executive KPIs ---
st.title("BuildControl AI — Executive Controls & Audit Dashboard")

kpis = dash["kpis"]
total_pv = sum(k["planned_value_aed"] for k in kpis)
total_ev = sum(k["earned_value_aed"] for k in kpis)
total_ac = sum(k["actual_cost_aed"] for k in kpis)
portfolio_spi = round(total_ev / total_pv, 3) if total_pv else 0.0
portfolio_cpi = round(total_ev / total_ac, 3) if total_ac else 0.0
total_exposure = sum(row["total_aed_at_risk"] for row in dash["audit_exposure"])

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Planned Value (PV)", f"AED {total_pv/1e6:.2f}M")
c2.metric("Earned Value (EV)", f"AED {total_ev/1e6:.2f}M")
c3.metric("Portfolio SPI", f"{portfolio_spi:.3f}", delta=f"{portfolio_spi - 1:.3f}")
c4.metric("Portfolio CPI", f"{portfolio_cpi:.3f}", delta=f"{portfolio_cpi - 1:.3f}")
c5.metric("Logged AED at Risk", f"AED {total_exposure/1e6:.2f}M")

st.divider()

# --- Row 1: Chart 1 (S-Curve) & Chart 2 (SPI/CPI) ---
col1, col2 = st.columns(2)

with col1:
    sc_df = pd.DataFrame(dash["scurve"])
    fig_scurve = go.Figure()
    if not sc_df.empty:
        fig_scurve.add_trace(go.Scatter(x=sc_df["report_month"], y=sc_df["cum_pv_aed"] / 1e6, mode="lines+markers", name="Planned Value (PV)", line=dict(color="#38BDF8", width=3)))
        fig_scurve.add_trace(go.Scatter(x=sc_df["report_month"], y=sc_df["cum_ev_aed"] / 1e6, mode="lines+markers", name="Earned Value (EV)", line=dict(color="#10B981", width=3)))
        fig_scurve.add_trace(go.Scatter(x=sc_df["report_month"], y=sc_df["cum_ac_aed"] / 1e6, mode="lines+markers", name="Actual Cost (AC)", line=dict(color="#EF4444", width=3)))
    st.plotly_chart(_dark_layout(fig_scurve, "1. Project S-Curve (Cumulative PV vs EV vs AC)", "AED (Millions)", category_x=True))

with col2:
    kpi_df = pd.DataFrame(kpis)
    fig_kpi = go.Figure()
    if not kpi_df.empty:
        fig_kpi.add_trace(go.Bar(x=kpi_df["project_name"], y=kpi_df["spi"], name="SPI (Schedule)", marker_color="#38BDF8"))
        fig_kpi.add_trace(go.Bar(x=kpi_df["project_name"], y=kpi_df["cpi"], name="CPI (Cost)", marker_color="#A855F7"))
        fig_kpi.add_hline(y=1.0, line_dash="dash", line_color="#F59E0B", annotation_text="Target = 1.0")
    fig_kpi.update_layout(barmode="group")
    fig_kpi.update_yaxes(range=[0, 1.18])
    st.plotly_chart(_dark_layout(fig_kpi, "2. SPI & CPI Health Tracker", "Index"))

# --- Row 2: Chart 3 (Billed vs Verified) & Chart 4 (Audit Exposure) ---
col3, col4 = st.columns(2)

with col3:
    bv_df = pd.DataFrame(dash["billed_vs_verified"])
    if selected_project and not bv_df.empty:
        bv_df = bv_df[bv_df["project_id"] == selected_project]
    fig_bv = go.Figure()
    if not bv_df.empty:
        fig_bv.add_trace(go.Bar(x=bv_df["invoice_id"], y=bv_df["claimed_pct"], name="Contractor Claimed %", marker_color="#F97316"))
        fig_bv.add_trace(go.Bar(x=bv_df["invoice_id"], y=bv_df["actual_pct"], name="SQL Verified Site %", marker_color="#10B981"))
    fig_bv.update_layout(barmode="group")
    fig_bv.update_yaxes(range=[0, 115])
    st.plotly_chart(_dark_layout(fig_bv, "3. Billed vs. Verified Site Progress", "Completion (%)"))

with col4:
    exp_df = pd.DataFrame(dash["audit_exposure"])
    fig_exp = go.Figure()
    color_map = {"ESCALATE": "#EF4444", "HOLD": "#F59E0B", "APPROVE": "#10B981", "INFO": "#38BDF8"}
    if not exp_df.empty:
        max_m = max(float(exp_df["total_aed_at_risk"].max()) / 1e6, 1.0)
        for _, row in exp_df.iterrows():
            v = row["verdict"]
            val_m = float(row["total_aed_at_risk"]) / 1e6
            fig_exp.add_trace(
                go.Bar(
                    x=[v],
                    y=[val_m],
                    name=f"{v} ({int(row['count'])})",
                    marker_color=color_map.get(v, "#9CA3AF"),
                    text=[f"AED {val_m:.2f}M ({int(row['count'])})"],
                    textposition="outside",
                )
            )
        fig_exp.update_yaxes(range=[0, max_m * 1.25])
    else:
        fig_exp.add_annotation(
            text="Run an invoice audit below to populate live exposure",
            showarrow=False,
            font=dict(color="#9CA3AF", size=13),
        )
    st.plotly_chart(_dark_layout(fig_exp, "4. Audit Exposure Breakdown by Verdict", "AED at Risk (Millions)"))

st.divider()

# --- Interactive Workspace ---
tab_audit, tab_qa, tab_logs = st.tabs(["Invoice Audit Runner", "Contract & KPI Q&A", "Recent Audit Log"])

with tab_audit:
    inv_map = {f"{i['invoice_id']} | {i['contractor']} | AED {i['claimed_amount_aed']:,.0f}": i["invoice_id"] for i in invoices}
    choice = st.selectbox("Select Contractor Invoice", list(inv_map.keys()))
    chosen_id = inv_map[choice]
    custom_note = st.text_input(
        "Audit Prompt",
        value=f"Audit invoice {chosen_id} for overbilling, duplicate billing, QA sign-off, variation approval, and EoT time bars.",
    )

    if st.button("Run Multi-Agent Audit"):
        with st.spinner("Running Supervisor -> Controls SQL -> Hybrid RAG -> Auditor -> Verifier..."):
            res = post_audit(custom_note, chosen_id)
        fetch_json.clear()
        v = res["verdict"]

        st.markdown(
            f"<span class='badge badge-{v['verdict']}'>{v['verdict']}</span> "
            f"&nbsp;&nbsp; Risk: **{v['risk_level']}** &nbsp;|&nbsp; "
            f"AED at Risk: **AED {v['aed_at_risk']:,.0f}**",
            unsafe_allow_html=True,
        )
        st.write(v["summary"])

        if v["flags"]:
            st.subheader("Detected Audit Flags")
            st.dataframe(pd.DataFrame(v["flags"]), hide_index=True)
        else:
            st.success("Zero policy or controls violations detected.")

        if v["citations"]:
            st.subheader("Grounded Contract Citations")
            for cit in v["citations"]:
                with st.expander(f"{cit['clause_id']} — {cit['doc_name']} (Page {cit['page_num']}, score {cit['score']})"):
                    st.write(cit["excerpt"])

        with st.expander("LangGraph Execution Trace"):
            for step in res["trace"]:
                st.code(step, language="text")

with tab_qa:
    q = st.text_input(
        "Ask a contract or project controls question",
        placeholder="e.g., What is the liquidated damages cap under FIDIC Clause 8.7?",
    )
    if st.button("Ask BuildControl AI") and q.strip():
        with st.spinner("Routing query..."):
            res = post_audit(q.strip(), None)
        v = res["verdict"]
        st.write(v["summary"])
        for cit in v["citations"]:
            with st.expander(f"{cit['clause_id']} — {cit['doc_name']} (Page {cit['page_num']})"):
                st.write(cit["excerpt"])
        with st.expander("LangGraph Execution Trace"):
            for step in res["trace"]:
                st.code(step, language="text")

with tab_logs:
    traces = dash["recent_traces"]
    if traces:
        st.dataframe(pd.DataFrame(traces), hide_index=True)
    else:
        st.info("No audit traces logged yet.")