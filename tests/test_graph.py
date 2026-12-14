"""Checks on graph routing, broadening logic, and graph compilation.

No API key needed. Run with:  pytest -q
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scout.graph import build_graph  # noqa: E402
from scout.models import Clarification, HiringRequest, SearchPlan  # noqa: E402
from scout.nodes import (  # noqa: E402
    MAX_RETRIES,
    MIN_POSTINGS,
    broaden,
    route_after_fetch,
    route_after_intake,
)


def test_route_after_intake_branches_on_clarity():
    ambiguous = {
        "clarification": Clarification(
            is_clear=False,
            questions=["Which engineering discipline?"],
        )
    }
    clear = {"clarification": Clarification(is_clear=True, questions=[])}
    assert route_after_intake(ambiguous) == "clarify"
    assert route_after_intake(clear) == "plan"


def test_route_after_fetch_respects_min_and_max_retries():
    few = [{"id": str(i)} for i in range(MIN_POSTINGS - 1)]
    enough = [{"id": str(i)} for i in range(MIN_POSTINGS)]

    assert route_after_fetch({"postings": few, "retries": 0}) == "broaden"
    assert route_after_fetch({"postings": few, "retries": MAX_RETRIES}) == "analyse"
    assert route_after_fetch({"postings": enough, "retries": 0}) == "analyse"


def test_broaden_steps_differ_across_retries():
    req = HiringRequest(role="Data Analyst", location="Austin, Texas")
    plan = SearchPlan(
        title_variants=["Senior Data Analyst"],
        location="Austin, Texas",
        max_days_old=30,
        target_count=50,
    )

    step1 = broaden({"request": req, "plan": plan, "retries": 0, "notes": []})
    assert step1["retries"] == 1
    assert step1["plan"].max_days_old == 90
    assert "Data Analyst" in step1["plan"].title_variants
    assert step1["plan"].location == "Austin, Texas"

    step2 = broaden({
        "request": req,
        "plan": step1["plan"],
        "retries": step1["retries"],
        "notes": step1["notes"],
    })
    assert step2["retries"] == 2
    assert step2["plan"].location == "Texas"
    assert step2["plan"].title_variants == ["Data Analyst"]


def test_graph_compiles_with_checkpointer_and_store():
    graph = build_graph()
    assert graph.checkpointer is not None
    assert graph.store is not None

