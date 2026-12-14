"""Pydantic models for structured output.

The brief is produced through these models, not parsed from free text. That is
a hard requirement, and it also makes the output testable: a run either fills
these fields or it fails validation.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


# --- Intake ---------------------------------------------------------------


class HiringRequest(BaseModel):
    """The normalised hiring request we build the brief around."""

    role: str = Field(description="Job title or role, e.g. 'Data Analyst'")
    location: str = Field(description="City, region, or country")
    seniority: Optional[str] = Field(default=None, description="e.g. junior, senior")
    remote: Optional[bool] = Field(default=None, description="True if remote is wanted")
    currency: Optional[str] = Field(default=None, description="ISO code, e.g. USD, INR")


class Clarification(BaseModel):
    """The decision on whether the request is clear enough to proceed."""

    is_clear: bool = Field(description="True if we can plan a search without asking")
    questions: list[str] = Field(
        default_factory=list,
        description="1-3 targeted questions if the request is ambiguous",
    )


class SearchPlan(BaseModel):
    """A small plan the agent drafts before fetching."""

    title_variants: list[str] = Field(description="Title spellings to search for")
    location: str
    max_days_old: int = Field(default=30, description="Only postings newer than this")
    target_count: int = Field(default=50, description="How many postings we aim for")


# --- Analysis -------------------------------------------------------------


class Confidence(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class Outlook(str, Enum):
    FAVOURABLE = "Favourable"
    COMPETITIVE = "Competitive"
    HARD_TO_FILL = "Hard to fill"


class Insight(BaseModel):
    """One finding, tagged with how much evidence sits behind it."""

    text: str = Field(description="The finding, in one or two sentences")
    confidence: Confidence
    postings_behind: int = Field(description="How many postings support this insight")


class Compensation(BaseModel):
    currency: str = Field(description="Currency of the figures below")
    period: Literal["year", "month", "hour", "unknown"] = "year"
    median: Optional[float] = None
    p25: Optional[float] = Field(default=None, description="25th percentile")
    p75: Optional[float] = Field(default=None, description="75th percentile")
    disclosed_share: float = Field(
        description="Fraction of postings (0-1) that disclosed any pay"
    )


class Recommendations(BaseModel):
    suggested_title: str
    salary_band: str = Field(description="Human-readable band, e.g. 'USD 90k-120k/yr'")
    lead_skills: list[str] = Field(description="Top skills to lead the JD with")


class MarketBrief(BaseModel):
    """The final deliverable. Serialised to JSON and rendered to Markdown."""

    role: str
    location: str
    summary: str = Field(description="2-3 sentences on the market")
    insights: list[Insight]
    compensation: Compensation
    top_skills: list[str]
    top_employers: list[str]
    recommendations: Recommendations
    outlook: Outlook
    outlook_reason: str = Field(description="One line justifying the outlook")
    postings_analysed: int
    run_notes: list[str] = Field(
        default_factory=list,
        description="Questions asked, answers given, and assumptions made",
    )
