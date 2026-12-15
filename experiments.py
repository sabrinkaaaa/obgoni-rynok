from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from backtest import TEST_YEARS, metrics, run_periods
from prices import STOCKS, load_prices
from rules import PRESETS, condition_met

RESULTS_DIR = Path(__file__).parent / "docs" / "results"
CASH = 100_000
FEE = 0.0005
PERIODS = {"old": "Старые данные", "new": "Новые данные"}
PERIOD_COLORS = {"Старые данные": "#1f6fb4", "Новые данные": "#e07b24"}


def sma_rule(days):
    return {"buy": ("above_sma", days), "sell": ("below_sma", days)}


def test_rule(prices, rule, fee=FEE):
    buy_signal = condition_met(prices, *rule["buy"])
    sell_signal = condition_met(prices, *rule["sell"])
    return run_periods(prices, buy_signal, sell_signal, CASH, fee)


def summary(label, results, part="rule"):
    rows = []
    for period, period_name in PERIODS.items():
        values = metrics(results[period][part])
        rows.append({
            "Правило": label,
            "Данные": period_name,
            "Доходность, %": round(values["total_return"] * 100, 1),
            "Шарп": round(values["sharpe"], 2),
            "Макс. просадка, %": round(values["max_drawdown"] * 100, 1),
            "Сделок": values["trades"],
        })
    return rows


def compare_rules(prices, rules):
    rows = []
    for label, rule in rules.items():
        results = test_rule(prices, rule)
        rows += summary(label, results)
    # «Купил и держи» от правила не зависит, берём из последнего расчёта.
    rows += summary("Купил и держи", results, part="hold")
    return pd.DataFrame(rows)


def returns_chart(table, title):
    figure = go.Figure()
    for period_name, color in PERIOD_COLORS.items():
        part = table[table["Данные"] == period_name]
        figure.add_bar(x=part["Правило"], y=part["Доходность, %"], name=period_name,
                       marker_color=color, texttemplate="%{y:.1f}", textposition="outside")
    figure.update_layout(title=title, yaxis_title="Доходность за период, %", barmode="group")
    return figure


def sma_sweep(prices):
    rows = []
    for days in range(5, 251):
        results = test_rule(prices, sma_rule(days))
        rows.append({
            "Дней в средней": days,
            "Старые данные, %": metrics(results["old"]["rule"])["total_return"] * 100,
            "Новые данные, %": metrics(results["new"]["rule"])["total_return"] * 100,
        })
    table = pd.DataFrame(rows)
    for period_name in PERIODS.values():
        table[f"Место: {period_name.lower()}"] = (
            table[f"{period_name}, %"].rank(ascending=False, method="min").astype(int))
    hold = {name: metrics(results[period]["hold"])["total_return"] * 100
            for period, name in PERIODS.items()}
    return table.round(1), hold


def sweep_chart(table, hold, best_days, title):
    figure = go.Figure()
    for period_name, color in PERIOD_COLORS.items():
        figure.add_scatter(x=table["Дней в средней"], y=table[f"{period_name}, %"],
                           name=f"Правило SMA, {period_name.lower()}", line={"color": color})
        days = [table["Дней в средней"].min(), table["Дней в средней"].max()]
        figure.add_scatter(x=days, y=[hold[period_name]] * 2, mode="lines",
                           name=f"Купил и держи, {period_name.lower()}: {hold[period_name]:.1f} %".replace(".", ","),
                           line={"color": color, "dash": "dash"})
    figure.add_vline(x=best_days, line={"color": "#555555", "dash": "dot"},
                     annotation_text=f"Лучшая на старых данных: {best_days} дн.")
    figure.update_layout(title=title, xaxis_title="Дней в средней",
                         yaxis_title="Доходность за период, %")
    return figure


def equity_chart(results, title):
    figure = make_subplots(rows=1, cols=2, subplot_titles=list(PERIODS.values()))
    for column, period in enumerate(PERIODS, start=1):
        for part, name, color in [("rule", "Правило", "#1f6fb4"), ("hold", "Купил и держи", "#9a9a9a")]:
            equity = results[period][part]["equity"]
            figure.add_scatter(x=equity.index, y=equity, name=name, line={"color": color},
                               showlegend=column == 1, row=1, col=column)
    figure.update_layout(title=title, yaxis_title="Стоимость счёта, ₽")
    # Без этого Plotly пишет суммы как «700k», а месяцы по-английски.
    figure.update_yaxes(tickformat=",.0f")
    figure.update_xaxes(tickformat="%m.%Y")
    return figure


def save(table, figure, name, rows_to_print=None):
    table.to_csv(RESULTS_DIR / f"{name}.csv", index=False, encoding="utf-8-sig")
    # Запятая в дробях и пробел между разрядами, как принято в русском тексте.
    figure.update_layout(separators=", ", template="plotly_white", font={"size": 14},
                         legend={"orientation": "h", "y": -0.18})
    figure.write_image(RESULTS_DIR / f"{name}.png", width=1100, height=550, scale=2)
    print(f"\n{figure.layout.title.text}")
    print(table.head(rows_to_print).to_string(index=False))


def main():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    sber = load_prices("SBER")
    gazp = load_prices("GAZP")
    sma_rules = {f"SMA {days}": sma_rule(days) for days in (20, 50, 200)}
    print(f"Старые данные: всё до последних {TEST_YEARS} лет, новые: последние {TEST_YEARS} года. "
          f"Начальная сумма {CASH} ₽, комиссия {FEE * 100} %.")

    table = compare_rules(sber, sma_rules)
    save(table, returns_chart(table, "Эксперимент 1. Сбербанк: SMA 20, 50, 200 и «купил и держи»"),
         "1_sma_sber")

    table, hold = sma_sweep(sber)
    best = table.loc[table["Старые данные, %"].idxmax()]
    title = "Эксперимент 2. Сбербанк: доходность SMA от 5 до 250 дней"
    table = table.sort_values("Место: старые данные")
    save(table, sweep_chart(table.sort_values("Дней в средней"), hold, int(best["Дней в средней"]), title),
         "2_sma_sweep_sber", rows_to_print=10)
    # Корреляция Спирмена - это обычная корреляция мест, а места уже посчитаны.
    correlation = table["Место: старые данные"].corr(table["Место: новые данные"])
    print(f"\nЛучшая средняя на старых данных: {best['Дней в средней']:.0f} дней, "
          f"{best['Старые данные, %']} %. На новых: {best['Новые данные, %']} %, "
          f"место {best['Место: новые данные']:.0f} из {len(table)}.")
    for period_name in PERIODS.values():
        beat = (table[f"{period_name}, %"] > hold[period_name]).sum()
        print(f"{period_name}: «купил и держи» {hold[period_name]:.1f} %, "
              f"его обогнали {beat} средних из {len(table)}.")
    print(f"Связь мест на старых и новых данных (корреляция Спирмена): {correlation:.2f}")

    presets = {name: {"buy": rule["buy"], "sell": rule["sell"]} for name, rule in PRESETS.items()}
    table = compare_rules(sber, presets)
    save(table, returns_chart(table, "Эксперимент 3. Сбербанк: три готовых правила"), "3_presets_sber")

    rows = []
    for fee in (0, 0.0005, 0.003):
        results = test_rule(sber, sma_rule(20), fee)
        rows += summary(f"Комиссия {fee * 100:.2f} %".replace(".", ","), results)
    table = pd.DataFrame(rows)
    save(table, returns_chart(table, "Эксперимент 4. Сбербанк, SMA 20: влияние комиссии"),
         "4_fees_sber")

    table = compare_rules(gazp, sma_rules)
    save(table, returns_chart(table, f"Эксперимент 5. {STOCKS['GAZP']}: SMA 20, 50, 200 и «купил и держи»"),
         "5_sma_gazp")

    results = test_rule(sber, sma_rule(20))
    save(pd.DataFrame(summary("SMA 20", results) + summary("Купил и держи", results, "hold")),
         equity_chart(results, "Сбербанк: счёт правила SMA 20 и «купил и держи»"), "equity_sber_sma20")


if __name__ == "__main__":
    main()
