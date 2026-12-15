from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.testing.v1 import AppTest

from prices import STOCKS

APP = str(Path(__file__).parent.parent / "app.py")


def start_app():
    return AppTest.from_file(APP, default_timeout=60).run()


def test_app_opens_with_default_rule():
    app = start_app()
    assert not app.exception
    assert app.button(key="rule_settings").label == "Правило: Средняя цена (SMA)"
    assert [metric.label for metric in app.metric] == [
        "Доходность", "Коэффициент Шарпа", "Максимальная просадка", "Число сделок"]
    assert len(app.success) + len(app.error) == 1
    # Графики: цена и счёт на старых данных.
    assert len(app.get("iframe")) == 2


def open_rule_settings(app):
    app.button(key="rule_settings").click().run()
    assert not app.exception


def apply_rule(app):
    app.button(key="apply_rule").click().run()
    assert not app.exception


def test_rule_without_trades():
    app = start_app()
    open_rule_settings(app)
    # RSI ниже 5 на дневных ценах Сбербанка не бывает, сделок не будет.
    app.selectbox(key="buy_condition_0").set_value("rsi_below").run()
    app.number_input(key="buy_value_0").set_value(5).run()
    apply_rule(app)
    assert app.metric[3].value == "0"
    assert app.button(key="rule_settings").label == "Правило: Своё правило"


def test_cancel_keeps_rule():
    app = start_app()
    open_rule_settings(app)
    app.number_input(key="buy_value_0").set_value(50).run()
    app.button(key="cancel_rule").click().run()
    assert app.button(key="rule_settings").label == "Правило: Средняя цена (SMA)"
    assert app.metric[3].value == "126"


def test_preset_and_fee_from_dialog():
    app = start_app()
    open_rule_settings(app)
    app.selectbox(key="preset").set_value("Пробой максимума").run()
    assert app.selectbox(key="buy_condition_0").value == "new_high"
    app.number_input(key="fee_input").set_value(0.3).run()
    apply_rule(app)
    assert app.button(key="rule_settings").label == "Правило: Пробой максимума"


def value_inputs(app):
    return [box.key for box in app.number_input if box.key.endswith(("_value_0", "_value_1"))]


def test_sell_in_may_has_no_number():
    app = start_app()
    open_rule_settings(app)
    app.selectbox(key="preset").set_value("Продавай в мае").run()
    assert not app.exception
    # У условий по дате нет настройки, поля с числом нет.
    assert value_inputs(app) == []
    apply_rule(app)
    assert app.button(key="rule_settings").label == "Правило: Продавай в мае"
    assert int(app.metric[3].value) > 0


def test_switch_to_date_condition_and_back():
    app = start_app()
    open_rule_settings(app)
    app.selectbox(key="buy_condition_0").set_value("winter_months").run()
    assert value_inputs(app) == ["sell_value_0"]
    app.selectbox(key="buy_condition_0").set_value("short_above_long").run()
    assert app.number_input(key="buy_value_0").value == 50
    apply_rule(app)
    assert not app.exception
    assert app.button(key="rule_settings").label == "Правило: Своё правило"


def test_new_presets_draw_their_lines():
    app = start_app()
    for name in ["Пересечение средних", "Полосы Боллинджера"]:
        open_rule_settings(app)
        app.selectbox(key="preset").set_value(name).run()
        apply_rule(app)
        assert app.button(key="rule_settings").label == f"Правило: {name}"
    # Линии правила Боллинджера попали в данные графика цены.
    price_chart = app.get("iframe")[0].proto.srcdoc
    assert "Нижняя полоса за 20 дн." in price_chart
    assert "Средняя за 20 дн." in price_chart


def stocks_table(app):
    return next(table.value for table in app.table if "Акция" in table.value.columns)


def test_check_on_new_data():
    app = start_app()
    assert not app.warning
    assert len(stocks_table(app)) == len(STOCKS)
    assert not any(column.startswith("Новые") for column in stocks_table(app).columns)

    app.button(key="check").click().run()
    assert not app.exception
    assert len(app.get("iframe")) == 3
    assert "Новые данные" in [header.value for header in app.subheader]
    assert "Новые: обогнало" in stocks_table(app).columns
    assert len(app.metric) == 8
    assert app.info[0].value.startswith("Результат")
    assert not app.warning

    # После проверки правило изменили: нужно предупредить.
    open_rule_settings(app)
    app.number_input(key="buy_value_0").set_value(50).run()
    apply_rule(app)
    assert "уже видели новые данные" in app.warning[0].value


def open_stock_search(app):
    app.button(key="search_stock").click().run()
    assert not app.exception


def test_user_chooses_stocks():
    app = start_app()
    open_stock_search(app)
    app.button(key="clear_all").click().run()
    for ticker in ["SBER", "GAZP", "LKOH"]:
        app.checkbox(key=f"compare_{ticker}").check().run()
    app.button(key="open_GAZP").click().run()
    assert not app.exception
    assert list(stocks_table(app)["Акция"]) == ["Сбербанк (SBER)", "Газпром (GAZP)", "Лукойл (LKOH)"]
    # Акция на графике сменилась, в списке справа она выделена.
    assert app.button(key="search_stock").label == "GAZP"
    assert app.button(key="pick_GAZP").proto.type == "primary"

    app.button(key="pick_LKOH").click().run()
    assert app.button(key="search_stock").label == "LKOH"

    open_stock_search(app)
    app.button(key="select_all").click().run()
    app.button(key="open_SBER").click().run()
    assert len(stocks_table(app)) == len(STOCKS)

    open_stock_search(app)
    app.button(key="clear_all").click().run()
    app.button(key="open_SBER").click().run()
    assert not app.exception
    assert "Акции для сравнения не выбраны." in [text.value for text in app.markdown]


def test_stock_search_filters():
    app = start_app()
    open_stock_search(app)
    app.text_input(key="search").input("газ").run()
    opened = [button.key for button in app.button if button.key.startswith("open_")]
    # «Сургутнефтегаз» тоже содержит «газ».
    assert opened == ["open_GAZP", "open_SIBN", "open_SNGS"]


def test_price_chart_settings():
    app = start_app()
    for kind, timeframe in [("Свечи", "Неделя"), ("Бары", "Месяц"), ("Линия", "Квартал")]:
        app.segmented_control(key="chart_kind").set_value(kind)
        app.segmented_control(key="timeframe").set_value(timeframe).run()
        assert not app.exception
    for period in ["1 год", "3 года", "5 лет", "Всё"]:
        app.segmented_control(key="chart_period").set_value(period).run()
        assert not app.exception


def test_several_conditions():
    app = start_app()
    open_rule_settings(app)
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
    open_rule_settings(app)
    app.number_input(key="buy_value_0").set_value(50).run()
    assert app.selectbox(key="preset").value == "Своё правило"


def start_app_with_downloads(monkeypatch):
    # AppTest не умеет нажимать кнопки скачивания, поэтому перехватываем их
    # и запоминаем, что получил бы пользователь.
    files = {}
    original = st.download_button

    def download_button(label, data, file_name=None, **kwargs):
        files[file_name] = data
        return original(label, data, file_name=file_name, **kwargs)

    monkeypatch.setattr(st, "download_button", download_button)
    return start_app(), files


def downloaded(files, extension):
    return next(data for name, data in files.items() if name.endswith(extension))


def report_text(report):
    # Отчёт собирается функцией make_report(title, sections) только по нажатию.
    # Текст в PDF сжат, поэтому проверяем то, что в него передаётся.
    title, sections = report.args
    parts = [title]
    for heading, items in sections:
        parts.append(heading)
        parts += [item.to_string() if isinstance(item, pd.DataFrame) else item
                  for item in items if not callable(item)]
    return "\n".join(parts)


def test_report_download(monkeypatch):
    app, files = start_app_with_downloads(monkeypatch)
    assert not app.exception
    report = downloaded(files, ".pdf")
    text = report_text(report)
    assert "Сбербанк (SBER)" in text
    assert "Цена выше средней (дней в средней: 20)" in text
    # До проверки отчёт, как и экран, не раскрывает новые данные.
    assert "Новые данные" not in text
    pdf = report()
    assert pdf.startswith(b"%PDF")
    assert pdf.count(b"/Subtype /Image") == 2

    trades = downloaded(files, ".csv").decode("utf-8-sig")
    assert trades.splitlines()[0].startswith("Период;Дата покупки;Цена покупки")
    assert "Новые данные" not in trades

    app.button(key="check").click().run()
    assert not app.exception
    report = downloaded(files, ".pdf")
    assert "Новые данные" in report_text(report)
    assert report().count(b"/Subtype /Image") == 3
    assert "Новые данные" in downloaded(files, ".csv").decode("utf-8-sig")
