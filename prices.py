from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

STOCKS = {
    # Сбербанк первым: он выбран по умолчанию. Остальные по алфавиту.
    "SBER": "Сбербанк",
    "ALRS": "Алроса",
    "AFKS": "АФК Система",
    "AFLT": "Аэрофлот",
    "BSPB": "Банк Санкт-Петербург",
    "VTBR": "ВТБ",
    "GAZP": "Газпром",
    "SIBN": "Газпром нефть",
    "IRAO": "Интер РАО",
    "LKOH": "Лукойл",
    "MGNT": "Магнит",
    "MTLR": "Мечел",
    "MAGN": "ММК",
    "MOEX": "Мосбиржа",
    "MSNG": "Мосэнерго",
    "MTSS": "МТС",
    "NLMK": "НЛМК",
    "NMTP": "НМТП",
    "NVTK": "Новатэк",
    "GMKN": "Норникель",
    "PLZL": "Полюс",
    "RASP": "Распадская",
    "ROSN": "Роснефть",
    "FEES": "Россети",
    "RTKM": "Ростелеком",
    "HYDR": "РусГидро",
    "CHMF": "Северсталь",
    "SNGS": "Сургутнефтегаз",
    "TATN": "Татнефть",
    "TRNFP": "Транснефть, прив.",
    "PHOR": "ФосАгро",
}

START_DATE = "2015-01-01"
COLUMNS = ["date", "open", "high", "low", "close", "volume"]
MAX_DAILY_CHANGE = 0.5

PROJECT_DIR = Path(__file__).parent
DATA_DIR = PROJECT_DIR / "data"
# Сертификат Мосбиржи подписан НУЦ Минцифры, которого нет в стандартном
# наборе сертификатов Python. Без этого файла проверка HTTPS не проходит.
CA_FILE = PROJECT_DIR / "certs" / "russian_trusted_root_ca.pem"

CANDLES_URL = (
    "https://iss.moex.com/iss/engines/stock/markets/shares/"
    "boards/TQBR/securities/{ticker}/candles.json"
)
NO_CONNECTION_MESSAGE = (
    "Не удалось получить цены с биржи. Проверьте интернет и выключите VPN."
)


def download_prices(ticker):
    # Сегодняшняя свеча ещё не закончена, поэтому берём историю по вчерашний день.
    till = date.today() - timedelta(days=1)
    verify = str(CA_FILE) if CA_FILE.exists() else True

    rows = []
    columns = None
    start = 0
    while True:
        params = {
            "from": START_DATE,
            "till": till.isoformat(),
            "interval": 24,
            "start": start,
            "iss.meta": "off",
        }
        response = requests.get(
            CANDLES_URL.format(ticker=ticker), params=params, timeout=30, verify=verify
        )
        response.raise_for_status()
        candles = response.json()["candles"]
        # Биржа отдаёт данные страницами, пустая страница значит конец истории.
        if not candles["data"]:
            break
        columns = candles["columns"]
        rows.extend(candles["data"])
        start += len(candles["data"])

    if not rows:
        raise ValueError(f"Биржа не вернула цен для {ticker}")

    prices = pd.DataFrame(rows, columns=columns).rename(columns={"begin": "date"})
    prices["date"] = pd.to_datetime(prices["date"]).dt.normalize()
    return prices[COLUMNS]


def check_prices(prices):
    if prices["date"].duplicated().any():
        raise ValueError("В ценах есть повторяющиеся даты")
    if not prices["date"].is_monotonic_increasing:
        raise ValueError("Даты в ценах идут не по порядку")
    price_columns = ["open", "high", "low", "close"]
    if prices[price_columns].isna().any().any():
        raise ValueError("В ценах есть пустые значения")
    if (prices[price_columns] <= 0).any().any():
        raise ValueError("В ценах есть нулевые или отрицательные значения")


def find_big_jumps(prices):
    # Скачок больше 50 % за день чаще всего означает дробление акций,
    # а не настоящее движение цены. Такие даты показываем пользователю.
    change = prices["close"].pct_change().abs()
    return list(prices.loc[change > MAX_DAILY_CHANGE, "date"].dt.date)


def resample_prices(prices, period):
    # Свеча за неделю или месяц собирается из дневных: открытие первого дня,
    # закрытие последнего, максимум и минимум за все дни. period: "W", "M" или "Q".
    groups = prices.groupby(prices["date"].dt.to_period(period))
    candles = groups.agg(open=("open", "first"), high=("high", "max"),
                         low=("low", "min"), close=("close", "last"))
    candles.insert(0, "date", candles.index.to_timestamp())
    return candles.reset_index(drop=True)


def price_file(ticker):
    return DATA_DIR / f"{ticker}_daily.csv"


def save_prices(ticker, prices):
    DATA_DIR.mkdir(exist_ok=True)
    prices.to_csv(price_file(ticker), index=False, date_format="%Y-%m-%d")


def load_prices(ticker):
    prices = pd.read_csv(price_file(ticker), parse_dates=["date"])
    check_prices(prices)
    return prices


def update_prices(ticker):
    try:
        prices = download_prices(ticker)
    except requests.RequestException as error:
        raise ConnectionError(NO_CONNECTION_MESSAGE) from error
    check_prices(prices)
    save_prices(ticker, prices)
    return prices


if __name__ == "__main__":
    for ticker, name in STOCKS.items():
        prices = update_prices(ticker)
        first, last = prices["date"].iloc[0].date(), prices["date"].iloc[-1].date()
        print(f"{ticker} ({name}): {len(prices)} дней, с {first} по {last}")
        for jump_date in find_big_jumps(prices):
            print(f"  скачок цены больше 50 % на {jump_date}")
