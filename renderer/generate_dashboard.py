#!/usr/bin/env python3
"""
Boox Note 10.3" (1404x1872) E-Ink Vertical Dashboard Generator
Location: 南投縣埔里鎮 (Puli, Nantou, Taiwan)
Generates crisp 8-bit grayscale PNG + manifest.json + preview index.html.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import sys
import urllib.request
from pathlib import Path
from typing import Any

from lunar_python import Solar
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Configuration (can be overridden via environment variables)
# ---------------------------------------------------------------------------
WIDTH = 1404
HEIGHT = 1872

LOCATION_TITLE = os.environ.get("LOCATION_TITLE", "南投縣 埔里鎮")
LOCATION_SUBTITLE = os.environ.get("LOCATION_SUBTITLE", "PULI, NANTOU · 23.97°N 120.97°E")
LAT = float(os.environ.get("LOCATION_LAT", "23.9667"))
LON = float(os.environ.get("LOCATION_LON", "120.9667"))

TZ_TAIPEI = dt.timezone(dt.timedelta(hours=8))

# E-Ink Grayscale Palette (0 = pure black, 255 = pure white)
C_WHITE = 255
C_BG_SUBTLE = 242
C_BORDER_LIGHT = 212
C_GRAY_LIGHT = 175
C_GRAY_MID = 115
C_GRAY_DARK = 60
C_BLACK = 0

WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
WEEKDAYS_SHORT = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
WEEKDAYS_EN = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]

# Simplified -> Traditional Chinese mapping for lunar calendar terms
S2T_MAP = str.maketrans({
    "闰": "閏",
    "腊": "臘",
    "龙": "龍",
    "马": "馬",
    "鸡": "雞",
    "猪": "豬",
    "惊": "驚",
    "蛰": "蟄",
    "谷": "穀",
    "满": "滿",
    "种": "種",
    "处": "處",
    "阳": "陽",
    "阴": "陰",
    "节": "節",
    "气": "氣",
})

WMO_DESC: dict[int, str] = {
    0: "晴朗無雲",
    1: "大致晴朗",
    2: "多雲時晴",
    3: "陰天多雲",
    45: "山谷起霧",
    48: "濃霧",
    51: "微毛毛雨",
    53: "毛毛雨",
    55: "細雨綿綿",
    56: "凍毛雨",
    57: "強凍毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "凍雨",
    67: "強凍雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "霰",
    80: "短暫陣雨",
    81: "陣雨",
    82: "強陣雨",
    85: "陣雪",
    86: "強陣雪",
    95: "雷陣雨",
    96: "雷雨伴冰雹",
    99: "強雷雨冰雹",
}


def to_trad(text: str) -> str:
    return text.translate(S2T_MAP)


# ---------------------------------------------------------------------------
# Font Discovery (Ubuntu Noto CJK + Windows JhengHei fallback)
# ---------------------------------------------------------------------------
def find_font(bold: bool = False) -> str:
    env_key = "FONT_BOLD" if bold else "FONT_REGULAR"
    if os.environ.get(env_key) and Path(os.environ[env_key]).exists():
        return os.environ[env_key]

    candidates_bold = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
        "C:/Windows/Fonts/msjhbd.ttc",
        "C:/Windows/Fonts/msjh.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    candidates_regular = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "C:/Windows/Fonts/msjh.ttc",
        "C:/Windows/Fonts/msjhl.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for path in (candidates_bold if bold else candidates_regular):
        if Path(path).exists():
            return path
    raise FileNotFoundError(
        "No CJK font found. On Ubuntu install `fonts-noto-cjk`; on Windows msjh.ttc is expected."
    )


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    font_path = find_font(bold=bold)
    # NotoSansCJK .ttc index 1 is usually Traditional Chinese (TC) on Debian/Ubuntu;
    # msjh.ttc only has index 0. Try TC index if it's NotoSansCJK.
    index = 0
    if "NotoSansCJK" in font_path or "NotoSerifCJK" in font_path:
        index = 1  # TC variant in Noto CJK super-TTC
    try:
        return ImageFont.truetype(font_path, size=size, index=index)
    except OSError:
        return ImageFont.truetype(font_path, size=size, index=0)


# ---------------------------------------------------------------------------
# Data Fetching: Open-Meteo (Free, No Key Required)
# ---------------------------------------------------------------------------
def fetch_weather(lat: float, lon: float) -> dict[str, Any]:
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m"
        "&hourly=temperature_2m,precipitation_probability,weather_code"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max"
        "&timezone=Asia%2FTaipei&forecast_days=6"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "BooxNote-InkBoard/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# Lunar & Solar Term Info (Taiwan UTC+8)
# ---------------------------------------------------------------------------
def get_lunar_info(now: dt.datetime) -> dict[str, str]:
    solar = Solar.fromYmd(now.year, now.month, now.day)
    lunar = solar.getLunar()

    month_zh = to_trad(lunar.getMonthInChinese())
    month_zh = {"冬": "十一", "臘": "十二"}.get(month_zh, month_zh)
    day_zh = to_trad(lunar.getDayInChinese())
    lunar_date_str = f"農曆 {month_zh}月{day_zh}"

    year_gz = to_trad(lunar.getYearInGanZhi())
    month_gz = to_trad(lunar.getMonthInGanZhi())
    day_gz = to_trad(lunar.getDayInGanZhi())
    zodiac = to_trad(lunar.getYearShengXiao())
    ganzhi_str = f"{year_gz}年（{zodiac}）· {month_gz}月 · {day_gz}日"

    # Current or upcoming solar term (24 節氣)
    jieqi_today = to_trad(lunar.getJieQi())
    if jieqi_today:
        jieqi_str = f"今日節氣：{jieqi_today}"
    else:
        next_jq = lunar.getNextJieQi(True)
        next_name = to_trad(next_jq.getName())
        next_solar = next_jq.getSolar()
        next_date = dt.date(next_solar.getYear(), next_solar.getMonth(), next_solar.getDay())
        diff_days = (next_date - now.date()).days
        if diff_days <= 0:
            jieqi_str = f"節氣：{next_name}"
        else:
            jieqi_str = f"距「{next_name}」還有 {diff_days} 天（{next_date.month}/{next_date.day}）"

    return {
        "lunar_date": lunar_date_str,
        "ganzhi": ganzhi_str,
        "jieqi": jieqi_str,
    }


# ---------------------------------------------------------------------------
# Crisp Vector Weather Icons (Supersampled 2x for Razor-Sharp E-Ink Rendering)
# ---------------------------------------------------------------------------
def weather_category(code: int) -> str:
    if code in (0, 1):
        return "clear"
    if code == 2:
        return "partly_cloudy"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "thunder"
    return "cloudy"


def draw_weather_icon(
    canvas: Image.Image,
    cx: int,
    cy: int,
    size: int,
    code: int,
    is_day: bool = True,
) -> None:
    """Draws a crisp monochrome vector weather icon centered at (cx, cy)."""
    scale = 2
    s = size * scale
    img = Image.new("L", (s, s), C_WHITE)
    d = ImageDraw.Draw(img)
    cat = weather_category(code)
    lw = max(4, s // 26)

    def draw_sun(sx: float, sy: float, r: float, ray_len: float) -> None:
        d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=C_WHITE, outline=C_BLACK, width=lw)
        for i in range(8):
            ang = math.radians(i * 45)
            x1 = sx + math.cos(ang) * (r + ray_len * 0.45)
            y1 = sy + math.sin(ang) * (r + ray_len * 0.45)
            x2 = sx + math.cos(ang) * (r + ray_len * 1.35)
            y2 = sy + math.sin(ang) * (r + ray_len * 1.35)
            d.line((x1, y1, x2, y2), fill=C_BLACK, width=lw)

    def draw_moon(mx: float, my: float, r: float) -> None:
        d.ellipse((mx - r, my - r, mx + r, my + r), fill=C_BLACK)
        d.ellipse((mx - r * 0.45, my - r * 1.05, mx + r * 1.25, my + r * 0.65), fill=C_WHITE)

    def draw_cloud(bx: float, by: float, w: float, h: float, fill_col: int = C_WHITE) -> None:
        # Clean composite cloud silhouette
        r1 = h * 0.42
        r2 = h * 0.56
        r3 = h * 0.38
        # Outline pass
        for (px, py, pr) in [
            (bx - w * 0.28, by + h * 0.08, r1),
            (bx - w * 0.02, by - h * 0.08, r2),
            (bx + w * 0.28, by + h * 0.12, r3),
        ]:
            d.ellipse((px - pr - lw, py - pr - lw, px + pr + lw, py + pr + lw), fill=C_BLACK)
        d.rectangle(
            (bx - w * 0.28, by + h * 0.08 - r1, bx + w * 0.28, by + h * 0.08 + r1 + lw),
            fill=C_BLACK,
        )
        # Inner fill pass
        for (px, py, pr) in [
            (bx - w * 0.28, by + h * 0.08, r1),
            (bx - w * 0.02, by - h * 0.08, r2),
            (bx + w * 0.28, by + h * 0.12, r3),
        ]:
            d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=fill_col)
        d.rectangle(
            (bx - w * 0.28, by + h * 0.08 - r1 * 0.5, bx + w * 0.28, by + h * 0.08 + r1),
            fill=fill_col,
        )

    mid = s / 2
    if cat == "clear":
        if is_day:
            draw_sun(mid, mid, s * 0.19, s * 0.12)
        else:
            draw_moon(mid, mid, s * 0.26)
    elif cat == "partly_cloudy":
        if is_day:
            draw_sun(mid + s * 0.14, mid - s * 0.14, s * 0.13, s * 0.08)
        else:
            draw_moon(mid + s * 0.16, mid - s * 0.14, s * 0.16)
        draw_cloud(mid - s * 0.05, mid + s * 0.09, s * 0.62, s * 0.36, fill_col=C_WHITE)
    elif cat == "cloudy":
        draw_cloud(mid + s * 0.08, mid - s * 0.07, s * 0.52, s * 0.32, fill_col=C_BG_SUBTLE)
        draw_cloud(mid - s * 0.05, mid + s * 0.09, s * 0.64, s * 0.38, fill_col=C_WHITE)
    elif cat == "fog":
        draw_cloud(mid, mid - s * 0.10, s * 0.62, s * 0.34, fill_col=C_WHITE)
        for i in range(3):
            y = mid + s * (0.17 + i * 0.09)
            pad = s * (0.16 + (i % 2) * 0.06)
            d.line((pad, y, s - pad, y), fill=C_GRAY_DARK, width=lw)
    elif cat == "rain":
        draw_cloud(mid, mid - s * 0.10, s * 0.64, s * 0.36, fill_col=C_WHITE)
        for dx in (-0.18, 0.0, 0.18):
            rx = mid + s * dx
            ry1 = mid + s * 0.16
            ry2 = mid + s * 0.33
            d.line((rx, ry1, rx - s * 0.05, ry2), fill=C_BLACK, width=lw)
    elif cat == "thunder":
        draw_cloud(mid, mid - s * 0.12, s * 0.64, s * 0.36, fill_col=C_BG_SUBTLE)
        bolt = [
            (mid + s * 0.03, mid + s * 0.07),
            (mid - s * 0.09, mid + s * 0.23),
            (mid + s * 0.01, mid + s * 0.23),
            (mid - s * 0.06, mid + s * 0.39),
            (mid + s * 0.11, mid + s * 0.19),
            (mid + s * 0.01, mid + s * 0.19),
        ]
        d.polygon(bolt, fill=C_BLACK)
    elif cat == "snow":
        draw_cloud(mid, mid - s * 0.10, s * 0.62, s * 0.36, fill_col=C_WHITE)
        for dx in (-0.18, 0.0, 0.18):
            rx = mid + s * dx
            ry = mid + s * 0.25
            r = s * 0.035
            d.ellipse((rx - r, ry - r, rx + r, ry + r), fill=C_BLACK)

    down = img.resize((size, size), Image.Resampling.LANCZOS)
    canvas.paste(down, (cx - size // 2, cy - size // 2))


# ---------------------------------------------------------------------------
# Text Helpers
# ---------------------------------------------------------------------------
def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: int = C_BLACK,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((x - tw // 2 - bbox[0], y - th // 2 - bbox[1]), text, font=font, fill=fill)


def draw_right_text(
    draw: ImageDraw.ImageDraw,
    right_x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: int = C_BLACK,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    draw.text((right_x - tw - bbox[0], y), text, font=font, fill=fill)


# ---------------------------------------------------------------------------
# Main Dashboard Renderer (1404 x 1872 Portrait)
# ---------------------------------------------------------------------------
def render_dashboard(now: dt.datetime, weather: dict[str, Any]) -> tuple[Image.Image, dict[str, Any]]:
    img = Image.new("L", (WIDTH, HEIGHT), C_WHITE)
    draw = ImageDraw.Draw(img)

    M = 64  # Outer horizontal margin
    INNER_W = WIDTH - 2 * M  # 1276

    lunar = get_lunar_info(now)
    current = weather["current"]
    hourly = weather["hourly"]
    daily = weather["daily"]

    cur_temp = round(current["temperature_2m"])
    feels_temp = round(current["apparent_temperature"])
    cur_hum = int(round(current["relative_humidity_2m"]))
    cur_wind = round(current["wind_speed_10m"])
    cur_code = int(current["weather_code"])
    cur_is_day = bool(current.get("is_day", 1))
    cur_desc = WMO_DESC.get(cur_code, "多雲")

    today_max = round(daily["temperature_2m_max"][0])
    today_min = round(daily["temperature_2m_min"][0])
    today_rain = int(round(daily["precipitation_probability_max"][0] or 0))
    sunrise_str = daily["sunrise"][0].split("T")[1]
    sunset_str = daily["sunset"][0].split("T")[1]

    # =========================================================================
    # 1. TOP HEADER BAR (Y: 44 .. 152)
    # =========================================================================
    f_loc = load_font(48, bold=True)
    f_sub = load_font(22, bold=False)
    f_upd = load_font(26, bold=False)

    draw.text((M, 42), LOCATION_TITLE, font=f_loc, fill=C_BLACK)
    draw.text((M, 102), LOCATION_SUBTITLE, font=f_sub, fill=C_GRAY_MID)

    upd_text = f"更新 {now.strftime('%H:%M')}"
    draw_right_text(draw, WIDTH - M, 56, upd_text, f_upd, fill=C_GRAY_DARK)
    draw_right_text(draw, WIDTH - M, 98, "UTC+8 · OPEN-METEO", load_font(20, False), fill=C_GRAY_MID)

    draw.line((M, 148, WIDTH - M, 148), fill=C_BLACK, width=5)

    # =========================================================================
    # 2. HERO CALENDAR & LUNAR SECTION (Y: 168 .. 640)
    # =========================================================================
    CAL_TOP = 172
    CAL_BOTTOM = 635
    SPLIT_X = 630

    # Left: Year-Month + Giant Editorial Day Number
    f_ym = load_font(42, bold=True)
    f_day_giant = load_font(310, bold=True)

    ym_text = f"{now.year} 年 {now.month:02d} 月"
    draw_centered_text(draw, (M + SPLIT_X) // 2, CAL_TOP + 34, ym_text, f_ym, fill=C_GRAY_DARK)

    day_str = f"{now.day:02d}"
    draw_centered_text(draw, (M + SPLIT_X) // 2, CAL_TOP + 258, day_str, f_day_giant, fill=C_BLACK)

    # Vertical thin divider
    draw.line((SPLIT_X, CAL_TOP + 18, SPLIT_X, CAL_BOTTOM - 18), fill=C_BORDER_LIGHT, width=3)

    # Right: Weekday Pill + Lunar Date + Ganzhi + Solar Term
    RX = SPLIT_X + 54
    RW = (WIDTH - M) - RX

    # Bold black weekday pill
    pill_w, pill_h = 300, 86
    draw.rounded_rectangle(
        (RX, CAL_TOP + 22, RX + pill_w, CAL_TOP + 22 + pill_h),
        radius=16,
        fill=C_BLACK,
    )
    draw_centered_text(
        draw,
        RX + pill_w // 2,
        CAL_TOP + 22 + pill_h // 2,
        WEEKDAYS_ZH[now.weekday()],
        load_font(48, bold=True),
        fill=C_WHITE,
    )
    draw.text(
        (RX + pill_w + 24, CAL_TOP + 48),
        WEEKDAYS_EN[now.weekday()],
        font=load_font(26, bold=True),
        fill=C_GRAY_MID,
    )

    # Lunar date (prominent)
    draw.text((RX, CAL_TOP + 150), lunar["lunar_date"], font=load_font(54, bold=True), fill=C_BLACK)

    # Ganzhi & zodiac
    draw.text((RX, CAL_TOP + 236), lunar["ganzhi"], font=load_font(30, bold=False), fill=C_GRAY_DARK)

    # Solar term card
    jq_y = CAL_TOP + 312
    draw.rounded_rectangle(
        (RX, jq_y, WIDTH - M, jq_y + 84),
        radius=14,
        fill=C_BG_SUBTLE,
        outline=C_BORDER_LIGHT,
        width=2,
    )
    draw.text((RX + 24, jq_y + 22), lunar["jieqi"], font=load_font(30, bold=True), fill=C_BLACK)

    # Horizontal divider
    draw.line((M, CAL_BOTTOM + 16, WIDTH - M, CAL_BOTTOM + 16), fill=C_BLACK, width=3)

    # =========================================================================
    # 3. CURRENT WEATHER HERO SECTION (Y: 675 .. 1045)
    # =========================================================================
    W_TOP = 678
    W_BOT = 1038

    # Weather icon
    draw_weather_icon(img, M + 135, W_TOP + 155, size=220, code=cur_code, is_day=cur_is_day)

    # Current temperature & condition
    draw.text((M + 278, W_TOP + 28), f"{cur_temp}°", font=load_font(168, bold=True), fill=C_BLACK)
    draw.text((M + 288, W_TOP + 232), cur_desc, font=load_font(42, bold=True), fill=C_BLACK)
    draw.text((M + 288, W_TOP + 292), f"體感 {feels_temp}°C", font=load_font(28, bold=False), fill=C_GRAY_MID)

    # Right 2x2 Metrics Cards
    GX = 760
    GW = (WIDTH - M - GX - 20) // 2
    GH = 158
    metrics = [
        ("今日溫度", f"{today_min}° ~ {today_max}°", "早晚溫差參考"),
        ("降雨機率", f"{today_rain}%", "今日最高預估"),
        ("濕度 · 風速", f"{cur_hum}%", f"風速 {cur_wind} km/h"),
        ("日出 · 日落", sunrise_str, f"日落 {sunset_str}"),
    ]
    for idx, (label, val, sub) in enumerate(metrics):
        col = idx % 2
        row = idx // 2
        bx = GX + col * (GW + 20)
        by = W_TOP + 14 + row * (GH + 20)
        draw.rounded_rectangle(
            (bx, by, bx + GW, by + GH),
            radius=16,
            fill=C_WHITE,
            outline=C_BLACK,
            width=2,
        )
        draw.text((bx + 22, by + 16), label, font=load_font(24, bold=False), fill=C_GRAY_MID)
        draw.text((bx + 22, by + 54), val, font=load_font(44, bold=True), fill=C_BLACK)
        draw.text((bx + 22, by + 114), sub, font=load_font(22, bold=False), fill=C_GRAY_DARK)

    # =========================================================================
    # 4. 24-HOUR TEMPERATURE & RAIN TREND CHART (Y: 1068 .. 1388)
    # =========================================================================
    CH_TOP = 1072
    CH_BOT = 1382

    draw.line((M, CH_TOP, WIDTH - M, CH_TOP), fill=C_BORDER_LIGHT, width=2)
    draw.text((M, CH_TOP + 18), "未來 24 小時溫度與降雨趨勢", font=load_font(30, bold=True), fill=C_BLACK)
    draw_right_text(draw, WIDTH - M, CH_TOP + 24, "實線：氣溫 (°C)   灰柱：降雨機率 (%)", load_font(22, False), fill=C_GRAY_MID)

    # Pick 8 points spaced every 3 hours starting from current hour
    h_times: list[str] = hourly["time"]
    h_temps: list[float] = hourly["temperature_2m"]
    h_probs: list[int] = hourly["precipitation_probability"]

    now_hour_prefix = now.strftime("%Y-%m-%dT%H")
    start_idx = 0
    for i, ts in enumerate(h_times):
        if ts.startswith(now_hour_prefix):
            start_idx = i
            break

    pts = []
    for k in range(8):
        idx = start_idx + k * 3
        if idx < len(h_times):
            hh = h_times[idx].split("T")[1][:5]
            label = "現在" if k == 0 else hh
            pts.append((label, round(h_temps[idx]), int(round(h_probs[idx] or 0))))

    if len(pts) >= 2:
        plot_left = M + 48
        plot_right = WIDTH - M - 48
        plot_top = CH_TOP + 106
        plot_bottom = CH_BOT - 76
        plot_h = plot_bottom - plot_top

        temps_only = [p[1] for p in pts]
        t_min = min(temps_only) - 2
        t_max = max(temps_only) + 2
        if t_max == t_min:
            t_max += 2

        step_x = (plot_right - plot_left) / (len(pts) - 1)
        coords = []
        for i, (lbl, t_val, rain_p) in enumerate(pts):
            px = int(plot_left + i * step_x)
            # Subtle rain probability bar along bottom
            if rain_p > 0:
                bar_h = max(8, int((rain_p / 100.0) * (plot_h * 0.65)))
                bar_w = 34
                draw.rounded_rectangle(
                    (px - bar_w // 2, plot_bottom - bar_h, px + bar_w // 2, plot_bottom),
                    radius=6,
                    fill=C_BORDER_LIGHT,
                )

            ratio = (t_val - t_min) / (t_max - t_min)
            py = int(plot_bottom - 18 - ratio * (plot_h - 42))
            coords.append((px, py, lbl, t_val, rain_p))

        # Baseline
        draw.line((M, plot_bottom, WIDTH - M, plot_bottom), fill=C_BORDER_LIGHT, width=2)

        # Temperature polyline
        line_xy = [(c[0], c[1]) for c in coords]
        draw.line(line_xy, fill=C_BLACK, width=5)

        # Nodes & labels (dedicated rain row below time so labels never overlap curve)
        f_node_t = load_font(28, bold=True)
        f_node_lbl = load_font(24, bold=False)
        f_node_rain = load_font(20, bold=False)
        for px, py, lbl, t_val, rain_p in coords:
            draw.ellipse((px - 9, py - 9, px + 9, py + 9), fill=C_WHITE, outline=C_BLACK, width=4)
            draw_centered_text(draw, px, py - 28, f"{t_val}°", f_node_t, fill=C_BLACK)
            draw_centered_text(draw, px, plot_bottom + 24, lbl, f_node_lbl, fill=C_GRAY_DARK)
            rain_txt = f"雨 {rain_p}%" if rain_p > 0 else "—"
            draw_centered_text(draw, px, plot_bottom + 54, rain_txt, f_node_rain, fill=C_GRAY_MID)

    # =========================================================================
    # 5. 5-DAY FORECAST STRIP (Y: 1408 .. 1765)
    # =========================================================================
    F_TOP = 1408
    F_BOT = 1765

    draw.line((M, F_TOP, WIDTH - M, F_TOP), fill=C_BLACK, width=3)
    draw.text((M, F_TOP + 18), "未來五日預報", font=load_font(30, bold=True), fill=C_BLACK)

    card_top = F_TOP + 72
    card_h = F_BOT - card_top
    gap = 18
    num_days = min(5, len(daily["time"]) - 1)
    card_w = (INNER_W - gap * (num_days - 1)) // num_days

    all_d_min = min(daily["temperature_2m_min"][1 : 1 + num_days])
    all_d_max = max(daily["temperature_2m_max"][1 : 1 + num_days])
    span = max(1.0, all_d_max - all_d_min)

    for i in range(num_days):
        di = i + 1  # tomorrow onwards
        d_date = dt.date.fromisoformat(daily["time"][di])
        d_code = int(daily["weather_code"][di])
        d_max = round(daily["temperature_2m_max"][di])
        d_min = round(daily["temperature_2m_min"][di])
        d_rain = int(round(daily["precipitation_probability_max"][di] or 0))
        d_desc = WMO_DESC.get(d_code, "多雲")

        cx_left = M + i * (card_w + gap)
        cx_mid = cx_left + card_w // 2

        draw.rounded_rectangle(
            (cx_left, card_top, cx_left + card_w, card_top + card_h),
            radius=16,
            fill=C_WHITE,
            outline=C_BORDER_LIGHT,
            width=2,
        )

        day_label = "明天" if i == 0 else WEEKDAYS_SHORT[d_date.weekday()]
        draw_centered_text(draw, cx_mid, card_top + 30, f"{d_date.month}/{d_date.day} {day_label}", load_font(26, True), fill=C_BLACK)

        draw_weather_icon(img, cx_mid, card_top + 106, size=94, code=d_code, is_day=True)

        draw_centered_text(draw, cx_mid, card_top + 174, d_desc, load_font(24, False), fill=C_GRAY_DARK)
        draw_centered_text(draw, cx_mid, card_top + 208, f"降雨 {d_rain}%", load_font(22, False), fill=C_GRAY_MID)

        # High / Low temp + mini range bar
        draw_centered_text(draw, cx_mid, card_top + 244, f"{d_min}° / {d_max}°", load_font(28, True), fill=C_BLACK)

        bar_x1 = cx_left + 26
        bar_x2 = cx_left + card_w - 26
        bar_y = card_top + 272
        draw.rounded_rectangle((bar_x1, bar_y, bar_x2, bar_y + 10), radius=5, fill=C_BG_SUBTLE)
        seg_x1 = int(bar_x1 + ((d_min - all_d_min) / span) * (bar_x2 - bar_x1))
        seg_x2 = int(bar_x1 + ((d_max - all_d_min) / span) * (bar_x2 - bar_x1))
        if seg_x2 - seg_x1 < 14:
            seg_x2 = min(bar_x2, seg_x1 + 14)
        draw.rounded_rectangle((seg_x1, bar_y, seg_x2, bar_y + 10), radius=5, fill=C_BLACK)

    # =========================================================================
    # 6. FOOTER BAR (Y: 1790 .. 1850)
    # =========================================================================
    draw.line((M, 1794, WIDTH - M, 1794), fill=C_BORDER_LIGHT, width=2)
    draw.text((M, 1812), "BOOX NOTE INKBOARD", font=load_font(22, bold=True), fill=C_GRAY_MID)
    draw_right_text(
        draw,
        WIDTH - M,
        1812,
        "輕觸螢幕開啟工具列 · 一鍵切換 KOReader",
        load_font(22, bold=False),
        fill=C_GRAY_MID,
    )

    meta = {
        "updated_at": now.isoformat(),
        "updated_display": now.strftime("%Y-%m-%d %H:%M"),
        "location": LOCATION_TITLE,
        "date": now.strftime("%Y-%m-%d"),
        "weekday": WEEKDAYS_ZH[now.weekday()],
        "lunar": lunar["lunar_date"],
        "ganzhi": lunar["ganzhi"],
        "jieqi": lunar["jieqi"],
        "temperature_c": cur_temp,
        "weather": cur_desc,
        "width": WIDTH,
        "height": HEIGHT,
        "image": "dashboard.png",
    }
    return img, meta


def write_preview_html(out_dir: Path, meta: dict[str, Any]) -> None:
    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{meta["location"]} · Boox Note InkBoard</title>
  <style>
    body {{
      margin: 0;
      padding: 24px;
      background: #e9e9e7;
      font-family: -apple-system, BlinkMacSystemFont, "Noto Sans TC", "Microsoft JhengHei", sans-serif;
      display: flex;
      flex-direction: column;
      align-items: center;
      color: #222;
    }}
    .frame {{
      background: #fff;
      padding: 16px;
      border-radius: 16px;
      box-shadow: 0 12px 32px rgba(0,0,0,0.14);
      max-width: 540px;
      width: 100%;
    }}
    img {{
      width: 100%;
      height: auto;
      display: block;
      border: 1px solid #ddd;
    }}
    .meta {{
      margin-top: 12px;
      font-size: 13px;
      color: #555;
      text-align: center;
    }}
  </style>
</head>
<body>
  <div class="frame">
    <img src="dashboard.png?v={meta['sha256'][:10]}" alt="Boox Note InkBoard" />
    <div class="meta">
      {meta["location"]} · {meta["date"]} ({meta["weekday"]}) · {meta["lunar"]}<br />
      最後更新：{meta["updated_display"]} (UTC+8)
    </div>
  </div>
</body>
</html>
"""
    (out_dir / "index.html").write_text(html, encoding="utf-8")


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    out_dir = Path(os.environ.get("OUT_DIR", str(repo_root / "docs")))
    out_dir.mkdir(parents=True, exist_ok=True)

    now = dt.datetime.now(TZ_TAIPEI)
    print(f"[InkBoard] Fetching Open-Meteo weather for {LOCATION_TITLE} ({LAT}, {LON})...")
    weather = fetch_weather(LAT, LON)

    print(f"[InkBoard] Rendering {WIDTH}x{HEIGHT} E-Ink grayscale dashboard...")
    img, meta = render_dashboard(now, weather)

    png_path = out_dir / "dashboard.png"
    img.save(png_path, format="PNG", optimize=True)

    sha256 = hashlib.sha256(png_path.read_bytes()).hexdigest()
    meta["sha256"] = sha256
    meta["bytes"] = png_path.stat().st_size

    (out_dir / "manifest.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    write_preview_html(out_dir, meta)

    print(f"[InkBoard] Done! {png_path} ({meta['bytes']:,} bytes, sha256={sha256[:12]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
