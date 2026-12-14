import os
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SELECTIONS_DIR = DATA_DIR / "selections"
POSITIONS_DIR = DATA_DIR / "positions"
ANALYSIS_DIR = DATA_DIR / "analysis"
RESOLUTIONS_CACHE_FILE = ANALYSIS_DIR / "resolutions_cache.json"
TRADE_HISTORY_FILE = ANALYSIS_DIR / "trade_history.json"
TIMEZONE_SKIP_DENYLIST_FILE = ANALYSIS_DIR / "timezone_skip_denylist.json"
SIM_TRADE_HISTORY_FILE = ANALYSIS_DIR / "sim_trade_history.json"
SIMULATION_DIR = DATA_DIR / "simulation"
SIM_PRICE_CACHE_DIR = SIMULATION_DIR / "price_cache"
SYNC_STATE_FILE = ANALYSIS_DIR / "sync_state.json"
LOGS_DIR = PROJECT_ROOT / "logs"
TRADES_LOG_DIR = LOGS_DIR / "trades"
BOUGHT_EVENTS_FILE = POSITIONS_DIR / "bought_events.json"
SOLD_EVENTS_FILE = POSITIONS_DIR / "sold_events.json"
CITY_COORDS_FILE = DATA_DIR / "city_coords.json"
CITY_TIMEZONES_FILE = DATA_DIR / "city_timezones.json"
CITY_RESOLUTION_SOURCES_FILE = DATA_DIR / "city_resolution_sources.json"

load_dotenv(PROJECT_ROOT / ".env")

GAMMA_API_BASE = "https://gamma-api.polymarket.com"
CLOB_HOST = "https://clob.polymarket.com"
CHAIN_ID = 137
API_NINJAS_BASE = "https://api.api-ninjas.com/v1/timezone"

ORDER_PRICE_SOURCES = ("yes_price", "buy_price", "best_bid", "best_ask", "midpoint")
SELECTION_PRICE_SOURCES = ORDER_PRICE_SOURCES


def _normalize_price_source(raw: str, *, allowed: tuple[str, ...], env_name: str) -> str:
    key = raw.strip().lower()
    if key not in allowed:
        raise ValueError(f"Invalid {env_name}={raw!r}. Choose from {list(allowed)}")
    return key


def _normalize_order_price_source(raw: str) -> str:
    return _normalize_price_source(raw, allowed=ORDER_PRICE_SOURCES, env_name="ORDER_PRICE_SOURCE")


def _normalize_selection_price_source(raw: str) -> str:
    return _normalize_price_source(
        raw, allowed=SELECTION_PRICE_SOURCES, env_name="SELECTION_PRICE_SOURCE"
    )


def events_file_for_date(target: Optional[date] = None) -> Path:
    """Path to dated events cache, e.g. data/events_2026-06-14.json."""
    d = target or date.today()
    return DATA_DIR / f"events_{d.isoformat()}.json"


def parse_event_date(value: Optional[str] = None) -> date:
    """Parse YYYY-MM-DD from CLI/env, defaulting to today."""
    raw = value or os.getenv("EVENT_DATE") or os.getenv("FETCH_DATE")
    if raw:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    return date.today()


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _parse_trading_window_time(raw: str, env_name: str, *, allow_hour_24: bool) -> tuple[int, int]:
    """Parse local time as (hour, minute). Accepts 12, 12:30, or 1230."""
    text = raw.strip()
    if ":" in text:
        parts = text.split(":", 1)
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            raise ValueError(
                f"Invalid {env_name}={raw!r}. Use hour (12), HH:MM (12:30), or HHMM (1230)"
            )
        hour, minute = int(parts[0]), int(parts[1])
    elif text.isdigit() and len(text) == 4:
        hour, minute = int(text[:2]), int(text[2:])
    elif text.isdigit() and len(text) <= 2:
        hour, minute = int(text), 0
    else:
        raise ValueError(
            f"Invalid {env_name}={raw!r}. Use hour (12), HH:MM (12:30), or HHMM (1230)"
        )

    max_hour = 24 if allow_hour_24 else 23
    if not (0 <= hour <= max_hour):
        raise ValueError(f"{env_name} hour must be 0–{max_hour}, got {hour}")
    if not (0 <= minute <= 59):
        raise ValueError(f"{env_name} minute must be 0–59, got {minute}")
    if hour == 24 and minute != 0:
        raise ValueError(f"{env_name}=24:00 is the latest valid end time")
    return hour, minute


def _minutes_since_midnight(hour: int, minute: int) -> int:
    return hour * 60 + minute


def _parse_trading_window_bounds() -> tuple[int, int, int, int]:
    start_h, start_m = _parse_trading_window_time(
        os.getenv("TRADING_WINDOW_START_HOUR", "14:00"),
        "TRADING_WINDOW_START_HOUR",
        allow_hour_24=False,
    )
    end_h, end_m = _parse_trading_window_time(
        os.getenv("TRADING_WINDOW_END_HOUR", "16:00"),
        "TRADING_WINDOW_END_HOUR",
        allow_hour_24=True,
    )
    if _minutes_since_midnight(end_h, end_m) <= _minutes_since_midnight(start_h, start_m):
        raise ValueError(
            f"TRADING_WINDOW_END ({end_h:02d}:{end_m:02d}) must be after "
            f"TRADING_WINDOW_START ({start_h:02d}:{start_m:02d})"
        )
    return start_h, start_m, end_h, end_m


_trading_window_start_h, _trading_window_start_m, _trading_window_end_h, _trading_window_end_m = (
    _parse_trading_window_bounds()
)


def _parse_stop_loss_min_local_time() -> tuple[int, int]:
    hour, minute = _parse_trading_window_time(
        os.getenv("STOP_LOSS_MIN_LOCAL_TIME", "16:30"),
        "STOP_LOSS_MIN_LOCAL_TIME",
        allow_hour_24=False,
    )
    return hour, minute


_stop_loss_min_local_h, _stop_loss_min_local_m = _parse_stop_loss_min_local_time()


def _parse_buy_band_low_min_local_time() -> tuple[int, int]:
    hour, minute = _parse_trading_window_time(
        os.getenv("BUY_BAND_LOW_MIN_LOCAL_TIME", "14:45"),
        "BUY_BAND_LOW_MIN_LOCAL_TIME",
        allow_hour_24=False,
    )
    return hour, minute


_buy_band_low_min_local_h, _buy_band_low_min_local_m = _parse_buy_band_low_min_local_time()


def _parse_sell_win_window_bounds() -> tuple[int, int, int, int]:
    start_h, start_m = _parse_trading_window_time(
        os.getenv("SELL_WIN_WINDOW_START", "15:00"),
        "SELL_WIN_WINDOW_START",
        allow_hour_24=False,
    )
    end_h, end_m = _parse_trading_window_time(
        os.getenv("SELL_WIN_WINDOW_END", "18:00"),
        "SELL_WIN_WINDOW_END",
        allow_hour_24=True,
    )
    if _minutes_since_midnight(end_h, end_m) <= _minutes_since_midnight(start_h, start_m):
        raise ValueError(
            f"SELL_WIN_WINDOW_END ({end_h:02d}:{end_m:02d}) must be after "
            f"SELL_WIN_WINDOW_START ({start_h:02d}:{start_m:02d})"
        )
    return start_h, start_m, end_h, end_m


def _parse_sell_win_tier_time(env_name: str, default: str) -> tuple[int, int]:
    return _parse_trading_window_time(
        os.getenv(env_name, default),
        env_name,
        allow_hour_24=False,
    )


_sell_win_window_start_h, _sell_win_window_start_m, _sell_win_window_end_h, _sell_win_window_end_m = (
    _parse_sell_win_window_bounds()
)
_sell_win_tier1_start_h, _sell_win_tier1_start_m = _parse_sell_win_tier_time(
    "SELL_WIN_TIER1_START", "15:00"
)
_sell_win_tier1_expire_h, _sell_win_tier1_expire_m = _parse_sell_win_tier_time(
    "SELL_WIN_TIER1_EXPIRE_BEFORE", "15:55"
)
_sell_win_tier2_start_h, _sell_win_tier2_start_m = _parse_sell_win_tier_time(
    "SELL_WIN_TIER2_START", "16:00"
)
_sell_win_tier2_expire_h, _sell_win_tier2_expire_m = _parse_sell_win_tier_time(
    "SELL_WIN_TIER2_EXPIRE_BEFORE", "16:55"
)
_sell_win_tier3_start_h, _sell_win_tier3_start_m = _parse_sell_win_tier_time(
    "SELL_WIN_TIER3_START", "17:00"
)
_sell_win_tier3_expire_h, _sell_win_tier3_expire_m = _parse_sell_win_tier_time(
    "SELL_WIN_TIER3_EXPIRE_BEFORE", "17:55"
)


def _parse_order_expiry_hours() -> float:
    mins = os.getenv("ORDER_EXPIRY_MINUTES")
    if mins is not None and mins.strip():
        return float(mins.strip()) / 60.0
    hours = os.getenv("ORDER_EXPIRY_HOURS")
    if hours is not None and hours.strip():
        return float(hours.strip())
    return 25.0 / 60.0


def _parse_stop_loss_order_expiry_hours() -> float:
    mins = os.getenv("STOP_LOSS_ORDER_EXPIRY_MINUTES")
    if mins is not None and mins.strip():
        return float(mins.strip()) / 60.0
    return 13.0 / 60.0


def _parse_optional_int(name: str) -> Optional[int]:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return None
    return int(raw.strip())


class Settings:
    api_ninjas_key: str = os.getenv("API_NINJAS_KEY", "")
    private_key: str = os.getenv("PRIVATE_KEY", "")
    deposit_wallet_address: str = os.getenv("DEPOSIT_WALLET_ADDRESS", "")
    signature_type: int = int(os.getenv("SIGNATURE_TYPE", "1"))
    strategy: str = os.getenv("STRATEGY", "highest_yes")
    share_count: int = int(os.getenv("SHARE_COUNT", "10"))
    # Extra shares when OM∩WU forecast Δ vs bought is +1°C (or +1/+2°F). 0 = off.
    forecast_agree_extra_shares: int = int(
        os.getenv("FORECAST_AGREE_EXTRA_SHARES", "0")
    )
    yes_price_max: float = float(os.getenv("YES_PRICE_MAX", "0.70"))
    # Tier-1 live stack: skip_bottom7_tz_surviving + spread<0.05 + buy>=0.45.
    # The extra guards (yes-gap / buy bands) are disabled by default and only
    # re-enabled via env.
    yes_price_min: float = float(os.getenv("YES_PRICE_MIN", "0.45"))
    # Minimum event open interest required to trade (0 = disabled).
    open_interest_min: float = float(os.getenv("OPEN_INTEREST_MIN", "0"))
    # Spread guard: SPREAD_MAX <= 0 disables it.
    # Stack: skip_bottom7_tz_surviving + spread<0.05 + buy>=0.45
    spread_max: float = float(os.getenv("SPREAD_MAX", "0.05"))
    # Skip when top Yes − runner-up Yes is at or below this (0 = disabled).
    yes_gap_min: float = float(os.getenv("YES_GAP_MIN", "0"))
    # Buy-price band [high_min, high_max): require stricter yes gap (0 gap disables).
    buy_band_high_min: float = float(os.getenv("BUY_BAND_HIGH_MIN", "0.60"))
    buy_band_high_max: float = float(os.getenv("BUY_BAND_HIGH_MAX", "0.70"))
    buy_band_high_yes_gap_min: float = float(os.getenv("BUY_BAND_HIGH_YES_GAP_MIN", "0"))
    # Buy-price band [low_min, low_max]: skip when city local time is before cutoff.
    # Band is disabled when max < min (Tier-1 default: 0.00 < 0.45 → disabled).
    buy_band_low_min: float = float(os.getenv("BUY_BAND_LOW_MIN", "0.45"))
    buy_band_low_max: float = float(os.getenv("BUY_BAND_LOW_MAX", "0.00"))
    buy_band_low_min_local_hour: int = _buy_band_low_min_local_h
    buy_band_low_min_local_minute: int = _buy_band_low_min_local_m
    # Skip cool-edge buckets when enabled (optional; off by default).
    skip_on_edge: bool = _env_bool("SKIP_ON_EDGE", False)
    selection_price_source: str = _normalize_selection_price_source(
        os.getenv("SELECTION_PRICE_SOURCE", "midpoint")
    )
    order_price_source: str = _normalize_order_price_source(
        os.getenv("ORDER_PRICE_SOURCE", "midpoint")
    )
    order_expiry_hours: float = _parse_order_expiry_hours()
    stop_loss_order_expiry_hours: float = _parse_stop_loss_order_expiry_hours()
    trading_window_start_hour: int = _trading_window_start_h
    trading_window_start_minute: int = _trading_window_start_m
    trading_window_end_hour: int = _trading_window_end_h
    trading_window_end_minute: int = _trading_window_end_m
    dry_run: bool = _env_bool("DRY_RUN", True)
    stop_loss_dry_run: bool = _env_bool("STOP_LOSS_DRY_RUN", True)
    stop_loss_schedule_enabled: bool = _env_bool("STOP_LOSS_SCHEDULE_ENABLED", False)
    daily_fetch_hour_utc: int = int(os.getenv("DAILY_FETCH_HOUR_UTC", "6"))
    event_date: str = os.getenv("EVENT_DATE", "")  # YYYY-MM-DD override; empty = today
    stop_loss_pct: float = float(os.getenv("STOP_LOSS_PCT", "50"))
    stop_loss_pct_floor: float = float(os.getenv("STOP_LOSS_PCT_FLOOR", "10"))
    stop_loss_sell_shares: Optional[int] = _parse_optional_int("STOP_LOSS_SELL_SHARES")
    stop_loss_event_slug_marker: str = os.getenv(
        "STOP_LOSS_EVENT_SLUG_MARKER", "highest-temperature-in-"
    )
    stop_loss_min_local_hour: int = _stop_loss_min_local_h
    stop_loss_min_local_minute: int = _stop_loss_min_local_m
    sell_win_dry_run: bool = _env_bool("SELL_WIN_DRY_RUN", False)
    sell_win_schedule_enabled: bool = _env_bool("SELL_WIN_SCHEDULE_ENABLED", True)
    sell_win_window_start_hour: int = _sell_win_window_start_h
    sell_win_window_start_minute: int = _sell_win_window_start_m
    sell_win_window_end_hour: int = _sell_win_window_end_h
    sell_win_window_end_minute: int = _sell_win_window_end_m
    sell_win_tier1_start_hour: int = _sell_win_tier1_start_h
    sell_win_tier1_start_minute: int = _sell_win_tier1_start_m
    sell_win_tier1_price: float = float(os.getenv("SELL_WIN_TIER1_PRICE", "0.94"))
    sell_win_tier1_expire_before_hour: int = _sell_win_tier1_expire_h
    sell_win_tier1_expire_before_minute: int = _sell_win_tier1_expire_m
    sell_win_tier2_start_hour: int = _sell_win_tier2_start_h
    sell_win_tier2_start_minute: int = _sell_win_tier2_start_m
    sell_win_tier2_price: float = float(os.getenv("SELL_WIN_TIER2_PRICE", "0.96"))
    sell_win_tier2_expire_before_hour: int = _sell_win_tier2_expire_h
    sell_win_tier2_expire_before_minute: int = _sell_win_tier2_expire_m
    sell_win_tier3_start_hour: int = _sell_win_tier3_start_h
    sell_win_tier3_start_minute: int = _sell_win_tier3_start_m
    sell_win_tier3_price: float = float(os.getenv("SELL_WIN_TIER3_PRICE", "0.98"))
    sell_win_tier3_expire_before_hour: int = _sell_win_tier3_expire_h
    sell_win_tier3_expire_before_minute: int = _sell_win_tier3_expire_m
    sell_win_event_slug_marker: str = os.getenv(
        "SELL_WIN_EVENT_SLUG_MARKER", "highest-temperature-in-"
    )
    sell_win_sell_shares: Optional[int] = _parse_optional_int("SELL_WIN_SELL_SHARES")
    city_skip_enabled: bool = _env_bool("CITY_SKIP_ENABLED", True)
    city_skip_bottom_n: int = int(os.getenv("CITY_SKIP_BOTTOM_N", "7"))
    # Timezones with win-summary denom <= computed min_count are ineligible for bottom-N skip.
    # Floor starts at this value; min_count = min(denom among zones with denom >= floor).
    city_skip_min_count: int = int(os.getenv("CITY_SKIP_MIN_COUNT", "3"))
    data_api_base: str = os.getenv("DATA_API_BASE", "https://data-api.polymarket.com")
    # Telegram digests for buy skips/orders and sell-win / stop-loss runs.
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")
    # Default on when credentials are present; set TELEGRAM_NOTIFY_ENABLED=false to disable.
    telegram_notify_enabled: bool = _env_bool("TELEGRAM_NOTIFY_ENABLED", True)
    # Weather.com frontend key. It is published (not secret) but rotates; when
    # unset the client scrapes the current key from wunderground.com on a 401.
    weather_com_api_key: str = os.getenv("WEATHER_COM_API_KEY", "")


settings = Settings()


def ensure_dirs() -> None:
    for path in (
        DATA_DIR,
        SELECTIONS_DIR,
        POSITIONS_DIR,
        ANALYSIS_DIR,
        SIMULATION_DIR,
        SIM_PRICE_CACHE_DIR,
        LOGS_DIR,
        TRADES_LOG_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)
