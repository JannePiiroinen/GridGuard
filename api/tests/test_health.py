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
