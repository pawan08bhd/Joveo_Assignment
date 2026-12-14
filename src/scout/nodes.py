"""The graph nodes.

Each function takes the state and returns a partial update. The two routing
decisions (clarify-or-skip, enough-postings-or-fetch-again) live in small
router functions at the bottom; the nodes themselves stay linear and testable.
"""

from __future__ import annotations

from langgraph.store.base import BaseStore
from langgraph.types import interrupt

from .analysis import (
    count_skills,
    recency,
    salary_stats,
    top_employers,
)
from .llm import build_llm, structured_call
from .memory import load_preferences, save_preferences
from .models import (
    Clarification,
    Compensation,
    HiringRequest,
    Insight,
    MarketBrief,
    Recommendations,
    SearchPlan,
)
from .state import ScoutState

# How few postings counts as "too few" before we broaden the search.
MIN_POSTINGS = 8
MAX_RETRIES = 2

# Explicit, defensible evidence thresholds for Confidence tags on insights.
HIGH_CONFIDENCE_MIN = 15
MEDIUM_CONFIDENCE_MIN = 5


# --- Step 1: intake -------------------------------------------------------


def intake(state: ScoutState, store: BaseStore | None = None) -> dict:
    """Normalise the raw request into a typed HiringRequest, and decide in the
    same call whether it is clear enough to proceed."""
    llm = build_llm()
    system = (
        "You intake a hiring request for a talent-market analysis. "
        "Extract role, location, and any optional details (seniority, remote, "
        "currency). Then judge whether the request is clear enough to search "
        "without guessing. It is ambiguous if the role could mean several very "
        "different jobs (e.g. 'Engineer' = software/civil/mechanical) or the "
        "location is unclear (e.g. a whole state vs one city). If ambiguous, "
        "write 1-3 short, specific questions."
    )

    request = structured_call(llm, HiringRequest, system, state["raw_request"])
    clarification = structured_call(
        llm, Clarification, system,
        f"Request: {state['raw_request']}\nExtracted: {request.model_dump()}",
    )

    notes = list(state.get("notes", []))
    prefs = load_preferences(store, state.get("user_id", ""))
    if not request.currency and prefs.get("currency"):
        request.currency = prefs["currency"]
        notes.append(f"Applied saved currency preference: {request.currency}.")

    notes.append(f"Intake: role='{request.role}', location='{request.location}'.")
    return {"request": request, "clarification": clarification, "notes": notes}


# --- Step 2: clarify (human-in-the-loop) ----------------------------------


def clarify(state: ScoutState) -> dict:
    """Pause and ask the user. interrupt() stops the graph here; the run resumes
    from this same node once a value is provided via Command(resume=...)."""
    clarification = state["clarification"]
    questions = clarification.questions if clarification else []

    # interrupt surfaces the questions to the caller and suspends the run.
    # On resume, it returns whatever the caller passed as the resume value.
    answers = interrupt({"questions": questions})
    answers_text = str(answers or "").strip()

    # Fold the answers back into the request so the rest of the graph sees them.
    llm = build_llm()
    system = (
        "Update the hiring request using the user's answers to the clarifying "
        "questions. Keep fields that were already known; fill in the rest. "
        "If an answer is vague or blank, choose a sensible default assumption "
        "rather than leaving role or location unusable."
    )
    user = (
        f"Original request: {state['raw_request']}\n"
        f"Current fields: {state['request'].model_dump()}\n"
        f"Questions asked: {questions}\n"
        f"User answers: {answers_text or '(no answer provided)'}"
    )
    updated = structured_call(llm, HiringRequest, system, user)

    notes = list(state.get("notes", []))
    if not answers_text:
        notes.append(
            f"Clarify: asked {questions}; user gave no detail — using best-fit assumptions."
        )
    else:
        notes.append(f"Clarify: asked {questions}; user answered: {answers_text!r}.")
    return {"request": updated, "user_answers": answers_text, "notes": notes}


# --- Step 3: plan + fetch -------------------------------------------------


def plan_search(state: ScoutState) -> dict:
    """Draft a small search plan: title variants, location, date range, target."""
    llm = build_llm()
    req = state["request"]
    system = (
        "Draft a job-search plan. Produce 2-5 realistic title variants for the "
        "role (include common synonyms and seniority spellings), keep the given "
        "location, and set a sensible date range and target count (aim ~50)."
    )
    plan = structured_call(llm, SearchPlan, system, req.model_dump_json())

    notes = list(state.get("notes", []))
    notes.append(f"Plan: titles={plan.title_variants}, target={plan.target_count}.")
    return {"plan": plan, "notes": notes}


def fetch(state: ScoutState) -> dict:
    """Bind the jobs API tool to the model so the model decides the tool calls
    (queries, location, max_results, max_days_old), then execute and dedupe.

    If the model emits no tool calls, fall back cleanly to the plan's queries so
    the graph never stalls.
    """
    from .jobs_tool import fetch_job_postings  # local import: tool needs config

    plan = state["plan"]
    req = state["request"]
    retries = state.get("retries", 0)

    llm_with_tools = build_llm(temperature=0.0).bind_tools([fetch_job_postings])
    system = (
        "You gather job postings for a talent-market brief using the "
        "fetch_job_postings tool. Based on the search plan, invoke "
        "fetch_job_postings 1 to 4 times covering the title variants and "
        "location. Split target_count sensibly across calls (at least 10 per "
        "call) and respect max_days_old."
    )
    user = (
        f"Role: {req.role}\n"
        f"Location: {plan.location}\n"
        f"Title variants: {plan.title_variants}\n"
        f"Max days old: {plan.max_days_old}\n"
        f"Target count: {plan.target_count}\n"
        f"Broaden retry attempt: {retries}"
    )

    merged: dict[str, dict] = {p["id"]: p for p in state.get("postings", [])}
    notes = list(state.get("notes", []))
    called_queries: list[str] = []

    try:
        ai_msg = llm_with_tools.invoke([("system", system), ("human", user)])
        tool_calls = [
            tc for tc in (getattr(ai_msg, "tool_calls", None) or [])
            if tc.get("name") == "fetch_job_postings"
        ]
    except Exception as err:
        tool_calls = []
        notes.append(f"Fetch tool-planning fallback ({type(err).__name__}); using plan directly.")

    if tool_calls:
        for tc in tool_calls:
            args = tc.get("args", {})
            called_queries.append(str(args.get("query", "")))
            results = fetch_job_postings.invoke(args)
            for p in results:
                merged[p["id"]] = p
    else:
        per_query = max(plan.target_count // max(len(plan.title_variants), 1), 10)
        for q in plan.title_variants:
            called_queries.append(q)
            results = fetch_job_postings.invoke({
                "query": q,
                "location": plan.location,
                "max_results": per_query,
                "max_days_old": plan.max_days_old,
            })
            for p in results:
                merged[p["id"]] = p

    postings = list(merged.values())
    label = "Fetch" if retries == 0 else f"Broaden #{retries}"
    notes.append(
        f"{label}: ran {len(called_queries)} tool call(s) {called_queries}; "
        f"{len(postings)} unique postings after merge."
    )
    if not postings and retries >= MAX_RETRIES:
        notes.append("No postings found after broadening; brief is directional only.")
    return {"postings": postings, "notes": notes}


# --- Step 4 + 5: analyse and write the brief ------------------------------


def analyse_and_write(state: ScoutState, store: BaseStore | None = None) -> dict:
    """Compute the facts deterministically, then ask the LLM to turn them into a
    readable brief. Numbers come from Python; prose comes from the model."""
    postings = state.get("postings", [])
    req = state["request"]

    skills = count_skills(postings)
    employers = top_employers(postings)
    pay = salary_stats(postings, default_currency=req.currency or "GBP")
    latest = recency(postings)

    facts = {
        "role": req.role,
        "location": req.location,
        "postings_analysed": len(postings),
        "most_recent_posting": latest,
        "top_skills": [s for s, _ in skills],
        "skill_counts": dict(skills),
        "top_employers": [e for e, _ in employers],
        "employer_counts": dict(employers),
        "compensation": pay,
    }

    llm = build_llm(temperature=0.3)
    system = (
        "You are a talent-market analyst writing a brief a customer-success "
        "manager can hand to a client. Use ONLY the facts provided; never invent "
        "numbers. Every insight must cite how many postings support it via "
        "'postings_behind'. Apply these confidence thresholds strictly: "
        f"High = postings_behind >= {HIGH_CONFIDENCE_MIN} (or disclosed pay "
        "share >= 0.50 across >= 10 postings); "
        f"Medium = {MEDIUM_CONFIDENCE_MIN}-{HIGH_CONFIDENCE_MIN - 1} postings "
        "(or disclosed pay share 0.20-0.49); "
        f"Low = < {MEDIUM_CONFIDENCE_MIN} postings (or disclosed pay share < 0.20). "
        "Pick exactly one outlook (Favourable / Competitive / Hard to fill) with a "
        "one-line reason. If postings are few or pay is mostly undisclosed, say so "
        "plainly and lower confidence. Keep the summary to 2-3 sentences."
    )
    brief = structured_call(
        llm, MarketBrief, system,
        f"Facts (all derived from real postings):\n{facts}",
    )

    # Trust our own maths over the model for the hard numbers.
    brief.postings_analysed = len(postings)
    brief.compensation = Compensation(**pay)
    brief.top_skills = facts["top_skills"][:8]
    brief.top_employers = facts["top_employers"]
    brief.run_notes = list(state.get("notes", [])) + brief.run_notes

    user_id = state.get("user_id", "")
    if user_id and (req.currency or pay.get("currency")):
        save_preferences(store, user_id, {"currency": req.currency or pay["currency"]})

    return {"brief": brief}


# --- Routers (the two decisions the graph makes) --------------------------


def route_after_intake(state: ScoutState) -> str:
    """Decision 1: is the request clear? If not, pause to clarify."""
    clarification = state.get("clarification")
    if clarification and not clarification.is_clear and clarification.questions:
        return "clarify"
    return "plan"


def route_after_fetch(state: ScoutState) -> str:
    """Decision 2: enough postings? If too few and retries remain, broaden."""
    postings = state.get("postings", [])
    retries = state.get("retries", 0)
    if len(postings) < MIN_POSTINGS and retries < MAX_RETRIES:
        return "broaden"
    return "analyse"


def broaden(state: ScoutState) -> dict:
    """Bump the retry counter and actually widen the search plan so each retry
    casts a broader net instead of repeating the same API queries."""
    retries = state.get("retries", 0) + 1
    plan = state["plan"]
    req = state["request"]

    variants = list(plan.title_variants)
    location = plan.location
    max_days = plan.max_days_old

    if retries == 1:
        max_days = min(max(plan.max_days_old * 3, 60), 90)
        if req.role not in variants:
            variants.append(req.role)
    else:
        max_days = 90
        if "," in location:
            location = location.split(",")[-1].strip()
        variants = [req.role]

    new_plan = SearchPlan(
        title_variants=variants,
        location=location,
        max_days_old=max_days,
        target_count=plan.target_count,
    )
    notes = list(state.get("notes", []))
    notes.append(
        f"Broaden #{retries}: location='{location}', max_days_old={max_days}, "
        f"titles={variants}."
    )
    return {"retries": retries, "plan": new_plan, "notes": notes}
