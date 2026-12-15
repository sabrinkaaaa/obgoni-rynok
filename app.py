import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from backtest import TEST_YEARS, metrics, run_periods, split_periods
from prices import STOCKS, find_big_jumps, load_prices, price_file, update_prices
from rules import CONDITIONS, DEFAULT_PRESET, PRESETS, condition_met, sma

CUSTOM_RULE = "Своё правило"
RULE_COLOR = "#1f6fb4"
HOLD_COLOR = "#9a9a9a"


@st.cache_data
def read_prices(ticker):
    return load_prices(ticker)


def apply_preset():
    preset = PRESETS.get(st.session_state.preset)
    if preset:
        st.session_state.buy_condition, st.session_state.buy_value = preset["buy"]
        st.session_state.sell_condition, st.session_state.sell_value = preset["sell"]


def current_rule():
    return {
        "buy": (st.session_state.buy_condition, st.session_state.buy_value),
        "sell": (st.session_state.sell_condition, st.session_state.sell_value),
    }


def rule_changed():
    # Если пользователь вернул настройки готового правила, снова показываем его название.
    rule = current_rule()
    st.session_state.preset = next(
        (name for name, preset in PRESETS.items() if preset == rule), CUSTOM_RULE)


def condition_changed(side):
    # У условий разные настройки (дни или уровень RSI), поэтому подставляем значение по умолчанию.
    condition = st.session_state[f"{side}_condition"]
    st.session_state[f"{side}_value"] = CONDITIONS[condition]["default"]
    rule_changed()


def condition_inputs(side, title):
    st.subheader(title)
    condition = st.selectbox(
        "Условие", list(CONDITIONS), format_func=lambda key: CONDITIONS[key]["name"],
        key=f"{side}_condition", on_change=condition_changed, args=(side,))
    settings = CONDITIONS[condition]
    st.number_input(settings["setting"], min_value=settings["min"], max_value=settings["max"],
                    step=1, key=f"{side}_value", on_change=rule_changed)


def percent(value):
    return f"{value * 100:+.1f} %".replace(".", ",")


def money(value):
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def show_metrics(rule, hold):
    columns = st.columns(4)
    rows = [
        ("Доходность", percent(rule["total_return"]), percent(hold["total_return"])),
        ("Коэффициент Шарпа", f"{rule['sharpe']:.2f}".replace(".", ","),
         f"{hold['sharpe']:.2f}".replace(".", ",")),
        ("Максимальная просадка", percent(rule["max_drawdown"]), percent(hold["max_drawdown"])),
        ("Число сделок", str(rule["trades"]), str(hold["trades"])),
    ]
    for column, (label, rule_value, hold_value) in zip(columns, rows):
        column.metric(label, rule_value)
        column.caption(f"Купил и держи: {hold_value}")


def equity_chart(rule_equity, hold_equity):
    figure = go.Figure()
    figure.add_scatter(x=rule_equity.index, y=rule_equity, name="Правило",
                       line={"color": RULE_COLOR})
    figure.add_scatter(x=hold_equity.index, y=hold_equity, name="Купил и держи",
                       line={"color": HOLD_COLOR})
    figure.update_layout(title="Сколько стоит счёт", yaxis_title="Рублей",
                         hovermode="x unified", legend={"orientation": "h", "y": -0.15})
    return figure


def price_chart(prices, trades, averages):
    figure = go.Figure()
    figure.add_scatter(x=prices["date"], y=prices["close"], name="Цена закрытия",
                       line={"color": "#444444", "width": 1})
    for days, line in averages.items():
        figure.add_scatter(x=prices["date"], y=line, name=f"Средняя за {days} дн.",
                           line={"width": 1.5})
    figure.add_scatter(x=trades["buy_date"], y=trades["buy_price"], mode="markers",
                       name="Покупка", marker={"symbol": "triangle-up", "size": 10, "color": "#2a9d3a"})
    closed = trades[~trades["is_open"]]
    figure.add_scatter(x=closed["sell_date"], y=closed["sell_price"], mode="markers",
                       name="Продажа", marker={"symbol": "triangle-down", "size": 10, "color": "#d1342f"})
    figure.update_layout(title="Цена и сделки", yaxis_title="Рублей за акцию",
                         hovermode="x unified", legend={"orientation": "h", "y": -0.15})
    return figure


def trades_table(trades):
    return pd.DataFrame({
        "Дата покупки": trades["buy_date"].dt.strftime("%d.%m.%Y"),
        "Цена покупки": trades["buy_price"].map(money),
        "Дата продажи": trades["sell_date"].dt.strftime("%d.%m.%Y").fillna("ещё не продана"),
        "Цена продажи": trades["sell_price"].map(money),
        "Результат, ₽": trades["profit"].map(money),
        "Результат, %": trades["profit_pct"].map(percent),
    })


st.set_page_config(page_title="Обгони рынок", layout="wide")

if "preset" not in st.session_state:
    st.session_state.preset = DEFAULT_PRESET
    apply_preset()

with st.sidebar:
    st.header("Настройки")
    ticker = st.selectbox("Акция", list(STOCKS), format_func=lambda t: f"{STOCKS[t]} ({t})")
    st.selectbox("Правило", list(PRESETS) + [CUSTOM_RULE], key="preset", on_change=apply_preset)
    condition_inputs("buy", "Покупать, когда…")
    condition_inputs("sell", "Продавать, когда…")
    st.subheader("Деньги")
    cash = st.number_input("Начальная сумма, ₽", min_value=1000, value=100_000, step=10_000)
    fee = st.number_input("Комиссия за сделку, %", min_value=0.0, max_value=1.0,
                          value=0.05, step=0.01, format="%.2f")
    if st.button("Обновить цены с биржи"):
        try:
            update_prices(ticker)
            read_prices.clear()
            st.success("Цены обновлены")
        except ConnectionError as error:
            st.error(f"{error} Пока используются сохранённые цены.")

st.title("Обгони рынок")
st.write(
    "Соберите торговое правило и проверьте на прошлых ценах, заработало бы оно больше, "
    f"чем «купил и держи». Последние {TEST_YEARS} года истории пока скрыты: "
    "на них правило можно будет проверить в конце."
)

if not price_file(ticker).exists():
    st.error("Сохранённых цен для этой акции нет. Нажмите «Обновить цены с биржи».")
    st.stop()

prices = read_prices(ticker)
for jump_date in find_big_jumps(prices):
    st.warning(f"{jump_date:%d.%m.%Y} цена изменилась больше чем на 50 % за день. "
               "Возможно, это дробление акций, а не настоящее движение цены.")

rule = current_rule()
buy_signal = condition_met(prices, *rule["buy"])
sell_signal = condition_met(prices, *rule["sell"])
results = run_periods(prices, buy_signal, sell_signal, cash, fee / 100)
old, _ = split_periods(prices)
old_prices = prices[old]
rule_result = results["old"]["rule"]
hold_result = results["old"]["hold"]
rule_metrics = metrics(rule_result)
hold_metrics = metrics(hold_result)

if rule_metrics["total_return"] > hold_metrics["total_return"]:
    st.success("Правило обогнало «купил и держи»")
else:
    st.error("Правило проиграло «купил и держи»")

first, last = old_prices["date"].iloc[0], old_prices["date"].iloc[-1]
st.caption(f"Старые данные: с {first:%d.%m.%Y} по {last:%d.%m.%Y}")
show_metrics(rule_metrics, hold_metrics)

st.plotly_chart(equity_chart(rule_result["equity"], hold_result["equity"]))

# Средние считаем по всей истории, чтобы в начале периода они уже были известны.
averages = {}
for condition, value in rule.values():
    if condition in ("above_sma", "below_sma"):
        averages[value] = sma(prices["close"], value)[old]
st.plotly_chart(price_chart(old_prices, rule_result["trades"], averages))

st.subheader("Сделки")
if rule_result["trades"].empty:
    st.write("Правило не совершило ни одной сделки.")
else:
    st.dataframe(trades_table(rule_result["trades"]), hide_index=True)

st.caption(
    f"Источник цен: Московская биржа (ISS API), дневные свечи {STOCKS[ticker]} "
    f"с {prices['date'].iloc[0]:%d.%m.%Y} по {prices['date'].iloc[-1]:%d.%m.%Y}. "
    "Дивиденды и налоги не учтены. Прошлая доходность не гарантирует будущую."
)
