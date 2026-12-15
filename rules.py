import numpy as np
import pandas as pd

RSI_PERIOD = 14
LONG_SMA = 200
BOLLINGER_WIDTH = 2
WINTER_MONTHS = [11, 12, 1, 2, 3, 4]

CONDITIONS = {
    "above_sma": {"name": "Цена выше средней", "setting": "Дней в средней",
                  "min": 2, "max": 250, "default": 20},
    "below_sma": {"name": "Цена ниже средней", "setting": "Дней в средней",
                  "min": 2, "max": 250, "default": 20},
    "short_above_long": {"name": f"Короткая средняя выше средней за {LONG_SMA} дней",
                         "setting": "Дней в короткой средней",
                         "min": 2, "max": LONG_SMA - 1, "default": 50},
    "short_below_long": {"name": f"Короткая средняя ниже средней за {LONG_SMA} дней",
                         "setting": "Дней в короткой средней",
                         "min": 2, "max": LONG_SMA - 1, "default": 50},
    "new_high": {"name": "Цена на новом максимуме", "setting": "За сколько дней",
                 "min": 2, "max": 250, "default": 20},
    "new_low": {"name": "Цена на новом минимуме", "setting": "За сколько дней",
                "min": 2, "max": 250, "default": 10},
    "below_lower_band": {"name": "Цена ниже нижней полосы Боллинджера",
                         "setting": "Дней в средней", "min": 2, "max": 250, "default": 20},
    "rsi_below": {"name": "RSI ниже уровня", "setting": "Уровень RSI",
                  "min": 5, "max": 95, "default": 30},
    "rsi_above": {"name": "RSI выше уровня", "setting": "Уровень RSI",
                  "min": 5, "max": 95, "default": 70},
    # Условия по дате: настройки нет, поэтому и числа в правиле нет (None).
    "winter_months": {"name": "Месяц с ноября по апрель", "setting": None, "default": None},
    "summer_months": {"name": "Месяц с мая по октябрь", "setting": None, "default": None},
}

# Покупка и продажа задаются списком условий и связкой между ними:
# "all" - должны выполниться все условия (И), "any" - хотя бы одно (ИЛИ).
MAX_CONDITIONS = 3
JOINS = {"all": "И: все условия", "any": "ИЛИ: хотя бы одно"}


def simple_rule(buy, sell):
    return {"buy": {"join": "all", "conditions": [buy]},
            "sell": {"join": "all", "conditions": [sell]}}


PRESETS = {
    "Средняя цена (SMA)": simple_rule(("above_sma", 20), ("below_sma", 20)),
    "Пробой максимума": simple_rule(("new_high", 20), ("new_low", 10)),
    "Покупка на падении (RSI)": simple_rule(("rsi_below", 30), ("rsi_above", 70)),
    "Пересечение средних": simple_rule(("short_above_long", 50), ("short_below_long", 50)),
    # Средняя линия полос Боллинджера - это обычная средняя за те же 20 дней.
    "Полосы Боллинджера": simple_rule(("below_lower_band", 20), ("above_sma", 20)),
    "Продавай в мае": simple_rule(("winter_months", None), ("summer_months", None)),
}
DEFAULT_PRESET = "Средняя цена (SMA)"


def sma(close, days):
    return close.rolling(days).mean()


def lower_band(close, days):
    # Боллинджер считает отклонение по всем N дням окна, а не как оценку
    # по выборке, поэтому ddof=0.
    return sma(close, days) - BOLLINGER_WIDTH * close.rolling(days).std(ddof=0)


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
    if condition == "short_above_long":
        return sma(close, value) > sma(close, LONG_SMA)
    if condition == "short_below_long":
        return sma(close, value) < sma(close, LONG_SMA)
    if condition == "below_lower_band":
        return close < lower_band(close, value)
    # Сегодняшнюю цену сравниваем только с предыдущими днями, поэтому shift(1).
    if condition == "new_high":
        return close > close.shift(1).rolling(value).max()
    if condition == "new_low":
        return close < close.shift(1).rolling(value).min()
    if condition == "rsi_below":
        return rsi(close) < value
    if condition == "rsi_above":
        return rsi(close) > value
    if condition in ("winter_months", "summer_months"):
        winter = prices["date"].dt.month.isin(WINTER_MONTHS)
        return winter if condition == "winter_months" else ~winter
    raise ValueError(f"Неизвестное условие: {condition}")


def side_signal(prices, side):
    signals = pd.concat([condition_met(prices, condition, value)
                         for condition, value in side["conditions"]], axis=1)
    if side["join"] == "all":
        return signals.all(axis=1)
    return signals.any(axis=1)


def rule_lines(close, rule):
    # Линии, по которым правило принимает решения: их рисуем на графике цены.
    lines = {}
    for side in rule.values():
        for condition, value in side["conditions"]:
            if condition in ("above_sma", "below_sma", "short_above_long", "short_below_long"):
                lines[f"Средняя за {value} дн."] = sma(close, value)
            if condition in ("short_above_long", "short_below_long"):
                lines[f"Средняя за {LONG_SMA} дн."] = sma(close, LONG_SMA)
            if condition == "below_lower_band":
                lines[f"Нижняя полоса за {value} дн."] = lower_band(close, value)
    return lines
