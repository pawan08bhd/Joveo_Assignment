"""The jobs API exposed as a LangChain tool bound to the model.

We use Adzuna (free developer key). The tool does three jobs:
  1. call the API with retry/backoff so transient errors do not crash the run,
  2. normalise each posting into our Posting shape,
  3. deduplicate by (title, company, location).

The model decides *when* and *with what arguments* to call this; the tool owns
the messy HTTP details.
"""

from __future__ import annotations

import time
from typing import Optional

import requests
from langchain_core.tools import tool

from .config import load_settings
from .state import Posting

ADZUNA_BASE = "https://api.adzuna.com/v1/api/jobs"
REQUEST_TIMEOUT = 20  # seconds
MAX_HTTP_RETRIES = 3

# Adzuna needs a country code in the path. Map common location hints to it.
# Unknown locations fall back to "gb" (Adzuna's largest index) and we note it.
COUNTRY_HINTS = {
    "india": "in", "bangalore": "in", "bengaluru": "in", "mumbai": "in",
    "delhi": "in", "hyderabad": "in", "pune": "in", "chennai": "in",
    "usa": "us", "united states": "us", "texas": "us", "new york": "us",
    "california": "us", "austin": "us", "san francisco": "us",
    "uk": "gb", "london": "gb", "united kingdom": "gb", "manchester": "gb",
    "canada": "ca", "toronto": "ca", "australia": "au", "sydney": "au",
    "germany": "de", "berlin": "de", "france": "fr", "paris": "fr",
    "singapore": "sg", "netherlands": "nl", "amsterdam": "nl",
}


def country_for(location: str) -> str:
    """Pick an Adzuna country code from the location text. Defaults to 'gb'."""
    loc = location.lower()
    for hint, code in COUNTRY_HINTS.items():
        if hint in loc:
            return code
    return "gb"


def _get_with_retry(url: str, params: dict) -> Optional[dict]:
    """GET with simple exponential backoff. Returns None if all retries fail,
    so the caller can continue with whatever it already has."""
    delay = 1.0
    for attempt in range(1, MAX_HTTP_RETRIES + 1):
        try:
            resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
            if resp.status_code == 429:  # rate limited
                time.sleep(delay)
                delay *= 2
                continue
            resp.raise_for_status()
            return resp.json()
        except (requests.Timeout, requests.ConnectionError):
            time.sleep(delay)
            delay *= 2
        except requests.HTTPError:
            return None  # 4xx other than 429: do not retry
    return None


def _normalise(raw: dict, country: str) -> Posting:
    """Turn one Adzuna result into our Posting shape. Adzuna salaries are annual
    in the country's currency, so we tag them as such."""
    currency_by_country = {
        "in": "INR", "us": "USD", "gb": "GBP", "ca": "CAD",
        "au": "AUD", "de": "EUR", "fr": "EUR", "sg": "SGD", "nl": "EUR",
    }
    return Posting(
        id=str(raw.get("id", "")),
        title=(raw.get("title") or "").strip(),
        company=((raw.get("company") or {}).get("display_name") or "Unknown").strip(),
        location=((raw.get("location") or {}).get("display_name") or "").strip(),
        description=(raw.get("description") or "").strip(),
        salary_min=raw.get("salary_min"),
        salary_max=raw.get("salary_max"),
        currency=currency_by_country.get(country, "GBP"),
        period="year",
        created=(raw.get("created") or "")[:10],
        url=raw.get("redirect_url") or "",
    )


def _dedupe(postings: list[Posting]) -> list[Posting]:
    """Drop duplicates by (title, company, location), case-insensitive."""
    seen: set[tuple] = set()
    out: list[Posting] = []
    for p in postings:
        key = (p["title"].lower(), p["company"].lower(), p["location"].lower())
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


@tool
def fetch_job_postings(
    query: str,
    location: str,
    max_results: int = 50,
    max_days_old: int = 30,
) -> list[dict]:
    """Fetch real job postings for a role and location.

    Args:
        query: the job title or keywords to search, e.g. "data analyst".
        location: city/region/country; used to pick the Adzuna country index.
        max_results: how many postings to return (capped at 100).
        max_days_old: only return postings newer than this many days.

    Returns a list of normalised postings (deduplicated). Returns an empty list
    if the API is unreachable, rather than raising.
    """
    settings = load_settings()
    if not settings.has_adzuna:
        # No key configured: fail soft so the graph can still be demoed with
        # a message in run notes instead of a crash.
        return []

    country = country_for(location)
    max_results = min(max_results, 100)
    per_page = min(max_results, 50)
    pages_needed = (max_results + per_page - 1) // per_page

    collected: list[Posting] = []
    for page in range(1, pages_needed + 1):
        url = f"{ADZUNA_BASE}/{country}/search/{page}"
        params = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_app_key,
            "what": query,
            "where": location,
            "results_per_page": per_page,
            "max_days_old": max_days_old,
            "content-type": "application/json",
        }
        data = _get_with_retry(url, params)
        if not data:
            break
        results = data.get("results", [])
        collected.extend(_normalise(r, country) for r in results)
        if len(results) < per_page:
            break  # no more pages

    return _dedupe(collected)[:max_results]
