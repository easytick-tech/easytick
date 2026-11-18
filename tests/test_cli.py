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
