import pandas as pd
import pytest

import prices as prices_module
from prices import check_prices, find_big_jumps


def make_prices(closes, dates=None):
    if dates is None:
        dates = pd.date_range("2024-01-01", periods=len(closes), freq="D")
    return pd.DataFrame({
        "date": pd.to_datetime(dates),
        "open": closes,
        "high": closes,
        "low": closes,
        "close": closes,
        "volume": 1000,
    })


def test_good_prices_pass():
    check_prices(make_prices([100.0, 101.0, 99.5]))


def test_duplicate_dates():
    prices = make_prices([100.0, 101.0], dates=["2024-01-01", "2024-01-01"])
    with pytest.raises(ValueError, match="повторяющиеся"):
        check_prices(prices)


def test_dates_out_of_order():
    prices = make_prices([100.0, 101.0], dates=["2024-01-02", "2024-01-01"])
    with pytest.raises(ValueError, match="не по порядку"):
        check_prices(prices)


def test_empty_price():
    with pytest.raises(ValueError, match="пустые"):
        check_prices(make_prices([100.0, None, 101.0]))


def test_zero_price():
    with pytest.raises(ValueError, match="нулевые"):
        check_prices(make_prices([100.0, 0.0, 101.0]))


def test_big_jump_found():
    prices = make_prices([100.0, 101.0, 1.0, 1.1])
    assert find_big_jumps(prices) == [pd.Timestamp("2024-01-03").date()]


def test_download_reads_all_pages(monkeypatch):
    columns = ["open", "close", "high", "low", "value", "volume", "begin", "end"]
    pages = [
        [[10, 11, 12, 9, 0, 5, "2024-01-01 00:00:00", "2024-01-01 23:59:59"],
         [11, 12, 13, 10, 0, 6, "2024-01-02 00:00:00", "2024-01-02 23:59:59"]],
        [[12, 13, 14, 11, 0, 7, "2024-01-03 00:00:00", "2024-01-03 23:59:59"]],
        [],
    ]

    class FakeResponse:
        def __init__(self, data):
            self.data = data

        def raise_for_status(self):
            pass

        def json(self):
            return {"candles": {"columns": columns, "data": self.data}}

    requested_starts = []

    def fake_get(url, params, timeout, verify):
        requested_starts.append(params["start"])
        return FakeResponse(pages[len(requested_starts) - 1])

    monkeypatch.setattr(prices_module.requests, "get", fake_get)
    result = prices_module.download_prices("SBER")

    assert requested_starts == [0, 2, 3]
    assert list(result.columns) == ["date", "open", "high", "low", "close", "volume"]
    assert list(result["close"]) == [11, 12, 13]
