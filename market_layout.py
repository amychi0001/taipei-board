"""Monochrome typography for the Kindle 4 Taipei board."""
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from dashboard import QUOTES, TW, font

# Leave room for the bezel. Large gaps keep the two regions distinct in monochrome.
MARGIN = 36
ROWS = (385, 475, 515, 555, 595, 635)
WEEK = "一二三四五六日"


@lru_cache(maxsize=96)
def face(kind, size):
    if kind == "book":
        return font("book", size)
    if os.name == "nt":
        names = {"headline": "NotoSerifTC-VF.ttf", "small": "NotoSansTC-VF.ttf",
                 "label": "NotoSansTC-VF.ttf", "body": "NotoSansTC-VF.ttf",
                 "serif": "NotoSerifTC-VF.ttf", "num": "seguisb.ttf", "fine": "segoeui.ttf"}
        weights = {"headline": 610, "serif": 560, "label": 580, "body": 490, "small": 465}
        try:
            f = ImageFont.truetype(str(Path(os.environ["WINDIR"])/"Fonts"/names[kind]), size)
            if kind in weights:
                f.set_variation_by_axes([weights[kind]])
            return f
        except (OSError, ValueError, AttributeError):
            return font("num" if kind in ("num", "fine", "headline") else "tw", size)
    if kind in ("num", "fine"):
        return ImageFont.truetype("LiberationSans-Bold.ttf" if kind == "num" else "LiberationSans-Regular.ttf", size)
    if kind == "headline":
        return ImageFont.truetype("LiberationSerif-Regular.ttf", size)
    if kind in ("body", "small", "serif"):
        try:
            return ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", size, index=3)
        except OSError:
            pass
    return font("tw", size)


def skyline(board):
    """A small Taipei skyline in the white space beside the date."""
    s = 4
    layer = Image.new("L", (312*s, 120*s), 255)
    d = ImageDraw.Draw(layer)

    def points(ps):
        return [(round((x-48)*s), round((y-51)*s)) for x, y in ps]

    def stroke(ps, width=1.2, gray=68):
        d.line(points(ps), gray, round(width*s), joint="curve")

    # Distant hills, with the second ridge cutting into the first one.
    for gray, ridge in [
            (204, [(70,171),(98,166),(114,167),(132,161),(142,160),(147,158),(156,158),
                   (164,155),(176,154),(192,149),(203,147),(213,144),(222,144),
                   (235,139),(243,135),(249,136),(253,134),(265,130),(277,132),
                   (286,131),(297,136),(303,142),(312,144),(319,151),(327,154),
                   (337,161),(345,163),(360,171)]),
            (170, [(124,171),(159,166),(171,162),(185,161),(204,155),(215,154),(227,148),
                   (234,149),(251,143),(263,144),(275,136),(293,145),(303,148),
                   (312,155),(325,160),(333,166),(351,171)])]:
        d.polygon(points(ridge), fill=gray)

    def building(x, width, h, gray):
        d.polygon(points([(x,171),(x,171-h),(x+width,171-h),(x+width,171)]), fill=gray)

    for x, w, h in [(170,9,6), (181,5,10), (188,8,8), (202,7,16), (204,3,18),
                    (211,10,9),(228,7,16),(246,9,15),(251,5,20),(285,8,17),
                    (293,5,10),(302,6,8),(311,7,4)]:
        building(x, w, h, 119)
    for x, w, h in [(149,11,4),(162,10,7),(171,18,4),(194,9,13),(194,3,15),
                    (203,13,6),(218,9,21),(220,5,23),(226,10,6),(237,8,27),
                    (239,4,31),(246,10,10),(256,8,12),(278,9,5),(287,7,9),(299,4,14)]:
        building(x, w, h, 68)
    # Taipei 101 has eight tapered sections over a wider, flared base.
    c = 271
    stroke([(c,61),(c,85)],1.5,34)
    building(c-2,4,94,34)
    building(c-4,8,87,34)
    for i in range(8):
        y = 89+i*7
        d.polygon(points([(c-8,y),(c+8,y),(c+6,y+6.3),(c-6,y+6.3)]),fill=34)
        stroke([(c+3,y+1),(c+2.1,y+5.4)],1.2,204)
    d.polygon(points([(c-7,145),(c+7,145),(c+10,171),(c-10,171)]),fill=34)
    stroke([(c+3,146),(c+5,170)],1.3,187)
    board.paste(layer.resize((312,120), Image.Resampling.LANCZOS), (48,51))


def render_board(now, weather, quotes, provider, markets, weather_icon):
    if len(quotes) != len(markets) or len(weather[2]) != 6:
        raise ValueError("欄位數量不符")
    board = Image.new("L", (600, 800), 255)
    d = ImageDraw.Draw(board)

    def write(x, y, value, size, kind="body", align="c", limit=526, color=0):
        while size >= 12:
            f = face(kind, size)
            l, t, r, b = d.textbbox((0, 0), value, font=f)
            if r-l <= limit:
                break
            size -= 1
        else:
            raise ValueError("欄位文字過長")
        offset = {"l": l, "r": r, "c": (l+r)/2}[align]
        d.text((x-round(offset), y-round((t+b)/2)), value, fill=color, font=f)

    def line(y, shade=85):
        d.line((MARGIN, y, 600-MARGIN, y), fill=shade)

    def rain(x, y, amount, size=20):
        label = f"{amount}%"
        width = round(face("num", size).getlength(label))
        dx = x-round((width+7)/2)
        d.polygon([(dx,y-8), (dx-5,y), (dx+5,y)], fill=34)
        d.ellipse((dx-5,y-3,dx+5,y+7), fill=34)
        write(x+9, y, label, size, "num", color=17)

    temp, code, days = weather
    icon, label = weather_icon(code, 78)
    skyline(board)
    write(42, 35, str(now.year), 24, "num", "l")
    d.line((119, 26, 119, 44), 85, 1)
    write(140, 35, "星期" + WEEK[now.weekday()], 24, "label", "l")
    write(34, 97, now.strftime("%m.%d"), 77, "headline", "l", 213)
    write(454, 35, "台北市  ·  " + label, 23, "label", limit=219)
    board.paste(icon, (348, 54))
    write(503, 89, f"{temp}°", 75, "num", limit=122)
    write(401, 144, f"{days[0][1]}° / {days[0][2]}°", 23, "num", limit=113)
    rain(521, 144, days[0][3], 23)
    line(171)

    for i, (day, high, low, chance, forecast) in enumerate(days[1:]):
        x = 82 + 109*i
        write(x, 200, "週"+WEEK[day.weekday()], 22, "label")
        img, _ = weather_icon(forecast, 52)
        board.paste(img, (x-26, 216))
        write(x, 277, f"{high}° / {low}°", 22, "num", limit=97)
        rain(x, 307, chance)

    same_close = all(quotes) and all(q[4] for q in quotes) and len({q[0].date() for q in quotes}) == 1
    heading = quotes[0][0].strftime("%m/%d") + "  收盤" if same_close else "指數"
    write(37, 348, heading, 20, "label", "l", color=17)
    if not same_close:
        write(270, 348, "台灣時間", 18, "body", "r", color=34)
    write(413 if not same_close else 354, 348, "點位", 19, "label", "r", color=34)
    write(563, 348, "漲跌幅", 19, "label", "r", color=34)
    line(367, 51)
    for y, (_, name), q in zip(ROWS, markets, quotes):
        write(37, y, name, 24, "body", "l", 123)
        if q is None:
            write(563, y, "暫無行情", 20, "body", "r")
            continue
        stamp, last, change, rate, _ = q
        if not same_close:
            stamp = stamp.astimezone(TW)
            write(270, y, stamp.strftime("%m/%d %H:%M"), 17, "fine", "r", 96, 17)
        write(354 if same_close else 413, y, f"{last:,.2f}", 26, "num", "r", 128)
        write(563, y, f"{rate:+.2f}%" if change else "0.00%", 25, "num", "r", 130)
    line(535, 136)
    line(655, 51)
    english, chinese = QUOTES[now.toordinal() % len(QUOTES)]
    write(300, 692, english, 28, "book")
    write(300, 734, chinese, 23, "serif")
    if provider == "demo":
        write(36, 776, "範例天氣與模擬行情", 18, "body", "l")
    elif " + " in provider:
        write(36, 760, "Open-Meteo / " + provider, 15, "num", "l", 530, 34)
        write(36, 782, "行情可能延遲", 17, "body", "l", color=34)
    else:
        write(36, 776, "Open-Meteo  /  " + provider, 17, "num", "l", 234, 34)
        write(341, 776, "行情可能延遲", 17, "body", color=34)
    write(564, 776, now.strftime("%H:%M  更新"), 18, "label", "r", 130, 17)
    return board.point([round(v / 17) * 17 for v in range(256)])
