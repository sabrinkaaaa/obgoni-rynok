import pandas as pd
import pytest

from rules import (CONDITIONS, LONG_SMA, PRESETS, condition_met, lower_band, rsi,
                   rule_lines, side_signal, sma)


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


def test_conditions_joined_with_and_or():
    prices = make_prices([10, 10, 10, 13, 7, 7])
    # Цена выше средней за 3 дня: только день 3. Цена на новом максимуме за 2 дня: только день 3.
    # Цена ниже средней за 3 дня: дни 4 и 5.
    conditions = [("above_sma", 3), ("below_sma", 3)]
    assert list(side_signal(prices, {"join": "all", "conditions": conditions})) == [False] * 6
    assert list(side_signal(prices, {"join": "any", "conditions": conditions})) == [
        False, False, False, True, True, True]
    both = [("above_sma", 3), ("new_high", 2)]
    assert list(side_signal(prices, {"join": "all", "conditions": both})) == [
        False, False, False, True, False, False]


def test_short_average_against_long():
    # Средняя за 200 дней появляется только на 200-й день (индекс 199).
    # День 199: обе средние равны 10. День 200: короткая за 3 дня (10+10+5)/3 = 8,33,
    # длинная (199*10 + 5)/200 = 9,975 - короткая ниже.
    prices = make_prices([10] * LONG_SMA + [5, 5, 5])
    above = condition_met(prices, "short_above_long", 3)
    below = condition_met(prices, "short_below_long", 3)
    assert not above.any()
    assert list(below[LONG_SMA - 1:]) == [False, True, True, True]
    assert not below[:LONG_SMA].any()

    rising = make_prices([10] * LONG_SMA + [15])
    assert condition_met(rising, "short_above_long", 3).iloc[-1]


def test_lower_band_counted_by_hand():
    # Средняя 3, отклонение по всем 5 дням: sqrt((4+1+0+1+4)/5) = sqrt(2).
    result = lower_band(pd.Series([1.0, 2.0, 3.0, 4.0, 5.0]), 5)
    assert result.isna().sum() == 4
    assert result.iloc[-1] == pytest.approx(3 - 2 * 2 ** 0.5)


def test_price_below_lower_band():
    # 19 дней по 10, потом 9: средняя 9,95, отклонение 0,218, нижняя полоса 9,51.
    prices = make_prices([10] * 19 + [9])
    assert list(condition_met(prices, "below_lower_band", 20)) == [False] * 19 + [True]
    # Если цена не менялась, полосы сходятся к средней и цена не ниже полосы.
    assert not condition_met(make_prices([10] * 25), "below_lower_band", 20).any()


def test_sell_in_may_months():
    prices = pd.DataFrame({"date": pd.date_range("2024-01-01", "2024-12-31", freq="D")})
    prices["close"] = 10.0
    winter = condition_met(prices, "winter_months", None)
    summer = condition_met(prices, "summer_months", None)
    months = prices["date"].dt.month
    assert set(months[winter]) == {11, 12, 1, 2, 3, 4}
    assert set(months[summer]) == {5, 6, 7, 8, 9, 10}
    # 30 апреля ещё держим, 1 мая уже продаём.
    assert winter[prices["date"] == "2024-04-30"].item()
    assert summer[prices["date"] == "2024-05-01"].item()


def test_date_conditions_have_no_setting():
    assert CONDITIONS["winter_months"]["setting"] is None
    assert PRESETS["Продавай в мае"]["buy"]["conditions"] == [("winter_months", None)]


def test_rule_lines_for_chart():
    close = pd.Series([float(x) for x in range(1, 260)])
    assert list(rule_lines(close, PRESETS["Пересечение средних"])) == [
        "Средняя за 50 дн.", "Средняя за 200 дн."]
    assert list(rule_lines(close, PRESETS["Полосы Боллинджера"])) == [
        "Нижняя полоса за 20 дн.", "Средняя за 20 дн."]
    assert rule_lines(close, PRESETS["Продавай в мае"]) == {}


def test_unknown_condition():
    with pytest.raises(ValueError):
        condition_met(make_prices([1, 2]), "moon_phase", 1)
