"""Tests for Polymarket Protocol V2 (ExchangeV3) order routing."""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.trade.executor import _build_order_args, _build_order_options
from src.trade.strategies.base import MarketSelection
from src.utils.market_parser import (
    get_market_version,
    get_position_id,
    get_trading_asset_id,
    get_yes_token_id,
    is_v2_market,
)

V2_POSITION_ID = "1145930097619655639553452436750042180234829455581589161839835239015939834624"
V1_TOKEN_ID = "37829671649456783086006498888190174876860954148606454621189935360267741292821"


def _v2_market() -> dict:
    return {
        "id": "7552639",
        "groupItemTitle": "7°C",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["0.62", "0.38"]',
        "clobTokenIds": f'["{V2_POSITION_ID}"]',
        "positionIds": f'["{V2_POSITION_ID}"]',
        "version": "v2",
        "negRisk": False,
        "orderMinSize": 5,
        "orderPriceMinTickSize": "0.001",
    }


def _v1_market() -> dict:
    return {
        "id": "2512768",
        "groupItemTitle": "92-93°F",
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["0.54", "0.46"]',
        "clobTokenIds": f'["{V1_TOKEN_ID}"]',
        "version": "v1",
        "negRisk": True,
        "orderMinSize": 5,
        "orderPriceMinTickSize": "0.01",
    }


# --- market_parser helpers ---


def test_v2_market_detected_by_version_field():
    assert get_market_version(_v2_market()) == "v2"
    assert is_v2_market(_v2_market()) is True


def test_missing_version_defaults_to_v1():
    market = {"id": "1", "clobTokenIds": f'["{V1_TOKEN_ID}"]'}
    assert get_market_version(market) == "v1"
    assert is_v2_market(market) is False


def test_v1_market_has_no_position_id():
    assert get_position_id(_v1_market()) is None


def test_v2_market_exposes_position_id():
    assert get_position_id(_v2_market()) == V2_POSITION_ID


def test_trading_asset_id_prefers_position_id():
    assert get_trading_asset_id(_v2_market()) == V2_POSITION_ID
    assert get_trading_asset_id(_v1_market()) == V1_TOKEN_ID


def test_yes_token_id_still_readable_for_v2():
    assert get_yes_token_id(_v2_market()) == V2_POSITION_ID


def test_position_id_falls_back_to_token_id_when_field_missing():
    # For V2 markets position ids and CLOB token ids are the same value.
    market = {"id": "1", "version": "v2", "clobTokenIds": f'["{V2_POSITION_ID}"]'}
    assert get_position_id(market) == V2_POSITION_ID


# --- order argument routing ---


class _FakeOrderArgs:
    """Mimics the SDK's OrderArgs signature (token_id and position_id)."""

    def __init__(self, token_id=None, price=None, size=None, position_id=None):
        self.kwargs = {
            "token_id": token_id,
            "price": price,
            "size": size,
            "position_id": position_id,
        }


class _FakeOptions:
    """Mimics the SDK's PartialCreateOrderOptions signature (tick_size, neg_risk, version)."""

    def __init__(self, tick_size=None, neg_risk=None, version=None):
        self.kwargs = {
            "tick_size": tick_size,
            "neg_risk": neg_risk,
            "version": version,
        }


def test_v2_order_uses_position_id_not_token_id():
    order_kwargs = {"token_id": V2_POSITION_ID, "price": 0.4, "size": 5.0}
    args = _build_order_args(_FakeOrderArgs, order_kwargs, position_id=V2_POSITION_ID)
    assert args.kwargs["position_id"] == V2_POSITION_ID
    assert args.kwargs["token_id"] is None


def test_v1_order_keeps_token_id():
    order_kwargs = {"token_id": V1_TOKEN_ID, "price": 0.4, "size": 5.0}
    args = _build_order_args(_FakeOrderArgs, order_kwargs, position_id=None)
    assert args.kwargs["token_id"] == V1_TOKEN_ID
    assert args.kwargs["position_id"] is None


def test_v2_options_request_exchange_v3():
    opts = _build_order_options(
        _FakeOptions,
        tick_size="0.001",
        neg_risk=True,
        is_v2=True,
        position_id=V2_POSITION_ID,
    )
    assert opts.kwargs["version"] == 3
    assert opts.kwargs["neg_risk"] is False


def test_v1_options_keep_neg_risk():
    opts = _build_order_options(
        _FakeOptions,
        tick_size="0.01",
        neg_risk=True,
        is_v2=False,
        position_id=None,
    )
    assert opts.kwargs["version"] is None
    assert opts.kwargs["neg_risk"] is True


def test_v2_without_position_id_does_not_force_version_3():
    opts = _build_order_options(
        _FakeOptions,
        tick_size="0.001",
        neg_risk=True,
        is_v2=True,
        position_id=None,
    )
    assert opts.kwargs["version"] is None


# --- MarketSelection ---


def _selection(**kwargs) -> MarketSelection:
    base = dict(
        event_id="1498985",
        city="Madrid",
        market_id="7552639",
        group_item_title="7°C",
        yes_price=0.62,
        yes_token_id=V2_POSITION_ID,
        buy_price=0.62,
        share_count=5,
        neg_risk=False,
        tick_size="0.001",
        order_min_size=5,
        strategy="highest_yes",
    )
    base.update(kwargs)
    return MarketSelection(**base)


def test_selection_is_not_v2_without_position_id():
    assert _selection().is_v2 is False


def test_selection_is_v2_with_position_id():
    assert _selection(position_id=V2_POSITION_ID).is_v2 is True


def test_selection_to_dict_includes_position_id_for_v2():
    data = _selection(position_id=V2_POSITION_ID).to_dict()
    assert data["position_id"] == V2_POSITION_ID
    assert data["market_version"] == "v2"


def test_selection_to_dict_omits_position_id_for_v1():
    data = _selection().to_dict()
    assert "position_id" not in data
    assert "market_version" not in data


if __name__ == "__main__":
    test_v2_market_detected_by_version_field()
    test_missing_version_defaults_to_v1()
    test_v1_market_has_no_position_id()
    test_v2_market_exposes_position_id()
    test_trading_asset_id_prefers_position_id()
    test_yes_token_id_still_readable_for_v2()
    test_position_id_falls_back_to_token_id_when_field_missing()
    test_v2_order_uses_position_id_not_token_id()
    test_v1_order_keeps_token_id()
    test_v2_options_request_exchange_v3()
    test_v1_options_keep_neg_risk()
    test_v2_without_position_id_does_not_force_version_3()
    test_selection_is_not_v2_without_position_id()
    test_selection_is_v2_with_position_id()
    test_selection_to_dict_includes_position_id_for_v2()
    test_selection_to_dict_omits_position_id_for_v1()
    print("All tests passed.")
