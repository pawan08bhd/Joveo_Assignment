"""Graph assembly.

This is the explicit LangGraph StateGraph: nodes, the two conditional edges,
a checkpointer so a paused run resumes on the same thread, and a Store for
long-term memory. Read this file to understand the whole agent at a glance.
"""

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore

from . import nodes
from .memory import build_store
from .state import ScoutState


def build_graph(checkpointer=None, store: BaseStore | None = None):
    """Compile and return the agent graph.

    checkpointer: required for the human-in-the-loop pause/resume. Defaults to
        MemorySaver (fine for a single process; swap for a DB-backed one later).
    store: long-term memory across runs. Defaults to an in-memory store.
    """
    g = StateGraph(ScoutState)

    # Nodes
    g.add_node("intake", nodes.intake)
    g.add_node("clarify", nodes.clarify)
    g.add_node("plan", nodes.plan_search)
    g.add_node("fetch", nodes.fetch)
    g.add_node("broaden", nodes.broaden)
    g.add_node("analyse", nodes.analyse_and_write)

    # Linear spine
    g.add_edge(START, "intake")

    # Decision 1: clarify or skip
    g.add_conditional_edges(
        "intake",
        nodes.route_after_intake,
        {"clarify": "clarify", "plan": "plan"},
    )
    g.add_edge("clarify", "plan")  # after answers, always continue to plan
    g.add_edge("plan", "fetch")

    # Decision 2: enough postings, or broaden and fetch again
    g.add_conditional_edges(
        "fetch",
        nodes.route_after_fetch,
        {"broaden": "broaden", "analyse": "analyse"},
    )
    g.add_edge("broaden", "fetch")  # the retry loop
    g.add_edge("analyse", END)

    return g.compile(
        checkpointer=checkpointer or MemorySaver(),
        store=store or build_store(),
    )
