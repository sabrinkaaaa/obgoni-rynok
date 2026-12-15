import pandas as pd
import pytest

from charts import chart_html, equity_chart_data, price_chart_data
from test_report import made_up_prices, made_up_trades


def averages_of(prices):
    return {"Средняя за 20 дн.": pd.Series(prices["close"].rolling(20).mean().to_numpy(), index=prices["date"])}


@pytest.mark.parametrize("kind, chart_type", [("Линия", "Line"), ("Свечи", "Candlestick"),
                                              ("Бары", "Bar")])
@pytest.mark.parametrize("period", [None, "W", "M"])
def test_price_chart_every_kind(kind, chart_type, period):
    prices = made_up_prices()
    data = price_chart_data(prices, made_up_trades(prices), averages_of(prices), kind, period, "")
    price, average = data["series"]
    assert price["type"] == chart_type
    assert average["name"] == "Средняя за 20 дн."

    # Все точки и сделки стоят на датах свечей, иначе библиотека раздвинет свечи.
    times = [point["time"] for point in price["data"]]
    assert {point["time"] for point in average["data"]} <= set(times)
    marker_times = [marker["time"] for marker in data["markers"]]
    assert set(marker_times) <= set(times)
    assert marker_times == sorted(marker_times)
    # Две покупки и одна продажа: вторая сделка ещё открыта.
    assert [marker["shape"] for marker in data["markers"]].count("arrowUp") == 2
    assert [marker["shape"] for marker in data["markers"]].count("arrowDown") == 1


def test_trades_after_period_are_not_marked():
    history = made_up_prices()
    # На графике первые 15 дней: продажа на 21-й день и вторая покупка в него не попали.
    data = price_chart_data(history[:15], made_up_trades(history), {}, "Свечи", None, "")
    assert [marker["shape"] for marker in data["markers"]] == ["arrowUp"]


def test_trade_notes_for_legend():
    prices = made_up_prices()
    data = price_chart_data(prices, made_up_trades(prices), {}, "Свечи", None, "")
    note = data["notes"]["2024-01-06"][0]
    assert (note["name"], note["date"], note["price"]) == ("Покупка", "06.01.2024", 105.0)


def test_cheap_stock_shows_four_digits():
    prices = made_up_prices()
    prices[["open", "high", "low", "close"]] /= 1000
    data = price_chart_data(prices, made_up_trades(prices), {}, "Линия", None, "")
    assert data["digits"] == 4


def test_chart_works_without_internet():
    prices = made_up_prices()
    equity = pd.Series(range(100, 160), index=prices["date"], dtype=float)
    data = equity_chart_data(equity, equity * 1.1, "Счёт</script>")
    assert [line["name"] for line in data["series"]] == ["Правило", "Купил и держи"]

    html = chart_html(data)
    # Библиотека вставлена в страницу целиком, ничего не загружается с других сайтов.
    assert "<script src" not in html
    assert "TradingView Lightweight Charts" in html
    # Текст из данных не закрывает тег script раньше времени.
    assert html.count("</script>") == 3
