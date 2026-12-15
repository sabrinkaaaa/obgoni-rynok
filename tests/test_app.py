from pathlib import Path

from streamlit.testing.v1 import AppTest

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
    app.selectbox(key="buy_condition").set_value("rsi_below").run()
    app.number_input(key="buy_value").set_value(5).run()
    assert not app.exception
    assert app.metric[3].value == "0"


def test_changed_rule_becomes_custom():
    app = start_app()
    app.number_input(key="buy_value").set_value(50).run()
    assert app.selectbox(key="preset").value == "Своё правило"
