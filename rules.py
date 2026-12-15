import numpy as np
import pandas as pd

RSI_PERIOD = 14

CONDITIONS = {
    "above_sma": {"name": "Цена выше средней", "setting": "Дней в средней",
                  "min": 2, "max": 250, "default": 20},
    "below_sma": {"name": "Цена ниже средней", "setting": "Дней в средней",
                  "min": 2, "max": 250, "default": 20},
    "new_high": {"name": "Цена на новом максимуме", "setting": "За сколько дней",
                 "min": 2, "max": 250, "default": 20},
    "new_low": {"name": "Цена на новом минимуме", "setting": "За сколько дней",
                "min": 2, "max": 250, "default": 10},
    "rsi_below": {"name": "RSI ниже уровня", "setting": "Уровень RSI",
                  "min": 5, "max": 95, "default": 30},
    "rsi_above": {"name": "RSI выше уровня", "setting": "Уровень RSI",
                  "min": 5, "max": 95, "default": 70},
}

PRESETS = {
    "Средняя цена (SMA)": {"buy": ("above_sma", 20), "sell": ("below_sma", 20)},
    "Пробой максимума": {"buy": ("new_high", 20), "sell": ("new_low", 10)},
    "Покупка на падении (RSI)": {"buy": ("rsi_below", 30), "sell": ("rsi_above", 70)},
}
DEFAULT_PRESET = "Средняя цена (SMA)"


def sma(close, days):
    return close.rolling(days).mean()


def rsi(close, period=RSI_PERIOD):
    change = close.diff().to_numpy()
    gain = np.clip(change, 0, None)
    loss = np.clip(-change, 0, None)

    avg_gain = np.full(len(close), np.nan)
    avg_loss = np.full(len(close), np.nan)
    if len(close) > period:
        # Сглаживание Уайлдера: первое значение - простое среднее за period дней,
        # дальше каждое новое изменение входит с весом 1/period.
        avg_gain[period] = gain[1:period + 1].mean()
        avg_loss[period] = loss[1:period + 1].mean()
        for i in range(period + 1, len(close)):
            avg_gain[i] = (avg_gain[i - 1] * (period - 1) + gain[i]) / period
            avg_loss[i] = (avg_loss[i - 1] * (period - 1) + loss[i]) / period

    # Если падений не было, деление на ноль даёт бесконечность и RSI = 100.
    strength = pd.Series(avg_gain, index=close.index) / pd.Series(avg_loss, index=close.index)
    return 100 - 100 / (1 + strength)


def condition_met(prices, condition, value):
    # Пока индикатор не посчитан (начало истории), сравнение с NaN даёт False,
    # то есть условие не выполняется.
    close = prices["close"]
    if condition == "above_sma":
        return close > sma(close, value)
    if condition == "below_sma":
        return close < sma(close, value)
    # Сегодняшнюю цену сравниваем только с предыдущими днями, поэтому shift(1).
    if condition == "new_high":
        return close > close.shift(1).rolling(value).max()
    if condition == "new_low":
        return close < close.shift(1).rolling(value).min()
    if condition == "rsi_below":
        return rsi(close) < value
    if condition == "rsi_above":
        return rsi(close) > value
    raise ValueError(f"Неизвестное условие: {condition}")
