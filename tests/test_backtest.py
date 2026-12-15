import math

import numpy as np
import pandas as pd
import pytest

from backtest import (buy_and_hold, max_drawdown, metrics, run_backtest,
                      run_periods, sharpe_ratio, split_periods)
from rules import PRESETS, condition_met, side_signal


def make_prices(opens, closes, start="2024-01-01"):
    return pd.DataFrame({
        "date": pd.date_range(start, periods=len(opens), freq="D"),
        "open": [float(x) for x in opens],
        "close": [float(x) for x in closes],
    })


def signal(values):
    return pd.Series(values, dtype=bool)


def random_prices(days=1500, seed=1):
    # Выдуманные цены только для тестов: случайное блуждание от 100.
    rng = np.random.default_rng(seed)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, days)))
    opens = closes * (1 + rng.normal(0, 0.005, days))
    return make_prices(opens, closes, start="2019-01-01")


def test_trade_counted_by_hand():
    # День 0: сигнал на покупку. День 1: покупаем по открытию 10.
    # День 2: сигнал на продажу. День 3: продаём по открытию 12.
    prices = make_prices(opens=[9, 10, 11, 12, 13], closes=[9.5, 10.5, 11.5, 12.5, 13.5])
    result = run_backtest(prices,
                          signal([1, 0, 0, 0, 0]), signal([0, 0, 1, 0, 0]),
                          cash=1000, fee=0)
    trades = result["trades"]

    assert len(trades) == 1
    assert trades.loc[0, "buy_date"] == prices.loc[1, "date"]
    assert trades.loc[0, "buy_price"] == 10
    assert trades.loc[0, "sell_date"] == prices.loc[3, "date"]
    assert trades.loc[0, "sell_price"] == 12
    assert trades.loc[0, "profit"] == pytest.approx(200)
    # Счёт по дням: деньги, 100 акций по закрытию 10.5 и 11.5, потом снова деньги.
    assert list(result["equity"]) == pytest.approx([1000, 1050, 1150, 1200, 1200])


def test_fee_taken_twice():
    prices = make_prices(opens=[9, 10, 11, 12, 13], closes=[9, 10, 11, 12, 13])
    result = run_backtest(prices,
                          signal([1, 0, 0, 0, 0]), signal([0, 0, 1, 0, 0]),
                          cash=1000, fee=0.01)
    # Покупка: на 1000 рублей с комиссией 1 %. Продажа: минус ещё 1 %.
    expected = 1000 / (10 * 1.01) * 12 * 0.99
    assert result["equity"].iloc[-1] == pytest.approx(expected)


def change_after_open(prices, day):
    # Меняем всё, что становится известно после открытия дня day:
    # закрытия с этого дня и открытия со следующего.
    changed = prices.copy()
    factor = np.random.default_rng(day).uniform(0.5, 1.5, len(prices) - day)
    changed.loc[day:, "close"] *= factor
    changed.loc[day + 1:, "open"] *= factor[1:]
    return changed


def run_rule(prices, buy, sell):
    return run_backtest(prices, side_signal(prices, buy), side_signal(prices, sell),
                        cash=1000, fee=0.0005)


def side(join, *conditions):
    return {"join": join, "conditions": list(conditions)}


def trades_until(result, date):
    trades = []
    for t in result["trades"].itertuples():
        if t.buy_date <= date:
            sold = pd.notna(t.sell_date) and t.sell_date <= date
            trades.append((t.buy_date, t.buy_price, t.sell_date if sold else None,
                           t.sell_price if sold else None))
    return trades


@pytest.mark.parametrize("buy, sell", [
    (side("all", ("above_sma", 20)), side("all", ("below_sma", 20))),
    (side("all", ("new_high", 20)), side("all", ("new_low", 10))),
    (side("all", ("rsi_below", 30)), side("all", ("rsi_above", 70))),
    (side("all", ("above_sma", 50), ("rsi_below", 70)),
     side("any", ("below_sma", 50), ("new_low", 10))),
    (side("all", ("short_above_long", 50)), side("all", ("short_below_long", 50))),
    (side("all", ("below_lower_band", 20)), side("all", ("above_sma", 20))),
    (side("all", ("winter_months", None)), side("all", ("summer_months", None))),
])
def test_no_look_ahead(buy, sell):
    # Проверяем каждый день: подглядывание видно только в дни, когда правило
    # принимает решение, а заранее неизвестно, какие это дни.
    prices = random_prices(days=600)
    before = run_rule(prices, buy, sell)
    for day in range(30, len(prices)):
        after = run_rule(change_after_open(prices, day), buy, sell)
        # Счёт до вчерашнего дня совпадает до копейки.
        assert list(before["equity"][:day]) == list(after["equity"][:day])
        # Сделки сегодняшнего утра решены по вчерашнему закрытию, поэтому тоже совпадают.
        date = prices.loc[day, "date"]
        assert trades_until(before, date) == trades_until(after, date)


def test_max_drawdown():
    equity = pd.Series([100.0, 120.0, 90.0, 130.0, 65.0])
    assert max_drawdown(equity) == pytest.approx(-0.5)


def test_sharpe_ratio():
    # Дневные доходности: +10 %, -10 %, +10 %. Среднее 1/30,
    # дисперсия выборки ((1/15)^2 * 2 + (2/15)^2) / 2 = 1/75.
    equity = pd.Series([100.0, 110.0, 99.0, 108.9])
    expected = (1 / 30) / math.sqrt(1 / 75) * math.sqrt(252)
    assert sharpe_ratio(equity, 252) == pytest.approx(expected)


def test_period_without_trades():
    prices = make_prices(opens=[10, 11, 12, 11], closes=[10, 11, 12, 11])
    result = run_backtest(prices, signal([0, 0, 0, 0]), signal([0, 0, 0, 0]),
                          cash=1000, fee=0.0005)
    values = metrics(result)
    assert values == {"total_return": 0, "sharpe": 0, "max_drawdown": 0, "trades": 0}


def test_open_trade_at_the_end():
    prices = make_prices(opens=[10, 10, 11, 12], closes=[10, 11, 12, 15])
    result = run_backtest(prices, signal([1, 0, 0, 0]), signal([0, 0, 0, 0]),
                          cash=1000, fee=0)
    trades = result["trades"]
    assert len(trades) == 1
    assert bool(trades.loc[0, "is_open"])
    assert pd.isna(trades.loc[0, "sell_date"])
    # 100 акций по последнему закрытию 15.
    assert trades.loc[0, "profit"] == pytest.approx(500)
    assert result["equity"].iloc[-1] == pytest.approx(1500)


def test_sell_wins_when_both_signals():
    prices = make_prices(opens=[10, 11, 12], closes=[10, 11, 12])
    result = run_backtest(prices, signal([1, 0, 0]), signal([1, 0, 0]),
                          cash=1000, fee=0)
    assert len(result["trades"]) == 0


def test_buy_and_hold():
    prices = make_prices(opens=[10, 11, 12], closes=[10.5, 11.5, 13])
    result = buy_and_hold(prices, cash=1010, fee=0.01)
    # На 1010 рублей с комиссией 1 % покупаем ровно 100 акций по 10.
    assert result["equity"].iloc[-1] == pytest.approx(1300)
    assert len(result["trades"]) == 1


def test_old_and_new_periods_do_not_overlap():
    prices = random_prices()
    old, new = split_periods(prices)
    assert not (old & new).any()
    assert (old | new).all()
    assert prices["date"][old].max() < prices["date"][new].min()
    new_days = (prices["date"][new].max() - prices["date"][new].min()).days
    assert 2 * 365 - 5 <= new_days <= 2 * 365 + 1


def test_periods_start_with_cash():
    prices = random_prices()
    buy = condition_met(prices, "above_sma", 20)
    sell = condition_met(prices, "below_sma", 20)
    results = run_periods(prices, buy, sell, cash=100_000, fee=0.0005)
    for period in ["old", "new"]:
        assert results[period]["rule"]["equity"].iloc[0] == 100_000


@pytest.mark.parametrize("name", list(PRESETS))
def test_every_preset_trades(name):
    prices = random_prices()
    result = run_rule(prices, PRESETS[name]["buy"], PRESETS[name]["sell"])
    assert len(result["trades"]) > 0


def test_sell_in_may_trades_by_calendar():
    # Решение по закрытию первого торгового дня месяца, сделка по открытию следующего дня.
    prices = random_prices(days=800)
    rule = PRESETS["Продавай в мае"]
    trades = run_rule(prices, rule["buy"], rule["sell"])["trades"]
    closed = trades[~trades["is_open"]]
    # История начинается 1 января, зимой: первая покупка сразу, на второй день.
    assert trades["buy_date"].iloc[0] == pd.Timestamp("2019-01-02")
    assert set(trades["buy_date"].iloc[1:].dt.strftime("%m-%d")) == {"11-02"}
    assert set(closed["sell_date"].dt.strftime("%m-%d")) == {"05-02"}
