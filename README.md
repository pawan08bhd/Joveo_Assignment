# Talent Market Scout Agent

A human-in-the-loop AI agent, built with **LangGraph** and **LangChain**, that
turns a hiring request into an evidence-backed talent market brief: how many
jobs are open, what they pay, which skills employers want, and how hard the role
will be to hire.

It takes a request like `"Data Analyst, Bangalore"`, pauses to ask clarifying
questions when the request is ambiguous, fetches **real job postings** from the
Adzuna jobs API via a tool call, analyses them, and produces a structured brief
as both JSON and readable Markdown.

---

## What it does

1. **Intake** — normalises the request into a typed `HiringRequest`.
2. **Clarify (human-in-the-loop)** — if the request is ambiguous (e.g.
   "Engineer, Texas"), it pauses with 1–3 questions and resumes on the same
   thread once you answer.
3. **Plan & fetch** — drafts a small search plan, then calls the jobs API tool.
   If there are too few postings, it broadens the search and retries (at most
   twice), then continues with what it has.
4. **Analyse** — computes demand, compensation (median + middle 50%), top
   skills (variants merged), and top employers — in plain Python, so every
   number traces back to real postings.
5. **Write the brief** — an LLM turns those facts into a summary, confidence-
   tagged insights, recommendations, and a single hiring outlook.

## Architecture at a glance

```
START → intake → [clear?] ─no→ clarify ─┐
                   │yes                  │ (resume with answers)
                   ▼                     ▼
                  plan ───────────────→ fetch → [enough?] ─too few→ broaden ─┐
                                                   │yes/retries used up       │
                                                   ▼                          │
                                                 analyse → END   ◄────────────┘
```

- **State** is a typed `TypedDict` (`src/scout/state.py`).
- **Two routing decisions** are conditional edges: clarify-or-skip, and
  enough-postings-or-broaden (`src/scout/graph.py`).
- **The pause** uses LangGraph's `interrupt()` and resumes with
  `Command(resume=...)`, backed by a `MemorySaver` checkpointer.
- **The jobs API** is a LangChain `@tool` bound to the model
  (`src/scout/jobs_tool.py`).
- **The brief** is produced through Pydantic models, not parsed from free text
  (`src/scout/models.py`).
- **Long-term memory** (stretch): a LangGraph `Store` remembers preferences such
  as currency across runs (`src/scout/memory.py`).

## Setup

```bash
# 1. Install
pip install -r requirements.txt

# 2. Add your keys
cp .env.example .env
#   then edit .env:
#     GOOGLE_API_KEY   — free at https://aistudio.google.com/app/apikey
#     ADZUNA_APP_ID    — free at https://developer.adzuna.com/
#     ADZUNA_APP_KEY
```

## Run it

```bash
# A clear request — goes straight through
PYTHONPATH=src python -m scout.cli "Data Analyst, Bangalore"

# An ambiguous request — pauses and asks you to clarify
PYTHONPATH=src python -m scout.cli "Engineer, Texas" --user pawan

# Save the brief to disk (JSON + Markdown)
PYTHONPATH=src python -m scout.cli "Data Analyst, Bangalore" --out samples/clear_request

# Or launch the minimal web UI (handles pause/resume in browser)
python app.py
```

On Windows PowerShell, set the path like this instead:

```powershell
$env:PYTHONPATH="src"; python -m scout.cli "Data Analyst, Bangalore"
```

## Generate the two sample runs

```bash
python make_samples.py
```

This writes `samples/clear_request.{json,md}` and
`samples/ambiguous_request.{json,md}`. The ambiguous run prompts you for answers
in the terminal.

## Confidence thresholds

Every insight carries a confidence tag backed by `postings_behind`:
- **High**: `>= 15` supporting postings (or `>= 50%` pay disclosure across `>= 10` postings)
- **Medium**: `5–14` supporting postings (or `20%–49%` pay disclosure)
- **Low**: `< 5` supporting postings (or `< 20%` pay disclosure)

## Tests

```bash
pytest -q
```

The tests cover the deterministic analysis (percentiles, salary stats with
mixed/missing pay, dedup, skill-variant merging). They need no API key.

## Known limitations

- **Skills come from a fixed keyword dictionary**, not open extraction. This is
  deliberate — a defensible short list beats a noisy scraped one — but it will
  miss skills outside the list. See `SKILL_KEYWORDS` in `analysis.py`.
- **Adzuna indexes by country.** Location text is mapped to a country code; an
  unrecognised location falls back to the UK index, and that is noted in the
  run notes rather than hidden.
- **Salary is the min/max midpoint**, annualised. Adzuna rarely exposes period,
  so hourly-vs-annual edge cases are handled defensively but not perfectly.
- **Memory is in-process** (`InMemoryStore`). It demonstrates the Store
  interface; a persistent backend would be a drop-in swap.

## Project layout

```
app.py           web UI launcher
src/scout/
  config.py      env + settings
  state.py       typed graph state
  models.py      Pydantic output models (the brief)
  jobs_tool.py   Adzuna jobs API as a @tool (retry, normalise, dedupe)
  analysis.py    deterministic maths (percentiles, skills, employers)
  llm.py         Gemini wiring + structured-output retry
  memory.py      long-term Store (stretch goal)
  nodes.py       graph nodes + the two routers
  graph.py       StateGraph assembly
  render.py      brief → Markdown
  cli.py         runner with the pause/resume loop
  web.py         minimal stdlib web UI (pause/resume)
tests/           analysis + routing tests
samples/         two sample runs (generated)
```
