"""
Ichimoku M1 orchestrator entrypoint.

    python main.py --dry-run
    python main.py
"""
from __future__ import annotations
import argparse
import logging
import logging.handlers
import sys
from pathlib import Path

from dotenv import load_dotenv

# Must run before data.price_sources (or anything importing it) is ever
# imported, since connect_mt5() reads MT5_LOGIN/PASSWORD/SERVER/PATH from the
# environment. Path is explicit, not CWD-relative.
load_dotenv(Path(__file__).resolve().parent / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.handlers.RotatingFileHandler(
            "orchestrator.log", maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8",
        ),
    ],
)
log = logging.getLogger("orchestrator")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ichimoku M1 gold desk")
    parser.add_argument("--dry-run", action="store_true", help="Log decisions only, send no orders")
    parser.add_argument("--db-path", default="ichimoku_journal.db")
    args = parser.parse_args()

    from runtime.engine import run
    run(dry_run=args.dry_run, db_path=args.db_path)


if __name__ == "__main__":
    main()
