import json
from pathlib import Path

from prices import resample_prices
from report import AVERAGE_COLORS, DOWN_COLOR, HOLD_COLOR, RULE_COLOR, UP_COLOR

HERE = Path(__file__).parent
# Библиотека TradingView лежит в репозитории: браузер не скачивает её из интернета,
# и приложение работает без сети.
LIBRARY = HERE / "vendor" / "lightweight-charts.standalone.production.js"
SCRIPT = HERE / "charts.js"
KINDS = {"Линия": "Line", "Свечи": "Candlestick", "Бары": "Bar"}


def day(value):
    return f"{value:%Y-%m-%d}"


def points(line):
    return [{"time": day(date), "value": round(float(value), 6)}
            for date, value in line.dropna().items()]


def candle_day(date, period):
    # Сделка отмечается на той свече, в которую попал её день.
    return date.to_period(period).to_timestamp() if period else date


def candle_line(line, period):
    # Все линии графика должны стоять на датах свечей, иначе библиотека раздвинет
    # недельные свечи под дневные точки. Берём значение средней в последний день свечи.
    if not period:
        return line
    values = line.groupby(line.index.to_period(period)).last()
    values.index = values.index.to_timestamp()
    return values


def price_chart_data(prices, trades, averages, kind, period, title):
    if period:
        prices = resample_prices(prices, period)
    if KINDS[kind] == "Line":
        main = {"type": "Line", "name": "Цена закрытия", "color": "#2962ff", "width": 2,
                "data": points(prices.set_index("date")["close"])}
    else:
        main = {"type": KINDS[kind], "name": "Цена", "data": [
            {"time": day(row.date), "open": row.open, "high": row.high, "low": row.low,
             "close": row.close} for row in prices.itertuples()]}
    series = [main]
    for (days, line), color in zip(averages.items(), AVERAGE_COLORS):
        series.append({"type": "Line", "name": f"Средняя за {days} дн.", "color": color,
                       "width": 1, "data": points(candle_line(line, period))})

    markers, notes = [], {}
    # Продажа может пройти после конца выбранного периода: её на графике нет.
    times = {point["time"] for point in main["data"]}
    closed = trades[~trades["is_open"]]
    for dates, values, name, position, shape, color in [
        (trades["buy_date"], trades["buy_price"], "Покупка", "belowBar", "arrowUp", UP_COLOR),
        (closed["sell_date"], closed["sell_price"], "Продажа", "aboveBar", "arrowDown", DOWN_COLOR),
    ]:
        for date, value in zip(dates, values):
            time = day(candle_day(date, period))
            if time not in times:
                continue
            markers.append({"time": time, "position": position, "shape": shape, "color": color})
            notes.setdefault(time, []).append({"name": name, "date": f"{date:%d.%m.%Y}",
                                               "price": value, "color": color})
    # Библиотека требует маркеры по порядку дат.
    markers.sort(key=lambda marker: marker["time"])
    # У дешёвых акций цена меньше рубля, двух знаков после запятой мало.
    digits = 2 if prices["close"].iloc[-1] >= 10 else 4
    return {"title": title, "digits": digits, "unit": "", "up": UP_COLOR, "down": DOWN_COLOR,
            "series": series, "markers": markers, "notes": notes}


def equity_chart_data(rule_equity, hold_equity, title):
    return {"title": title, "digits": 0, "unit": " ₽", "up": UP_COLOR, "down": DOWN_COLOR,
            "markers": [], "notes": {}, "series": [
        {"type": "Line", "name": "Правило", "color": RULE_COLOR, "width": 2,
         "data": points(rule_equity)},
        {"type": "Line", "name": "Купил и держи", "color": HOLD_COLOR, "width": 2,
         "data": points(hold_equity)},
    ]}


def chart_html(data):
    # "</" внутри данных закрыл бы тег script раньше времени.
    data_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
html, body {{ overflow: hidden; }}
body {{ margin: 0; background: #131722; font-family: -apple-system, BlinkMacSystemFont, "Trebuchet MS", Roboto, Ubuntu, sans-serif; }}
#chart {{ position: absolute; inset: 0; }}
#legend {{ position: absolute; left: 12px; top: 8px; z-index: 3; font-size: 13px; color: #d1d4dc;
           line-height: 20px; pointer-events: none; background: rgba(19, 23, 34, 0.85);
           padding: 2px 6px; border-radius: 4px; }}
#legend .title {{ font-size: 15px; font-weight: 600; color: #ffffff; }}
</style></head><body>
<div id="chart"></div><div id="legend"></div>
<script>{LIBRARY.read_text(encoding="utf-8")}</script>
<script>const DATA = {data_json};</script>
<script>{SCRIPT.read_text(encoding="utf-8")}</script>
</body></html>"""
