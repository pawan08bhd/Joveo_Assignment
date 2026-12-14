# Talent Market Scout Agent — Write-up

## Architecture

The agent is an explicit LangGraph `StateGraph` over one typed state object
(`ScoutState`, a `TypedDict`). I chose a typed state because it lets me say
exactly which node owns which field: `intake` writes `request` and
`clarification`, `clarify` writes `user_answers`, `plan`/`fetch` write `plan`
and `postings`, and `analyse` writes `brief`. Nothing is a loose dict I have to
guess about.

The graph has a linear spine (`intake → plan → fetch → analyse`) with two
decisions expressed as conditional edges:

- **Clear request?** `route_after_intake` sends ambiguous requests to `clarify`
  and clear ones straight to `plan`.
- **Enough postings?** `route_after_fetch` sends thin results to `broaden`
  (which bumps a retry counter and loops back to `fetch`), at most twice, then
  on to `analyse`.

I kept the nodes linear and pure where possible and pushed the branching into
small router functions, so each node is easy to test and explain on its own.

The single most important decision is the **split between maths and prose**. All
numbers — percentiles, skill counts, employer tallies, disclosed-pay share — are
computed in plain Python (`analysis.py`). The LLM plans searches, decides the
`fetch_job_postings` tool calls (`bind_tools` in `fetch`), and turns computed
facts into readable text with confidence tags (`High` ≥ 15 postings or ≥ 50%
pay disclosure across ≥ 10 postings; `Medium` 5–14 or 20–49%; `Low` < 5 or
< 20%). That keeps every number traceable to real postings.

## Human-in-the-loop

The pause is in the `clarify` node. It calls LangGraph's `interrupt()` with the
questions, which suspends the run and surfaces them to the caller. A
`MemorySaver` checkpointer persists the state against a `thread_id`, so when the
caller resumes with `Command(resume=answers)` on the same thread, execution
continues *inside the same node* — the answers are folded back into the
`HiringRequest` and the graph flows on to `plan`. The CLI loops on
`__interrupt__` so one run can pause, collect answers, and finish seamlessly.

## Failure modes (honest)

- **Skills are regex-matched** (whole-word boundaries) against a fixed dictionary,
  so skills outside the list are missed. I traded recall for precision and defensibility.
- **Location → country mapping is a lookup.** Unknown locations fall back to the
  UK index; the agent records this in run notes instead of pretending.
- **Salary quality depends on Adzuna.** Pay is often undisclosed; I surface the
  disclosed share and lower confidence rather than guess a band from thin data.
- **The LLM can still mis-tag confidence** on borderline cases. The retry
  wrapper handles malformed output, but it does not make a judgment call right.
- **Memory is in-process**, so it resets when the process exits. The graph injects
  LangGraph's `Store` into `intake` and `analyse`; swapping to a persistent
  backend requires no node changes.

## What's next

A note on the >200-posting case: today I sidestep the context window because the
LLM never sees raw postings — it only receives already-aggregated facts (counts,
percentiles, top-N lists), which stay small no matter how many postings there
are. That works, but it means the model can't reason over individual postings.

With more time I would: add a second pause so the user can approve or edit the
search plan before fetching; add true batched LLM analysis over raw postings
with LangGraph's `Send` API, for cases where per-posting reasoning helps; swap
`InMemoryStore` for a persistent store; and broaden skill extraction to a hybrid
of the dictionary plus LLM extraction, with the dictionary as a canonicaliser.
