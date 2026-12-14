"""Generate the two required sample runs into samples/.

Run this ONCE after you have put your keys in .env:

    python make_samples.py

It produces, in samples/:
  - clear_request.json / .md       (goes straight through, no pause)
  - ambiguous_request.json / .md   (triggers the clarifying pause)

The ambiguous run needs answers to the clarifying questions; it will prompt you
in the terminal, exactly as a real run would. Answer "software, Austin only"
(or similar) when asked.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from scout.cli import run  # noqa: E402
from scout.render import brief_to_markdown  # noqa: E402

SAMPLES = Path(__file__).resolve().parent / "samples"


def save(name: str, brief) -> None:
    SAMPLES.mkdir(exist_ok=True)
    (SAMPLES / f"{name}.json").write_text(
        json.dumps(brief.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (SAMPLES / f"{name}.md").write_text(brief_to_markdown(brief), encoding="utf-8")
    print(f"  saved samples/{name}.json and samples/{name}.md")


def main() -> int:
    print("\n[1/2] Clear request: 'Data Analyst, Bangalore' (no pause expected)")
    clear = run("Data Analyst, Bangalore", user_id="demo")
    save("clear_request", clear["brief"])

    print("\n[2/2] Ambiguous request: 'Engineer, Texas' (pause expected)")
    print("      When prompted, answer with a specific discipline and city.")
    ambiguous = run("Engineer, Texas", user_id="demo")
    save("ambiguous_request", ambiguous["brief"])

    print("\nDone. Two sample runs are in samples/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
