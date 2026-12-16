"""Compatibility entry point for the previous script location."""

from pathlib import Path
import sys


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from amazon_competitor.cli import main

    raise SystemExit(main())
