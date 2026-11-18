# EasyTick Python SDK

[![Python Version](https://img.shields.io/badge/python-3.9+-blue.svg?style=flat)](https://pypi.org/project/easytick/)
[![PyPI Package](https://img.shields.io/pypi/v/easytick.svg?maxAge=60)](https://pypi.org/project/easytick/)
[![Docs](https://img.shields.io/badge/docs-docs.easytick.cn-blue)](https://docs.easytick.cn)

EasyTick 行情数据 API 的官方 Python 客户端：沪深京 A 股（含退市）、ETF、指数、可转债的行情快照、K 线、五档盘口、复权因子与 WebSocket 快照推送。类型化、同步接口，三行代码上手。

> **完整文档**：<https://docs.easytick.cn> ·  **AI Agent 对接**：把 <https://docs.easytick.cn/llms.txt> 交给你的 Agent 即可自动理解接口与用法。

## 为什么选 EasyTick

- **稳定可靠** —— 托管式 API，官方维护，自动压缩传输（zstd / br / gzip），批量接口为大规模拉取而设计。
- **开箱即用** —— `pip install easytick`，设置 API Key，三行代码取到数据；同步接口，无需自己处理连接、重连、限流。
- **类型化、对 IDE 友好** —— 全量类型标注，返回结构清晰，`as_pd` / `as_pl` 一键转 pandas / polars。
- **AI / Agent 友好** —— 自带 JSON 输出的命令行可直接作为 Agent 工具；文档站提供 <https://docs.easytick.cn/llms.txt>，让大模型秒懂接口。
- **覆盖全面** —— 沪深京全市场 + ETF / 指数 / 可转债，含退市股篮子（规避回测幸存者偏差），行情快照、历史 K 线、五档盘口、复权因子、WebSocket 推送一站齐备。

---

## 安装

**uv（推荐）** —— 先按[官方指引](https://docs.astral.sh/uv/getting-started/installation/)安装 uv，然后：

```bash
uv add "easytick[full]"
```

**pip**

```bash
pip install "easytick[full]" --upgrade
```

可选依赖：`easytick[pandas]`、`easytick[polars]`、`easytick[frames]`（两者）、`easytick[full]`（含进度条）。WebSocket 已内置，无需额外依赖。SDK 支持 Python 3.9+。

---

## ⚡ 免 Key 快速体验

无需注册、无需 API Key，装好即可立刻跑起来——这就是「免 Key 体验模式」。部分只读接口可直接调用，额度较低，适合快速试用与 AI Agent 即时验证；可用接口与额度由服务端决定，详见[文档](https://docs.easytick.cn/zh-Hans/faq?utm_source=github)。

```python
from easytick import EasyTick

et = EasyTick()  # 不传 api_key 即为免 Key 体验模式
print(et.quotes.get(symbols=["600519.SH", "000001.SZ"]))      # 行情快照
print(et.bars.get("600519.SH", period="1d", count=20, as_pd=True))  # 日 K 线
```

> 额度仅供体验，正式/生产请[注册并创建 API Key](https://easytick.cn/dashboard/keys?utm_source=github)并订阅套餐。超出服务端限制时会抛出对应异常（如 `RateLimitError`、`BadRequestError`），报错信息里写明了原因。未检测到 Key 时 SDK 会打印一次提示，设 `EASYTICK_SUPPRESS_FREE_TIER_WARNING=1` 可关闭。

---

## 获取 API Key

1. 打开 [easytick.cn](https://easytick.cn?utm_source=github)，注册并登录账号。
2. 进入 [控制台 → API Keys](https://easytick.cn/dashboard/keys?utm_source=github)，点击「创建」并为 Key 命名。
3. **复制并妥善保存**生成的 Key —— 出于安全考虑，完整 Key 只在创建时显示一次。
4. 带 Key 的请求按账户权限鉴权与计额度，可用接口见[文档](https://docs.easytick.cn/zh-Hans/faq?utm_source=github)。

> API Key 属于机密，请放在环境变量（`EASYTICK_API_KEY`）或服务端，不要提交到代码仓库或写进前端。若不慎泄露，可在控制台删除旧 Key 并重新创建。

> **想先试试？** 不提供 API Key 也能直接调用部分接口——即「免 Key 体验模式」，额度较低。未检测到 Key 时 SDK 会打印一条提示，可用环境变量 `EASYTICK_SUPPRESS_FREE_TIER_WARNING=1` 关闭。

---

## 命令行

SDK 自带命令行，输出 JSON，适合快速调试或作为 Agent 工具调用。用 uv 可免安装直接运行：

```bash
export EASYTICK_API_KEY="your-api-key"

uvx easytick quotes 600519.SH 000001.SZ    # 行情快照（沪/深）
uvx easytick bars 600519.SH -p 1d -n 20    # 日 K 线
uvx easytick intraday 600519.SH -p 1m      # 日内分时（--basket 按篮子全市场扫描）
uvx easytick baskets                        # 标的篮子列表
uvx easytick orderbook 600519.SH            # 盘口深度
uvx easytick instruments 920045.BJ          # 标的元数据（京市）
uvx easytick adjustments 600519.SH          # 复权因子

python -m easytick --help                   # 已安装到环境里时
```

WebSocket 推送命令开箱即用：`uvx easytick ws 600519.SH`。

---

## 快速开始

```python
from easytick import EasyTick

et = EasyTick(api_key="your-api-key")  # 或设置 EASYTICK_API_KEY 后 EasyTick()

# 行情快照（沪 / 深 / 京）
quotes = et.quotes.get(symbols=["600519.SH", "000001.SZ", "920045.BJ"])
for q in quotes:
    print(q["symbol"], q["last_price"])

# 整个标的篮子一次取回（DataFrame）
df = et.quotes.get(baskets=["CN_Stock"], as_pd=True)

# K 线：日 K -> pandas DataFrame
bars = et.bars.get("600519.SH", period="1d", count=120, as_pd=True)

# 盘口深度
ob = et.orderbook.get("600519.SH")

# 复权因子
factors = et.adjustments.get("600519.SH", as_pd=True)
```

DataFrame 输出用 `as_pd=True`（pandas）或 `as_pl=True`（polars）。

### WebSocket 快照推送

```python
ws = et.ws

@ws.on_quotes
def on_quotes(quotes):
    for q in quotes:
        print(q["symbol"], q["last_price"])

ws.subscribe("quotes", ["600519.SH", "000001.SZ"])
ws.connect()  # 阻塞直到 close() 或 Ctrl+C
```

---

## 功能

- **行情快照** `et.quotes` —— 按标的或标的篮子查询，含名称与换手率
- **K 线** `et.bars` —— 日/周/月/季/年 K、分钟 K、日内分时、批量、前/后复权
> 频率限制处理：`EasyTick(on_rate_limit="warn"|"raise")`，默认 `warn`——遇到 429 时**不重试**；批量请求下成功的照常返回、被限流的标的记一条 warning 日志并跳过；设为 `raise` 则直接抛出 `RateLimitError`（错误/日志均含具体信息与 `Retry-After`）。命令行同样支持 `--on-rate-limit raise`（遇到 429 时打印 error 并以退出码 1 结束）。
>
> 其他错误不会被吞掉：批量请求中任一批次遇到非 429 错误（如参数/标的数量超限等 4xx、重试后仍失败的 5xx、网络错误）都会直接抛出对应异常，不会静默返回不完整的结果。网络错误（连接失败、请求中途断开等）统一抛出 `easytick.ConnectionError`（原始 httpx 异常保留在 `__cause__`），与超时、5xx 一样按 `max_retries` 自动重试。

- **复权因子** `et.adjustments` —— 历史除权除息因子；`get(symbol)` 单只、`batch([...])` 批量
- **盘口深度** `et.orderbook` —— 五档买卖盘，单只与批量
- **标的元数据** `et.instruments` —— 名称、上市日期、涨跌停价、流通股本等
- **标的篮子** `et.baskets` —— `CN_Stock` / `CN_ETF` / `CN_Index` / `CN_Bond` / `CN_Delisted_Stock`（退市股，可用于规避幸存者偏差的回测）
- **WebSocket** `et.ws` —— 按 `quotes` / `orderbook` 频道订阅，支持按 SH/SZ/BJ 后缀整市场订阅

完整的用法、参数与进阶示例请见[文档站](https://docs.easytick.cn)。

## License

MIT
