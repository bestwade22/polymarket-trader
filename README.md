# Polymarket Weather Trading Bot

Periodic Python bot for Polymarket "highest temperature" daily weather markets.

## Features

- **Daily fetch** (`fetch-daily`): discovers today's highest-temp events via Gamma API, enriches with city timezone (API Ninjas) and local noon UTC window.
- **Hourly trade** (`trade-hourly`): trades events inside the local trading window (default **14:00–16:00**). After position checks, refreshes each event's markets from the Gamma API and CLOB buy prices before selection and order placement.
- **Stop-loss check** (`check-stop-loss`): every 15 minutes, scans live wallet positions via the Polymarket Data API; for events whose slug/title contains `highest-temperature-in-`, only evaluates positions when city local time is at or after **4:30 PM** on the event date; sells only when **`STOP_LOSS_PCT_FLOOR`% < value_pct < `STOP_LOSS_PCT`%** (where \(value\_pct = (current\_mid / avgPrice) \times 100\)); skips when an open sell order already exists.
- **Sell-win check** (`check-sell-win`): every hour, scans live wallet positions and places tiered limit **sell orders** during each city's **15:00–18:00** local window. Tier floors default to **94¢ / 96¢ / 98¢** (or current price if higher); orders expire 5 minutes before the next tier hour; skips when an open sell order already exists.
- **Two strategies** (select via `STRATEGY` env or `--strategy`):
  - `highest_yes` — buy only when **CLOB midpoint** and **Gamma Yes %** agree on the same top market, and that market's selection price is below `YES_PRICE_MAX` (default 0.70); skip if they disagree.
  - `forecast_match` — fetch forecast max temp (Weather.com by station ICAO, Open-Meteo fallback, Wunderground hourly scrape as the second source), buy the matching bucket. The forecast is requested in the unit the market's buckets settle in, so Fahrenheit markets are not priced off a Celsius value rounded to the nearest degree.
- **Trade logging**: step-by-step JSON logs in `logs/trades/` and `logs/app.log`.
- **Dry-run default**: no real orders until `DRY_RUN=false` or `--live`.
- **Strategy simulator** (`simulate-trades`): replay `highest_yes` (or other strategies) on historical weather events using CLOB Yes-% history; optional sell-win tiers; dashboard at `web/simulator.html`.

## Setup

Requires **Python 3.9.10+** (3.12+ recommended). Live trading needs `py-clob-client-v2` (included in `requirements.txt`).

```bash
cd polymarket-trader
# Use Python 3.12+ if your system python is older than 3.9.10 (e.g. macOS 3.9.6)
python3.12 -m venv .venv   # or: /opt/homebrew/bin/python3.12 -m venv ../.venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with API_NINJAS_KEY and wallet credentials for live trading
```

## Usage

```bash
# Fetch today's events (run once daily)
python -m src.main fetch-daily

# Fetch events for a specific date
python -m src.main fetch-daily --date 2026-06-14

# Hourly trade (dry-run by default, uses today's events file)
python -m src.main trade-hourly
python -m src.main trade-hourly --date 2026-06-14
python -m src.main trade-hourly --strategy forecast_match
python -m src.main trade-hourly --strategy highest_yes --live
python -m src.main trade-hourly --date 2026-06-19 --live

# Manual run outside the noon window (trades every city for the date)
python -m src.main trade-hourly --date 2026-06-19 --all-cities --live

# Stop-loss check (dry-run by default)
python -m src.main check-stop-loss
python -m src.main check-stop-loss --live

# Sell-win check (live by default; use --dry-run to simulate)
python -m src.main check-sell-win --dry-run
python -m src.main check-sell-win --live

# Sync wallet trade history from Data API activity (no local bot audit files)
python -m src.main sync-trade-history --init-days 7
python -m src.main sync-trade-history

# Simulate strategies on historical weather events (writes sim_trade_history.json)
python -m src.main simulate-trades
python -m src.main simulate-trades --from 2026-07-13 --to 2026-07-19 --strategy highest_yes

# Offline walk-through of the live filter chain on a cached events file (no orders)
python scripts/tier1_check_demo.py
python scripts/tier1_check_demo.py data/events_2026-11-15.json

# Run built-in scheduler (daily fetch + hourly trade)
python -m src.main run-scheduler
```

### `trade-hourly` commands explained

| Command | Date | Strategy | Real orders? |
|---------|------|----------|--------------|
| `trade-hourly` | Today (or `EVENT_DATE` env) | `STRATEGY` env (default `highest_yes`) | No — dry-run |
| `trade-hourly --date 2026-06-14` | June 14 events file | `STRATEGY` env | No — dry-run |
| `trade-hourly --strategy forecast_match` | Today | `forecast_match` | No — dry-run |
| `trade-hourly --strategy highest_yes --live` | Today | `highest_yes` | Yes |
| `trade-hourly --date 2026-06-19 --live` | June 19 | `STRATEGY` env | Yes |
| `trade-hourly --date 2026-06-19 --all-cities --live` | June 19 | `STRATEGY` env | Yes (all cities, skip noon filter) |

`--strategy highest_yes` and omitting `--strategy` are **identical** when `STRATEGY=highest_yes` in `.env` (the default). Use `--strategy` only to override the env var.

`--live` overrides `DRY_RUN=true` in `.env` and places real Polymarket orders. Without `--live`, the bot may select markets and log `DRY RUN buy`, but no orders are sent.

### When trades run

By default, the bot trades cities inside **`TRADING_WINDOW_START_HOUR`–`TRADING_WINDOW_END_HOUR`** (default **14:00–16:00** local). Window bounds use each city's timezone and `event_date` in the events file.

- Run during a city's trading window → tradable.
- Run outside the window → `Found 0 tradable events` (expected).
- Past event dates → all windows have passed; use `--all-cities` for a manual run.
- `run-scheduler` and AWS Lambda call `trade-hourly` at **:15 and :45 UTC** each hour; the gate skips when no event is in its local window.

Cities are skipped when:
1. You have an **open buy order** on any market for that city (checked first — one API call), or
2. The selected market's live price is **≥ `YES_PRICE_MAX`** (no extra API calls), or
3. You already hold **`SHARE_COUNT`** Yes shares on any market in that city, or
4. You hold a **partial** position on a **different** market than the one selected (`partial_on_other_market`).

If you hold a **partial** position (`0 < shares < SHARE_COUNT`) on the **selected** market, the bot still trades and orders only the gap: `SHARE_COUNT - held_shares` (rounded up).

If your order is gone (filled, cancelled, or expired) and you have no position, the city can trade again. `data/positions/bought_events.json` is an audit log only.

### Prices: selection vs order

Both selection and orders use **live CLOB book** prices (after `refresh_prices`).

| Field | Role |
|-------|------|
| `selection_price` / `yes_price` | **Market selection price** after agreement — live book via `SELECTION_PRICE_SOURCE` (default `midpoint`). |
| `order_price` | **Order limit price** — `ORDER_PRICE_SOURCE` (default `midpoint`). |
| `gamma_yes_price` | Gamma `outcomePrices` (Polymarket UI %). Used with CLOB mid for `highest_yes` agreement. |
| `midpoint` | CLOB mid or (bid+ask)/2 — default for selection price and orders. |
| `buy_price` / `best_ask` | Lowest ask on the book. |
| `best_bid` | Highest bid. |

**Default (`highest_yes`):** require the same market to be highest by CLOB `midpoint` **and** Gamma Yes %; then place limit buy at refreshed `ORDER_PRICE_SOURCE`. The shipped live stack is `skip_bottom7_tz_surviving + spread<0.05 + buy>=0.45` (`SPREAD_MAX=0.05`, `YES_PRICE_MIN=0.45`; the timezone skip ranks on the surviving pool). `OPEN_INTEREST_MIN=0` disables the open-interest floor. The yes-gap / buy-band guards are **disabled by default** (`0` or an empty band) and can be re-enabled per environment. Skip the city when the two leaders disagree.

**Flow:** city-timezone win-summary skip (bottom `CITY_SKIP_BOTTOM_N`, ranked on the surviving pool) → refresh all markets (Gamma + CLOB) → open-order filter → select only if CLOB mid + Gamma agree on top market → drop if selection price < `YES_PRICE_MIN` → drop if event open interest < `OPEN_INTEREST_MIN` *(disabled by default)* → drop if spread ≥ `SPREAD_MAX` → drop if yes_gap ≤ `YES_GAP_MIN` *(disabled)* → drop buy-band high yes-gap / low early-local-time *(disabled)* → attach forecasts → if OM∩WU Δ vs bought is +1°C (or +1/+2°F) add `FORECAST_AGREE_EXTRA_SHARES` → position check (only survivors) → refresh selected market → re-check price/open-interest/spread/gap/band guards → place order at `ORDER_PRICE_SOURCE`.

City timezone groups (same as strategy insight **By city timezone**) are ranked by **win summary %** on current `trade_history.json` (opens and shares &lt; 1 excluded). Ranking uses **surviving** trades that match the full live stack (`YES_PRICE_MIN` / `YES_PRICE_MAX` / `OPEN_INTEREST_MIN` / `SPREAD_MAX` / `YES_GAP_MIN` / buy-band rules) when those fields exist — not a hard-coded city list. Timezones with win-summary denom ≤ computed `min_count` are ineligible for the skip list: `min_count` starts at `CITY_SKIP_MIN_COUNT` (default 3) and is the minimum denom among zones that already meet that floor (so sparse 1–2 trade zones, and the floor-tier itself, are never skipped). Markets whose city falls in the bottom `CITY_SKIP_BOTTOM_N` **eligible** timezone groups are skipped. The denylist is rewritten at least daily to `data/analysis/timezone_skip_denylist.json` (also on sync/enrich). The dashboard **By city timezone (surviving pool)** table uses the same filter logic in JS.

> **Note on `OPEN_INTEREST_MIN`:** the threshold is checked against the **event-level** `openInterest` from Gamma. The filter is **fail-closed** — an event with missing/unknown open interest is skipped. `0` disables the filter. Because daily event liquidity varies a lot, this is the most restrictive guard in the stack; set it lower per environment if trade volume matters more than market quality.

`SKIP_ON_EDGE` remains optional and is **off by default**. Use the history dashboard **Filter sweep** section (`enrich-trade-history`) to research stricter stacks before enabling extra filters.

Example: Gamma shows 23°C highest (44%) but book midpoint peaks on 22°C (40¢ mid on a wide spread) — **skip**, do not buy.

### Resolution sources and the forecast

The **resolution source** is where Polymarket reads the *realized* daily high from. It is **not** a forecast source — the bot only uses it to identify the resolving station.

| Resolution source | Station identified from | Realized value |
|-------------------|------------------------|----------------|
| `aviationweather.gov` (METAR) | `ids=` query param, then the `(XXXX)` code in the market description | Hourly METAR `T` group (tenths of °C), routine reports only |
| `wunderground.com` | `/history/daily/.../{ICAO}` path | Daily high from the history page |
| `weather.gov.hk` | description text | Daily high |
| `weather.gov` / `noaa.gov` | `?site=` param / path | Daily high |

The station ICAO is stored in `data/city_resolution_sources.json` and drives the **forecast** lookup:

- **Primary forecast** — Weather.com daily high for that station's ICAO.
- **Fallback** — Open-Meteo daily high at the city coordinates.
- **Second source** — Wunderground hourly page for the station (`/hourly/{ICAO}`), used for the `FORECAST_AGREE_EXTRA_SHARES` bump. This works even when the resolution source is not Wunderground.

Two details matter for correctness:

- **The station comes from the market, not the URL alone.** The description names the resolving station ("…at Denver International Airport (KDEN)…"); a city's older events may have resolved at a different site (Denver moved from `KBKF` to `KDEN`). The description code wins.
- **The forecast is requested in the market's bucket unit.** A market's buckets settle in °F or °C independently of the resolution source (METAR is always °C). Requesting a °F market's forecast in °C rounds it to the nearest degree Celsius and then converts, which shifts the forecast by up to 1°F — enough to land in the wrong 2°F-wide bucket. Measured over 58 aviationweather city/dates: **43.1%** bucket hit rate when requested in the market's unit vs **24.1%** when routed through °C.

> AviationWeather itself provides **no** daily-max-temperature forecast — TAFs carry no temperature group and there is no gridpoint endpoint. Its METAR stream is the *realized* max, which is why it is used for resolution, not prediction.

Selection snapshots in `data/selections/` include `order_price`, `order_status`, and `order_id` after the run.

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `API_NINJAS_KEY` | — | API Ninjas timezone lookup |
| `PRIVATE_KEY` | — | Wallet private key for CLOB |
| `DEPOSIT_WALLET_ADDRESS` | — | Polymarket proxy/funder address (from your profile) |
| `SIGNATURE_TYPE` | `1` | `0`=MetaMask EOA, `1`=email/Magic proxy, `2`=Gnosis Safe. Avoid `3` until SDK fix |
| `STRATEGY` | `highest_yes` | `highest_yes` or `forecast_match` |
| `SHARE_COUNT` | `10` | Shares per buy (min 5 on weather markets) |
| `FORECAST_AGREE_EXTRA_SHARES` | `0` | Extra shares when OM∩WU forecast Δ vs bought is +1°C (or +1/+2°F). `0` disables |
| `YES_PRICE_MAX` | `0.70` | Max live selection price for highest_yes (checked after price refresh) |
| `YES_PRICE_MIN` | `0.45` | Min live selection price for the shipped profit stack |
| `OPEN_INTEREST_MIN` | `0` | Min event open interest (Gamma `openInterest`); skip market if OI &lt; this value or OI is unknown (`0` disables) |
| `SPREAD_MAX` | `0.05` | Max bid–ask spread; skip market if spread ≥ this value (`0` disables) |
| `YES_GAP_MIN` | `0` | Min top−runner-up Yes gap; skip if gap ≤ this value (`0` disables — off in Tier-1) |
| `BUY_BAND_HIGH_MIN` / `BUY_BAND_HIGH_MAX` | `0.60` / `0.70` | Buy-price band `[min, max)` for stricter yes-gap rule |
| `BUY_BAND_HIGH_YES_GAP_MIN` | `0` | In high buy band, skip if yes gap ≤ this (`0` disables band rule — off in Tier-1) |
| `BUY_BAND_LOW_MIN` / `BUY_BAND_LOW_MAX` | `0.45` / `0.00` | Buy-price band `[min, max]` for early-local-time skip (band is disabled when `max` &lt; `min`) |
| `BUY_BAND_LOW_MIN_LOCAL_TIME` | `14:45` | In low buy band, skip when city local time is before this |
| `SKIP_ON_EDGE` | `false` | Optional: skip when all cooler temp buckets had Yes &lt; 1% at select time |
| `CITY_SKIP_ENABLED` | `true` | Skip markets in the worst city-timezone win summary groups |
| `CITY_SKIP_BOTTOM_N` | `7` | How many lowest win-summary city timezones to skip |
| `CITY_SKIP_MIN_COUNT` | `3` | Floor for skip eligibility; `min_count` = min denom among zones ≥ this floor; zones with denom ≤ `min_count` are never skipped |
| `SELECTION_PRICE_SOURCE` | `midpoint` | Rank markets by live book: `midpoint`, `buy_price`, `best_bid`, `best_ask`, `yes_price` |
| `ORDER_PRICE_SOURCE` | `midpoint` | Order limit price: `midpoint`, `buy_price`, `yes_price`, `best_bid`, `best_ask` |
| `ORDER_EXPIRY_MINUTES` | `25` | Minutes until unfilled orders expire (`GTD`). Set `ORDER_EXPIRY_HOURS=0` for no expiry (`GTC`). |
| `TRADING_WINDOW_START_HOUR` | `14:00` | Local time when trading opens: `14`, `14:00`, or `1400` (city timezone) |
| `TRADING_WINDOW_END_HOUR` | `16:00` | Local time when trading closes: `16`, `16:00`, or `1600` (city timezone) |
| `DRY_RUN` | `true` | Skip real order placement |
| `TELEGRAM_BOT_TOKEN` | _(empty)_ | Bot token from [@BotFather](https://t.me/BotFather); enables skip/order digests when set with chat ID |
| `TELEGRAM_CHAT_ID` | _(empty)_ | Destination chat ID (DM or group). Add both keys to Secrets Manager for Lambda |
| `TELEGRAM_NOTIFY_ENABLED` | `true` | Set `false` to disable Telegram even when credentials are present |
| `DAILY_FETCH_HOUR_UTC` | `6` | Scheduler daily fetch hour |
| `EVENT_DATE` | _(empty)_ | Default date `YYYY-MM-DD` for fetch/trade (today if empty) |
| `STOP_LOSS_DRY_RUN` | `true` | Stop-loss-only dry-run flag (independent from `DRY_RUN`) |
| `STOP_LOSS_SCHEDULE_ENABLED` | `false` | Enable/disable the AWS stop-loss scheduler (schedule is disabled by default) |
| `STOP_LOSS_ORDER_EXPIRY_MINUTES` | `13` | Stop-loss sell order expiry (independent from `ORDER_EXPIRY_MINUTES`) |
| `STOP_LOSS_PCT_FLOOR` | `10` | Stop-loss lower bound: only sell when value_pct is above this and below `STOP_LOSS_PCT` |
| `STOP_LOSS_MIN_LOCAL_TIME` | `16:30` | Stop-loss only runs at or after this local time on the event date (city timezone) |
| `SELL_WIN_DRY_RUN` | `false` | Sell-win dry-run flag (independent from `DRY_RUN` and `STOP_LOSS_DRY_RUN`) |
| `SELL_WIN_SCHEDULE_ENABLED` | `true` | Enable/disable the AWS sell-win scheduler |
| `SELL_WIN_WINDOW_START` | `15:00` | Sell-win local window start (city timezone) |
| `SELL_WIN_WINDOW_END` | `18:00` | Sell-win local window end (exclusive) |
| `SELL_WIN_TIER1_PRICE` / `TIER2_PRICE` / `TIER3_PRICE` | `0.94` / `0.96` / `0.98` | Tier floor prices for limit sell orders |

## Data layout

```
data/events_*.json           # daily event cache per date
data/selections/              # markets_yes_DATE_TIME.json snapshots
data/positions/bought_events.json
data/analysis/trade_history.json   # wallet trade ledger (from Data API activity)
data/analysis/sync_state.json
data/analysis/resolutions_cache.json  # cached winning temp per event (slim)
logs/app.log
logs/trades/                  # per-event step logs
web/                          # trade history dashboard (GitHub Pages)
```

## Trade history analysis

Builds a unified ledger of **all wallet highest-temperature market trades** from Polymarket Data API `/activity` (TRADE + REDEEM) and `/closed-positions`. Does **not** use `bought_events.json`, `sold_events.json`, or `selections/` snapshots.

```bash
# Initial backfill (last 7 days)
python -m src.main sync-trade-history --init-days 7

# Incremental sync (since last run)
python -m src.main sync-trade-history

# Skip slow CLOB price-history lookups
python -m src.main sync-trade-history --skip-price-drop

# Offline: backfill selection fields (spread, mid, gamma, yes_gap, …), filter-sweep, skipped analysis
python -m src.main enrich-trade-history
```

Output: `data/analysis/trade_history.json` with per-trade rows (date, city, temp, result, P&L, winning temp comparison, sell regret flags) plus summary, strategy insights, **filter_sweep**, and **skipped_analysis**.

**Dashboard:** https://bestwade22.github.io/polymarket-trader/web/

History dashboard sections:
- **Strategy insights** — win summary by city, spread, edge, OI, timezone, …
- **Filter sweep (≥60% OOS)** — candidate stacks with train/OOS win summary, P&L, n; recommended = loosest stack that clears ≥60% OOS. The **live stack** row mirrors what actually trades (`skip_bottom7_tz_surviving + spread_live + buy_live`, plus `oi_live` when `OPEN_INTEREST_MIN > 0`)
- **Skipped / not-bought** — `skipped_bought` reasons from `markets_yes_*` with would-have-won when resolution is known

**Simulator:** https://bestwade22.github.io/polymarket-trader/web/simulator.html

Local preview: `python3 -m http.server 8080` from repo root → http://localhost:8080/web/ (simulator: http://localhost:8080/web/simulator.html)

**GitHub Pages setup (one-time, if the URL 404s):** Settings → Pages → Build and deployment → **Source: Deploy from a branch** → branch **gh-pages** → folder **/ (root)**. The workflow pushes site files to `gh-pages` on each run (no PAT required).

| Column | Description |
|--------|-------------|
| `result` | `win`, `loss`, `sold`, or `open` |
| `win_temp_vs_bought` | Whether the winning bucket was higher/lower/same vs bought temp |
| `sold_but_would_have_won` | Sold early but bought temp matched final winner |
| `sell_value_pct` | Sell price as % of buy price (stop-loss timing analysis) |
| `final_value_usd` | Realized P&L (from closed-positions when available) |

Scheduled on AWS: `sync-trade-history` Lambda every **1 hour UTC** commits `data/analysis/*` to git.

## Strategy simulator

Offline replay of trade strategies on past highest-temperature events (no Lambda, no live orders).

```bash
# Default: last 7 days ending yesterday, STRATEGY=highest_yes
python -m src.main simulate-trades

python -m src.main simulate-trades --from 2026-07-13 --to 2026-07-19
python -m src.main simulate-trades --strategy highest_yes --yes-price-max 0.55 --spread-max 0.15
python -m src.main simulate-trades --force  # redo even if dates already simulated
```

**Flow:** for each date → load `events_YYYY-MM-DD.json` (fetch if missing) → at city-local **:15 / :45** inside the trading window → price each bucket from CLOB `/prices-history` (Polymarket chart %) → run strategy + `YES_PRICE_MAX` / `YES_PRICE_MIN` → apply `OPEN_INTEREST_MIN` (event-level, fail-closed) → apply `SPREAD_MAX` only when nearest `markets_yes_*` has spread → first pass buys `SHARE_COUNT` (100% fill at that %) → simulate sell-win tiers on the same history → else resolve win/loss via Gamma cache.

**Idempotency:** `sim_trade_history.json` stores `process_version`, `completed_dates`, and `simulated_events`. Re-running the same strategy/process skips already-completed dates; only new dates (or `--force` / bumped process version / changed strategy params) are simulated. Events marked `pending` (CLOB price history not yet fresh within 5 minutes of the sample time) are retried on the next run; that date is not marked complete until those resolve. Each run still **concludes open** sim records from `resolutions_cache.json` / Gamma once markets resolve.

**Fresh prices:** sample times still in the future, or whose CLOB Yes-% history is older than 5 minutes from the sample, are skipped — the sim does not use stale snapshots.

**Output:** `data/analysis/sim_trade_history.json`

**Dashboard:** https://bestwade22.github.io/polymarket-trader/web/simulator.html (also linked from History). Local: http://localhost:8080/web/simulator.html

GitHub Pages deploys `web/` plus `sim_trade_history.json` / `trade_history.json` / `resolutions_cache.json` on each push to `main` that touches those paths.

**Assumptions / limits:**
- Fills are 100% at historical Yes % (optimistic vs live book).
- Bid/ask/`SPREAD_MAX` only when a local `markets_yes_*` snapshot exists near the sample time; otherwise spread is ignored.
- When Gamma snapshot is missing, both CLOB mid and Gamma are set from the same history series (`gamma_proxy` badge on the simulator page).
- Price history is fetched for selection in memory; **disk cache only for bought tokens** under `data/simulation/price_cache/` (gitignored).
- One simulated buy max per event; wallet open-order / position checks are skipped.
- Parameter sweeps are out of scope for v1 (single-run CLI only).


## Cron

See [`scripts/cron.example`](scripts/cron.example).

## AWS Lambda (scheduled jobs)

Fetch and trade run on **AWS Lambda in ap-east-1** (Hong Kong), avoiding Polymarket geo-blocks (Singapore is close-only). A thin GitHub Actions workflow deploys code on push to `main`.

| Job | Schedule | What it does |
|-----|----------|--------------|
| `fetch-daily` | **00:01 HKT** daily | Fetches that day's events and commits `data/events_YYYY-MM-DD.json` plus the refreshed `data/city_resolution_sources.json` (so a brand-new city gets its station ICAO / coords for forecasting) |
| `trade-hourly` | **:15 and :45 UTC** each hour | Fetches events JSON from GitHub, skips when no event is in its local trading window; otherwise runs trade and commits `data/selections/*.json` |
| `stop-loss-check` | **Disabled (manual only)** | Stop-loss code and Lambda remain available, but the scheduler is disabled by default |
| `sell-win-check` | **Hourly (UTC)** | Sell-win scheduler; disable with `SELL_WIN_SCHEDULE_ENABLED=false` |
| `sync-trade-history` | **Every 1 hour UTC** | Syncs wallet activity to `data/analysis/trade_history.json` |

```mermaid
flowchart LR
  subgraph github [GitHub]
    Repo[polymarket-trader]
    DeployGHA[deploy-lambda.yml]
  end
  subgraph aws [AWS ap-east-1]
    EB1[Scheduler fetch 00:01 HKT]
    EB2[Scheduler hourly UTC]
    EB3[Scheduler stop-loss 15m]
    EB4[Scheduler sell-win hourly]
    LF[fetch-daily Lambda]
    LT[trade-hourly Lambda]
    LS[stop-loss-check Lambda]
    LSW[sell-win-check Lambda]
    SM[Secrets Manager]
  end
  DeployGHA -->|sam deploy| LF
  DeployGHA -->|sam deploy| LT
  DeployGHA -->|sam deploy| LS
  EB1 --> LF
  EB2 --> LT
  EB3 --> LS
  LF --> Repo
  LT --> Repo
  LS --> Repo
  SM --> LF
  SM --> LT
  SM --> LS
```

### One-time AWS setup

Full console walkthrough (steps 1–6) and region migration: **[`docs/aws-console-setup.md`](docs/aws-console-setup.md)**

| Step | What |
|------|------|
| 1 | IAM OIDC provider for GitHub |
| 2 | Deploy role trust policy |
| 3 | Deploy role permissions policy |
| 4 | GitHub variables + first deploy (GHA) |
| 5 | Secrets Manager credentials |
| 6 | Verify CloudFormation, Lambda, Scheduler |

Policy files: [`infrastructure/iam/github-deploy-trust.json`](infrastructure/iam/github-deploy-trust.json), [`infrastructure/iam/github-deploy-policy.json`](infrastructure/iam/github-deploy-policy.json).

### Manual invoke

```bash
# Fetch today's events (HKT date)
aws lambda invoke --function-name polymarket-trader-fetch-daily \
  --region ap-east-1 \
  --payload '{"date":"2026-06-27"}' out.json && cat out.json

# Trade (respects trading window gate)
aws lambda invoke --function-name polymarket-trader-trade-hourly \
  --region ap-east-1 \
  --payload '{"date":"2026-06-27"}' out.json && cat out.json

# Force trade outside window (dry-run unless DRY_RUN=false in Secrets Manager / .env)
aws lambda invoke --function-name polymarket-trader-trade-hourly \
  --region ap-east-1 \
  --payload '{"force":true,"date":"2026-06-27"}' out.json && cat out.json

# Stop-loss check (skips clone when wallet has no positions)
aws lambda invoke --function-name polymarket-trader-stop-loss-check \
  --region ap-east-1 \
  --payload '{}' out.json && cat out.json

# Sell-win check (skips clone when wallet has no positions)
aws lambda invoke --function-name polymarket-trader-sell-win-check \
  --region ap-east-1 \
  --payload '{}' out.json && cat out.json

# Optional: verify Polymarket geoblock from your machine (HK/ap-east-1 is not restricted)
python scripts/check_geoblock.py
```

### Data storage

- **Events and selections** are committed to git (`data/events_*.json`, `data/selections/*.json`) via `git add -f` from Lambda.
- **Stop-loss and sell-win runs** commit `data/positions/sold_events.json` when a sell order is placed.
- **Verbose step logs** go to CloudWatch Logs (`/aws/lambda/polymarket-trader-trade-hourly`, `...-stop-loss-check`, `...-sell-win-check`).
- **`bought_events.json`** is force-committed when live trading updates it.

### Enabling live trading

Set `DRY_RUN=false` to enable live **buy** orders (default expiry `ORDER_EXPIRY_MINUTES=25`), set `STOP_LOSS_DRY_RUN=false` to enable live **stop-loss sell** orders, and set `SELL_WIN_DRY_RUN=false` (default) for live **sell-win** limit orders. They are independent flags.

### Telegram notifications

Buy hourly digests every skip + order. Sell-win / stop-loss digests placed/sold orders, errors, and non-idle skips (routine holds like `above_threshold` / window-not-open stay in JSON only).

Sell-order rows also carry the live market price (`now <mid>`) and whether the held bucket is still the highest-Yes market of its event (`🥇 top yes` / `⚠️ not top`). The badge is omitted when the event has no comparable markets (unknown, rather than a wrong claim).

1. Message [@BotFather](https://t.me/BotFather) → `/newbot` → copy the bot token.
2. Open the bot and press **Start** once.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `"chat":{"id": ...}` → that is `TELEGRAM_CHAT_ID`.
4. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` (local) and in the Lambda Secrets Manager JSON (same keys). Optional: `TELEGRAM_NOTIFY_ENABLED=false` to disable.

### Deploy troubleshooting

**`ROLLBACK_FAILED` on `sam deploy` (Creating the required resources…)**

SAM creates a bootstrap stack `aws-sam-cli-managed-default` for the S3 artifact bucket. If the deploy role lacks `s3:TagResource` or `s3:DeleteBucket`, bucket creation fails and the stack gets stuck in `ROLLBACK_FAILED`.

**Fix (in order):**

1. **Update the deploy role policy** — attach [`infrastructure/iam/github-deploy-policy.json`](infrastructure/iam/github-deploy-policy.json) to `github-polymarket-trader-deploy` (or merge the missing actions into your existing policy). Key actions that are often missing:
   - `s3:TagResource`
   - `s3:DeleteBucket`
   - `cloudformation:ListStacks`

2. **Clean up the failed bootstrap stack** (AWS Console → **ap-east-1**):
   - **S3** → find bucket `aws-sam-cli-managed-default-samclisourcebucket-*` → empty and delete it
   - **CloudFormation** → delete stack `aws-sam-cli-managed-default` (if still present)
   - If delete is blocked, use an admin/root account — the deploy role may not have had `s3:DeleteBucket` when the stack was created

3. Re-run **Deploy Lambda** workflow

If deploy fails again, check the workflow step **Diagnose CloudFormation failure** for recent stack events.

**Orphan secret:** If you manually created `polymarket-trader/credentials` before deploy, delete it or the stack may fail on duplicate names (the template now uses an auto-generated secret name).

### Code updates

Push to `main` — [`.github/workflows/deploy-lambda.yml`](.github/workflows/deploy-lambda.yml) runs `sam build` and `sam deploy` automatically when `src/`, `lambda_handlers/`, `infrastructure/`, etc. change.


## Notes

- Polymarket may block trading from geo-restricted regions.
- Weather markets typically require `orderMinSize` of 5 shares.
- `outcomePrices` are probabilities 0.0–1.0 (0.60 = 60%).
