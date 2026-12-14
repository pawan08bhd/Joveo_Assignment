"""The typed graph state.

Every node reads and writes this one object. Keeping it a TypedDict (not a
free dict) is what lets me explain the graph field by field: each key has a
clear owner and a clear point in the flow where it gets filled.
"""

from __future__ import annotations

from typing import Annotated, Optional, TypedDict

from .models import (
    Clarification,
    HiringRequest,
    MarketBrief,
    SearchPlan,
)


class Posting(TypedDict, total=False):
    """One job posting after we normalise it from the jobs API."""

    id: str
    title: str
    company: str
    location: str
    description: str
    salary_min: Optional[float]
    salary_max: Optional[float]
    currency: str
    period: str  # "year" | "month" | "hour" | "unknown"
    created: str  # ISO date the posting appeared
    url: str


def keep_last(_old, new):
    """Reducer: later writes win. Used for scalar fields several nodes touch."""
    return new


class ScoutState(TypedDict, total=False):
    # --- intake ---
    raw_request: str  # what the user typed
    request: Optional[HiringRequest]  # normalised

    # --- clarify (human-in-the-loop) ---
    clarification: Optional[Clarification]
    user_answers: Annotated[Optional[str], keep_last]

    # --- plan + fetch ---
    plan: Optional[SearchPlan]
    postings: list[Posting]
    retries: int  # how many times we have broadened the search

    # --- analysis + output ---
    brief: Optional[MarketBrief]
    notes: list[str]  # run notes accumulated along the way

    # --- long-term memory (stretch goal) ---
    user_id: str  # which user's preferences to load/save
