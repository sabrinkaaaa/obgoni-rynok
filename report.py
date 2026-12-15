from io import BytesIO
from pathlib import Path

import matplotlib
import matplotlib.dates as mdates
import pandas as pd
from fpdf import FPDF
from fpdf.fonts import FontFace
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from prices import resample_prices

# Цвета как у TradingView: графики на сайте рисует его библиотека, и PDF выглядит так же.
RULE_COLOR = "#2962ff"
HOLD_COLOR = "#9598a1"
UP_COLOR = "#26a69a"
DOWN_COLOR = "#ef5350"
# Правило может использовать до шести разных средних.
AVERAGE_COLORS = ["#ff9800", "#ab47bc", "#a1887f", "#e91e63", "#00bcd4", "#90a4ae"]
# Шрифт с русскими буквами берём из matplotlib, чтобы не хранить его в репозитории.
FONTS_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"


def axis_number(value, position=None):
    # Как в приложении: пробел между тысячами и десятичная запятая.
    text = f"{value:,.4f}".rstrip("0").rstrip(".")
    return text.replace(",", " ").replace(".", ",")


def style_axes(axes, title, label):
    axes.set_title(title, loc="left", fontsize=11)
    axes.set_ylabel(label)
    axes.yaxis.set_major_formatter(FuncFormatter(axis_number))
    axes.xaxis.set_major_formatter(mdates.DateFormatter("%m.%Y"))
    axes.grid(color="#e5e5e5")
    # Подписи линий под графиком, как в приложении: так они не закрывают линии.
    axes.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=5, frameon=False, fontsize=8)
    axes.figure.tight_layout()


def pdf_equity_chart(rule_equity, hold_equity, title):
    figure = Figure(figsize=(10, 4.2))
    axes = figure.subplots()
    axes.plot(rule_equity.index, rule_equity, color=RULE_COLOR, linewidth=1.2, label="Правило")
    axes.plot(hold_equity.index, hold_equity, color=HOLD_COLOR, linewidth=1.2,
              label="Купил и держи")
    style_axes(axes, title, "Рублей")
    return figure


def pdf_price_chart(prices, trades, averages, kind, period):
    last_day = prices["date"].iloc[-1]
    if period:
        prices = resample_prices(prices, period)
    figure = Figure(figsize=(10, 4.6))
    axes = figure.subplots()
    if kind == "Линия":
        axes.plot(prices["date"], prices["close"], color="#444444", linewidth=1,
                  label="Цена закрытия")
    else:
        colors = [UP_COLOR if up else DOWN_COLOR for up in prices["close"] >= prices["open"]]
        axes.vlines(prices["date"], prices["low"], prices["high"], colors=colors, linewidth=0.8)
        if kind == "Свечи":
            # Ширина свечи в днях: чуть меньше расстояния между соседними свечами.
            days = max(prices["date"].diff().median().days, 1)
            axes.bar(prices["date"], (prices["close"] - prices["open"]).abs(),
                     bottom=prices[["open", "close"]].min(axis=1), width=days * 0.7, color=colors)
        else:
            # Маркеры 0 и 1 в matplotlib - чёрточки влево и вправо: открытие и закрытие бара.
            axes.scatter(prices["date"], prices["open"], marker=0, c=colors, s=20)
            axes.scatter(prices["date"], prices["close"], marker=1, c=colors, s=20)
    for (days, line), color in zip(averages.items(), AVERAGE_COLORS):
        axes.plot(line.index, line, color=color, linewidth=1.2, label=f"Средняя за {days} дн.")
    closed = trades[~trades["is_open"]]
    axes.scatter(trades["buy_date"], trades["buy_price"], marker="^", s=40, color=UP_COLOR,
                 edgecolors="#222222", linewidths=0.6, zorder=3, label="Покупка")
    axes.scatter(closed["sell_date"], closed["sell_price"], marker="v", s=40, color=DOWN_COLOR,
                 edgecolors="#222222", linewidths=0.6, zorder=3, label="Продажа")
    axes.set_xlim(prices["date"].iloc[0], last_day)
    style_axes(axes, "Цена и сделки", "Рублей за акцию")
    return figure


def add_table(pdf, table):
    pdf.set_font("DejaVu", size=8)
    # Узкие таблицы (метрики) не растягиваем на всю страницу. В широких первый
    # столбец - название акции или дата - делаем шире остальных.
    wide = len(table.columns) > 3
    widths = [2] + [1] * (len(table.columns) - 1) if wide else None
    with pdf.table(width=pdf.epw if wide else 120, col_widths=widths, align="LEFT",
                   line_height=5, text_align="LEFT",
                   headings_style=FontFace(emphasis="BOLD", fill_color=(242, 242, 242))) as rows:
        for values in [list(table.columns)] + table.astype(str).values.tolist():
            row = rows.row()
            for value in values:
                row.cell(str(value))
    pdf.ln(2)
    pdf.set_font("DejaVu", size=10)


def add_chart(pdf, figure):
    image = BytesIO()
    figure.savefig(image, format="png", dpi=150)
    pdf.image(image, w=pdf.epw)
    pdf.ln(2)


def make_report(title, sections):
    # В разделе могут быть строки текста, таблицы pandas и графики. График передаётся
    # функцией, которая его рисует: рисование - самая долгая часть, и делать его
    # стоит только при скачивании, а не при каждом изменении настроек.
    pdf = FPDF()
    pdf.add_font("DejaVu", "", FONTS_DIR / "DejaVuSans.ttf")
    pdf.add_font("DejaVu", "B", FONTS_DIR / "DejaVuSans-Bold.ttf")
    pdf.set_title(title)
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 16)
    pdf.multi_cell(0, 9, title, align="L", new_x="LMARGIN", new_y="NEXT")
    for heading, items in sections:
        pdf.ln(4)
        pdf.set_font("DejaVu", "B", 13)
        pdf.multi_cell(0, 8, heading, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("DejaVu", size=10)
        for item in items:
            if isinstance(item, str):
                pdf.multi_cell(0, 5.5, item, align="L", new_x="LMARGIN", new_y="NEXT")
            elif isinstance(item, pd.DataFrame):
                add_table(pdf, item)
            else:
                add_chart(pdf, item())
    return bytes(pdf.output())
