"""Command-line interface for the EasyTick SDK.

Enables quick data access from a terminal or an agent tool, e.g.::

    uvx easytick quotes 600000.SH 000001.SZ
    uvx easytick bars 600000.SH --period 1d --count 20
    uvx easytick intraday 600000.SH --period 1m
    python -m easytick baskets
    python -m easytick instruments 600000.SH

Output is JSON on stdout (pretty by default, ``--compact`` for one line), so it
pipes cleanly into ``jq`` or an LLM tool call. The API key is read from
``--api-key`` or the ``EASYTICK_API_KEY`` environment variable; the base URL
from ``--base-url`` or ``EASYTICK_BASE_URL``.

WebSocket streaming (``ws``) works out of the box — ``websockets`` is a core
dependency.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, List, Optional

from .__version__ import __version__
from ._exceptions import EasyTickError
from .client import EasyTick


def _emit(obj: Any, *, compact: bool) -> None:
    """Write *obj* as JSON to stdout (UTF-8, CJK preserved)."""
    if compact:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(obj, ensure_ascii=False, indent=2)
    # Flush every message: when stdout is a pipe Python block-buffers it, so a
    # streaming command (ws) would show nothing to the reader for a long time.
    print(text, flush=True)


def _client(args: argparse.Namespace) -> EasyTick:
    # API key is optional: without one the client runs in keyless free-tier mode
    # (EasyTick() prints a one-time notice; suppress via EASYTICK_SUPPRESS_FREE_TIER_WARNING=1).
    api_key = getattr(args, "api_key", None) or os.environ.get("EASYTICK_API_KEY")
    base_url = getattr(args, "base_url", None) or os.environ.get("EASYTICK_BASE_URL")
    return EasyTick(
        api_key=api_key,
        base_url=base_url,
        on_rate_limit=getattr(args, "on_rate_limit", "warn"),
    )


# ── command handlers ────────────────────────────────────────────────────────


def _cmd_quotes(et: EasyTick, args: argparse.Namespace) -> Any:
    if args.basket:
        return et.quotes.get(baskets=args.basket)
    if not args.symbols:
        raise SystemExit("error: provide SYMBOLS or --basket")
    return et.quotes.get(symbols=args.symbols)


def _cmd_bars(et: EasyTick, args: argparse.Namespace) -> Any:
    kwargs: dict = {"period": args.period}
    if args.count is not None:
        kwargs["count"] = args.count
    if args.start is not None:
        kwargs["start_time"] = args.start
    if args.end is not None:
        kwargs["end_time"] = args.end
    if args.adjust is not None:
        kwargs["adjust"] = args.adjust
    if len(args.symbols) == 1:
        return et.bars.get(args.symbols[0], **kwargs)
    return et.bars.batch(args.symbols, **kwargs)


def _cmd_intraday(et: EasyTick, args: argparse.Namespace) -> Any:
    base: dict = {"period": args.period}
    if args.count is not None:
        base["count"] = args.count
    if args.basket:
        if args.start is not None:
            base["start_time"] = args.start
        if args.end is not None:
            base["end_time"] = args.end
        return et.bars.intraday_basket(args.basket, **base)
    if not args.symbols:
        raise SystemExit("error: provide SYMBOLS or --basket")
    if len(args.symbols) == 1:
        return et.bars.intraday(args.symbols[0], **base)
    return et.bars.intraday_batch(args.symbols, **base)


def _cmd_orderbook(et: EasyTick, args: argparse.Namespace) -> Any:
    if len(args.symbols) == 1:
        return et.orderbook.get(args.symbols[0])
    return et.orderbook.batch(args.symbols)


def _cmd_instruments(et: EasyTick, args: argparse.Namespace) -> Any:
    if len(args.symbols) == 1:
        return et.instruments.get(args.symbols[0])
    return et.instruments.batch(args.symbols)


def _cmd_adjustments(et: EasyTick, args: argparse.Namespace) -> Any:
    syms = args.symbols
    if len(syms) == 1:
        return {syms[0]: et.adjustments.get(syms[0])}
    return et.adjustments.batch(syms)


def _cmd_baskets(et: EasyTick, args: argparse.Namespace) -> Any:
    if args.id:
        return et.baskets.get(args.id)
    return et.baskets.list()


def _cmd_ws(et: EasyTick, args: argparse.Namespace) -> Any:
    # Streaming prints one JSON object per frame until Ctrl+C.
    ws = et.ws
    channel = args.channel

    def _on_frame(batch: List[dict]) -> None:
        try:
            for item in batch:
                _emit({"channel": channel, **item}, compact=getattr(args, "compact", False))
        except BrokenPipeError:
            # Reader went away (e.g. `| head`): stop instead of reconnecting forever,
            # and point stdout at devnull so the flush at exit doesn't fail again.
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            ws.close()

    if channel == "orderbook":
        ws.on_orderbook(_on_frame)
    else:
        ws.on_quotes(_on_frame)
    ws.on_error(lambda msg: print(f"error: {msg}", file=sys.stderr))
    ws.subscribe(channel, args.symbols)
    print(
        f"subscribed {channel}: {', '.join(args.symbols)} (Ctrl+C to stop)",
        file=sys.stderr,
    )
    ws.connect()  # blocks until Ctrl+C
    return None


# ── parser ──────────────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    # Shared options usable either before or after the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--api-key",
        default=argparse.SUPPRESS,
        help="API key（默认读环境变量 EASYTICK_API_KEY）",
    )
    common.add_argument(
        "--base-url",
        default=argparse.SUPPRESS,
        help="API 地址（默认读 EASYTICK_BASE_URL）",
    )
    common.add_argument(
        "--on-rate-limit",
        choices=["warn", "raise"],
        default=argparse.SUPPRESS,
        help="遇到频率限制(429)时：warn 警告并继续（默认）、raise 抛出错误",
    )
    common.add_argument(
        "--compact",
        action="store_true",
        default=argparse.SUPPRESS,
        help="输出单行紧凑 JSON（默认缩进美化）",
    )

    parser = argparse.ArgumentParser(
        prog="easytick",
        parents=[common],
        description="EasyTick 命令行：快速获取 A 股行情 / K 线 / 盘口等数据（输出 JSON）。",
        epilog=(
            "示例:\n"
            "  easytick quotes 600000.SH 000001.SZ\n"
            "  easytick quotes --basket CN_Stock\n"
            "  easytick bars 600000.SH -p 1d -n 20\n"
            "  easytick intraday 600000.SH -p 1m      # 日内分时\n"
            "  easytick intraday --basket CN_Stock -n 1\n"
            "  easytick orderbook 600000.SH\n"
            "  easytick instruments 600000.SH 123250.SZ\n"
            "  easytick baskets\n"
            "  easytick baskets CN_Stock\n"
            "  easytick ws 600000.SH            # WebSocket 快照推送\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version", action="version", version=f"easytick {__version__}"
    )

    sub = parser.add_subparsers(dest="command", metavar="<command>", required=True)

    p = sub.add_parser("quotes", parents=[common], help="行情快照")
    p.add_argument("symbols", nargs="*", help="标的代码，如 600000.SH")
    p.add_argument(
        "-b", "--basket", action="append", metavar="ID", help="按标的篮子查询（可重复）"
    )
    p.set_defaults(func=_cmd_quotes)

    p = sub.add_parser(
        "bars", parents=[common], help="K 线（单只用 get，多只用 batch）"
    )
    p.add_argument("symbols", nargs="+", help="标的代码，可传多个")
    p.add_argument("-p", "--period", default="1d", help="周期，默认 1d")
    p.add_argument("-n", "--count", type=int, help="返回数量")
    p.add_argument("--start", type=int, help="开始时间（毫秒时间戳）")
    p.add_argument("--end", type=int, help="结束时间（毫秒时间戳）")
    p.add_argument(
        "-a",
        "--adjust",
        choices=[
            "forward",
            "backward",
            "forward_additive",
            "backward_additive",
            "none",
        ],
        help="复权方式",
    )
    p.set_defaults(func=_cmd_bars)

    p = sub.add_parser(
        "intraday", parents=[common], help="日内分时（单只/多只/按篮子全市场扫描）"
    )
    p.add_argument("symbols", nargs="*", help="标的代码，可传多个")
    p.add_argument(
        "-b", "--basket", metavar="ID", help="按标的篮子查询（全市场扫描）"
    )
    p.add_argument("-p", "--period", default="1m", help="周期，默认 1m")
    p.add_argument("-n", "--count", type=int, help="每标的返回数量")
    p.add_argument("--start", type=int, help="开始时间（毫秒时间戳，仅 --basket）")
    p.add_argument("--end", type=int, help="结束时间（毫秒时间戳，仅 --basket）")
    p.set_defaults(func=_cmd_intraday)

    p = sub.add_parser(
        "orderbook", parents=[common], help="盘口深度（单只 get，多只 batch）"
    )
    p.add_argument("symbols", nargs="+", help="标的代码")
    p.set_defaults(func=_cmd_orderbook)

    p = sub.add_parser("instruments", parents=[common], help="标的元数据")
    p.add_argument("symbols", nargs="+", help="标的代码")
    p.set_defaults(func=_cmd_instruments)

    p = sub.add_parser("adjustments", parents=[common], help="复权因子")
    p.add_argument("symbols", nargs="+", help="标的代码")
    p.set_defaults(func=_cmd_adjustments)

    p = sub.add_parser(
        "baskets", parents=[common], help="标的篮子：无参列表，带 ID 查详情"
    )
    p.add_argument("id", nargs="?", help="标的篮子 ID，如 CN_Stock")
    p.set_defaults(func=_cmd_baskets)

    p = sub.add_parser("ws", parents=[common], help="WebSocket 快照推送")
    p.add_argument("symbols", nargs="+", help="标的代码，或 SH/SZ/BJ 后缀")
    p.add_argument(
        "-c",
        "--channel",
        choices=["quotes", "orderbook"],
        default="quotes",
        help="频道",
    )
    p.set_defaults(func=_cmd_ws)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        with _client(args) as et:
            result = args.func(et, args)
        if result is not None:
            _emit(result, compact=getattr(args, "compact", False))
        return 0
    except KeyboardInterrupt:
        return 130
    except EasyTickError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
