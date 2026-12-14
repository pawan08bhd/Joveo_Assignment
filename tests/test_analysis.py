"""Checks on the deterministic analysis — the maths the brief depends on.

No API key needed. Run with:  pytest -q
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scout.analysis import (  # noqa: E402
    _percentile,
    canonical_skill,
    count_skills,
    salary_stats,
    top_employers,
)
from scout.jobs_tool import _dedupe, country_for  # noqa: E402


def _posting(**kw):
    base = {
        "id": kw.get("id", "x"), "title": "Data Analyst", "company": "Acme",
        "location": "Bangalore", "description": "", "salary_min": None,
        "salary_max": None, "currency": "INR", "period": "year",
        "created": "2026-12-01", "url": "",
    }
    base.update(kw)
    return base


def test_percentile_matches_known_values():
    data = [10, 20, 30, 40, 50]
    assert _percentile(data, 50) == 30
    assert _percentile(data, 25) == 20
    assert _percentile(data, 75) == 40


def test_percentile_handles_single_and_empty():
    assert _percentile([42], 90) == 42
    assert _percentile([], 50) == 0.0


def test_salary_stats_reports_disclosed_share():
    postings = [
        _posting(id="1", salary_min=1000000, salary_max=1200000),
        _posting(id="2", salary_min=800000, salary_max=1000000),
        _posting(id="3"),  # no pay disclosed
        _posting(id="4"),  # no pay disclosed
    ]
    stats = salary_stats(postings)
    assert stats["disclosed_share"] == 0.5  # 2 of 4
    assert stats["median"] is not None
    assert stats["currency"] == "INR"


def test_salary_stats_annualises_hourly():
    hourly = [_posting(id="h", salary_min=50, salary_max=50, period="hour")]
    stats = salary_stats(hourly)
    assert stats["median"] == 50 * 2080  # 40h * 52w


def test_salary_stats_empty_is_safe():
    stats = salary_stats([])
    assert stats["disclosed_share"] == 0.0
    assert stats["median"] is None


def test_skill_variants_merge():
    assert canonical_skill("postgres") == "PostgreSQL"
    assert canonical_skill("postgresql") == "PostgreSQL"
    assert canonical_skill("js") == "JavaScript"
    assert canonical_skill("sql") == "SQL"
    assert canonical_skill("power bi") == "Power BI"


def test_count_skills_counts_once_per_posting():
    postings = [
        _posting(id="1", description="python python python and sql, power bi"),
        _posting(id="2", description="python and react"),
    ]
    counts = dict(count_skills(postings))
    assert counts["Python"] == 2  # once per posting, not 4 times
    assert counts["SQL"] == 1
    assert counts["Power BI"] == 1


def test_count_skills_uses_word_boundaries():
    postings = [
        _posting(
            id="1",
            description="Going forward, digital marketing algorithms need javascript.",
        ),
    ]
    counts = dict(count_skills(postings))
    assert "Go" not in counts
    assert "Git" not in counts
    assert "Java" not in counts
    assert counts["JavaScript"] == 1


def test_salary_stats_uses_default_currency_when_undisclosed():
    stats = salary_stats([_posting(id="1", currency="INR")], default_currency="INR")
    assert stats["currency"] == "INR"
    assert stats["median"] is None


def test_dedupe_removes_same_title_company_location():
    postings = [
        _posting(id="1", title="Data Analyst", company="Acme", location="BLR"),
        _posting(id="2", title="data analyst", company="ACME", location="blr"),
        _posting(id="3", title="Data Analyst", company="Other", location="BLR"),
    ]
    out = _dedupe(postings)
    assert len(out) == 2  # first two collapse, third stays


def test_top_employers_skips_unknown():
    postings = [
        _posting(id="1", company="Acme"),
        _posting(id="2", company="Acme"),
        _posting(id="3", company="Unknown"),
    ]
    employers = dict(top_employers(postings))
    assert employers.get("Acme") == 2
    assert "Unknown" not in employers


def test_country_mapping():
    assert country_for("Bangalore, India") == "in"
    assert country_for("Austin, Texas") == "us"
    assert country_for("somewhere unknown") == "gb"  # safe default
