"""Tests for the engine's run log (runlog.py, decision T46)."""

import re
import subprocess

from ggengine import runlog

VERSION = re.compile(r"^(#\d+ )?[0-9a-f]{7}(-dirty)?$")


def test_the_checkout_has_a_version_in_the_shown_form():
    v = runlog.code_version()
    assert v == runlog.UNKNOWN or VERSION.match(v), v


def test_the_script_and_the_engine_agree():
    out = subprocess.run([str(runlog.VERSION_SCRIPT)], capture_output=True, text=True, check=True).stdout.strip()
    assert runlog.code_version() == out


def test_a_missing_script_reads_as_unknown(monkeypatch, tmp_path):
    monkeypatch.setattr(runlog, "VERSION_SCRIPT", tmp_path / "nope")
    assert runlog.code_version() == runlog.UNKNOWN


def test_gg_layers_is_named_with_its_subcommand():
    assert runlog.command_name("gg-layers", ["gg-layers", "row-watch", "--year", "2026"]) == "gg-layers row-watch"
    assert runlog.command_name("gg-layers", ["gg-layers", "--help"]) == "gg-layers"
    assert runlog.command_name("gg-events", ["gg-events", "--level", "normal"]) == "gg-events"


def test_a_run_is_logged_only_when_it_finishes(monkeypatch):
    calls = []
    monkeypatch.setenv("DATABASE_URL", "postgresql://example/none")
    monkeypatch.setattr(runlog, "record", lambda url, cmd, ver, started: calls.append((cmd, ver)) or True)
    monkeypatch.setattr(runlog, "code_version", lambda: "#55 1a2b3c4")
    monkeypatch.setattr(runlog.sys, "argv", ["gg-events"])

    @runlog.recorded("gg-events")
    def ok():
        pass

    @runlog.recorded("gg-events")
    def fails():
        raise SystemExit("no spans")

    ok()
    assert calls == [("gg-events", "#55 1a2b3c4")]
    try:
        fails()
    except SystemExit:
        pass
    assert len(calls) == 1


def test_no_database_no_log(monkeypatch):
    calls = []
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(runlog, "record", lambda *a: calls.append(a))

    @runlog.recorded("gg-grid")
    def ok():
        pass

    ok()
    assert calls == []
