#!/usr/bin/env python3
"""雲端版生日賀卡（GitHub Actions 用）：抓運勢 → 整張生圖 → 更新網頁。

    python cloud/make_card.py                 # 今天（台北時間），已有卡就略過
    python cloud/make_card.py --force         # 重生今天的
    python cloud/make_card.py --dry-run       # 只印 prompt，不花錢
    python cloud/make_card.py --image x.png   # 用現成圖測試流程，不花錢

版型與文案規則同 birthday-card 技能；改規則時兩邊都要改。
"""
import argparse
import base64
import io
import os
import random
import re
import sys
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("BDAY_REPO", str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("BDAY_SRC", tempfile.mkdtemp())  # 雲端沒有原圖資料夾

import publish_bday as pub  # noqa: E402
from PIL import Image  # noqa: E402

# 星座: (astroNum, 主色, 輔色, 固定語×2)
ZODIAC = {
    "牡羊座": (1, "暖紅 #E2533B", "珊瑚橘 #F39C6B", ["熱情勇敢・活力四射", "直率坦誠・勇往直前"]),
    "金牛座": (2, "苔綠 #7A9A65", "大地棕 #B59A77", ["踏實穩重・溫暖可靠", "耐心堅持・美好如常"]),
    "雙子座": (3, "淺天藍 #6FB1D6", "薄荷 #9BD3C8", ["靈動巧思・妙語如珠", "聰穎機智・魅力洋溢"]),
    "巨蟹座": (4, "月光藍紫 #7E8FD0", "珍珠白藍 #B8C6E8", ["溫柔守護・情深似海", "念舊重情・家的溫暖"]),
    "獅子座": (5, "金黃 #E6A532", "暖橘 #F0B95C", ["陽光自信・光芒四射", "王者風範・熱情耀眼"]),
    "處女座": (6, "橄欖綠 #8A9A5B", "米卡其 #C8B78F", ["細膩用心・溫暖體貼", "認真踏實・追求完美"]),
    "天秤座": (7, "粉藍 #7FB8D9", "淡紫粉 #D8A9C8", ["優雅從容・平衡和諧", "溫文儒雅・魅力天成"]),
    "天蠍座": (8, "深藍紫 #5E5EA0", "莓紫 #9A6FB0", ["深情專注・堅毅不移", "神秘魅力・意志堅定"]),
    "射手座": (9, "朱紅 #D9533C", "琥珀 #E8A24A", ["樂觀自由・勇於探索", "熱愛自由・幽默風趣"]),
    "摩羯座": (10, "深苔綠 #5E7355", "灰褐 #A08F76", ["堅毅踏實・穩健前行", "腳踏實地・步步高升"]),
    "水瓶座": (11, "電光藍 #5BA4D4", "銀灰藍 #A9C4D6", ["獨特創意・自由不羈", "前衛獨立・博愛眾生"]),
    "雙魚座": (12, "夢幻藍紫 #8095D6", "海泡綠 #9FD0C5", ["浪漫多情・溫柔如夢", "富有想像・善解人意"]),
}
OUTFITS = ["淺藍色短袖Polo衫搭卡其短褲", "白色素面短袖襯衫搭淺色短褲",
           "橘灰配色短袖T恤搭牛仔短褲", "海軍藍短袖休閒衫搭卡其短褲"]
POSES = ["舉手比讚，燦爛笑容", "溫暖微笑，自然站立", "開心揮手打招呼"]
WISHES = ["心想事成", "萬事如意", "福壽安康", "好運連連", "平安喜樂", "福星高照"]

PROMPT = (
    "1:1 正方形生日賀卡，主題『生日快樂』，全部繁體中文字體清晰銳利不可亂碼。精緻喜氣插畫風、明亮溫暖、藍天白雲柔光，"
    "深藍與橘金喜氣色調，畫面飽滿協調。【版面】最上方置中超大深藍粗體字『生日快樂』(白邊、橘色小星點)；其下一條飽滿橘色緞帶寫"
    "『千竹 祝福您』；緞帶下置中深藍粗體日期『{date}』。左側中段一個大型圓形{zodiac}星盤(以{main}{sub}做光暈、白色星座符號、"
    "星空連線、外圈星座符號)，下方手寫感小字『{motto}』。右側中段一個淺色圓角資訊面板(頂端有貝殼裝飾)，標題『今日好運報』，"
    "逐列含小圖示：{rows}。【公仔】畫面正中央偏下、星盤與面板之間，自然站著一隻Q版千竹公仔(腰部以上半身)：年輕男性、短黑髮、"
    "濃眉、燦爛笑容，{outfit}，{pose}(休閒服非制服)，自然融入背景、不要白框或空白亮塊。左下角一個多層生日蛋糕(蠟燭、水果)與"
    "馬卡龍；右下角一疊精美包裝禮物盒與藍橘花束。頂部三角彩旗，左右深藍與粉色氣球。【下方】畫面底部置中放兩句紅色加金邊喜氣"
    "大字吉祥話(正常大小、就兩句不要更多)：第一行『平安順心』，第二行『{wish}』。【限制】繁中正確不亂碼簡體；不可出現任何資料來源、"
    "網站名稱、浮水印；不可出現 LINE ID 或英文帳號；不可出現『教官』；公仔自然融入不要留白亮區或白框；不要陰暗負面；"
    "不要破碎英文；左下角不要小熊或卡通動物。"
)


def fetch_fortune(astro_num, day):
    """回傳「今日好運報」的列。抓不到就回空清單，不編造。"""
    url = f"https://m.click108.com.tw/astro/index.php?astroNum={astro_num}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        page = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    except OSError as e:
        print(f"  [!] 運勢抓取失敗：{e}")
        return []
    shown = re.search(r'selected="[^"]*"\s*>\s*(\d{4}-\d{2}-\d{2})', page)
    if not shown or shown.group(1).replace("-", "") != day:
        print("  [!] 運勢頁日期不是今天，不採用")
        return []

    # 只報喜：星等圖 score_xxx04.png = 4 顆星；3 星以下的不列
    scores = []
    for key, label in (("all", "整體運"), ("money", "財運"), ("career", "事業運"), ("love", "愛情運")):
        m = re.search(rf'id="astroDailyScore_{key}"[^>]*?score_[a-z]+0(\d)\.png', page)
        if m and int(m.group(1)) >= 3:
            scores.append((label, int(m.group(1))))
    scores.sort(key=lambda s: -s[1])  # 同分照原順序（整體、財運優先）
    rows = [f"{label} {'★' * n}{'☆' * (5 - n)}" for label, n in scores[:2]]

    def field(key, label):
        m = re.search(rf'id="astroDailyData_{key}"[^>]*>\s*{label}：\s*(.*?)</li>', page, re.S)
        return m.group(1).replace("&nbsp;", " ").strip() if m else ""

    color = field("luckyTC", "吉時吉色").split()
    for label, value in (("開運顏色", color[-1] if color else ""),
                         ("開運方位", field("luckyDir", "開運方位")),
                         ("幸運數字", field("luckyNum", "幸運數字")),
                         ("貴人星座", field("vip", "貴人星座"))):
        if value:
            rows.append(f"{label} {value}")
    return rows


def generate(prompt):
    from openai import OpenAI
    result = OpenAI().images.generate(model="gpt-image-2", prompt=prompt, size="1024x1024",
                                      quality="medium", n=1)
    return base64.b64decode(result.data[0].b64_json)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--image")
    args = ap.parse_args()

    today = datetime.now(timezone(timedelta(hours=8)))
    day = today.strftime("%Y%m%d")
    full = pub.BDAY_DIR / f"bday-{day}.jpg"
    # 已經有今天的卡就不再花錢（防手機連按）
    if full.exists() and not args.force and not args.dry_run:
        print(f"今天（{day}）已經有卡，略過。要重生請勾選 force。")
        return

    zodiac = pub.zodiac_of(day)
    astro_num, main_color, sub_color, mottos = ZODIAC[zodiac]
    rows = fetch_fortune(astro_num, day)
    if not rows:
        sys.exit("抓不到今天的運勢，停止（不生圖、不花錢）")
    prompt = PROMPT.format(
        date=today.strftime("%Y.%m.%d"), zodiac=zodiac, main=main_color, sub=sub_color,
        motto=random.choice(mottos), rows="".join(f"『{r}』" for r in rows),
        outfit=random.choice(OUTFITS), pose=random.choice(POSES), wish=random.choice(WISHES))
    print(zodiac, rows)
    if args.dry_run:
        print(prompt)
        return

    png = Path(args.image).read_bytes() if args.image else generate(prompt)
    pub.BDAY_DIR.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(png)) as im:
        im = im.convert("RGB")
        for name, size, quality in ((full.name, pub.FULL_SIZE, pub.FULL_Q),
                                    (f"thumb-{day}.jpg", pub.THUMB_SIZE, pub.THUMB_Q)):
            out = im.copy()
            out.thumbnail((size, size), Image.LANCZOS)
            out.save(pub.BDAY_DIR / name, "JPEG", quality=quality, optimize=True)
    sys.argv = ["publish_bday.py", "--no-push"]  # commit/push 交給 workflow
    pub.main()


if __name__ == "__main__":
    main()
