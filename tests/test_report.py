import pandas as pd
import plotly.graph_objects as go

from report import make_report


def test_report_has_text_tables_and_charts():
    table = pd.DataFrame({"Показатель": ["Доходность"], "Правило": ["+10,0 %"]})
    charts = [go.Figure(go.Scatter(x=[1, 2], y=[3, 4])) for _ in range(2)]
    page = make_report("Обгони рынок", [("Настройки", ["Цена < средней", table] + charts)])

    assert page.startswith("<!DOCTYPE html>")
    assert '<meta charset="utf-8">' in page
    assert "<h2>Настройки</h2>" in page
    # Знак «<» из текста не должен ломать разметку.
    assert "Цена &lt; средней" in page
    assert "<td>+10,0 %</td>" in page
    assert page.count("Plotly.newPlot") == 2
    # Библиотека графиков встроена один раз, иначе отчёт весил бы вдвое больше.
    assert page.count("plotly.js v") == 1
