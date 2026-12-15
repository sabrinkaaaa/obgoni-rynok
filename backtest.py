import numpy as np
import pandas as pd

# Последние TEST_YEARS лет истории скрыты: на них правило проверяется в самом конце.
TEST_YEARS = 2

TRADE_COLUMNS = ["buy_date", "buy_price", "sell_date", "sell_price",
                 "profit", "profit_pct", "is_open"]


def split_periods(prices):
    border = prices["date"].iloc[-1] - pd.DateOffset(years=TEST_YEARS)
    is_new = prices["date"] > border
    return ~is_new, is_new


def run_backtest(prices, buy_signal, sell_signal, cash, fee):
    opens = prices["open"].to_numpy()
    closes = prices["close"].to_numpy()
    dates = list(prices["date"])
    buy = buy_signal.to_numpy()
    sell = sell_signal.to_numpy()

    start_cash = cash
    shares = 0.0
    order = None
    trades = []
    equity = []
    for i in range(len(prices)):
        # Решение принято вчера по цене закрытия, а сделка проходит сегодня по цене
        # открытия. Так при решении программа не знает цену, по которой купит.
        if order == "buy":
            shares = cash / (opens[i] * (1 + fee))
            trades.append({"buy_date": dates[i], "buy_price": opens[i],
                           "cost": cash, "is_open": False})
            cash = 0.0
        elif order == "sell":
            cash = shares * opens[i] * (1 - fee)
            trades[-1].update(sell_date=dates[i], sell_price=opens[i], value=cash)
            shares = 0.0
        order = None

        holding = shares > 0
        # Если в один день сработали оба условия, продажа главнее.
        if holding and sell[i]:
            order = "sell"
        elif not holding and buy[i] and not sell[i]:
            order = "buy"

        equity.append(cash + shares * closes[i])

    # Акция осталась на руках: оцениваем по последней цене закрытия, без продажи.
    if shares > 0:
        trades[-1].update(sell_date=pd.NaT, sell_price=closes[-1],
                          value=shares * closes[-1], is_open=True)

    return {
        "equity": pd.Series(equity, index=prices["date"].to_numpy()),
        "trades": make_trades_table(trades),
        "cash": start_cash,
    }


def buy_and_hold(prices, cash, fee):
    shares = cash / (prices["open"].iloc[0] * (1 + fee))
    equity = shares * prices["close"].to_numpy()
    trade = {
        "buy_date": prices["date"].iloc[0], "buy_price": prices["open"].iloc[0],
        "sell_date": pd.NaT, "sell_price": prices["close"].iloc[-1],
        "cost": cash, "value": equity[-1], "is_open": True,
    }
    return {
        "equity": pd.Series(equity, index=prices["date"].to_numpy()),
        "trades": make_trades_table([trade]),
        "cash": cash,
    }


def make_trades_table(trades):
    if not trades:
        # Те же типы столбцов, что у непустой таблицы. Иначе фильтр по is_open
        # на пустой таблице pandas принимает за список столбцов.
        empty = pd.DataFrame(columns=TRADE_COLUMNS)
        return empty.astype({"buy_date": "datetime64[ns]", "sell_date": "datetime64[ns]",
                             "buy_price": float, "sell_price": float, "profit": float,
                             "profit_pct": float, "is_open": bool})
    table = pd.DataFrame(trades)
    table["sell_date"] = pd.to_datetime(table["sell_date"])
    table["profit"] = table["value"] - table["cost"]
    table["profit_pct"] = table["value"] / table["cost"] - 1
    return table[TRADE_COLUMNS]


def trading_days_per_year(dates):
    # Считаем по данным, а не берём 252: на Мосбирже с 2025 года есть торги
    # по выходным, и в разные годы число торговых дней разное.
    years = (dates[-1] - dates[0]).days / 365.25
    return (len(dates) - 1) / years


def sharpe_ratio(equity, days_per_year):
    # Безрисковая ставка принята за 0.
    returns = equity.pct_change().dropna()
    if returns.std() == 0:
        return 0.0
    return returns.mean() / returns.std() * np.sqrt(days_per_year)


def max_drawdown(equity):
    return (equity / equity.cummax() - 1).min()


def metrics(result):
    equity = result["equity"]
    return {
        "total_return": equity.iloc[-1] / result["cash"] - 1,
        "sharpe": sharpe_ratio(equity, trading_days_per_year(equity.index)),
        "max_drawdown": max_drawdown(equity),
        "trades": len(result["trades"]),
    }


def run_periods(prices, buy_signal, sell_signal, cash, fee):
    # Сигналы посчитаны по всей истории, поэтому в начале нового периода
    # средние и RSI уже известны. Будущих цен в них нет: rolling смотрит только назад.
    old, new = split_periods(prices)
    results = {}
    for name, mask in [("old", old), ("new", new)]:
        period = prices[mask]
        results[name] = {
            "rule": run_backtest(period, buy_signal[mask], sell_signal[mask], cash, fee),
            "hold": buy_and_hold(period, cash, fee),
        }
    return results
