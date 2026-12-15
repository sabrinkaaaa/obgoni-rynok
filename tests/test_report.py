from functools import partial

import pandas as pd
import pytest

from report import axis_number, make_report, pdf_equity_chart, pdf_price_chart


def made_up_prices(days=60):
    dates = pd.date_range("2024-01-01", periods=days, freq="D")
    close = pd.Series(range(100, 100 + days), dtype=float)
    return pd.DataFrame({"date": dates, "open": close - 1, "high": close + 2,
                         "low": close - 2, "close": close})


def made_up_trades(prices):
    return pd.DataFrame({
        "buy_date": [prices["date"].iloc[5], prices["date"].iloc[40]],
        "buy_price": [105.0, 140.0],
        "sell_date": [prices["date"].iloc[20], pd.NaT],
        "sell_price": [120.0, 159.0],
        "profit": [1500.0, 1300.0],
        "profit_pct": [0.14, 0.13],
        "is_open": [False, True],
    })


def test_axis_numbers_look_russian():
    assert axis_number(700000) == "700 000"
    assert axis_number(0.4512) == "0,4512"
    assert axis_number(250.5) == "250,5"


def test_report_is_pdf_with_charts():
    prices = made_up_prices()
    equity = pd.Series(range(100, 160), index=prices["date"], dtype=float)
    table = pd.DataFrame({"Показатель": ["Доходность"], "Правило": ["+10,0 %"]})
    sections = [
        ("Настройки", ["Акция: Сбербанк (SBER)", table]),
        ("Графики", [partial(pdf_equity_chart, equity, equity * 1.1, "Счёт"),
                     partial(pdf_price_chart, prices, made_up_trades(prices), {}, "Линия", None)]),
    ]
    pdf = make_report("Обгони рынок", sections)

    assert pdf.startswith(b"%PDF")
    assert pdf.count(b"/Subtype /Image") == 2


@pytest.mark.parametrize("kind", ["Линия", "Свечи", "Бары"])
@pytest.mark.parametrize("period", [None, "W", "M"])
def test_price_chart_every_kind(kind, period):
    prices = made_up_prices()
    averages = {"Средняя за 20 дн.": pd.Series(prices["close"].rolling(20).mean().to_numpy(), index=prices["date"])}
    figure = pdf_price_chart(prices, made_up_trades(prices), averages, kind, period)
    labels = [text.get_text() for text in figure.axes[0].get_legend().get_texts()]
    assert "Средняя за 20 дн." in labels
    assert "Покупка" in labels
