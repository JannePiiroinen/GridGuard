"""The engine's run log (decision T46): which code wrote the data the control room shows, and when.

Every engine command that writes to DATABASE_URL appends one row to `engine_run` when it finishes: the command
(for gg-layers with its subcommand), the version of the checkout from scripts/gg-version and the start and end
time. GET /health returns the newest gg-events run, and the control room shows it beside the code's own version,
so two people looking at two screens can tell whether they see the same code and the same data.

A failed command writes no row: the newest row is the newest run that finished. A database without the table
(007_engine_run.sql not applied) gets a loud warning and the run's own result stands; the control room then shows
the data's version as unknown, never as current.
"""

from __future__ import annotations

import functools
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[3]
VERSION_SCRIPT = ROOT / "scripts" / "gg-version"
UNKNOWN = "unknown"


def code_version() -> str:
    """This checkout's version as scripts/gg-version prints it, or 'unknown' when git cannot tell."""
    try:
        out = subprocess.run([str(VERSION_SCRIPT)], capture_output=True, text=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError):
        return UNKNOWN
    return out.stdout.strip() or UNKNOWN


def command_name(prog: str, argv: list[str]) -> str:
    """The command as the run log names it: the program, and for gg-layers its subcommand."""
    if prog == "gg-layers" and len(argv) > 1 and not argv[1].startswith("-"):
        return f"{prog} {argv[1]}"
    return prog


def record(url: str, command: str, version: str, started_at: datetime) -> bool:
    """Appends one finished run; False (with a warning on stderr) when the table is missing."""
    import psycopg

    try:
        with psycopg.connect(url) as conn:
            conn.execute(
                "INSERT INTO engine_run (command, version, started_at) VALUES (%s, %s, %s)",
                (command, version, started_at),
            )
            conn.commit()
    except psycopg.errors.UndefinedTable:
        print(f"WARNING: engine_run is missing, so the control room cannot show that {command} ran on {version}. "
              "Apply db/migrations/007_engine_run.sql (see the file's first lines).", file=sys.stderr)
        return False
    return True


def recorded(prog: str) -> Callable[[Callable[[], None]], Callable[[], None]]:
    """Wraps an engine entry point: when it returns and DATABASE_URL is set, the run is logged."""

    def wrap(main: Callable[[], None]) -> Callable[[], None]:
        @functools.wraps(main)
        def run() -> None:
            started = datetime.now(timezone.utc)
            main()
            url = os.environ.get("DATABASE_URL")
            if url:
                record(url, command_name(prog, sys.argv), code_version(), started)

        return run

    return wrap
