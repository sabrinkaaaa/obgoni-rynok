from functools import partial

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from backtest import TEST_YEARS, metrics, run_periods, split_periods
from prices import (STOCKS, find_big_jumps, load_prices, price_file, resample_prices,
                    update_prices)
from report import (DOWN_COLOR, HOLD_COLOR, RULE_COLOR, UP_COLOR, make_report, pdf_equity_chart,
                    pdf_price_chart)
from rules import (CONDITIONS, DEFAULT_PRESET, JOINS, MAX_CONDITIONS, PRESETS, side_signal,
                   sma)

CUSTOM_RULE = "Своё правило"
CHART_KINDS = ["Линия", "Свечи", "Бары"]
TIMEFRAMES = {"День": None, "Неделя": "W", "Месяц": "M", "Квартал": "Q"}
# У Streamlit и Plotly нет перевода на русский: панель кнопок над графиком
# подписана по-английски, поэтому её скрываем. Приближать можно и без неё:
# выделить участок мышью, двойной щелчок возвращает весь график.
CHART_CONFIG = {"displayModeBar": False}


@st.cache_data
def read_prices(ticker):
    return load_prices(ticker)


def set_side(side, settings):
    st.session_state[f"{side}_count"] = len(settings["conditions"])
    st.session_state[f"{side}_join"] = settings["join"]
    for i, (condition, value) in enumerate(settings["conditions"]):
        st.session_state[f"{side}_condition_{i}"] = condition
        st.session_state[f"{side}_value_{i}"] = value


def apply_preset():
    preset = PRESETS.get(st.session_state.preset)
    if preset:
        set_side("buy", preset["buy"])
        set_side("sell", preset["sell"])


def current_side(side):
    count = st.session_state[f"{side}_count"]
    conditions = [(st.session_state[f"{side}_condition_{i}"], st.session_state[f"{side}_value_{i}"])
                  for i in range(count)]
    # При одном условии связка ни на что не влияет, считаем её «И». Выбор связки
    # не показан на экране, и Streamlit мог стереть его значение, поэтому get.
    join = st.session_state.get(f"{side}_join", "all") if count > 1 else "all"
    return {"join": join, "conditions": conditions}


def current_rule():
    return {"buy": current_side("buy"), "sell": current_side("sell")}


def rule_changed():
    # Если пользователь вернул настройки готового правила, снова показываем его название.
    rule = current_rule()
    st.session_state.preset = next(
        (name for name, preset in PRESETS.items() if preset == rule), CUSTOM_RULE)


def condition_changed(side, i):
    # У условий разные настройки (дни или уровень RSI), поэтому подставляем значение по умолчанию.
    condition = st.session_state[f"{side}_condition_{i}"]
    st.session_state[f"{side}_value_{i}"] = CONDITIONS[condition]["default"]
    rule_changed()


def add_condition(side):
    i = st.session_state[f"{side}_count"]
    condition = next(iter(CONDITIONS))
    st.session_state[f"{side}_condition_{i}"] = condition
    st.session_state[f"{side}_value_{i}"] = CONDITIONS[condition]["default"]
    st.session_state[f"{side}_count"] = i + 1
    rule_changed()


def remove_condition(side):
    st.session_state[f"{side}_count"] -= 1
    rule_changed()


def condition_inputs(side, title):
    st.subheader(title)
    count = st.session_state[f"{side}_count"]
    for i in range(count):
        condition = st.selectbox(
            f"Условие {i + 1}", list(CONDITIONS), format_func=lambda key: CONDITIONS[key]["name"],
            key=f"{side}_condition_{i}", on_change=condition_changed, args=(side, i))
        settings = CONDITIONS[condition]
        st.number_input(settings["setting"], min_value=settings["min"], max_value=settings["max"],
                        step=1, key=f"{side}_value_{i}", on_change=rule_changed)
    if count > 1:
        st.radio("Как объединить условия", list(JOINS), format_func=JOINS.get,
                 key=f"{side}_join", on_change=rule_changed)
    add_column, remove_column = st.columns(2)
    add_column.button("Добавить условие", key=f"{side}_add", on_click=add_condition,
                      args=(side,), disabled=count >= MAX_CONDITIONS)
    remove_column.button("Убрать последнее", key=f"{side}_remove", on_click=remove_condition,
                         args=(side,), disabled=count <= 1)


def percent(value):
    return f"{value * 100:+.1f} %".replace(".", ",")


def money(value):
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def price(value):
    # У дешёвых акций (Россети, РусГидро) цена меньше рубля, двух знаков после запятой мало.
    digits = 2 if value >= 10 else 4
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def metric_rows(rule, hold):
    return [
        ("Доходность", percent(rule["total_return"]), percent(hold["total_return"])),
        ("Коэффициент Шарпа", f"{rule['sharpe']:.2f}".replace(".", ","),
         f"{hold['sharpe']:.2f}".replace(".", ",")),
        ("Максимальная просадка", percent(rule["max_drawdown"]), percent(hold["max_drawdown"])),
        ("Число сделок", str(rule["trades"]), str(hold["trades"])),
    ]


def show_metrics(places, rule, hold):
    for place, (label, rule_value, hold_value) in zip(places, metric_rows(rule, hold)):
        place.metric(label, rule_value)
        place.caption(f"Купил и держи: {hold_value}")


def metrics_table(rule, hold):
    return pd.DataFrame(metric_rows(rule, hold),
                        columns=["Показатель", "Правило", "Купил и держи"])


def side_text(side):
    parts = []
    for condition, value in side["conditions"]:
        settings = CONDITIONS[condition]
        setting = settings["setting"][0].lower() + settings["setting"][1:]
        parts.append(f"{settings['name']} ({setting}: {value})")
    return (" И " if side["join"] == "all" else " ИЛИ ").join(parts)


def check_new_data():
    # Запоминаем правило, с которым открыли новые данные: если его потом изменят,
    # проверка уже не честная и нужно предупредить. Новые данные открываются сразу
    # по всем акциям, потому что их показывает и таблица по выбранным акциям.
    st.session_state.checked_rule = current_rule()


def select_all_stocks():
    st.session_state.tickers = list(STOCKS)


def test_rule(prices, rule, cash, fee):
    buy_signal = side_signal(prices, rule["buy"])
    sell_signal = side_signal(prices, rule["sell"])
    return run_periods(prices, buy_signal, sell_signal, cash, fee)


def beats_hold(rule, hold):
    return rule["total_return"] > hold["total_return"]


def stocks_table(tickers, rule, cash, fee, show_new):
    periods = {"old": "Старые"}
    if show_new:
        periods["new"] = "Новые"
    rows = []
    for ticker in tickers:
        name = STOCKS[ticker]
        if not price_file(ticker).exists():
            continue
        results = test_rule(read_prices(ticker), rule, cash, fee)
        row = {"Акция": f"{name} ({ticker})"}
        for period, title in periods.items():
            rule_metrics = metrics(results[period]["rule"])
            hold_metrics = metrics(results[period]["hold"])
            row[f"{title}: правило"] = percent(rule_metrics["total_return"])
            row[f"{title}: купил и держи"] = percent(hold_metrics["total_return"])
            row[f"{title}: обогнало"] = "да" if beats_hold(rule_metrics, hold_metrics) else "нет"
        rows.append(row)
    return pd.DataFrame(rows)


def wins_text(table, title):
    wins = (table[f"{title}: обогнало"] == "да").sum()
    return f"{title} данные: правило обогнало «купил и держи»: {wins} из {len(table)}"


def confirmation(old_won, new_won):
    result = "обогнало" if new_won else "проиграло"
    if old_won == new_won:
        return f"Результат подтвердился: на новых данных правило снова {result} «купил и держи»"
    return f"Результат не подтвердился: на новых данных правило {result} «купил и держи»"


def period_dates(period_prices):
    first, last = period_prices["date"].iloc[0], period_prices["date"].iloc[-1]
    return f"с {first:%d.%m.%Y} по {last:%d.%m.%Y}"


def russian_dates(figure):
    # Иначе Plotly подписывает месяцы по-английски («Apr 2023»).
    figure.update_xaxes(hoverformat="%d.%m.%Y", tickformatstops=[
        {"dtickrange": [None, "M1"], "value": "%d.%m.%Y"},
        {"dtickrange": ["M1", None], "value": "%m.%Y"},
    ])
    return figure


def equity_chart(rule_equity, hold_equity, title):
    figure = go.Figure()
    for equity, name, color in [(rule_equity, "Правило", RULE_COLOR),
                                (hold_equity, "Купил и держи", HOLD_COLOR)]:
        figure.add_scatter(x=equity.index, y=equity, name=name, line={"color": color},
                           hovertemplate=f"{name}: %{{y:,.0f}} ₽<extra></extra>")
    # Без separators и tickformat Plotly пишет «700k» и десятичную точку.
    figure.update_layout(title=title, yaxis_title="Рублей", separators=", ",
                         yaxis_tickformat=",.0f", hovermode="x unified",
                         legend={"orientation": "h", "y": -0.15})
    return russian_dates(figure)


def price_chart(prices, trades, averages, kind, timeframe):
    last_day = prices["date"].iloc[-1]
    if TIMEFRAMES[timeframe]:
        prices = resample_prices(prices, TIMEFRAMES[timeframe])
    # Подсказки при наведении задаём сами: иначе Plotly пишет open, high, low, close
    # и показывает цены с лишними знаками. Знаков столько же, сколько в таблице сделок.
    digits = ",.2f" if prices["close"].iloc[-1] >= 10 else ",.4f"
    figure = go.Figure()
    if kind in ("Свечи", "Бары"):
        add_trace = figure.add_candlestick if kind == "Свечи" else figure.add_ohlc
        add_trace(x=prices["date"], open=prices["open"], high=prices["high"],
                  low=prices["low"], close=prices["close"], name="Цена",
                  increasing_line_color=UP_COLOR, decreasing_line_color=DOWN_COLOR,
                  hovertemplate=(f"Открытие: %{{open:{digits}}}<br>Максимум: %{{high:{digits}}}<br>"
                                 f"Минимум: %{{low:{digits}}}<br>Закрытие: %{{close:{digits}}}"
                                 "<extra></extra>"))
    else:
        figure.add_scatter(x=prices["date"], y=prices["close"], name="Цена закрытия",
                           line={"color": "#444444", "width": 1},
                           hovertemplate=f"Цена закрытия: %{{y:{digits}}}<extra></extra>")
    for days, line in averages.items():
        name = f"Средняя за {days} дн."
        figure.add_scatter(x=line.index, y=line, name=name, line={"width": 1.5},
                           hovertemplate=f"{name}: %{{y:{digits}}}<extra></extra>")
    closed = trades[~trades["is_open"]]
    for dates, values, name, symbol, color in [
        (trades["buy_date"], trades["buy_price"], "Покупка", "triangle-up", UP_COLOR),
        (closed["sell_date"], closed["sell_price"], "Продажа", "triangle-down", DOWN_COLOR),
    ]:
        figure.add_scatter(x=dates, y=values, mode="markers", name=name,
                           marker={"symbol": symbol, "size": 11, "color": color,
                                   "line": {"width": 1, "color": "#222222"}},
                           hovertemplate=f"{name} %{{x|%d.%m.%Y}}: %{{y:{digits}}}<extra></extra>")
    # У свечей Plotly по умолчанию рисует под графиком второй ползунок дат, он лишний:
    # период выбирается ползунком над графиком.
    figure.update_layout(title="Цена и сделки", yaxis_title="Рублей за акцию", separators=", ",
                         hovermode="x unified", legend={"orientation": "h", "y": -0.15},
                         xaxis_rangeslider_visible=False)
    # Ось ограничена периодом, иначе продажа после его конца растягивает график.
    figure.update_xaxes(range=[prices["date"].iloc[0], last_day])
    return russian_dates(figure)


def trades_table(trades):
    return pd.DataFrame({
        "Дата покупки": trades["buy_date"].dt.strftime("%d.%m.%Y"),
        "Цена покупки": trades["buy_price"].map(price),
        "Дата продажи": trades["sell_date"].dt.strftime("%d.%m.%Y").fillna("ещё не продана"),
        "Цена продажи": trades["sell_price"].map(price),
        "Результат, ₽": trades["profit"].map(money),
        "Результат, %": trades["profit_pct"].map(percent),
    })


def trades_csv(trades_by_period):
    # Excel с русскими настройками ждёт точку с запятой и десятичную запятую,
    # а без BOM показывает русские буквы кракозябрами.
    tables = []
    for period, trades in trades_by_period.items():
        tables.append(pd.DataFrame({
            "Период": period,
            "Дата покупки": trades["buy_date"].dt.strftime("%d.%m.%Y"),
            "Цена покупки": trades["buy_price"],
            "Дата продажи": trades["sell_date"].dt.strftime("%d.%m.%Y").fillna("ещё не продана"),
            "Цена продажи": trades["sell_price"],
            "Результат, ₽": trades["profit"].round(2),
            "Результат, %": (trades["profit_pct"] * 100).round(2),
        }))
    return pd.concat(tables).to_csv(sep=";", decimal=",", index=False).encode("utf-8-sig")


st.set_page_config(page_title="Обгони рынок", layout="wide")

if "preset" not in st.session_state:
    st.session_state.preset = DEFAULT_PRESET
    apply_preset()

st.title("Обгони рынок")
st.write(
    "Соберите торговое правило и проверьте на прошлых ценах, заработало бы оно больше, "
    f"чем «купил и держи». Последние {TEST_YEARS} года истории пока скрыты: "
    "на них правило можно будет проверить в конце."
)

# Настройки сверху, а не в боковой панели: так их сразу видно, и блок можно свернуть.
with st.expander("Настройки", expanded=True):
    stock_column, preset_column, cash_column, fee_column, update_column = st.columns(
        [2, 2, 1, 1, 1], vertical_alignment="bottom")
    ticker = stock_column.selectbox("Акция", list(STOCKS), key="ticker",
                                    format_func=lambda t: f"{STOCKS[t]} ({t})")
    preset_column.selectbox("Правило", list(PRESETS) + [CUSTOM_RULE], key="preset",
                            on_change=apply_preset)
    cash = cash_column.number_input("Начальная сумма, ₽", min_value=1000, value=100_000,
                                    step=10_000)
    fee = fee_column.number_input("Комиссия за сделку, %", min_value=0.0, max_value=1.0,
                                  value=0.05, step=0.01, format="%.2f")
    update_clicked = update_column.button(
        "Обновить цены", key="update",
        help="Скачать свежие цены этой акции с Московской биржи. Нужен интернет.")

    buy_column, sell_column = st.columns(2)
    with buy_column:
        condition_inputs("buy", "Покупать, когда…")
    with sell_column:
        condition_inputs("sell", "Продавать, когда…")

    tickers = st.multiselect(
        "Акции для сравнения", list(STOCKS), default=list(STOCKS), key="tickers",
        format_func=lambda t: f"{STOCKS[t]} ({t})", placeholder="Выберите акции",
        # Встроенный пункт «Select all» не переводится, вместо него своя кнопка.
        select_all=False,
        help="На этих акциях правило проверяется в таблице внизу страницы.")
    st.button("Выбрать все акции", key="select_all", on_click=select_all_stocks,
              disabled=len(tickers) == len(STOCKS))

if update_clicked:
    try:
        update_prices(ticker)
        read_prices.clear()
        st.success("Цены обновлены")
    except ConnectionError as error:
        st.error(f"{error} Пока используются сохранённые цены.")

if not price_file(ticker).exists():
    st.error("Сохранённых цен для этой акции нет. Нажмите «Обновить цены с биржи».")
    st.stop()

prices = read_prices(ticker)
for jump_date in find_big_jumps(prices):
    st.warning(f"{jump_date:%d.%m.%Y} цена изменилась больше чем на 50 % за день. "
               "Возможно, это дробление акций, а не настоящее движение цены.")

rule = current_rule()
results = test_rule(prices, rule, cash, fee / 100)
old, new = split_periods(prices)
old_prices = prices[old]
rule_result = results["old"]["rule"]
hold_result = results["old"]["hold"]
rule_metrics = metrics(rule_result)
hold_metrics = metrics(hold_result)
old_won = beats_hold(rule_metrics, hold_metrics)

verdict = "Правило обогнало «купил и держи»" if old_won else "Правило проиграло «купил и держи»"
if old_won:
    st.success(verdict)
else:
    st.error(verdict)
# Кнопки скачивания стоят наверху, но заполняются в конце: отчёту нужны
# графики и таблицы, которые строятся ниже.
downloads = st.container(horizontal=True)

checked_rule = st.session_state.get("checked_rule")
changed_warning = ("Вы уже видели новые данные и после этого изменили правило. "
                   "Проверка больше не такая честная: правило можно невольно "
                   "подогнать и под новые данные.")

if checked_rule is None:
    st.caption(f"Старые данные: {period_dates(old_prices)}")
    show_metrics(st.columns(4), rule_metrics, hold_metrics)
    st.button("Проверить на новых данных", type="primary", key="check",
              on_click=check_new_data)
else:
    new_rule_metrics = metrics(results["new"]["rule"])
    new_hold_metrics = metrics(results["new"]["hold"])
    if checked_rule != rule:
        st.warning(changed_warning)
    confirmed = confirmation(old_won, beats_hold(new_rule_metrics, new_hold_metrics))
    st.info(confirmed)
    old_column, new_column = st.columns(2)
    for column, title, period_prices, period_rule, period_hold in [
        (old_column, "Старые данные", old_prices, rule_metrics, hold_metrics),
        (new_column, "Новые данные", prices[new], new_rule_metrics, new_hold_metrics),
    ]:
        column.subheader(title)
        column.caption(period_dates(period_prices))
        show_metrics([column] * 4, period_rule, period_hold)

equity_lines = [(rule_result["equity"], hold_result["equity"], "Сколько стоит счёт: старые данные")]
if checked_rule is not None:
    equity_lines.append((results["new"]["rule"]["equity"], results["new"]["hold"]["equity"],
                         "Сколько стоит счёт: новые данные"))
# Для PDF те же графики рисует matplotlib: Plotly сохраняет картинки только через Chrome.
report_charts = []
for rule_equity, hold_equity, title in equity_lines:
    st.plotly_chart(equity_chart(rule_equity, hold_equity, title), config=CHART_CONFIG)
    report_charts.append(partial(pdf_equity_chart, rule_equity, hold_equity, title))

st.subheader("График цены")
st.caption("Вид, свеча и период меняют только этот график. Правило всегда считается "
           "по дневным ценам за весь период. Чтобы приблизить график, выделите участок мышью; "
           "двойной щелчок возвращает весь график.")
kind_column, timeframe_column = st.columns(2)
kind = kind_column.radio("Вид графика", CHART_KINDS, horizontal=True, key="chart_kind")
timeframe = timeframe_column.radio("Одна свеча", list(TIMEFRAMES), horizontal=True,
                                   key="timeframe")

# До проверки новые данные скрыты, поэтому и на графике их показывать нельзя.
if checked_rule is None:
    visible_prices = old_prices
    visible_trades = rule_result["trades"]
else:
    visible_prices = prices
    visible_trades = pd.concat([rule_result["trades"], results["new"]["rule"]["trades"]])
first, last = visible_prices["date"].iloc[0].date(), visible_prices["date"].iloc[-1].date()
start, end = st.slider("Период графика", min_value=first, max_value=last,
                       value=(first, last), format="DD.MM.YYYY")
start, end = pd.Timestamp(start), pd.Timestamp(end)
chart_prices = visible_prices[visible_prices["date"].between(start, end)]
chart_trades = visible_trades[visible_trades["buy_date"].between(start, end)]

# Средние считаем по всей истории, чтобы в начале периода они уже были известны.
averages = {}
for side in rule.values():
    for condition, value in side["conditions"]:
        if condition in ("above_sma", "below_sma"):
            line = pd.Series(sma(prices["close"], value).to_numpy(), index=prices["date"])
            averages[value] = line[start:end]
if chart_prices.empty:
    st.write("В выбранном периоде нет торговых дней.")
else:
    st.plotly_chart(price_chart(chart_prices, chart_trades, averages, kind, timeframe),
                    config=CHART_CONFIG)
    report_charts.append(partial(pdf_price_chart, chart_prices, chart_trades, averages, kind,
                                 TIMEFRAMES[timeframe]))

st.subheader("Это правило на выбранных акциях")
st.write("Если правило обгоняет «купил и держи» только на одной акции, это может быть "
         "везением. Если на большинстве, это уже довод в его пользу. "
         "Список акций можно изменить в настройках, в поле «Акции для сравнения».")
stocks_report = []
if not tickers:
    st.write("Акции для сравнения не выбраны.")
    stocks_report.append("Акции для сравнения не выбраны.")
else:
    stocks = stocks_table(tickers, rule, cash, fee / 100, show_new=checked_rule is not None)
    wins = [wins_text(stocks, "Старые")]
    if checked_rule is not None:
        wins.append(wins_text(stocks, "Новые"))
    for line in wins:
        st.write(line)
    # Простая таблица, а не st.dataframe: у интерактивной таблицы меню и подсказки
    # на английском. Сделки и так можно скачать кнопкой.
    st.table(stocks, hide_index=True)
    stocks_report = wins + [stocks]

st.subheader("Сделки")
if rule_result["trades"].empty:
    st.write("Правило не совершило ни одной сделки.")
else:
    st.table(trades_table(rule_result["trades"]), hide_index=True, height=420)

source = (f"Источник цен: Московская биржа (ISS API), дневные свечи {STOCKS[ticker]} "
          f"с {prices['date'].iloc[0]:%d.%m.%Y} по {prices['date'].iloc[-1]:%d.%m.%Y}. "
          "Дивиденды и налоги не учтены. Прошлая доходность не гарантирует будущую.")
st.caption(source)

# Отчёт повторяет экран: новые данные попадают в него только после проверки.
trades_by_period = {"Старые данные": rule_result["trades"]}
results_report = [verdict, f"Старые данные: {period_dates(old_prices)}",
                  metrics_table(rule_metrics, hold_metrics)]
if checked_rule is not None:
    trades_by_period["Новые данные"] = results["new"]["rule"]["trades"]
    if checked_rule != rule:
        results_report.append(changed_warning)
    results_report += [confirmed, f"Новые данные: {period_dates(prices[new])}",
                       metrics_table(new_rule_metrics, new_hold_metrics)]

trades_report = []
for period, trades in trades_by_period.items():
    trades_report.append(period)
    trades_report.append(trades_table(trades) if not trades.empty
                         else "Правило не совершило ни одной сделки.")

today = pd.Timestamp.today()
report_title = f"Обгони рынок: {STOCKS[ticker]} ({ticker})"
report_sections = [
    ("Настройки", [
        f"Акция: {STOCKS[ticker]} ({ticker})",
        f"Правило: {st.session_state.preset}",
        f"Покупать, когда: {side_text(rule['buy'])}",
        f"Продавать, когда: {side_text(rule['sell'])}",
        f"Начальная сумма: {money(cash)} ₽",
        f"Комиссия за сделку: {fee:.2f} %".replace(".", ","),
        "Решение принимается по цене закрытия, сделка проходит по цене открытия следующего дня.",
    ]),
    ("Результат", results_report),
    ("Графики", report_charts),
    ("Это правило на выбранных акциях", stocks_report),
    ("Сделки", trades_report),
    ("Ограничения", [source, f"Отчёт сформирован {today:%d.%m.%Y}."]),
]

file_stem = f"obgoni_rynok_{ticker}_{today:%Y-%m-%d}"
with downloads:
    # Отчёт собирается около секунды (рисуются графики), поэтому только по нажатию кнопки.
    st.download_button("Скачать отчёт (PDF)", partial(make_report, report_title, report_sections),
                       file_name=f"{file_stem}.pdf", mime="application/pdf", key="download_report",
                       on_click="ignore")
    st.download_button("Скачать сделки (CSV для Excel)", trades_csv(trades_by_period),
                       file_name=f"{file_stem}_trades.csv", mime="text/csv",
                       key="download_trades", on_click="ignore")
