from functools import partial

import pandas as pd
import streamlit as st

from backtest import TEST_YEARS, metrics, run_periods, split_periods
from charts import chart_html, equity_chart_data, price_chart_data
from prices import STOCKS, find_big_jumps, load_prices, price_file, update_prices
from report import make_report, pdf_equity_chart, pdf_price_chart
from rules import (CONDITIONS, DEFAULT_PRESET, JOINS, MAX_CONDITIONS, PRESETS, rule_lines,
                   side_signal)

CUSTOM_RULE = "Своё правило"
CHART_KINDS = ["Линия", "Свечи", "Бары"]
TIMEFRAMES = {"День": None, "Неделя": "W", "Месяц": "M", "Квартал": "Q"}
# Короткие подписи интервалов, как в TradingView.
TIMEFRAME_LABELS = {"День": "1Д", "Неделя": "1Н", "Месяц": "1М", "Квартал": "3М"}
# Сколько последних лет показывать на графике цены.
CHART_PERIODS = {"1 год": 1, "3 года": 3, "5 лет": 5, "Всё": None}
EQUITY_HEIGHT = 300
PRICE_HEIGHT = 480
WATCHLIST_HEIGHT = 720
WATCHLIST_COLUMNS = [1.2, 1.1, 0.9, 1.1]


@st.cache_data
def read_prices(ticker):
    return load_prices(ticker)


def init_state():
    # Правило, акция и список сравнения хранятся отдельно от элементов ввода:
    # элементы живут в окнах, а Streamlit стирает их значения, когда окно закрыто.
    defaults = {"ticker": next(iter(STOCKS)), "rule": PRESETS[DEFAULT_PRESET],
                "rule_name": DEFAULT_PRESET, "cash": 100_000, "fee": 0.05,
                "tickers": list(STOCKS)}
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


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
    conditions = []
    for i in range(count):
        condition = st.session_state[f"{side}_condition_{i}"]
        # У условий по дате поля с числом нет, и Streamlit мог стереть его старое значение.
        value = (st.session_state[f"{side}_value_{i}"] if CONDITIONS[condition]["setting"]
                 else None)
        conditions.append((condition, value))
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
    st.markdown(f"**{title}**")
    count = st.session_state[f"{side}_count"]
    for i in range(count):
        condition_column, value_column = st.columns([3, 2], vertical_alignment="bottom")
        condition = condition_column.selectbox(
            f"Условие {i + 1}", list(CONDITIONS), format_func=lambda key: CONDITIONS[key]["name"],
            key=f"{side}_condition_{i}", on_change=condition_changed, args=(side, i))
        settings = CONDITIONS[condition]
        if settings["setting"]:
            value_column.number_input(settings["setting"], min_value=settings["min"],
                                      max_value=settings["max"], step=1, key=f"{side}_value_{i}",
                                      on_change=rule_changed)
    if count > 1:
        st.radio("Как объединить условия", list(JOINS), format_func=JOINS.get,
                 key=f"{side}_join", on_change=rule_changed, horizontal=True)
    buttons = st.container(horizontal=True)
    buttons.button("Добавить условие", key=f"{side}_add", on_click=add_condition,
                   args=(side,), disabled=count >= MAX_CONDITIONS)
    buttons.button("Убрать последнее", key=f"{side}_remove", on_click=remove_condition,
                   args=(side,), disabled=count <= 1)


def start_rule_editing():
    # В окне правится черновик: правило меняется, только когда нажали «Применить».
    rule = st.session_state.rule
    set_side("buy", rule["buy"])
    set_side("sell", rule["sell"])
    st.session_state.preset = st.session_state.rule_name
    st.session_state.cash_input = st.session_state.cash
    st.session_state.fee_input = st.session_state.fee


@st.dialog("Настройки правила", width="medium")
def rule_dialog():
    conditions_tab, account_tab, presets_tab = st.tabs(
        ["Условия", "Счёт и комиссия", "Готовые правила"])
    with conditions_tab:
        condition_inputs("buy", "Покупать, когда…")
        st.divider()
        condition_inputs("sell", "Продавать, когда…")
        st.caption("Решение принимается по цене закрытия, сделка проходит по цене открытия "
                   "следующего дня. Чем больше условий, тем легче подогнать правило под прошлое.")
    with account_tab:
        st.number_input("Начальная сумма, ₽", min_value=1000, step=10_000, key="cash_input")
        st.number_input("Комиссия за сделку, %", min_value=0.0, max_value=1.0, step=0.01,
                        format="%.2f", key="fee_input")
    with presets_tab:
        st.selectbox("Правило", list(PRESETS) + [CUSTOM_RULE], key="preset",
                     on_change=apply_preset)
        st.caption(f"Покупать, когда: {side_text(current_side('buy'))}")
        st.caption(f"Продавать, когда: {side_text(current_side('sell'))}")
    buttons = st.container(horizontal=True, horizontal_alignment="right")
    if buttons.button("Отмена", key="cancel_rule"):
        st.rerun()
    if buttons.button("Применить", key="apply_rule", type="primary"):
        st.session_state.rule = current_rule()
        st.session_state.rule_name = st.session_state.preset
        st.session_state.cash = st.session_state.cash_input
        st.session_state.fee = st.session_state.fee_input
        st.rerun()


def set_compared(tickers):
    st.session_state.tickers = list(tickers)
    for ticker in STOCKS:
        st.session_state[f"compare_{ticker}"] = ticker in tickers


def start_stock_search():
    set_compared(st.session_state.tickers)


def toggle_compare(ticker):
    chosen = set(st.session_state.tickers)
    if st.session_state[f"compare_{ticker}"]:
        chosen.add(ticker)
    else:
        chosen.discard(ticker)
    # Порядок как в общем списке, а не в порядке щелчков.
    st.session_state.tickers = [t for t in STOCKS if t in chosen]


@st.dialog("Поиск акции", width="medium", on_dismiss="rerun")
def stock_dialog():
    # Streamlit под полем пишет по-английски «Press Enter to apply», отключить это нельзя,
    # поэтому подсказка скрыта стилем, а про Enter сказано в подписи поля.
    st.html("<style>[data-testid='InputInstructions'] {display: none;}</style>")
    query = st.text_input("Тикер или название, затем Enter", key="search",
                          placeholder="например, газ")
    buttons = st.container(horizontal=True, vertical_alignment="center")
    buttons.button("Выбрать все", key="select_all", on_click=set_compared, args=(list(STOCKS),))
    buttons.button("Снять все", key="clear_all", on_click=set_compared, args=([],))
    buttons.caption(f"В сравнении: {len(st.session_state.tickers)} из {len(STOCKS)}")
    found = [t for t, name in STOCKS.items() if query.strip().lower() in f"{t} {name}".lower()]
    if not found:
        st.write("Ничего не найдено.")
    with st.container(height=420, border=False):
        for ticker in found:
            name_column, compare_column = st.columns([3, 1], vertical_alignment="center")
            if name_column.button(f"**{ticker}** · {STOCKS[ticker]}", key=f"open_{ticker}",
                                  type="tertiary", help="Открыть на графике"):
                st.session_state.ticker = ticker
                st.rerun()
            compare_column.checkbox("Сравнивать", key=f"compare_{ticker}",
                                    on_change=toggle_compare, args=(ticker,))
    st.caption("Щелчок по названию открывает акцию на графике. Галочка добавляет её в список "
               "акций справа и в таблицу «На других акциях».")


def pick_stock(ticker):
    st.session_state.ticker = ticker


def percent(value):
    return f"{value * 100:+.1f} %".replace(".", ",")


def short_percent(value):
    # В узком списке акций без десятых: +343 %, а у малых чисел оставляем одну цифру.
    digits = 0 if abs(value) >= 0.1 else 1
    return f"{value * 100:+.{digits}f} %".replace(".", ",")


def money(value):
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def price(value):
    # У дешёвых акций (Россети, РусГидро) цена меньше рубля, двух знаков после запятой мало.
    digits = 2 if value >= 10 else 4
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def colored(text, positive):
    return f":green[{text}]" if positive else f":red[{text}]"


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
        if settings["setting"]:
            setting = settings["setting"][0].lower() + settings["setting"][1:]
            parts.append(f"{settings['name']} ({setting}: {value})")
        else:
            parts.append(settings["name"])
    return (" И " if side["join"] == "all" else " ИЛИ ").join(parts)


def check_new_data():
    # Запоминаем правило, с которым открыли новые данные: если его потом изменят,
    # проверка уже не честная и нужно предупредить. Новые данные открываются сразу
    # по всем акциям, потому что их показывает и список акций.
    st.session_state.checked_rule = st.session_state.rule


def test_rule(prices, rule, cash, fee):
    buy_signal = side_signal(prices, rule["buy"])
    sell_signal = side_signal(prices, rule["sell"])
    return run_periods(prices, buy_signal, sell_signal, cash, fee)


def beats_hold(rule, hold):
    return rule["total_return"] > hold["total_return"]


def stock_rows(tickers, rule, cash, fee, show_new):
    periods = ["old", "new"] if show_new else ["old"]
    rows = []
    for ticker in tickers:
        if not price_file(ticker).exists():
            continue
        prices = read_prices(ticker)
        results = test_rule(prices, rule, cash, fee)
        # До проверки последние цены тоже скрыты: показываем конец старых данных.
        visible = prices if show_new else prices[split_periods(prices)[0]]
        close = visible["close"]
        row = {"ticker": ticker, "price": close.iloc[-1], "change": close.iloc[-1] / close.iloc[-2] - 1}
        for period in periods:
            row[period] = {"rule": metrics(results[period]["rule"]),
                           "hold": metrics(results[period]["hold"])}
        rows.append(row)
    return rows


def stocks_table(rows, show_new):
    periods = {"old": "Старые"}
    if show_new:
        periods["new"] = "Новые"
    table = []
    for row in rows:
        line = {"Акция": f"{STOCKS[row['ticker']]} ({row['ticker']})"}
        for period, title in periods.items():
            rule_metrics, hold_metrics = row[period]["rule"], row[period]["hold"]
            line[f"{title}: правило"] = percent(rule_metrics["total_return"])
            line[f"{title}: купил и держи"] = percent(hold_metrics["total_return"])
            line[f"{title}: обогнало"] = "да" if beats_hold(rule_metrics, hold_metrics) else "нет"
        table.append(line)
    return pd.DataFrame(table)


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


def show_trades(trades):
    if trades.empty:
        st.write("Правило не совершило ни одной сделки.")
    else:
        st.table(trades_table(trades), hide_index=True, height=360)


st.set_page_config(page_title="Обгони рынок", layout="wide")
init_state()
ticker = st.session_state.ticker
rule = st.session_state.rule
cash = st.session_state.cash
fee = st.session_state.fee
tickers = st.session_state.tickers
checked_rule = st.session_state.get("checked_rule")
show_new = checked_rule is not None

# Верхняя панель как в TradingView: акция, свеча, вид графика и файлы.
toolbar = st.container(horizontal=True, vertical_alignment="center", gap="small")
toolbar.markdown("**Обгони рынок**", width="content")
if toolbar.button(ticker, key="search_stock", icon=":material/search:",
                  on_click=start_stock_search, help="Выбрать акцию"):
    stock_dialog()
timeframe = toolbar.segmented_control(
    "Одна свеча", list(TIMEFRAMES), default="День", required=True, key="timeframe",
    format_func=TIMEFRAME_LABELS.get, label_visibility="collapsed")
kind = toolbar.segmented_control("Вид графика", CHART_KINDS, default="Линия", required=True,
                                 key="chart_kind", label_visibility="collapsed")
toolbar.space("stretch")
# Кнопки скачивания заполняются в конце: отчёту нужны графики и таблицы, которые строятся ниже.
downloads = toolbar.container(horizontal=True, width="content", gap="small")

chart_column, list_column = st.columns([3.2, 1], gap="medium")
# Правая колонка заполняется в конце, но кнопка обновления цен нужна раньше графика,
# поэтому места в колонке занимаем заранее.
with list_column:
    watchlist_place = st.container()
    stock_card = st.container(border=True)
    stock_info = stock_card.container()
    update_clicked = stock_card.button(
        "Обновить цены", key="update", icon=":material/refresh:", width="stretch",
        help="Скачать свежие цены этой акции с Московской биржи. Нужен интернет.")

with chart_column:
    if update_clicked:
        try:
            update_prices(ticker)
            read_prices.clear()
            st.success("Цены обновлены")
        except ConnectionError as error:
            st.error(f"{error} Пока используются сохранённые цены.")

    if not price_file(ticker).exists():
        st.error("Сохранённых цен для этой акции нет. Нажмите «Обновить цены».")
        st.stop()

    prices = read_prices(ticker)
    for jump_date in find_big_jumps(prices):
        st.warning(f"{jump_date:%d.%m.%Y} цена изменилась больше чем на 50 % за день. "
                   "Возможно, это дробление акций, а не настоящее движение цены.")

    results = test_rule(prices, rule, cash, fee / 100)
    old, new = split_periods(prices)
    old_prices = prices[old]
    rule_result = results["old"]["rule"]
    hold_result = results["old"]["hold"]
    rule_metrics = metrics(rule_result)
    hold_metrics = metrics(hold_result)
    old_won = beats_hold(rule_metrics, hold_metrics)

    # До проверки новые данные скрыты, поэтому и на графике их показывать нельзя.
    if show_new:
        visible_prices = prices
        visible_trades = pd.concat([rule_result["trades"], results["new"]["rule"]["trades"]])
    else:
        visible_prices = old_prices
        visible_trades = rule_result["trades"]

    # График рисуется над выбором периода, но зависит от него, поэтому место занимаем заранее.
    chart_place = st.container()
    chart_period = st.segmented_control("Период графика", list(CHART_PERIODS), default="Всё",
                                        required=True, key="chart_period",
                                        label_visibility="collapsed")
    end = visible_prices["date"].iloc[-1]
    years = CHART_PERIODS[chart_period]
    start = end - pd.DateOffset(years=years) if years else visible_prices["date"].iloc[0]
    chart_prices = visible_prices[visible_prices["date"] >= start]
    chart_trades = visible_trades[visible_trades["buy_date"] >= start]
    # Линии считаем по всей истории, чтобы в начале периода они уже были известны.
    lines = rule_lines(prices.set_index("date")["close"], rule)
    averages = {name: line[chart_prices["date"].iloc[0]:end] for name, line in lines.items()}
    chart_title = f"{STOCKS[ticker]} · {TIMEFRAME_LABELS[timeframe]}"
    chart_place.iframe(chart_html(price_chart_data(chart_prices, chart_trades, averages, kind,
                                                   TIMEFRAMES[timeframe], chart_title)),
                       height=PRICE_HEIGHT)
    report_charts = []

    verdict = ("Правило обогнало «купил и держи»" if old_won
               else "Правило проиграло «купил и держи»")
    changed_warning = ("Вы уже видели новые данные и после этого изменили правило. "
                       "Проверка больше не такая честная: правило можно невольно "
                       "подогнать и под новые данные.")

    # Кнопка правила стоит прямо над результатами: правило меняют, глядя на то, что оно дало.
    tester_head = st.container(horizontal=True, vertical_alignment="center", gap="medium")
    tester_head.markdown("**Тестер правила**", width="content")
    if tester_head.button(f"Правило: {st.session_state.rule_name}", key="rule_settings",
                          type="primary", icon=":material/tune:", on_click=start_rule_editing,
                          help="Условия покупки и продажи, сумма и комиссия"):
        rule_dialog()
    st.caption(f"Покупать, когда: {side_text(rule['buy'])}. "
               f"Продавать, когда: {side_text(rule['sell'])}.")
    overview_tab, metrics_tab, trades_tab, stocks_tab = st.tabs(
        ["Обзор", "Метрики", "Сделки", "На других акциях"])

    equity_lines = [(rule_result["equity"], hold_result["equity"],
                     "Сколько стоит счёт: старые данные")]
    with overview_tab:
        if old_won:
            st.success(verdict)
        else:
            st.error(verdict)
        if not show_new:
            summary_column, check_column = st.columns([3, 1], gap="medium")
            with summary_column:
                st.caption(f"Старые данные: {period_dates(old_prices)}")
                show_metrics(st.columns(4), rule_metrics, hold_metrics)
                st.iframe(chart_html(equity_chart_data(*equity_lines[0])), height=EQUITY_HEIGHT)
            with check_column.container(border=True):
                st.markdown("**Проверка на новых данных**")
                st.write(f"Последние {TEST_YEARS} года истории скрыты. Откройте их, когда "
                         "правило готово: так видно, работает ли оно на ценах, которых не видело.")
                st.button("Проверить на новых данных", type="primary", key="check",
                          on_click=check_new_data, width="stretch")
        else:
            new_rule_metrics = metrics(results["new"]["rule"])
            new_hold_metrics = metrics(results["new"]["hold"])
            if checked_rule != rule:
                st.warning(changed_warning)
            confirmed = confirmation(old_won, beats_hold(new_rule_metrics, new_hold_metrics))
            st.info(confirmed)
            equity_lines.append((results["new"]["rule"]["equity"], results["new"]["hold"]["equity"],
                                 "Сколько стоит счёт: новые данные"))
            old_column, new_column = st.columns(2, gap="medium")
            for column, title, period_prices, period_rule, period_hold, line in [
                (old_column, "Старые данные", old_prices, rule_metrics, hold_metrics,
                 equity_lines[0]),
                (new_column, "Новые данные", prices[new], new_rule_metrics, new_hold_metrics,
                 equity_lines[1]),
            ]:
                with column:
                    st.subheader(title)
                    st.caption(period_dates(period_prices))
                    # В половине ширины четыре числа в ряд не помещаются, поэтому два ряда.
                    left, right = st.columns(2)
                    show_metrics([left, right, left, right], period_rule, period_hold)
                    st.iframe(chart_html(equity_chart_data(*line)), height=EQUITY_HEIGHT)
    # Для PDF те же графики рисует matplotlib: картинки браузерных графиков без браузера не сделать.
    for line in equity_lines:
        report_charts.append(partial(pdf_equity_chart, *line))
    report_charts.append(partial(pdf_price_chart, chart_prices, chart_trades, averages, kind,
                                 TIMEFRAMES[timeframe]))

    with metrics_tab:
        st.caption(f"Старые данные: {period_dates(old_prices)}")
        st.table(metrics_table(rule_metrics, hold_metrics), hide_index=True)
        if show_new:
            st.caption(f"Новые данные: {period_dates(prices[new])}")
            st.table(metrics_table(new_rule_metrics, new_hold_metrics), hide_index=True)

    with trades_tab:
        st.caption("Старые данные")
        show_trades(rule_result["trades"])
        if show_new:
            st.caption("Новые данные")
            show_trades(results["new"]["rule"]["trades"])

    rows = stock_rows(tickers, rule, cash, fee / 100, show_new)
    stocks_report = []
    with stocks_tab:
        st.write("Если правило обгоняет «купил и держи» только на одной акции, это может быть "
                 "везением. Если на большинстве, это уже довод в его пользу. Список акций "
                 "меняется кнопкой «Изменить» над списком справа.")
        if not rows:
            st.write("Акции для сравнения не выбраны.")
            stocks_report.append("Акции для сравнения не выбраны.")
        else:
            stocks = stocks_table(rows, show_new)
            wins = [wins_text(stocks, "Старые")]
            if show_new:
                wins.append(wins_text(stocks, "Новые"))
            for line in wins:
                st.write(line)
            # Простая таблица, а не st.dataframe: у интерактивной таблицы меню и подсказки
            # на английском.
            st.table(stocks, hide_index=True)
            stocks_report = wins + [stocks]

    source = (f"Источник цен: Московская биржа (ISS API), дневные свечи {STOCKS[ticker]} "
              f"с {prices['date'].iloc[0]:%d.%m.%Y} по {prices['date'].iloc[-1]:%d.%m.%Y}. "
              "Дивиденды и налоги не учтены. Прошлая доходность не гарантирует будущую.")
    st.caption(source)
    # Лицензия библиотеки графиков требует указать TradingView и дать ссылку на сайт.
    st.caption("Графики: TradingView Lightweight Charts™, © TradingView, Inc., "
               "[tradingview.com](https://www.tradingview.com/).")

with watchlist_place:
    head = st.container(horizontal=True, vertical_alignment="center")
    head.markdown("**Список акций**")
    head.space("stretch")
    if head.button("Изменить", key="add_stocks", icon=":material/add:",
                   on_click=start_stock_search, help="Добавить или убрать акции"):
        stock_dialog()
    period = "new" if show_new else "old"
    with st.container(height=WATCHLIST_HEIGHT, border=False, gap="xxsmall"):
        for column, title in zip(st.columns(WATCHLIST_COLUMNS), ["Акция", "Цена", "Изм.", "Правило"]):
            column.caption(title)
        for row in rows:
            row_rule, row_hold = row[period]["rule"], row[period]["hold"]
            name, last, change, result = st.columns(WATCHLIST_COLUMNS, vertical_alignment="center")
            # Акция на графике выделена, как выбранная строка в TradingView.
            name.button(row["ticker"], key=f"pick_{row['ticker']}", on_click=pick_stock,
                        args=(row["ticker"],), help=STOCKS[row["ticker"]],
                        type="primary" if row["ticker"] == ticker else "tertiary")
            last.markdown(price(row["price"]))
            change.markdown(colored(f"{row['change'] * 100:+.2f}".replace(".", ","),
                                    row["change"] >= 0))
            result.markdown(colored(short_percent(row_rule["total_return"]),
                                    beats_hold(row_rule, row_hold)))
    if rows:
        wins = sum(beats_hold(row[period]["rule"], row[period]["hold"]) for row in rows)
        data_name = "новых" if show_new else "старых"
        st.caption(f"Зелёный в столбце «Правило» — правило обогнало «купил и держи» на {data_name} "
                   f"данных. Всего: {wins} из {len(rows)}.")
    else:
        st.caption("Список пуст. Добавьте акции кнопкой «Изменить».")
    with stock_info:
        last_day = visible_prices.iloc[-1]
        st.caption(f"{STOCKS[ticker]} · {ticker} · Мосбиржа, режим TQBR")
        st.markdown(f"**{price(last_day['close'])} ₽** на {last_day['date']:%d.%m.%Y}")
        st.caption(f"Старые данные: {len(old_prices)} торговых дней, {period_dates(old_prices)}. "
                   "Цены скорректированы на дробления акций, дивиденды не учтены.")

# Отчёт повторяет экран: новые данные попадают в него только после проверки.
trades_by_period = {"Старые данные": rule_result["trades"]}
results_report = [verdict, f"Старые данные: {period_dates(old_prices)}",
                  metrics_table(rule_metrics, hold_metrics)]
if show_new:
    trades_by_period["Новые данные"] = results["new"]["rule"]["trades"]
    if checked_rule != rule:
        results_report.append(changed_warning)
    results_report += [confirmed, f"Новые данные: {period_dates(prices[new])}",
                       metrics_table(new_rule_metrics, new_hold_metrics)]

trades_report = []
for period_title, trades in trades_by_period.items():
    trades_report.append(period_title)
    trades_report.append(trades_table(trades) if not trades.empty
                         else "Правило не совершило ни одной сделки.")

today = pd.Timestamp.today()
report_title = f"Обгони рынок: {STOCKS[ticker]} ({ticker})"
report_sections = [
    ("Настройки", [
        f"Акция: {STOCKS[ticker]} ({ticker})",
        f"Правило: {st.session_state.rule_name}",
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
    st.download_button("Отчёт PDF", partial(make_report, report_title, report_sections),
                       file_name=f"{file_stem}.pdf", mime="application/pdf", key="download_report",
                       icon=":material/download:", on_click="ignore")
    st.download_button("Сделки CSV", trades_csv(trades_by_period),
                       file_name=f"{file_stem}_trades.csv", mime="text/csv",
                       key="download_trades", icon=":material/download:", on_click="ignore")
