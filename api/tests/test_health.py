import os
import socket

os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")

import app.main as m  # noqa: E402


def fresh(monkeypatch, host):
    monkeypatch.setattr(m, "HEALTH_PROBE_HOST", host)
    monkeypatch.setattr(m, "_probe_cache", {"at": 0.0, "mode": None})


def test_mode_is_not_claimed_without_a_probe(monkeypatch):
    fresh(monkeypatch, "")
    assert m.network_mode() is None


def test_isolated_when_the_probe_cannot_connect(monkeypatch):
    fresh(monkeypatch, "probe.invalid:443")

    def refuse(*args, **kwargs):
        raise OSError("no route")

    monkeypatch.setattr(socket, "create_connection", refuse)
    assert m.network_mode() == "isolated"


def test_online_when_the_probe_connects_and_the_answer_is_cached(monkeypatch):
    fresh(monkeypatch, "probe.invalid:443")
    calls = []

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def connect(*args, **kwargs):
        calls.append(args)
        return Conn()

    monkeypatch.setattr(socket, "create_connection", connect)
    assert m.network_mode() == "online"
    assert m.network_mode() == "online"
    assert len(calls) == 1


class FakeConn:
    """Answers the two queries engine_run() makes: whether the table exists, and its newest gg-events row."""

    def __init__(self, exists, run):
        self.exists, self.run = exists, run

    def execute(self, sql, *args):
        answer = {"ok": self.exists} if "to_regclass" in sql else self.run

        class Result:
            def fetchone(self):
                return answer

        return Result()


def test_engine_run_is_null_without_the_table():
    assert m.engine_run(FakeConn(False, None)) is None


def test_engine_run_is_null_before_any_run():
    assert m.engine_run(FakeConn(True, None)) is None


def test_engine_run_names_the_newest_gg_events():
    from datetime import datetime, timezone

    run = {"command": "gg-events", "version": "#55 8564953", "finished_at": datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)}
    out = m.engine_run(FakeConn(True, run))
    assert out["command"] == "gg-events" and out["version"] == "#55 8564953"
    assert str(out["finished_at"]).startswith("2026-11-28")


def test_the_version_is_never_blank():
    assert m.GG_VERSION
