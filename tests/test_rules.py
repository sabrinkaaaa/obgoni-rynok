import pandas as pd
import pytest

from rules import condition_met, rsi, sma


def make_prices(closes):
    return pd.DataFrame({"close": [float(c) for c in closes]})


def test_sma():
    result = sma(pd.Series([1.0, 2.0, 3.0, 4.0, 5.0]), 3)
    assert result.isna().sum() == 2
    assert list(result[2:]) == [2.0, 3.0, 4.0]


def test_rsi_counted_by_hand():
    # Изменения: +1, -1, +2, -1. Период 2.
    # День 2: средний рост (1+0)/2 = 0.5, среднее падение (0+1)/2 = 0.5, RSI = 50.
    # День 3: рост (0.5*1 + 2)/2 = 1.25, падение (0.5*1 + 0)/2 = 0.25, RSI = 100 - 100/6.
    # День 4: рост (1.25 + 0)/2 = 0.625, падение (0.25 + 1)/2 = 0.625, RSI = 50.
    result = rsi(pd.Series([10.0, 11.0, 10.0, 12.0, 11.0]), period=2)
    assert result.isna().sum() == 2
    assert result[2] == pytest.approx(50)
    assert result[3] == pytest.approx(100 - 100 / 6)
    assert result[4] == pytest.approx(50)


def test_rsi_only_growth_is_100():
    result = rsi(pd.Series([float(x) for x in range(1, 30)]))
    assert result.iloc[-1] == pytest.approx(100)


def test_rsi_only_fall_is_0():
    result = rsi(pd.Series([float(x) for x in range(30, 1, -1)]))
    assert result.iloc[-1] == pytest.approx(0)


def test_price_above_and_below_sma():
    prices = make_prices([10, 10, 10, 13, 7])
    assert list(condition_met(prices, "above_sma", 3)) == [False, False, False, True, False]
    assert list(condition_met(prices, "below_sma", 3)) == [False, False, False, False, True]


def test_new_high_uses_only_previous_days():
    prices = make_prices([5, 7, 6, 7, 8])
    # День 3: цена 7 равна прошлому максимуму 7, это ещё не новый максимум.
    assert list(condition_met(prices, "new_high", 2)) == [False, False, False, False, True]


def test_new_low():
    prices = make_prices([5, 4, 6, 3, 4])
    assert list(condition_met(prices, "new_low", 2)) == [False, False, False, True, False]


def test_unknown_condition():
    with pytest.raises(ValueError):
        condition_met(make_prices([1, 2]), "moon_phase", 1)
