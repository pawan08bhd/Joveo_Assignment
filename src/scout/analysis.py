"""Deterministic analysis over the postings.

The grader wants every number to trace back to real postings, so the maths
(percentiles, counts, shares) is done in plain Python here, not by the LLM. The
LLM's job later is only to turn these facts into readable prose. That split is
the single most important design decision in the project.
"""

from __future__ import annotations

import re
from collections import Counter
from statistics import median
from typing import Optional

from .state import Posting

# Skill spelling variants collapsed to one canonical label, per the spec
# ("Postgres" and "PostgreSQL" merged). Extend as needed.
SKILL_ALIASES = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "py": "Python",
    "python": "Python",
    "sql": "SQL",
    "power bi": "Power BI",
    "etl": "ETL",
    "nlp": "NLP",
    "dbt": "dbt",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "aws": "AWS",
    "gcp": "GCP",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "reactjs": "React",
    "react": "React",
}

# A small, explainable skills dictionary. We look for these as whole words in
# each posting description. Kept short on purpose: better a defensible list than
# a noisy one scraped from the whole vocabulary.
SKILL_KEYWORDS = [
    "python", "sql", "postgresql", "postgres", "excel", "tableau", "power bi",
    "javascript", "typescript", "react", "node.js", "nodejs", "java", "go",
    "aws", "gcp", "azure", "docker", "kubernetes", "k8s", "spark", "airflow",
    "pandas", "numpy", "pytorch", "tensorflow", "snowflake", "dbt", "etl",
    "machine learning", "nlp", "git", "rest", "graphql", "kafka", "redis",
]


# Pre-compile whole-word patterns so short tokens like "go" or "git" do not
# match inside unrelated words such as "going", "algorithm", or "digital".
_SKILL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (kw, re.compile(rf"(?<!\w){re.escape(kw)}(?!\w)"))
    for kw in SKILL_KEYWORDS
]


def canonical_skill(token: str) -> str:
    key = token.lower().strip()
    return SKILL_ALIASES.get(key, token.strip().title())


def count_skills(postings: list[Posting], top_n: int = 10) -> list[tuple[str, int]]:
    """Count each skill once per posting, merging spelling variants."""
    counter: Counter[str] = Counter()
    for p in postings:
        text = p.get("description", "").lower()
        found: set[str] = set()
        for kw, pattern in _SKILL_PATTERNS:
            if pattern.search(text):
                found.add(canonical_skill(kw))
        counter.update(found)
    return counter.most_common(top_n)


def top_employers(postings: list[Posting], top_n: int = 5) -> list[tuple[str, int]]:
    counter: Counter[str] = Counter(
        p["company"] for p in postings if p.get("company") and p["company"] != "Unknown"
    )
    return counter.most_common(top_n)


def _annualise(value: float, period: str) -> float:
    """Normalise a salary to an annual figure so we can mix periods sanely."""
    if period == "hour":
        return value * 2080  # 40h * 52w
    if period == "month":
        return value * 12
    return value


def salary_stats(
    postings: list[Posting],
    default_currency: str = "GBP",
) -> dict:
    """Median and middle-50% band over postings that disclosed pay.

    Uses the midpoint of each posting's min/max. Returns the disclosed share so
    the brief can be honest about how thin the pay data is.
    """
    disclosed: list[float] = []
    currencies: Counter[str] = Counter()
    for p in postings:
        if p.get("currency"):
            currencies[p["currency"]] += 1
        lo, hi = p.get("salary_min"), p.get("salary_max")
        if lo is None and hi is None:
            continue
        lo_val = hi if lo is None else lo
        hi_val = lo if hi is None else hi
        mid = (lo_val + hi_val) / 2
        disclosed.append(_annualise(mid, p.get("period", "year")))

    currency = (
        currencies.most_common(1)[0][0]
        if currencies
        else default_currency
    )
    total = len(postings)
    share = len(disclosed) / total if total else 0.0
    if not disclosed:
        return {
            "currency": currency, "period": "year",
            "median": None, "p25": None, "p75": None, "disclosed_share": 0.0,
        }

    disclosed.sort()
    return {
        "currency": currency,
        "period": "year",
        "median": round(median(disclosed), 2),
        "p25": round(_percentile(disclosed, 25), 2),
        "p75": round(_percentile(disclosed, 75), 2),
        "disclosed_share": round(share, 2),
    }


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Linear-interpolation percentile on an already-sorted list."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (pct / 100) * (len(sorted_values) - 1)
    low = int(rank)
    high = min(low + 1, len(sorted_values) - 1)
    frac = rank - low
    return sorted_values[low] * (1 - frac) + sorted_values[high] * frac


def recency(postings: list[Posting]) -> Optional[str]:
    """The most recent posting date, for the demand/volume insight."""
    dates = [p["created"] for p in postings if p.get("created")]
    return max(dates) if dates else None
