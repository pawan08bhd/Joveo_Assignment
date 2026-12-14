"""Command-line runner.

Drives the graph, handles the human-in-the-loop pause, and writes the brief to
disk as JSON + Markdown. This is also what the demo walkthrough runs.

Usage:
    python -m scout.cli "Data Analyst, Bangalore"
    python -m scout.cli "Engineer, Texas" --user pawan
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid

from langgraph.types import Command

from .graph import build_graph
from .render import brief_to_markdown
from .state import ScoutState


def _ask_user(questions: list[str]) -> str:
    """Collect answers to the clarifying questions from the terminal."""
    print("\n  The agent needs a bit more detail:\n")
    answers: list[str] = []
    for q in questions:
        reply = input(f"  • {q}\n    > ").strip()
        answers.append(f"{q} -> {reply}")
    print()
    return " | ".join(answers)


def run(request: str, user_id: str = "") -> dict:
    """Run one request to completion, pausing for the user if needed."""
    graph = build_graph()
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    initial: ScoutState = {
        "raw_request": request,
        "postings": [],
        "retries": 0,
        "notes": [],
        "user_id": user_id,
    }

    result = graph.invoke(initial, config=config)

    # If the graph paused, it surfaces an __interrupt__ payload. Resume it with
    # the user's answers on the SAME thread, so state is preserved.
    while "__interrupt__" in result:
        payload = result["__interrupt__"][0].value
        answers = _ask_user(payload.get("questions", []))
        result = graph.invoke(Command(resume=answers), config=config)

    return {"brief": result["brief"], "thread_id": thread_id}


def main() -> int:
    parser = argparse.ArgumentParser(description="Talent Market Scout Agent")
    parser.add_argument("request", help='e.g. "Data Analyst, Bangalore"')
    parser.add_argument("--user", default="", help="user id for saved preferences")
    parser.add_argument("--out", default="", help="path prefix to save json+md")
    args = parser.parse_args()

    result = run(args.request, user_id=args.user)
    brief = result["brief"]

    md = brief_to_markdown(brief)
    print("\n" + "=" * 70 + "\n")
    print(md)

    if args.out:
        with open(f"{args.out}.json", "w", encoding="utf-8") as f:
            json.dump(brief.model_dump(mode="json"), f, indent=2, ensure_ascii=False)
        with open(f"{args.out}.md", "w", encoding="utf-8") as f:
            f.write(md)
        print(f"\nSaved {args.out}.json and {args.out}.md")

    return 0


if __name__ == "__main__":
    sys.exit(main())
