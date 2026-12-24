from langgraph.graph import END, START, StateGraph

from app.graph.nodes import (
    auditor_node,
    contract_agent_node,
    controls_agent_node,
    supervisor_node,
    verifier_node,
)
from app.graph.state import AgentState


def _route_after_supervisor(state: AgentState) -> str:
    if state["route"] == "contract_agent":
        return "contract_agent"
    return "controls_agent"  # Runs first for both "controls_agent" and "both"


def _route_after_controls(state: AgentState) -> str:
    if state["route"] == "both":
        return "contract_agent"
    return "auditor"


def _route_after_verifier(state: AgentState) -> str:
    # Stop if grounded OR we already spent our 1 allowed retry
    if state.get("is_grounded", True) or state.get("retry_count", 0) > 1:
        return END
    return "contract_agent"


def build_workflow():
    graph = StateGraph(AgentState)

    graph.add_node("supervisor", supervisor_node)
    graph.add_node("controls_agent", controls_agent_node)
    graph.add_node("contract_agent", contract_agent_node)
    graph.add_node("auditor", auditor_node)
    graph.add_node("verifier", verifier_node)

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        _route_after_supervisor,
        {"contract_agent": "contract_agent", "controls_agent": "controls_agent"},
    )
    graph.add_conditional_edges(
        "controls_agent",
        _route_after_controls,
        {"contract_agent": "contract_agent", "auditor": "auditor"},
    )
    graph.add_edge("contract_agent", "auditor")
    graph.add_edge("auditor", "verifier")
    graph.add_conditional_edges(
        "verifier",
        _route_after_verifier,
        {"contract_agent": "contract_agent", END: END},
    )

    return graph.compile()


audit_graph = build_workflow()


def run_audit_workflow(query: str, invoice_id: str | None = None) -> dict:
    """Executes the compiled graph with a hard recursion limit."""
    initial_state: AgentState = {
        "query": query,
        "invoice_id": invoice_id,
        "route": "",
        "contract_citations": [],
        "controls_data": {},
        "draft_verdict": None,
        "is_grounded": False,
        "missing_info": "",
        "retry_count": 0,
        "trace": [],
    }
    return audit_graph.invoke(initial_state, config={"recursion_limit": 12})