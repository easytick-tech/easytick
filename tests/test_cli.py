"""Issue 1: CLI --on-rate-limit must reach the client."""

from __future__ import annotations

import json

import pytest

from easytick import cli


def _rate_limited(path, query):
    return 429, {"code": "RATE_LIMITED", "message": "请求过于频繁"}


def test_client_receives_on_rate_limit():
    args = cli._build_parser().parse_args(["--on-rate-limit", "raise", "baskets"])
    with cli._client(args) as et:
        assert et._client.on_rate_limit == "raise"
    args = cli._build_parser().parse_args(["baskets"])
    with cli._client(args) as et:
        assert et._client.on_rate_limit == "warn"


@pytest.mark.parametrize("position", ["before", "after"])
def test_bars_raise_exits_1(local_server, capsys, position):
    srv = local_server(_rate_limited)
    opts = ["--base-url", srv.url, "--on-rate-limit", "raise"]
    cmd = ["bars", "600519.SH", "000001.SZ"]
    argv = opts + cmd if position == "before" else cmd + opts
    rc = cli.main(argv)
    out = capsys.readouterr()
    assert rc == 1
    assert out.out == ""
    assert "error:" in out.err and "请求过于频繁" in out.err
    assert len(srv.requests) == 1  # 429 is not retried


def test_bars_warn_default_exits_0_with_warning(local_server, capsys, caplog):
    srv = local_server(_rate_limited)
    with caplog.at_level("WARNING", logger="easytick.batch"):
        rc = cli.main(["--base-url", srv.url, "bars", "600519.SH", "000001.SZ"])
    out = capsys.readouterr()
    assert rc == 0
    assert json.loads(out.out) == {}
    assert any("600519.SH" in r.getMessage() for r in caplog.records)


def test_non_429_error_exits_1(local_server, capsys):
    srv = local_server(lambda p, q: (400, {"code": "TOO_MANY_SYMBOLS", "message": "标的数量超限"}))
    rc = cli.main(["--base-url", srv.url, "bars", "600519.SH", "000001.SZ"])
    out = capsys.readouterr()
    assert rc == 1
    assert "标的数量超限" in out.err


def test_emit_flushes_when_piped(monkeypatch):
    # stdout is block-buffered when piped; ws output must not sit in the buffer.
    import io

    class Pipe(io.StringIO):
        flushes = 0

        def isatty(self):
            return False

        def flush(self):
            Pipe.flushes += 1

    pipe = Pipe()
    monkeypatch.setattr("sys.stdout", pipe)
    cli._emit({"symbol": "600519.SH"}, compact=True)
    assert pipe.getvalue() == '{"symbol":"600519.SH"}\n'
    assert Pipe.flushes >= 1


def test_ws_stops_on_broken_pipe(monkeypatch):
    # `easytick ws ... | head`: once the reader exits, stop instead of reconnecting.
    import os
    import types

    r, w = os.pipe()
    os.close(r)
    out = os.fdopen(w, "w")
    monkeypatch.setattr("sys.stdout", out)

    class FakeWS:
        closed = False

        def on_quotes(self, fn):
            self.fn = fn

        def on_error(self, fn):
            pass

        def subscribe(self, channel, symbols):
            pass

        def connect(self):
            self.fn([{"symbol": "600519.SH"}, {"symbol": "000001.SZ"}])

        def close(self):
            self.closed = True

    ws = FakeWS()
    args = cli._build_parser().parse_args(["ws", "600519.SH"])
    assert cli._cmd_ws(types.SimpleNamespace(ws=ws), args) is None
    assert ws.closed
    out.close()  # stdout now points at devnull; closing must not raise
