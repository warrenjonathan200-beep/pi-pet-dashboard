#!/usr/bin/python3
"""Small full-screen solar / Pi-hole / clock page for a 3.5in SPI screen."""
import fcntl, glob, json, math, os, random, signal, sys, threading, time, traceback, urllib.error, urllib.request
from PIL import Image, ImageChops, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

API = "http://127.0.0.1/api"
SOLAR = "http://YOUR-SOLAR-SERVER:8377/api/status"   # your Solar Monitor address (read only)
SOLAR_HISTORY = "http://YOUR-SOLAR-SERVER:8377/api/history"
# Electricity price in dollars per kWh, and the day it started. When the price
# changes, add a line; earlier days keep the old price.
PRICES = [
    ("2000-01-01", 0.2363),   # per-kWh part of the electric bill; put your own price here, without the fixed charge
]
# weather: put your own town and map position here (free service, no account)
PLACE = "Your Town"
WEATHER = ("https://api.open-meteo.com/v1/forecast?latitude=0.0&longitude=0.0"
           "&current=temperature_2m,weather_code,is_day&daily=temperature_2m_max,temperature_2m_min,"
           "precipitation_probability_max,sunshine_duration&temperature_unit=fahrenheit"
           "&timezone=auto&forecast_days=2")
W, H = 480, 320
ANIMATE = True     # False = still page
FPS = 5
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf"
BG, CARD, TEXT, DIM = (6, 8, 14), (28, 36, 50), (255, 255, 255), (205, 215, 230)
LABEL, GAIN, LOSS = (215, 224, 238), (95, 235, 140), (255, 130, 120)
GREEN, AMBER, RED = (80, 210, 130), (250, 185, 70), (245, 95, 95)
SUN = (255, 205, 70)
sid = None


def font(size, bold=True):
    return ImageFont.truetype(FONT % ("-Bold" if bold else ""), size)


F_CLOCK, F_LARGE, F_MID, F_TITLE, F_SMALL, F_TINY = font(29), font(18), font(15), font(14), font(12), font(11, False)


def call(path, method="GET", body=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body else None)
    req.add_header("Content-Type", "application/json")
    if sid:
        req.add_header("X-FTL-SID", sid)
    with urllib.request.urlopen(req, timeout=4) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


def login():
    global sid
    sid = None
    with open(os.path.join(os.environ["CREDENTIALS_DIRECTORY"], "pihole")) as f:
        sid = call("/auth", "POST", {"password": f.read().strip()})["session"]["sid"]


def stats():
    """Return Pi-hole numbers, or None if Pi-hole can't be reached."""
    try:
        if not sid:
            login()
        try:
            s = call("/stats/summary")
        except urllib.error.HTTPError as e:
            if e.code != 401:
                raise
            login()
            s = call("/stats/summary")
        q = s["queries"]
        return (q["total"], q["blocked"], q["percent_blocked"],
                call("/dns/blocking")["blocking"])
    except Exception:
        return None


history = {"time": None, "days": []}


def price(day):
    return [p for start, p in PRICES if start <= day][-1]


def savings(s):
    """Dollars saved today and in total: solar energy made x electricity price."""
    try:
        if history["time"] is None or time.monotonic() - history["time"] > 600:
            with urllib.request.urlopen(SOLAR_HISTORY, timeout=3) as r:
                history["days"] = json.loads(r.read())
            history["time"] = time.monotonic()
        day = s["date"]
        today = ((s["ez1_wh"] or 0) + (s["eco_wh"] or 0)) / 1000 * price(day)
        past = [d for d in history["days"] if d["date"] != day]
        total = today + sum(((d["ez1"] or 0) + (d["eco"] or 0)) / 1000 * price(d["date"]) for d in past)
        # what the EZ1 made before Solar Monitor started keeping records
        known = ((s["ez1_wh"] or 0) + sum(d["ez1"] or 0 for d in past)) / 1000
        total += max(0, s["life_kwh"] - known) * PRICES[0][1]
        return round(today, 2), round(total, 2)
    except Exception:
        return None


def solar():
    """Return Solar Monitor's live readings, or None if the server can't be reached."""
    try:
        with urllib.request.urlopen(SOLAR, timeout=3) as r:
            s = json.loads(r.read())

        def watts(k):
            v = s.get(k) or {}
            return round(v["watts"]) if v.get("ok") and v.get("watts") is not None else None
        eco_ok = bool((s.get("eco") or {}).get("ok"))
        return {"ez1": watts("ez1"), "eco": watts("eco"), "grid": watts("grid"),
                "ez1_kwh": round((s.get("ez1_wh") or 0) / 1000, 2),
                "eco_kwh": round((s.get("eco_wh") or 0) / 1000, 2),
                "soc": s.get("soc") if eco_ok else None,
                "out": round(s["eco_out"]) if eco_ok and s.get("eco_out") is not None else None,
                "exporting": bool(s.get("exporting")), "saved": savings(s)}
    except Exception:
        return None


def sky(code):
    for top, name in ((0, "Clear"), (2, "Partly cloudy"), (3, "Cloudy"), (48, "Fog"), (57, "Drizzle"),
                      (67, "Rain"), (77, "Snow"), (82, "Showers"), (86, "Snow showers"), (99, "Thunderstorm")):
        if code <= top:
            return name
    return ""


def weather():
    """Return current weather and a two-day forecast, or None if it can't be fetched."""
    try:
        with urllib.request.urlopen(WEATHER, timeout=5) as r:
            w = json.loads(r.read())
        d = w["daily"]
        return {"now": round(w["current"]["temperature_2m"]), "sky": sky(w["current"]["weather_code"]),
                "is_day": bool(w["current"].get("is_day", 1)),
                "days": {day: (round(hi), round(lo), rain, round(sun / 3600, 1)) for day, hi, lo, rain, sun in
                         zip(d["time"], d["temperature_2m_max"], d["temperature_2m_min"],
                             d["precipitation_probability_max"], d["sunshine_duration"])}}
    except Exception:
        return None


def temperature():
    with open("/sys/class/thermal/thermal_zone0/temp") as f:
        return round(int(f.read()) / 1000)


def num(v, unit=""):
    return "--" if v is None else f"{v:,}{unit}"


# bar colours: (background, text)
DARK, WHITE = (20, 20, 24), (255, 255, 255)
YELLOW_BAR, PURPLE_BAR = ((255, 208, 60), DARK), ((120, 65, 200), WHITE)
RED_BAR, GREY_BAR = ((190, 25, 35), WHITE), ((62, 70, 84), WHITE)
BLUE_BAR = ((30, 100, 215), WHITE)
TRADE_BAR = ((35, 110, 235), WHITE)


def solar_bar(s):
    cols = (10, 69, 159)
    if not s:
        return GREY_BAR, "Solar", "Server not responding", cols, [
            ("--", "now"), ("--", "today"), ("--", "saved today"),
            ("--", "battery"), ("--", "grid (one leg)"), ("--", "saved total")]
    live = [v for v in (s["ez1"], s["eco"]) if v is not None]
    soc, g, saved = s["soc"], s["grid"], s.get("saved")
    style, note = YELLOW_BAR, f"EZ1 {num(s['ez1'])} · Delta {num(s['eco'])}"
    if s["exporting"]:
        style, note = RED_BAR, "WARNING: sending power out"
    elif soc is not None and soc < 20:
        style, note = RED_BAR, "Battery low"
    way = "grid (1 leg)" if not g else "buying (1 leg)" if g > 0 else "sending (1 leg)"
    return style, "Solar", note, cols, [
        (num(sum(live) if live else None, " W"), "now"),
        (f"{s['ez1_kwh'] + s['eco_kwh']:.2f} kWh", "today"),
        (f"${saved[0]:.2f}" if saved else "--", "saved today"),
        (num(soc, "%"), "battery"),
        (num(None if g is None else abs(g), " W"), way),
        (f"${saved[1]:,.{0 if saved[1] >= 100 else 2}f}" if saved else "--", "saved total")]


def forecast(w, now):
    """(high, low, "today" or "tomorrow"): today's until 3 PM, then tomorrow's."""
    later = now.tm_hour >= 15
    day = time.strftime("%Y-%m-%d", time.localtime(time.mktime(now[:3] + (12, 0, 0, 0, 0, -1)) + 86400 * later))
    f = w["days"].get(day)
    return (f[0], f[1], "tomorrow" if later else "today") if f else None


def pihole_bar(st):
    lookups, blocked, pct, mode = st or (None,) * 4
    on = mode == "enabled"
    note = "Not responding" if not st else "On  ·  last 24 hours" if on else "Blocking is off"
    return PURPLE_BAR if on else RED_BAR, "Pi-hole", note, (10, 88, 160), [
        (num(blocked), "ads blocked"), (f"{pct:.1f}%" if st else "--", "blocked"),
        (num(lookups), "lookups")]


BAR_W, BAR_H = 230, 114
ROWS = ((48, 90), (141, 114), (258, 60))      # top and height of each bar: Solar, AI traders, Pi-hole
PET_X, STATS_X = 0, 240      # which half each side starts at; PET_X must match pet.py
_r = random.Random(7)
SPOTS = [(_r.random(), _r.random(), _r.random()) for _ in range(60)]


def mix(a, b, k):
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


def cloud(d, x, y, size, color):
    for dx, dy, r in ((-1.1, .25, .55), (-.4, -.15, .8), (.45, -.05, .7), (1.15, .3, .5)):
        d.ellipse((x + (dx - r) * size, y + (dy - r) * size, x + (dx + r) * size, y + (dy + r) * size), color)
    d.rounded_rectangle((x - 1.6 * size, y + .1 * size, x + 1.6 * size, y + .8 * size), size * .35, color)


def move_solar(d, t, fill, watts):
    """Bands of light; the more solar power, the faster they move."""
    speed = 8 + min(watts or 0, 800) / 8
    light = (98, 74, 8)
    for i in range(4):
        x = (t * speed + i * 110) % 330 - 60
        d.polygon(((x, 0), (x + 34, 0), (x + 4, BAR_H), (x - 30, BAR_H)), light)


def move_pihole(d, t, fill, share):
    """Dots are lookups; the blocked share turn red and stop halfway."""
    ok, bad = (82, 48, 146), (158, 28, 62)
    n, wall = 20, BAR_W * .55
    for i, (a, b, c) in enumerate(SPOTS[:n]):
        x, y, r = (a * 290 + t * (12 + 12 * b)) % 290 - 30, 5 + c * 50, 2 + 2 * b
        if (i + .5) / n < (share or 0) / 100:
            if x > wall:
                k = (x - wall) / 40
                if k < 1:
                    r += 4 * k
                    d.ellipse((wall - r, y - r, wall + r, y + r), outline=bad, width=2)
                continue
            d.ellipse((x - r, y - r, x + r, y + r), bad)
        else:
            d.ellipse((x - r, y - r, x + r, y + r), ok)


def trading():
    """The pretend-money AI trader's account (see /opt/paper-trader), or None."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/api/status", timeout=4) as r:
            return json.load(r)
    except Exception:
        return None


NAMES = {"careful": (120, 190, 255), "wild": (70, 225, 195)}      # same families as the chart lines


def tone(v):
    return WHITE if abs(v) < .005 else GAIN if v > 0 else LOSS


def trade_bar(tr):
    def cash(v):
        return "$0.00" if abs(v) < .005 else ("+" if v > 0 else "-") + f"${abs(v):,.{0 if abs(v) >= 10 else 2}f}"
    cols, both = (10, 82, 156), (("careful", "Careful AI"), ("wild", "Wild AI"))
    if not tr:
        return GREY_BAR, "AI traders", "Not responding", cols, [("--", x) for _, name in both for x in (name, "today", "invested")]
    note = "Waiting for prices" if not tr["ok"] else "Market open" if tr["open"] else "Market closed"
    items = []
    for key, name in both:
        a = tr["accounts"][key]
        items += [(f"${a['value']:,.0f}", name, WHITE, NAMES[key]), (cash(a["today"]), "today", tone(a["today"])), (f"${a['invested']:,.0f}", "invested")]
    return TRADE_BAR, "AI traders", note, cols, items


def move_trade(d, t, fill, tr):
    """Little price candles drifting past; still while the market is closed."""
    soft = (24, 66, 148)
    for i in range(15):
        x = (i * 18 - (t * 6 if tr["open"] else 0)) % 270 - 20
        y, tall = 58 + 20 * math.sin(i * 1.26) + 5 * math.sin(i * 2.51), 6 + 4 * math.sin(i * 3.77)
        d.line((x + 4, y - tall - 4, x + 4, y + tall + 4), soft, 1)
        d.rectangle((x, y - tall, x + 8, y + tall), soft)


SKIES = {"Clear": (30, 110, 215), "Partly cloudy": (40, 105, 195), "Cloudy": (66, 92, 135), "Fog": (84, 100, 124)}


def sky_fill(w):
    c = SKIES.get(w["sky"], (62, 98, 160) if "now" in w["sky"] else (38, 68, 125))
    return c if w["is_day"] else mix(c, (8, 14, 50), .6)


def move_weather(d, t, fill, w, bw=BAR_W, bh=50, cx=208, cy=30):
    """The sky right now. Also used, larger, behind the pet."""
    name, day = w["sky"], w["is_day"]
    if name in ("Clear", "Partly cloudy"):
        if day:
            sun = mix(fill, (255, 215, 70), .8)
            for i in range(10):
                a = t * .25 + i * math.pi / 5
                d.line((cx + 15 * math.cos(a), cy + 15 * math.sin(a), cx + 21 * math.cos(a), cy + 21 * math.sin(a)), sun, 2)
            d.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), sun)
        else:
            for a, b, c in SPOTS[:26]:
                x, y, k = a * bw, 3 + b * (bh - 6), .3 + .3 * math.sin(t * (.6 + c) + c * 40)
                r = 1 + c * .8
                d.ellipse((x - r, y - r, x + r, y + r), mix(fill, (225, 232, 255), max(.08, k)))
            moon = mix(fill, (240, 236, 205), .8)
            d.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), moon)
            d.ellipse((cx - 5, cy - 16, cx + 19, cy + 8), fill)
    if name not in ("Clear", "Fog"):
        shade = mix(fill, WHITE, .17)
        n = 1 if name == "Partly cloudy" else 3
        for i in range(n):
            cloud(d, (t * (4 + 2 * (i % 3)) + i * 125) % (bw + 130) - 65, 24 + 14 * (i % 3), 18 + 3 * (i % 2), shade)
    if name == "Fog":
        for i in range(bh // 14):
            x = 30 * math.sin(t * .2 + i * 1.7)
            d.rounded_rectangle((x - 40 + 30 * (i % 2), 6 + i * 14, x + bw - 20, 11 + i * 14), 3, mix(fill, WHITE, .14))
    if name in ("Rain", "Drizzle", "Showers", "Thunderstorm"):
        drop = mix(fill, (170, 205, 255), .5)
        for a, b, c in SPOTS[:16 if name == "Drizzle" else 32]:
            y = (b + t * (60 + 45 * c) / (bh + 18)) % 1 * (bh + 18) - 12
            x = a * (bw + 15) - y * .2
            d.line((x, y, x - 2, y + 9), drop, 1 if name == "Drizzle" else 2)
    if "now" in name:
        flake = mix(fill, WHITE, .5)
        for a, b, c in SPOTS[:30]:
            y, r = (b + t * (9 + 9 * c) / (bh + 12)) % 1 * (bh + 12) - 6, 1.2 + 1.4 * c
            x = a * bw + 6 * math.sin(t * .8 + c * 30)
            d.ellipse((x - r, y - r, x + r, y + r), flake)
    if name == "Thunderstorm" and t % 9 < .5:      # one bolt every 9 seconds, no flashing
        d.line(((cx + 4, cy - 26), (cx - 6, cy), (cx + 5, cy + 2), (cx - 6, cy + 28)), (255, 226, 120), 3)


def warmth(f):
    """A color for a temperature in °F: icy, cool, mild, warm, hot."""
    return next(c for top, c in ((32, (175, 235, 255)), (50, (130, 255, 215)), (70, (255, 230, 90)), (85, (255, 185, 80)), (999, (255, 145, 120))) if f <= top)


def pet_sky(wx):
    """Paints the real weather into the pet's scene."""
    def paint(scene, t):
        w = wx or {"sky": "Cloudy", "is_day": True}
        fill = sky_fill(w)
        scene.paste(fill, (0, 0) + scene.size)
        move_weather(ImageDraw.Draw(scene), t, fill, w, *scene.size, cx=scene.size[0] - 28, cy=50)
        d = ImageDraw.Draw(scene)
        edge = {"stroke_width": 2, "stroke_fill": (8, 12, 30)}       # dark outline, so it reads on any sky
        if not wx:
            d.text((8, 13), "No forecast right now", WHITE, F_TINY, "lm", **edge)
            return
        temp, f = f"{wx['now']}°F", forecast(wx, time.localtime())
        d.text((8, 13), temp, warmth(wx["now"]), F_MID, "lm", **edge)
        end = scene.size[0] - 8
        if f:
            parts = [(f"{f[1]}°", warmth(f[1])), (" / ", WHITE), (f"{f[0]}°", warmth(f[0]))] + ([("Tomorrow ", WHITE)] if f[2] == "tomorrow" else [])
            for text, color in parts:                  # right to left
                d.text((end, 13), text, color, F_SMALL, "rm", **edge)
                end -= F_SMALL.getlength(text)
            end -= 6
        x = 14 + F_MID.getlength(temp)
        if x + F_SMALL.getlength(wx["sky"]) <= end:
            d.text((x, 13), wx["sky"], WHITE, F_SMALL, "lm", **edge)
    return paint


CORNERS = {}
for _, _tall in ROWS:
    CORNERS[_tall] = Image.new("L", (BAR_W, _tall), 0)
    ImageDraw.Draw(CORNERS[_tall]).rounded_rectangle((0, 0, BAR_W - 1, _tall - 1), 9, 255)


def layout(now, st, temp, sun, wx, tr=None):
    """Everything that stays still on the stats half: the top line, and each bar's text."""
    base = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(base)
    d.text((STATS_X + 8, 23), time.strftime("%I:%M", now).lstrip("0"), TEXT, F_CLOCK, "lm")
    x = STATS_X + 12 + F_CLOCK.getlength(time.strftime("%I:%M", now).lstrip("0"))
    d.text((x, 28), time.strftime("%p", now), DIM, F_SMALL, "lm")
    d.text((STATS_X + 232, 14), time.strftime("%a, %b ", now) + str(now.tm_mday), TEXT, F_TITLE, "rm")
    d.text((STATS_X + 232, 33), f"Pi {temp}°C", RED if temp >= 80 else AMBER if temp >= 70 else DIM, F_SMALL, "rm")
    watts = sum(v for v in (sun["ez1"], sun["eco"]) if v) if sun else 0
    bars = [(solar_bar(sun), move_solar, watts), (trade_bar(tr), move_trade, tr),
            (pihole_bar(st), move_pihole, st[2] if st else 0)]
    out = []
    for i, (((fill, ink), title, note, cols, items), move, value) in enumerate(bars):
        if (fill, ink) in (RED_BAR, GREY_BAR):
            move = None                 # warnings and missing readings stay still
        body = mix(fill, (6, 8, 14), .5 if fill == RED_BAR[0] else .86)       # dark behind the numbers, bright title strip on top
        text = Image.new("RGBA", (BAR_W, BAR_H), body + (0,))
        m = ImageDraw.Draw(text)
        m.fontmode = "L"
        m.rectangle((0, 0, BAR_W, 20), fill + (255,))
        m.text((10, 11), title, ink, F_TITLE, "lm")
        m.text((BAR_W - 8, 11), note, ink, F_TINY, "rm")
        for n, (number, label, *color) in enumerate(items):
            rows = -(-len(items) // len(cols))
            spare = ROWS[i][1] - 21 - 29 * rows           # share out any extra height
            x, y = cols[n % len(cols)], 28 + spare // 3 + (29 + spare // 4) * (n // len(cols))
            large = spare > 30                             # room for bigger numbers
            m.text((x, y + 2), number, color[0] if color else WHITE, F_LARGE if large else F_MID, "lm")
            m.text((x, y + (19 if large else 16)), label, color[1] if len(color) > 1 else LABEL, F_SMALL if large else F_TINY, "lm")
        out.append((ROWS[i], body, ink, text, move, value))
    return base, out


def frame(lay, t, pet=None, sky=None):
    base, bars = lay
    im = base.copy()
    for (y, tall), fill, ink, text, move, value in bars:
        bar = Image.new("RGB", (BAR_W, BAR_H), fill)
        if move and ANIMATE:
            move(ImageDraw.Draw(bar), t, fill, value)
        bar.paste(text, (0, 0), text)
        im.paste(bar.crop((0, 0, BAR_W, tall)), (STATS_X + 4, y), CORNERS[tall])
    if pet:
        im.paste(pet.draw(t, sky), (PET_X, 0))
    return im


def render(now, st, temp, sun, wx=None, tr=None, t=0, pet=None):
    return frame(layout(now, st, temp, sun, wx, tr), t, pet, pet_sky(wx))


def rgb565(im):
    """Convert to the screen's 16-bit colour format (little-endian RGB565)."""
    r, g, b = im.split()
    hi = ImageChops.add(r.point(lambda v: v & 0xF8), g.point(lambda v: v >> 5))
    lo = ImageChops.add(g.point(lambda v: (v & 0x1C) << 3), b.point(lambda v: v >> 3))
    return Image.merge("LA", (lo, hi)).tobytes()


def find_screen():
    for p in glob.glob("/sys/class/graphics/fb*"):
        with open(p + "/name") as f:
            if "ili9486" in f.read():
                w, h = map(int, open(p + "/virtual_size").read().split(","))
                stride = int(open(p + "/stride").read())
                bpp = int(open(p + "/bits_per_pixel").read())
                if bpp != 16 or stride != w * 2:
                    sys.exit(f"unexpected screen format {w}x{h} {bpp}bpp stride {stride}")
                return "/dev/" + os.path.basename(p), w, h
    return None


def own_console():
    """Switch to our own text console and stop it drawing over the page."""
    n = int(os.environ.get("DASH_VT", "8"))
    fcntl.ioctl(0, 0x5606, n)      # VT_ACTIVATE
    fcntl.ioctl(0, 0x5607, n)      # VT_WAITACTIVE
    fcntl.ioctl(0, 0x4B3A, 1)      # KDSETMODE, KD_GRAPHICS


def stop(*_):
    raise SystemExit(0)


def poll(data):
    """Fetch new numbers in the background so the page never freezes."""
    wx, wx_time, next_wx = None, 0, 0
    while True:
        if time.monotonic() >= next_wx:      # every 15 min; keep the last one for up to 2 hours
            fresh = weather()
            if fresh:
                wx, wx_time = fresh, time.monotonic()
            elif time.monotonic() - wx_time > 7200:
                wx = None
            next_wx = time.monotonic() + (900 if fresh else 120)
        data["now"] = (stats(), temperature(), solar(), wx, trading())
        time.sleep(15)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--preview":
        render(time.localtime(), stats(), temperature(), solar(), weather(), trading()).save(sys.argv[2])
        if sid:
            call("/auth", "DELETE")
        return
    signal.signal(signal.SIGTERM, stop)
    while not (screen := find_screen()):
        time.sleep(5)
    dev, w, h = screen
    own_console()
    fd = os.open(dev, os.O_WRONLY)
    data = {}
    reader = threading.Thread(target=poll, args=(data,), daemon=True)
    reader.start()
    last = lay = pet = view = None
    wake = threading.Event()
    try:                        # the stats keep working even if the pet has a problem
        from pet import Pet
        from traderview import View
        pet, view = Pet(os.environ["STATE_DIRECTORY"], wake), View()

        def elsewhere(x, y):
            """Taps outside the pet: the trader's bar opens its page, which then takes every tap."""
            if view.open:
                view.tap(x, y)
                return True
            top, tall = ROWS[1]
            if x >= STATS_X and top - 6 <= y <= top + tall + 3:
                view.show("Stocks")
                return True
            return False
        pet.elsewhere = elsewhere
    except Exception:
        traceback.print_exc()
    try:
        while True:
            began = time.monotonic()
            if not reader.is_alive():
                sys.exit("reader stopped")      # systemd starts the page again
            if "now" in data:
                now = time.localtime()
                state = (now.tm_yday, now.tm_hour, now.tm_min, data["now"])
                changed = state != last
                if changed:
                    lay, last = layout(now, *data["now"]), state
                if changed or ANIMATE:
                    st, _, sun, wx, tr = data["now"]
                    skip = False
                    try:
                        if pet:
                            pet.handle_touches()
                            pet.tick(sum(v for v in (sun["ez1"], sun["eco"]) if v) if sun else 0, st[1] if st else None)
                        fast = bool(pet and pet.busy() and ANIMATE and not changed and w < h and not (view and view.dirty))
                        if view:
                            view.expire()
                        if view and view.open:
                            fast, skip = False, not (view.dirty or changed)
                            im = None if skip else view.draw(tr)
                        elif fast:            # only send the pet's half, so its animations run smoother
                            im = pet.draw(began, pet_sky(wx))
                        else:
                            im = frame(lay, began, pet, pet_sky(wx))
                            if view:
                                view.dirty = False
                    except Exception:
                        traceback.print_exc()
                        pet, view, fast, skip = None, None, False, False
                        im = frame(lay, began)
                    if skip:            # the trader page is still; nothing new to draw
                        im = None
                    elif w < h:
                        im = im.transpose(Image.Transpose.ROTATE_270)
                    if im:
                        os.pwrite(fd, rgb565(im), PET_X * w * 2 if fast else 0)
            time.sleep(.02)
            wake.wait(max(0, (1 / (11 if pet and pet.busy() else FPS) if ANIMATE else 1) - (time.monotonic() - began)))     # a tap redraws at once
            wake.clear()
    finally:
        try:
            if pet:
                pet.save()
        except Exception:
            pass
        try:
            fcntl.ioctl(0, 0x4B3A, 0)  # back to text mode
            if sid:
                call("/auth", "DELETE")
        except Exception:
            pass


if __name__ == "__main__":
    main()
