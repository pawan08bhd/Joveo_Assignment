"""Render a MarketBrief to readable Markdown.

The brief is already structured (Pydantic -> JSON). This turns the same object
into something a CSM can paste into an email. One source of truth, two formats.
"""

from __future__ import annotations

from .models import MarketBrief


def _fmt_money(value: float | None, currency: str) -> str:
    if value is None:
        return "n/a"
    if value >= 1000:
        return f"{currency} {value/1000:.0f}k"
    return f"{currency} {value:.0f}"


def brief_to_markdown(brief: MarketBrief) -> str:
    c = brief.compensation
    lines: list[str] = []
    lines.append(f"# Talent Market Brief — {brief.role} in {brief.location}")
    lines.append("")
    lines.append(brief.summary)
    lines.append("")

    lines.append(f"**Hiring outlook: {brief.outlook.value}** — {brief.outlook_reason}")
    lines.append("")

    lines.append("## Insights")
    for ins in brief.insights:
        lines.append(
            f"- [{ins.confidence.value}] {ins.text} "
            f"_(based on {ins.postings_behind} postings)_"
        )
    lines.append("")

    lines.append("## Compensation")
    if c.median is None:
        lines.append("- Median: Not disclosed")
        lines.append("- Middle 50%: Not disclosed")
    else:
        band = f"{_fmt_money(c.p25, c.currency)} – {_fmt_money(c.p75, c.currency)}"
        lines.append(f"- Median: {_fmt_money(c.median, c.currency)} per {c.period}")
        lines.append(f"- Middle 50%: {band} per {c.period}")
    lines.append(f"- Pay disclosed in {c.disclosed_share*100:.0f}% of postings")
    lines.append("")

    lines.append("## Top skills")
    lines.append(", ".join(brief.top_skills) if brief.top_skills else "n/a")
    lines.append("")

    lines.append("## Top employers")
    lines.append(", ".join(brief.top_employers) if brief.top_employers else "n/a")
    lines.append("")

    lines.append("## Recommendations")
    r = brief.recommendations
    lines.append(f"- Suggested title: **{r.suggested_title}**")
    lines.append(f"- Salary band: {r.salary_band}")
    lines.append(f"- Lead the JD with: {', '.join(r.lead_skills)}")
    lines.append("")

    lines.append(f"_Postings analysed: {brief.postings_analysed}_")
    lines.append("")
    lines.append("## Run notes")
    for note in brief.run_notes:
        lines.append(f"- {note}")

    return "\n".join(lines)
