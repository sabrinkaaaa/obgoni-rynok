from datetime import date
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from prices import STOCKS

APP = str(Path(__file__).parent.parent / "app.py")


def start_app():
    return AppTest.from_file(APP, default_timeout=60).run()


def test_app_opens_with_default_rule():
    app = start_app()
    assert not app.exception
    assert app.selectbox(key="preset").value == "Средняя цена (SMA)"
    assert [metric.label for metric in app.metric] == [
        "Доходность", "Коэффициент Шарпа", "Максимальная просадка", "Число сделок"]
    assert len(app.success) + len(app.error) == 1


def test_rule_without_trades():
    app = start_app()
    # RSI ниже 5 на дневных ценах Сбербанка не бывает, сделок не будет.
    app.selectbox(key="buy_condition_0").set_value("rsi_below").run()
    app.number_input(key="buy_value_0").set_value(5).run()
    assert not app.exception
    assert app.metric[3].value == "0"


def stocks_table(app):
    return next(table.value for table in app.table if "Акция" in table.value.columns)


def test_check_on_new_data():
    app = start_app()
    assert not app.warning
    assert len(stocks_table(app)) == len(STOCKS)
    assert not any(column.startswith("Новые") for column in stocks_table(app).columns)

    app.button(key="check").click().run()
    assert not app.exception
    assert "Новые данные" in [header.value for header in app.subheader]
    assert "Новые: обогнало" in stocks_table(app).columns
    assert len(app.metric) == 8
    assert app.info[0].value.startswith("Результат")
    assert not app.warning

    # После проверки правило изменили: нужно предупредить.
    app.number_input(key="buy_value_0").set_value(50).run()
    assert "уже видели новые данные" in app.warning[0].value


def test_user_chooses_stocks():
    app = start_app()
    app.multiselect(key="tickers").set_value(["SBER", "GAZP", "LKOH"]).run()
    assert not app.exception
    assert list(stocks_table(app)["Акция"]) == ["Сбербанк (SBER)", "Газпром (GAZP)", "Лукойл (LKOH)"]

    app.button(key="select_all").click().run()
    assert app.multiselect(key="tickers").value == list(STOCKS)
    assert len(stocks_table(app)) == len(STOCKS)

    app.multiselect(key="tickers").set_value([]).run()
    assert not app.exception
    assert "Акции для сравнения не выбраны." in [text.value for text in app.markdown]


def test_price_chart_settings():
    app = start_app()
    # До проверки ползунок периода не заходит в скрытые новые данные.
    hidden_end = app.slider[0].max
    for kind, timeframe in [("Свечи", "Неделя"), ("Бары", "Месяц"), ("Линия", "Квартал")]:
        app.radio(key="chart_kind").set_value(kind)
        app.radio(key="timeframe").set_value(timeframe).run()
        assert not app.exception
    app.slider[0].set_value((date(2020, 1, 1), date(2020, 6, 30))).run()
    assert not app.exception

    app.button(key="check").click().run()
    assert app.slider[0].max > hidden_end


def test_several_conditions():
    app = start_app()
    app.button(key="buy_add").click().run()
    assert not app.exception
    assert app.selectbox(key="preset").value == "Своё правило"
    app.selectbox(key="buy_condition_1").set_value("rsi_below").run()
    app.number_input(key="buy_value_1").set_value(70).run()
    app.radio(key="buy_join").set_value("any").run()
    assert not app.exception
    assert app.button(key="buy_remove").disabled is False

    # Убрали второе условие: правило снова совпадает с готовым.
    app.button(key="buy_remove").click().run()
    assert app.selectbox(key="preset").value == "Средняя цена (SMA)"
    assert app.button(key="buy_remove").disabled is True


def test_changed_rule_becomes_custom():
    app = start_app()
    app.number_input(key="buy_value_0").set_value(50).run()
    assert app.selectbox(key="preset").value == "Своё правило"


def start_app_with_downloads(monkeypatch):
    # AppTest не умеет нажимать кнопки скачивания, поэтому перехватываем их
    # и сами собираем файлы, которые получил бы пользователь.
    files = {}
    original = st.download_button

    def download_button(label, data, file_name=None, **kwargs):
        files[file_name] = data() if callable(data) else data
        return original(label, data, file_name=file_name, **kwargs)

    monkeypatch.setattr(st, "download_button", download_button)
    return start_app(), files


def test_report_download(monkeypatch):
    app, files = start_app_with_downloads(monkeypatch)
    assert not app.exception
    page = next(data for name, data in files.items() if name.endswith(".html"))
    trades = next(data for name, data in files.items() if name.endswith(".csv"))

    assert "Сбербанк (SBER)" in page
    assert "Цена выше средней (дней в средней: 20)" in page
    assert page.count("Plotly.newPlot") == 2
    # До проверки отчёт, как и экран, не раскрывает новые данные.
    assert "Новые данные" not in page

    text = trades.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("Период;Дата покупки;Цена покупки")
    assert "Новые данные" not in text

    app.button(key="check").click().run()
    assert not app.exception
    page = next(data for name, data in files.items() if name.endswith(".html"))
    trades = next(data for name, data in files.items() if name.endswith(".csv"))
    assert "Новые данные" in page
    assert page.count("Plotly.newPlot") == 3
    assert "Новые данные" in trades.decode("utf-8-sig")
