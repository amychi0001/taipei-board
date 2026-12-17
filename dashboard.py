import argparse
import base64
import calendar
import hashlib
import json
import math
import os
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.request import urlopen

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
TW = timezone(timedelta(hours=8))
API = ('https://api.open-meteo.com/v1/forecast?latitude=25.0478&longitude=121.5319'
       '&timezone=Asia%2FTaipei&forecast_days=1&current=temperature_2m,weather_code'
       '&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max')
QUOTES = [
    ('Give a small idea room to grow.', '給小小的想法，留一點生長的空間。'),
    ('Leave a little sky in your day.', '在一天裡，留一小片天空給自己。'),
    ('A quiet hour can change a week.', '安靜的一小時，能改變整個星期。'),
    ('Some roads begin with a question.', '有些路，從一個問題開始。'),
    ('Make time for the long way home.', '留點時間，繞遠路回家。'),
    ('Listen for the space between notes.', '聽聽音符之間的留白。'),
    ('A slow page is still a page turned.', '讀得再慢，也翻過了一頁。'),
    ('Begin with what is within reach.', '從伸手可及的地方開始。'),
    ('The rain has a rhythm of its own.', '雨有自己的節奏。'),
    ('Let the first draft be a beginning.', '初稿只需要是一個開始。'),
    ('Rest is part of the journey.', '休息也是旅程的一部分。'),
]


def weather(now):
    for attempt in range(3):
        try:
            with urlopen(API, timeout=12) as response:
                data = json.load(response)
            break
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(2)
    current, daily = data['current'], data['daily']
    stamp = datetime.fromisoformat(current['time']).replace(tzinfo=TW)
    if daily['time'][0] != now.date().isoformat() or not -900 <= (now-stamp).total_seconds() <= 7200:
        raise ValueError('天氣日期或時間不符，保留舊圖')
    values = [current['temperature_2m'], daily['temperature_2m_max'][0],
              daily['temperature_2m_min'][0], daily['precipitation_probability_max'][0]]
    if not all(math.isfinite(value) for value in values) or not 0 <= values[3] <= 100 or values[1] < values[2]:
        raise ValueError('天氣資料異常')
    return (*map(round, values), int(current['weather_code']))


@lru_cache(None)
def font(kind, size):
    if os.name == 'nt':
        name = {'tw':'msjhbd.ttc', 'num':'arialbd.ttf', 'book':'georgiai.ttf'}[kind]
        return ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts'/name), size)
    if kind == 'tw':
        return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', size, index=3)
    return ImageFont.truetype('LiberationSans-Bold.ttf' if kind == 'num' else 'LiberationSerif-Italic.ttf', size)


def symbol(draw, code):
    if code in (0,1,2):
        center = 84 if code == 0 else 62
        draw.ellipse((center-23,130,center+23,176), outline=0, width=5)
        for angle in range(0,360,45):
            radians = math.radians(angle)
            draw.line([(center+radius*math.cos(radians),153+radius*math.sin(radians)) for radius in (30,39)],0,4)
        if code == 0:
            return '晴朗'
    for inset, color in ((0,0),(6,255)):
        for left, top, right, bottom in [(34,160,82,208),(57,137,121,201),(96,155,148,208)]:
            draw.ellipse((left+inset,top+inset,right-inset,bottom-inset),fill=color)
        draw.rectangle((57,177,123,208-inset),fill=color)
    if code in (45,48):
        for top in (216,228):
            draw.line((50,top,130,top),0,4)
        return '有霧'
    if code < 4:
        return ['晴朗','晴時多雲','多雲','陰天'][code]
    if code in (71,73,75,77,85,86):
        for left in (56,87,118):
            draw.ellipse((left,216,left+8,224),fill=0)
        return '降雪'
    for left in (63,94,125):
        draw.line((left,215,left-9,232),0,6)
    return '雷雨' if code >= 95 else '陣雨' if code >= 80 else '有雨' if code >= 61 else '毛毛雨'


def render(now, forecast, demo, snapshot=False, trial=None):
    image = Image.new('L',(600,800),255)
    draw = ImageDraw.Draw(image)

    def text(center, middle, label, size, kind='tw', width=536, ink=0):
        while True:
            face = font(kind,size)
            left,top,right,bottom = draw.textbbox((0,0),label,font=face)
            if right-left <= width:
                break
            size -= 1
        draw.text((round(center-(left+right)/2),round(middle-(top+bottom)/2)),label,font=face,fill=ink)

    temp, high, low, rain, code = forecast
    weekdays = '一二三四五六日'
    text(87,50,'台 北 市' if not trial else '測試 '+trial,30)
    text(300,50,now.strftime('%Y.%m.%d'),37,'num')
    draw.rounded_rectangle((460,25,568,76),radius=5,fill=0)
    text(514,50,'星期'+weekdays[now.weekday()],25,ink=255)
    for top, thickness in [(95,4),(282,3),(614,3),(745,1)]:
        draw.line((32,top,568,top),0,thickness)
    label = symbol(draw,code)
    text(91,252,label,22)
    text(272,188,f'{temp}°',117,'num',194)
    draw.line((386,123,386,254),0,2)
    for middle, title, value in [(141,'最高',f'{high}°'),(189,'最低',f'{low}°'),(237,'降雨',f'{rain}%')]:
        text(435,middle,title,23)
        text(526,middle,value,31,'num',83)
    weeks = calendar.Calendar(6).monthdayscalendar(now.year,now.month)
    for column, day in enumerate('日一二三四五六'):
        text(72+76*column,315,day,23)
    draw.line((32,340,568,340),0,1)
    for row, week in enumerate(weeks):
        middle = round(345+(row+.5)*260/len(weeks))
        for column, day in enumerate(week):
            if not day:
                continue
            center = 72+76*column
            if day == now.day:
                draw.ellipse((center-21,middle-21,center+21,middle+21),fill=0)
            text(center,middle,str(day),27,'num',ink=255 if day == now.day else 0)
    english, chinese = QUOTES[now.toordinal()%len(QUOTES)]
    text(300,657,english,34,'book')
    text(300,706,chinese,24)
    text(128,771,'範例天氣・非即時' if demo else '天氣  Open-Meteo',18)
    if trial:
        draw.rounded_rectangle((322,753,568,789),radius=5,fill=0)
        text(445,771,'A  等待 15 秒' if trial == 'A' else 'B  自動換圖成功',20,ink=255)
    elif snapshot:
        draw.rounded_rectangle((334,753,568,789),radius=5,fill=0)
        text(451,771,now.strftime('靜態測試  %m/%d  %H:%M'),18,ink=255)
    else:
        text(452,771,now.strftime('台灣時間  %H:%M  更新'),18)
    return image.point([round(level/17)*17 for level in range(256)])


def add_freshness(page, generated):
    """Show the age of this exact embedded image, without any extra requests."""
    if 'id="board-age"' in page or '</header>' not in page:
        raise ValueError("預覽頁缺少標頭或已加入時間提示")
    stamp = int(generated.timestamp() * 1000)
    hint = """<div id="board-age" role="status" style="display:none;border-left:3px solid;padding:5px 10px;margin:0 0 12px;font-size:14px"></div>
<script>
(function () {
  var generated = @@STAMP@@;
  var notice = document.getElementById("board-age");
  function checkAge() {
    var age = new Date().getTime() - generated;
    var text = age < -300000 ? "裝置時間與產圖時間不符，請核對日期。" :
      age >= 5400000 ? "資料可能過期。這張圖已產生至少 90 分鐘，請核對圖上日期與時間。" : "";
    notice.textContent = text;
    notice.style.display = text ? "block" : "none";
  }
  checkAge();
  setInterval(checkAge, 60000);
}());
</script>"""
    return page.replace("</header>", "</header>" + hint.replace("@@STAMP@@", str(stamp)), 1)


def generate(demo, snapshot=False):
    now = datetime.now(TW)
    image = render(now, (22,25,18,40,2) if demo else weather(now), demo, snapshot)
    folder = ROOT/('snapshot' if snapshot else 'preview' if demo else 'public')
    folder.mkdir(exist_ok=True)
    pending = folder/'pending.png'
    image.save(pending,optimize=True)
    with Image.open(pending) as check:
        if check.mode != 'L' or check.size != (600,800) or check.format != 'PNG':
            raise ValueError('PNG 格式錯誤')
        check.verify()
    digest = hashlib.sha256(pending.read_bytes()).hexdigest()
    pending.replace(folder/'dashboard.png')
    (folder/'dashboard.sha256').write_bytes((digest+'\n').encode())
    html = (ROOT/'index.html').read_text('utf-8')
    encoded = base64.b64encode((folder/'dashboard.png').read_bytes()).decode()
    embedded = '"data:image/png;base64,'+encoded+'"'
    html = html.replace('"dashboard.png"', embedded).replace(' download>', ' download="dashboard.png">')
    if not snapshot:
        reader = (ROOT/'reader.html').read_text('utf-8')
        (folder/'reader.html').write_text(reader.replace('"dashboard.png"', embedded),encoding='utf-8')
    label = '靜態測試' if snapshot else '範例天氣' if demo else '台北市天氣'
    if not demo and not snapshot:
        html = add_freshness(html, now)
    (folder/'index.html').write_text(html.replace('@@MODE@@',label),encoding='utf-8')
    print(folder/'index.html')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--demo',action='store_true')
    mode.add_argument('--snapshot',action='store_true')
    args = parser.parse_args()
    generate(args.demo, args.snapshot)
