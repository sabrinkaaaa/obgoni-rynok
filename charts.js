// Рисует график по данным DATA из charts.py библиотекой TradingView Lightweight Charts.
const L = LightweightCharts;
const MONTHS = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"];
const numbers = new Intl.NumberFormat("ru-RU", {
  minimumFractionDigits: DATA.digits, maximumFractionDigits: DATA.digits,
});
// На шкале числа без единиц, как у TradingView, в легенде - с рублями.
const axisNumber = value => numbers.format(value);
const number = value => numbers.format(value) + DATA.unit;

// Время приходит то строкой "2024-07-11", то объектом {year, month, day}.
function dateKey(time) {
  if (typeof time === "string") return time;
  if (typeof time === "number") return new Date(time * 1000).toISOString().slice(0, 10);
  const pad = value => String(value).padStart(2, "0");
  return `${time.year}-${pad(time.month)}-${pad(time.day)}`;
}

function russianDate(time) {
  const [year, month, day] = dateKey(time).split("-");
  return `${day}.${month}.${year}`;
}

// Подписи оси дат пишем сами, чтобы месяцы были по-русски в любом браузере.
function tickMark(time, type) {
  const [year, month, day] = dateKey(time).split("-").map(Number);
  if (type === L.TickMarkType.Year) return String(year);
  if (type === L.TickMarkType.Month) return MONTHS[month - 1];
  return `${day} ${MONTHS[month - 1]}`;
}

// Размер задаём сами, а не через autoSize: иначе график вписывается в окно до того,
// как окно получило размер, и вначале видна только часть периода.
const chart = L.createChart(document.getElementById("chart"), {
  width: window.innerWidth, height: window.innerHeight,
  layout: { background: { color: "#131722" }, textColor: "#b2b5be", fontSize: 12,
            attributionLogo: true },
  grid: { vertLines: { color: "#1e222d" }, horzLines: { color: "#1e222d" } },
  crosshair: { mode: L.CrosshairMode.Normal },
  rightPriceScale: { borderColor: "#2a2e39", scaleMargins: { top: 0.15, bottom: 0.08 } },
  timeScale: { borderColor: "#2a2e39", tickMarkFormatter: tickMark, minBarSpacing: 0.05 },
  localization: { locale: "ru-RU", timeFormatter: russianDate, priceFormatter: axisNumber },
});

const KINDS = { Line: L.LineSeries, Candlestick: L.CandlestickSeries, Bar: L.BarSeries };
const priceFormat = { type: "custom", formatter: axisNumber, minMove: Math.pow(10, -DATA.digits) };
const added = DATA.series.map((item, i) => {
  const options = { priceFormat, priceLineVisible: i === 0 };
  if (item.type === "Line") {
    Object.assign(options, { color: item.color, lineWidth: item.width });
  } else {
    Object.assign(options, {
      upColor: DATA.up, downColor: DATA.down, borderVisible: false,
      wickUpColor: DATA.up, wickDownColor: DATA.down,
    });
  }
  const series = chart.addSeries(KINDS[item.type], options);
  series.setData(item.data);
  return { item, series };
});
// Без autoScale: false шкала цены на длинном периоде растягивалась до нуля.
if (DATA.markers.length) L.createSeriesMarkers(added[0].series, DATA.markers, { autoScale: false });
chart.timeScale().fitContent();
window.addEventListener("resize", () => {
  chart.resize(window.innerWidth, window.innerHeight);
  chart.timeScale().fitContent();
});

function pointText(point, color) {
  if (!("open" in point)) return `<span style="color:${color}">${number(point.value)}</span>`;
  const change = (point.close / point.open - 1) * 100;
  const candleColor = point.close >= point.open ? DATA.up : DATA.down;
  const sign = change >= 0 ? "+" : "−";
  const percent = Math.abs(change).toFixed(2).replace(".", ",");
  return `Откр <b style="color:${candleColor}">${number(point.open)}</b> ` +
         `Макс <b style="color:${candleColor}">${number(point.high)}</b> ` +
         `Мин <b style="color:${candleColor}">${number(point.low)}</b> ` +
         `Закр <b style="color:${candleColor}">${number(point.close)}</b> ` +
         `<span style="color:${candleColor}">(${sign}${percent} %)</span>`;
}

// Легенда в левом верхнем углу, как у TradingView: значения под перекрестием,
// а когда мышь не над графиком - последние значения.
function showLegend(param) {
  const time = param && param.time !== undefined ? param.time : null;
  const lines = [`<div class="title">${DATA.title}</div>`];
  if (time !== null) lines.push(`<div>${russianDate(time)}</div>`);
  for (const { item, series } of added) {
    const point = time === null ? item.data[item.data.length - 1] : param.seriesData.get(series);
    if (point) lines.push(`<div>${item.name}: ${pointText(point, item.color || "#d1d4dc")}</div>`);
  }
  for (const note of (time === null ? [] : DATA.notes[dateKey(time)] || [])) {
    lines.push(`<div style="color:${note.color}">${note.name} ${note.date}: ` +
               `${number(note.price)}</div>`);
  }
  document.getElementById("legend").innerHTML = lines.join("");
}

chart.subscribeCrosshairMove(showLegend);
showLegend(null);
