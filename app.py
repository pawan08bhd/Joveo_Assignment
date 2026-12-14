"""Launch the web UI:  python app.py  then open http://localhost:8080

Mirrors make_samples.py: puts src/ on the path so `scout` imports without an
editable install. ponytail: one bootstrap line beats a packaging setup.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from scout.web import main  # noqa: E402

if __name__ == "__main__":
    main()
