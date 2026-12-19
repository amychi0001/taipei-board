"""Private preview for the 600 x 800 Taipei weather and index dashboard."""
import argparse
import base64
import hashlib
import html
import io
import json
import math
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image, ImageDraw

from dashboard import API, ROOT, TW, add_freshness
from market_layout import WEEK, render_board

MARKETS = (("TWII", "台灣加權"), ("N225", "日經 225"), ("KS11", "南韓綜合"),
           ("DJI", "道瓊工業"), ("IXIC", "那斯達克"), ("SOX", "費城半導體"))
LOCAL = ROOT / "preview" / "markets"
SAMPLE = ROOT / "preview" / "market-demo"
WEATHER = API.replace("forecast_days=1", "forecast_days=6") + ",weather_code"
STOOQ = {"TWII": "%5Etwse", "N225": "%5Enkx", "KS11": "%5Ekospi"}
NASDAQ = {"IXIC": "COMP", "SOX": "SOX"}
FRED_DJIA = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DJIA"
CONDITIONS = {0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67,
              71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99}
DATA_ERRORS = (KeyError, OSError, TypeError, ValueError, IndexError, OverflowError)


def number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError("缺少有效數值")
    return value


def parse_weather(raw, now):
    current, daily = raw["current"], raw["daily"]
    stamp = datetime.fromisoformat(current["time"]).replace(tzinfo=TW)
    if not -900 <= (now - stamp).total_seconds() <= 7200 or raw["utc_offset_seconds"] != 28800:
        raise ValueError("天氣時間不符")
    days = []
    for i in range(6):
        date = now.date() + timedelta(days=i)
        if daily["time"][i] != date.isoformat():
            raise ValueError("預報日期不連續")
        high, low, chance, condition = [number(daily[key][i]) for key in (
            "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max", "weather_code")]
        if not -40 <= low <= high <= 60 or not 0 <= chance <= 100 or condition not in CONDITIONS:
            raise ValueError("天氣數值不符")
        days.append((date, round(high), round(low), round(chance), int(condition)))
    temp, code = number(current["temperature_2m"]), number(current["weather_code"])
    if not -40 <= temp <= 60 or code not in CONDITIONS:
        raise ValueError("目前天氣資料異常")
    return round(temp), int(code), days


def point(value):
    dec = Decimal(str(number(value)))
    if not Decimal("0.01") <= dec < Decimal(10_000_000):
        raise ValueError("指數超出有效範圍")
    return dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def quote_values(now, stamp, price, prior_close, ended=False):
    if not -300 <= (now - stamp).total_seconds() <= 7 * 86400:
        raise ValueError("報價時間不符")
    last, previous = point(price), point(prior_close)
    change = last - previous
    percent = (change * 100 / previous).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return stamp, last, change, percent, ended


def parse_quote(symbol, payload, now):
    """Read an already saved, local chart for layout checks only."""
    chart = payload["chart"]
    if chart.get("error") or not chart.get("result"):
        raise ValueError("無報價")
    info = chart["result"][0]
    meta = info["meta"]
    if meta["symbol"] != "^" + symbol or meta["instrumentType"] != "INDEX":
        raise ValueError("指數代碼不符")
    zone = timezone(timedelta(seconds=meta["gmtoffset"]))
    stamp = datetime.fromtimestamp(meta["regularMarketTime"], zone)
    dates = [datetime.fromtimestamp(t, zone).date() for t in info["timestamp"]]
    closes = info["indicators"]["quote"][0]["close"]
    if len(dates) != len(closes) or not dates or dates != sorted(set(dates)) or dates[-1] > stamp.date():
        raise ValueError("交易日資料不符")
    # chartPreviousClose refers to the start of the five-day window, not yesterday.
    prior = [v for d, v in zip(dates, closes) if d < stamp.date()]
    if not prior:
        raise ValueError("缺少前一交易日收盤價")
    session = meta["currentTradingPeriod"]["regular"]
    end = datetime.fromtimestamp(session["end"], zone)
    ended = stamp >= end and stamp.date() == dates[-1] == end.date()
    return quote_values(now, stamp, meta["regularMarketPrice"], prior[-1], ended)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url):
    allowed = (url == WEATHER or url.startswith("https://stooq.com/q/d/l/?s=%5E")
               or url.startswith("https://api.nasdaq.com/api/quote/")
               or url.startswith("https://query1.finance.yahoo.com/v8/finance/chart/%5E")
               or url.startswith(FRED_DJIA))
    if not allowed:
        raise ValueError("未設定的資料來源")
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 TaipeiBoard/1.0",
                                "Accept": "application/json,text/csv,*/*"})
    for attempt in range(2):
        try:
            with build_opener(NoRedirect).open(req, timeout=15) as response:
                data = response.read(1048577)
                if len(data) > 1048576 or response.status != 200:
                    raise ValueError("回應格式不符")
                return data.decode("utf-8-sig")
        except OSError:
            if attempt:
                raise


def download(url):
    return json.loads(fetch(url))


def daily_quote(rows, now, close_hour=23, close_minute=59):
    """rows: [(date, close)] ascending; return quote tuple for the last close."""
    rows = [(d, v) for d, v in rows if v is not None]
    if len(rows) < 2 or rows[-1][0] > now.date():
        raise ValueError("交易日資料不符")
    (day, last), (_, prior) = rows[-1], rows[-2]
    stamp = min(now, datetime(day.year, day.month, day.day, close_hour, close_minute, tzinfo=TW))
    return quote_values(now, stamp, last, prior, ended=True)


def parse_stooq(text, now, symbol=None):
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines or not lines[0].startswith("Date,"):
        raise ValueError("Stooq 資料格式不符")
    rows = []
    for ln in lines[1:]:
        parts = ln.split(",")
        rows.append((datetime.strptime(parts[0], "%Y-%m-%d").date(), float(parts[4])))
    close = {"TWII": (13, 30), "N225": (14, 0), "KS11": (14, 30)}.get(symbol, (23, 59))
    return daily_quote(rows, now, *close)


def parse_nasdaq(payload, now):
    rows = payload["data"]["tradesTable"]["rows"]
    parsed = [(datetime.strptime(r["date"], "%m/%d/%Y").date(),
               float(r["close"].replace(",", ""))) for r in rows]
    return daily_quote(sorted(parsed), now)


def parse_fred(text, now):
    rows = []
    for ln in text.strip().splitlines()[1:]:
        day, _, value = ln.partition(",")
        if value.strip() in ("", "."):
            continue
        rows.append((datetime.strptime(day.strip(), "%Y-%m-%d").date(), float(value)))
    return daily_quote(rows, now)


def fetch_quote(symbol, now):
    # Stooq/Nasdaq endpoints stopped responding from the cloud runner
    # (2026-12-18); Yahoo chart data is the primary source now.
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/%5E{symbol}"
           "?range=5d&interval=1d")
    for attempt in range(3):
        try:
            return parse_quote(symbol, json.loads(fetch(url)), now), "Yahoo"
        except DATA_ERRORS:
            if attempt == 2:
                break
    start = (now.date() - timedelta(days=21)).strftime("%Y%m%d")
    end = now.date().strftime("%Y%m%d")
    if symbol in STOOQ:
        url = f"https://stooq.com/q/d/l/?s={STOOQ[symbol]}&d1={start}&d2={end}&i=d"
        return parse_stooq(fetch(url), now, symbol), "Stooq"
    if symbol in NASDAQ:
        url = (f"https://api.nasdaq.com/api/quote/{NASDAQ[symbol]}/historical"
               f"?assetclass=index&fromdate={(now.date()-timedelta(days=21)).isoformat()}&limit=30")
        return parse_nasdaq(json.loads(fetch(url)), now), "Nasdaq"
    if symbol == "DJI":
        url = FRED_DJIA + f"&cosd={(now.date()-timedelta(days=30)).isoformat()}"
        return parse_fred(fetch(url), now), "FRED"
    raise ValueError("未設定的指數")


def parse_feed(symbol, rows, now):
    matches = [item for item in rows if isinstance(item, dict) and item.get("symbol") == "^" + symbol]
    if len(matches) != 1 or matches[0].get("exchange", "INDEX") != "INDEX":
        raise ValueError("找不到唯一的指數報價")
    row = matches[0]
    # The index feed supplies a time but does not establish final closing status.
    stamp = datetime.fromtimestamp(number(row["timestamp"]), TW)
    return quote_values(now, stamp, row["price"], row["previousClose"])


def load_data(now, fixture=None, *, with_sources=False):
    if fixture is not None:
        def read(key):
            return json.loads((fixture / (key + ".json")).read_text(encoding="utf-8"))
        weather = parse_weather(read("taipei"), now)
        def get_quote(symbol):
            return parse_quote(symbol, read(symbol), now), "Yahoo"
    else:
        weather = parse_weather(download(WEATHER), now)
        def get_quote(symbol):
            return fetch_quote(symbol, now)

    quotes = []
    sources = set()
    for symbol, title in MARKETS:
        try:
            q, source = get_quote(symbol)
            sources.add(source)
        except DATA_ERRORS as exc:
            print(title, "暫無報價", type(exc).__name__)
            q = None
        quotes.append(q)
    if not any(quotes):
        raise ValueError("六個市場均無有效行情，保留上次預覽")
    if with_sources:
        return weather, quotes, sources
    return weather, quotes


def weather_icon(code, width):
    # A common monochrome icon grid keeps the small forecast symbols legible.
    icon = Image.new("L", (120, 108), 255)
    d = ImageDraw.Draw(icon)
    if code in (0, 1, 2):
        x, y = (60, 54) if code == 0 else (39, 40)
        r = 27 if code == 0 else 20
        d.ellipse((x-r, y-r, x+r, y+r), outline=0, width=6)
        for i in range(8):
            angle = math.pi*i/4
            ends = [(x + s*math.cos(angle), y + s*math.sin(angle)) for s in (r+8, r+16)]
            d.line(ends, 0, 5)
            for u, v in ends:
                d.ellipse((u-2, v-2, u+2, v+2), fill=0)
        if code == 0:
            return icon.resize((width, round(width*0.9)), Image.Resampling.LANCZOS), "晴朗"
    base = 12 if code == 3 else 0
    if code in (1, 2):
        for inset, color in ((0, 0), (6, 255)):
            for x, y, r in ((43, 73, 19), (69, 61, 31), (91, 74, 18)):
                d.ellipse((x-r+inset, y-r+inset, x+r-inset, y+r-inset), fill=color)
            d.rectangle((43, 69, 91, 92-inset), fill=color)
        return icon.resize((width, round(width*0.9)), Image.Resampling.LANCZOS), ("晴時多雲" if code == 1 else "多雲")
    for inset, color in ((0, 0), (6, 255)):
        for x, y, r in ((32, 52, 23), (61, 39, 32), (89, 53, 22)):
            d.ellipse((x-r+inset, y-r+base+inset, x+r-inset, y+r+base-inset), fill=color)
        d.rectangle((32, 49+base, 89, 75+base-inset), fill=color)
    if code == 3:
        label = "陰天"
    elif code in (45, 48):
        d.line((27, 84, 93, 84), 0, 5)
        d.line((36, 96, 84, 96), 0, 5)
        label = "有霧"
    elif code in (71, 73, 75, 77, 85, 86):
        for x in (36, 60, 84):
            d.ellipse((x-5, 86, x+5, 96), fill=0)
        label = "降雪"
    elif code >= 95:
        d.polygon([(59,58),(78,58),(65,77),(77,77),(48,106),(56,85),(45,85)], fill=0)
        label = "雷雨"
    else:
        for x in (39, 63, 87):
            d.line((x, 84, x-8, 101), 0, 6)
        label = "陣雨" if code >= 80 else "有雨" if code >= 61 else "毛毛雨"
    return icon.resize((width, round(width*0.9)), Image.Resampling.LANCZOS), label


def render(now, weather, quotes, provider):
    return render_board(now, weather, quotes, provider, MARKETS, weather_icon)


def save(board, provider, quotes, target, days, now):
    if board.mode != "L" or board.size != (600, 800) or any(v % 17 for _, v in board.getcolors()):
        raise ValueError("圖片尺寸或灰階錯誤")
    buf = io.BytesIO()
    board.save(buf, "PNG", optimize=True)
    blob = buf.getvalue()
    encoded = base64.b64encode(blob).decode()
    embedded = f'"data:image/png;base64,{encoded}"'
    reader = (ROOT / "reader.html").read_text(encoding="utf-8")
    reader = reader.replace("台北日曆", "台北看板").replace('"dashboard.png"', embedded)
    preview = (ROOT / "markets.html").read_text(encoding="utf-8")
    rows = []
    for (_, label), record in zip(MARKETS, quotes):
        if record:
            stamp, last, delta, pct, _ = record
            values = (stamp.astimezone(TW).strftime("%m/%d %H:%M"), f"{last:,.2f}",
                      f"{delta:+,.2f}" if delta else "0.00", f"{pct:+.2f}%" if delta else "0.00%")
        else:
            values = ("—", "暫無行情", "—", "—")
        cells = "".join("<td>" + html.escape(v) + "</td>" for v in values)
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    attribution = html.escape(provider) if provider != "demo" else "範例天氣與模擬行情"
    preview = preview.replace('src="dashboard.png"', "src=" + embedded)
    preview = preview.replace('href="dashboard.png"', "href=" + embedded)
    preview = preview.replace("@@ROWS@@", "".join(rows))
    daily = []
    for day, hi, lo, chance, code in days[1:]:
        _, condition = weather_icon(code, 49)
        daily.append(f'<tr><th scope="row">{day:%m/%d} 週{WEEK[day.weekday()]}</th>'
                     f'<td>{condition}</td><td>{hi}° / {lo}°</td><td>{chance}%</td></tr>')
    preview = preview.replace("@@FORECAST@@", "".join(daily))
    preview = preview.replace("@@SOURCE@@", attribution)
    if provider != "demo":
        preview = add_freshness(preview, now)
    target.mkdir(exist_ok=True, parents=True)
    for name, content in (("dashboard.png", blob), ("index.html", preview.encode("utf-8")),
                          ("reader.html", reader.encode("utf-8")),
                          ("dashboard.sha256", (hashlib.sha256(blob).hexdigest()+"\n").encode())):
        pending = target / (name + ".tmp")
        pending.write_bytes(content)
        pending.replace(target / name)
    print(target / "index.html")


def demo(now):
    days = [(now.date()+timedelta(days=i), *daily) for i, daily in enumerate([
        (23, 17, 20, 2), (24, 18, 10, 1), (21, 16, 85, 61), (20, 15, 100, 95),
        (21, 16, 20, 3), (24, 17, 5, 0)])]
    quotes = [quote_values(now, now - timedelta(hours=h), v, p)
              for h, v, p in ((1, 25315.35, 25000), (2, 47620, 48000), (2, 3123, 3123),
                              (12, 43503, 45000), (12, 22647, 22000), (12, 6159, 6200))]
    return (21, 2, days), quotes


def generate(now, fixture=None, sample=False):
    if sample:
        provider = "demo"
        weather, quotes = demo(now)
    else:
        weather, quotes, sources = load_data(now, fixture, with_sources=True)
        provider = "Yahoo Finance" if sources == {"Yahoo"} else " + ".join(sorted(sources))
    board = render(now, weather, quotes, provider)
    save(board, provider, quotes, SAMPLE if sample else LOCAL, weather[2], now)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    mode = args.add_mutually_exclusive_group()
    mode.add_argument("--fixture", type=Path, help="已在本機取得的 JSON 資料夾")
    mode.add_argument("--demo", action="store_true", help="離線排版測試，使用模擬資料")
    options = args.parse_args()
    try:
        generate(datetime.now(TW), options.fixture, options.demo)
    except DATA_ERRORS as exc:
        raise SystemExit("未能更新看板，請確認網路與字型。"
                         + type(exc).__name__) from None
