import json
import re
from typing import Any, List, Optional, Tuple


def parse_float(value: Any) -> Optional[float]:
    """Parse API/CLOB price fields; treat blank strings as missing."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return float(stripped)
        except ValueError:
            return None
    return None


def parse_json_field(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def get_outcome_prices(market: dict) -> Optional[list[float]]:
    try:
        outcome_prices = parse_json_field(market.get("outcomePrices", []))
        parsed = [parse_float(p) for p in outcome_prices]
        if not parsed or any(p is None for p in parsed):
            return None
        return parsed
    except (TypeError, ValueError):
        return None


def _get_outcome_yes_price(market: dict) -> Optional[float]:
    try:
        outcome_prices = parse_json_field(market.get("outcomePrices", []))
        outcomes = parse_json_field(market.get("outcomes", []))
        for i, outcome in enumerate(outcomes):
            if str(outcome).lower() == "yes":
                return parse_float(outcome_prices[i])
    except (TypeError, ValueError, IndexError):
        return None
    return None


def get_gamma_yes_price(market: dict) -> Optional[float]:
    """Gamma outcomePrices Yes only — no CLOB midpoint fallback."""
    return _get_outcome_yes_price(market)


def _get_book_midpoint(market: dict) -> Optional[float]:
    midpoint = parse_float(market.get("midpoint"))
    if midpoint is not None:
        return midpoint
    bid = parse_float(market.get("bestBid"))
    ask = parse_float(market.get("bestAsk"))
    if bid is not None and ask is not None:
        return (bid + ask) / 2
    return None


def get_book_price(market: dict, source: Optional[str] = None) -> Optional[float]:
    """Live CLOB book price only — no Gamma outcomePrices fallback."""
    from config.settings import ORDER_PRICE_SOURCES, settings

    key = (source or settings.selection_price_source).strip().lower()
    if key not in ORDER_PRICE_SOURCES:
        raise ValueError(
            f"Unknown book price source: {key!r}. Choose from {list(ORDER_PRICE_SOURCES)}"
        )
    if key == "midpoint":
        return _get_book_midpoint(market)
    if key == "buy_price":
        return parse_float(market.get("clobBuyPrice")) or parse_float(market.get("bestAsk"))
    if key == "best_bid":
        return parse_float(market.get("bestBid"))
    if key == "best_ask":
        return parse_float(market.get("bestAsk"))
    if key == "yes_price":
        return get_yes_price(market)
    return None


def get_selection_price(market: dict, source: Optional[str] = None) -> Optional[float]:
    """Price used to rank markets; defaults to live book per SELECTION_PRICE_SOURCE."""
    return get_book_price(market, source=source)


def get_yes_price(market: dict) -> Optional[float]:
    """Current Yes probability for ranking — matches Polymarket UI % column."""
    outcome = _get_outcome_yes_price(market)
    if outcome is not None:
        return outcome
    book_mid = _get_book_midpoint(market)
    if book_mid is not None:
        return book_mid
    return parse_float(market.get("lastTradePrice"))


def apply_live_prices(market: dict, live: dict) -> dict:
    """Merge CLOB live order book prices into a market dict."""
    updated = dict(market)
    if live.get("best_bid") is not None:
        updated["bestBid"] = live["best_bid"]
    if live.get("best_ask") is not None:
        updated["bestAsk"] = live["best_ask"]
    if live.get("clob_buy_price") is not None:
        updated["clobBuyPrice"] = live["clob_buy_price"]
    if live.get("midpoint") is not None:
        updated["midpoint"] = live["midpoint"]
    # lastTradePrice kept for logging only; get_yes_price uses outcomePrices / book midpoint
    return updated


def get_market_version(market: dict) -> str:
    """Protocol version of a Gamma market: "v2" (Polymarket Protocol V2) or "v1" (CTF).

    Protocol V2 markets settle through ExchangeV3 and use EIP-712 domain
    version "3"; CTF markets use the V2 exchange contracts with domain "2".
    """
    version = str(market.get("version") or "").strip().lower()
    return version if version == "v2" else "v1"


def is_v2_market(market: dict) -> bool:
    """True when the market is a Polymarket Protocol V2 market."""
    return get_market_version(market) == "v2"


def get_position_id(market: dict) -> Optional[str]:
    """Yes-outcome position id of a Protocol V2 market (None for CTF markets).

    Gamma exposes V2 positions under ``positionIds``; for these markets the
    ids equal the CLOB token ids, so the token id is used as a fallback.
    """
    if not is_v2_market(market):
        return None
    try:
        position_ids = parse_json_field(market.get("positionIds", []))
        if position_ids:
            return str(position_ids[0])
    except (TypeError, ValueError, IndexError):
        pass
    return get_yes_token_id(market)


def get_yes_token_id(market: dict) -> Optional[str]:
    try:
        token_ids = parse_json_field(market.get("clobTokenIds", []))
        return str(token_ids[0]) if token_ids else None
    except (TypeError, ValueError, IndexError):
        return None


def get_trading_asset_id(market: dict) -> Optional[str]:
    """Asset id used to trade a market: Protocol V2 position id, else CTF token id."""
    return get_position_id(market) or get_yes_token_id(market)


def get_order_price(market: dict, source: Optional[str] = None) -> Optional[float]:
    """Limit price for buy orders; source from ORDER_PRICE_SOURCE env (default midpoint)."""
    from config.settings import ORDER_PRICE_SOURCES, settings

    key = (source or settings.order_price_source).strip().lower()
    if key not in ORDER_PRICE_SOURCES:
        raise ValueError(
            f"Unknown ORDER_PRICE_SOURCE: {key!r}. Choose from {list(ORDER_PRICE_SOURCES)}"
        )
    if key in ("midpoint", "buy_price", "best_bid", "best_ask"):
        return get_book_price(market, source=key)
    if key == "yes_price":
        return get_yes_price(market)
    return None


def get_buy_price(market: dict) -> Optional[float]:
    clob_buy = parse_float(market.get("clobBuyPrice"))
    if clob_buy is not None:
        return clob_buy
    best_ask = parse_float(market.get("bestAsk"))
    if best_ask is not None:
        return best_ask
    last_trade = parse_float(market.get("lastTradePrice"))
    if last_trade is not None:
        return last_trade
    return get_yes_price(market)


def get_sell_price(market: dict) -> Optional[float]:
    """Limit price for sell orders — midpoint first, then best bid."""
    midpoint = _get_book_midpoint(market)
    if midpoint is not None:
        return midpoint
    return parse_float(market.get("bestBid"))


def get_order_min_size(market: dict) -> int:
    return int(market.get("orderMinSize") or 5)


def get_tick_size(market: dict) -> str:
    tick = market.get("orderPriceMinTickSize")
    if tick is not None:
        return str(tick)
    return "0.01"


def is_neg_risk(market: dict) -> bool:
    return bool(market.get("negRisk", False))


def parse_temperature_bucket(group_item_title: str) -> Optional[Tuple[int, Optional[int], str]]:
    """Parse groupItemTitle or market question into (low, high, unit). high is None for open-ended buckets."""
    title = (group_item_title or "").strip()
    unit = "F" if "°F" in title or "F" in title else "C"

    below_match = re.search(r"(\d+)[°]?[FC]\s+or\s+below", title, re.IGNORECASE)
    if below_match:
        return int(below_match.group(1)), None, unit

    above_match = re.search(r"(\d+)[°]?[FC]\s+or\s+higher", title, re.IGNORECASE)
    if above_match:
        return int(above_match.group(1)), None, unit

    range_match = re.search(r"(\d+)-(\d+)[°]?[FC]", title, re.IGNORECASE)
    if range_match:
        return int(range_match.group(1)), int(range_match.group(2)), unit

    single_match = re.search(r"(\d+)[°]?[FC]\s*$", title, re.IGNORECASE)
    if single_match:
        temp = int(single_match.group(1))
        return temp, temp, unit

    question_match = re.search(r"be\s+(\d+)[°]?([FC])\b", title, re.IGNORECASE)
    if question_match:
        temp = int(question_match.group(1))
        unit = question_match.group(2).upper()
        return temp, temp, unit

    return None


def market_unit(markets: List[dict]) -> Optional[str]:
    """Unit ("F" or "C") of the market's temperature buckets, if determinable.

    The bucket labels carry the unit the market settles in (e.g. "48-49°F" vs
    "11°C"), which is not always the unit the resolution source reports in.
    The market's own unit is what a forecast must be expressed in to be
    compared against the buckets.
    """
    for market in markets or []:
        if not isinstance(market, dict):
            continue
        title = market.get("groupItemTitle") or ""
        if "°F" in title:
            return "F"
        if "°C" in title:
            return "C"
    return None


def market_unit_from_title(title: str) -> Optional[str]:
    """Unit ("F"/"C") of a single temperature bucket label, e.g. '48-49°F'."""
    text = (title or "").strip()
    if "°F" in text:
        return "F"
    if "°C" in text:
        return "C"
    return None


def extract_temp_label(title: str) -> str:
    """Human-readable temperature bucket from groupItemTitle or market question."""
    raw = (title or "").strip()
    if not raw:
        return ""
    bucket = parse_temperature_bucket(raw)
    if not bucket:
        return raw
    low, high, unit = bucket
    sym = f"°{unit}"
    lower = raw.lower()
    if high is None and "or below" in lower:
        return f"{low}{sym} or below"
    if high is None and "or higher" in lower:
        return f"{low}{sym} or higher"
    if high is not None and high != low:
        return f"{low}-{high}{sym}"
    return f"{low}{sym}"


def temp_bucket_sort_value(bucket: Optional[Tuple[int, Optional[int], str]]) -> Optional[int]:
    """Numeric value for comparing temperature buckets (uses low bound)."""
    if not bucket:
        return None
    low, _high, _unit = bucket
    return low


def compare_temp_buckets(
    bought_title: str, winning_title: str
) -> str:
    """Return higher, lower, same, or unknown comparing two bucket labels."""
    bought = parse_temperature_bucket(bought_title)
    winning = parse_temperature_bucket(winning_title)
    bought_val = temp_bucket_sort_value(bought)
    winning_val = temp_bucket_sort_value(winning)
    if bought_val is None or winning_val is None:
        return "unknown"
    if bought_val == winning_val:
        return "same"
    if winning_val > bought_val:
        return "higher"
    return "lower"


def get_spread(market: dict) -> Optional[float]:
    """CLOB bid–ask spread (ask − bid). None if either side missing or ask < bid."""
    bid = parse_float(market.get("bestBid"))
    ask = parse_float(market.get("bestAsk"))
    if bid is None or ask is None or ask < bid:
        return None
    return round(ask - bid, 4)


def market_price_snapshot(market: dict) -> dict:
    """All live price fields for a market, for logging and selection output."""
    best_bid = market.get("bestBid")
    best_ask = market.get("bestAsk")
    clob_buy = market.get("clobBuyPrice")
    last_trade = market.get("lastTradePrice")
    return {
        "yes_price": get_yes_price(market),
        "selection_price": get_selection_price(market),
        "buy_price": get_buy_price(market),
        "order_price": get_order_price(market),
        "best_bid": parse_float(best_bid),
        "best_ask": parse_float(best_ask),
        "spread": get_spread(market),
        "clob_buy_price": parse_float(clob_buy),
        "last_trade_price": parse_float(last_trade),
        "midpoint": parse_float(market.get("midpoint")),
        "outcomePrices": get_outcome_prices(market),
    }


def match_temp_to_market(markets: List[dict], temp_f: int) -> Optional[dict]:
    """Map integer Fahrenheit to the matching temperature bucket market."""
    for market in markets:
        title = market.get("groupItemTitle", "")
        if temp_matches_bucket(float(temp_f), title, temp_is_f=True):
            return market
    return None


def temp_matches_bucket(
    temp: float,
    bucket_title: str,
    *,
    temp_is_f: bool,
) -> Optional[bool]:
    """True if `temp` falls in the bucket label; None if bucket unparsable."""
    bucket = parse_temperature_bucket(bucket_title or "")
    if not bucket:
        return None
    low, high, unit = bucket
    if unit == "F":
        value = float(temp) if temp_is_f else float(temp) * 9.0 / 5.0 + 32.0
    else:
        value = float(temp) if not temp_is_f else (float(temp) - 32.0) * 5.0 / 9.0
    value_i = int(round(value))
    title = (bucket_title or "").lower()
    if "or below" in title:
        return value_i <= low
    if "or higher" in title:
        return value_i >= low
    if high is not None:
        return low <= value_i <= high
    return value_i == low


def forecast_matches_winning_temp(
    winning_temp: Optional[str],
    *,
    forecast_temp_c: Optional[float] = None,
    forecast_temp_f: Optional[float] = None,
) -> Optional[bool]:
    """Whether Open-Meteo/WU forecast falls in the event's winning temp bucket."""
    if not winning_temp:
        return None
    if forecast_temp_c is not None:
        return temp_matches_bucket(float(forecast_temp_c), winning_temp, temp_is_f=False)
    if forecast_temp_f is not None:
        return temp_matches_bucket(float(forecast_temp_f), winning_temp, temp_is_f=True)
    return None


def forecast_temp_as_c(
    *,
    forecast_temp_c: Optional[float] = None,
    forecast_temp_f: Optional[float] = None,
) -> Optional[float]:
    """Normalize a forecast to Celsius (prefers explicit °C)."""
    if forecast_temp_c is not None:
        try:
            return float(forecast_temp_c)
        except (TypeError, ValueError):
            return None
    if forecast_temp_f is not None:
        try:
            return (float(forecast_temp_f) - 32.0) * 5.0 / 9.0
        except (TypeError, ValueError):
            return None
    return None


def winning_temp_midpoint_c(winning_temp: Optional[str]) -> Optional[float]:
    """Winning bucket midpoint in °C (open-ended buckets use the bound)."""
    bucket = parse_temperature_bucket(winning_temp or "")
    if not bucket:
        return None
    low, high, unit = bucket
    mid = float(low) if high is None else (float(low) + float(high)) / 2.0
    if unit == "F":
        return (mid - 32.0) * 5.0 / 9.0
    return mid


def forecast_vs_result_delta_c(
    winning_temp: Optional[str],
    *,
    forecast_temp_c: Optional[float] = None,
    forecast_temp_f: Optional[float] = None,
) -> Optional[float]:
    """Forecast daily high − winning bucket midpoint, in °C.

    Positive = forecast ran hot vs the resolved result.
    """
    fc = forecast_temp_as_c(
        forecast_temp_c=forecast_temp_c, forecast_temp_f=forecast_temp_f
    )
    mid = winning_temp_midpoint_c(winning_temp)
    if fc is None or mid is None:
        return None
    return round(fc - mid, 2)
