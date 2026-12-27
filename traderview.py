"""Full-screen look at the AI trader, opened by tapping its bar. Big buttons along the bottom."""
import time
from PIL import Image, ImageDraw, ImageFont

W, H, TOP, TABS = 480, 320, 40, 268
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf"
BIG, MID, TXT, SML = (ImageFont.truetype(FONT % b, n) for b, n in (("-Bold", 19), ("-Bold", 13), ("", 13), ("", 11)))
BG, CARD, INK, DIM, LINE = (6, 8, 14), (34, 43, 60), (255, 255, 255), (208, 217, 231), (58, 70, 92)
UP, DOWN, AI, WILD = (95, 235, 140), (255, 130, 120), (51, 140, 237), (0, 168, 136)
PAGES = ("Back", "Stocks", "Chart", "Trades", "Why")
COLOR = {"careful": AI, "wild": WILD}
CLOSE_AFTER = 180            # seconds without a tap


def signed(v):
    return "$0.00" if v is None or abs(v) < .005 else ("+" if v > 0 else "-") + f"${abs(v):,.2f}"


def tone(v):
    return INK if v is None or abs(v) < .005 else UP if v > 0 else DOWN


def when(t):
    p = time.localtime(t)
    return time.strftime("%b ", p) + str(p.tm_mday) + time.strftime(" %I:%M %p", p).replace(" 0", " ")


def wrap(text, font, width, most):
    lines, line = [], ""
    for word in str(text).split():
        if line and font.getlength(line + " " + word) > width:
            lines.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    lines.append(line)
    if len(lines) > most:
        lines = lines[:most]
        while font.getlength(lines[-1] + "...") > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "..."
    return lines


class View:
    def __init__(self):
        self.page, self.turn, self.touched, self.dirty, self.who = None, 0, 0, False, "careful"

    @property
    def open(self):
        return self.page is not None

    def show(self, page):
        self.page, self.turn, self.touched, self.dirty = page, 0, time.monotonic(), True

    def tap(self, x, y):
        """A tap anywhere while open: a bottom button, or the list itself for the next page."""
        self.touched, self.dirty = time.monotonic(), True
        if y >= TABS - 8:
            i = max(0, min(4, int(x // 96)))
            self.show(PAGES[i] if i else None)
        elif y < TOP + 6:
            self.who, self.turn = "careful" if x < 240 else "wild", 0
        else:
            self.turn += 1

    def expire(self):
        if self.open and time.monotonic() - self.touched > CLOSE_AFTER:
            self.show(None)

    def draw(self, d):
        """d is the trader's report, or None if it isn't answering."""
        self.dirty = False
        im = Image.new("RGB", (W, H), BG)
        p = ImageDraw.Draw(im)
        for i, name in enumerate(PAGES):
            on = name == self.page
            p.rounded_rectangle((i * 96 + 3, TABS, i * 96 + 92, H - 4), 9, (24, 98, 190) if on else CARD)
            p.text((i * 96 + 48, (TABS + H - 4) / 2), "< Back" if not i else name, INK, MID, "mm")
        if not d:
            p.text((W / 2, 140), "The trader isn't answering right now", DIM, TXT, "mm")
            return im
        for i, who in enumerate(("careful", "wild")):          # the two halves of the top switch between the AIs
            a, x = d["accounts"][who], i * 240
            if self.who == who:
                p.rounded_rectangle((x + 3, 2, x + 236, TOP - 3), 8, CARD, COLOR[who], 2)
            p.text((x + 12, 12), who.capitalize(), INK if self.who == who else DIM, MID, "lm")
            p.text((x + 230, 12), f"${a['value']:,.2f}", INK if self.who == who else DIM, MID, "rm")
            p.text((x + 12, 28), f"${a['invested']:,.0f} invested, ${a['cash']:,.0f} cash", DIM, SML, "lm")
            p.text((x + 230, 28), signed(a["today"]), tone(a["today"]), SML, "rm")
        getattr(self, self.page.lower())(p, {**d, **d["accounts"][self.who], "history": d["history"]})
        return im

    def pages(self, p, rows, per):
        """The rows for the current page, with a hint when there are more."""
        count = max(1, -(-len(rows) // per))
        n = self.turn % count
        if count > 1:
            p.text((W / 2, TABS - 9), f"Page {n + 1} of {count}  -  tap the list for more", DIM, SML, "mm")
        return rows[n * per:(n + 1) * per]

    def stocks(self, p, d):
        cols = ((258, "Shares"), (322, "Price"), (392, "Worth"), (470, "Profit"))
        p.text((10, 52), "Stock", DIM, SML, "lm")
        for x, name in cols:
            p.text((x, 52), name, DIM, SML, "rm")
        for i, r in enumerate(d["stocks"][:10]):
            y = 70 + i * 18
            p.text((10, y), r["sym"], INK, MID, "lm")
            p.text((68, y), wrap(r["name"], SML, 134, 1)[0], DIM, SML, "lm")
            for (x, _), v, c in zip(cols, (f"{r['shares']:.3f}", f"${r['price']:,.2f}", f"${r['value']:,.2f}", signed(r["profit"])),
                                    (DIM, INK, INK, tone(r["profit"]))):
                p.text((x, y), v, c, SML, "rm")
        p.text((10, 256), f"Safe funds and cash ${d['safe']:,.2f}   Dividends ${d['dividends']:,.2f}" + (f"   Floor ${d['floor']:,.2f}" if d["floor"] else "   No limits"), DIM, SML, "lm")

    def chart(self, p, d):
        pts = d["history"]
        if len(pts) < 2:
            p.text((W / 2, 150), "The chart starts when the market is open", DIM, TXT, "mm")
            return
        pts = pts[::max(1, len(pts) // 400)] + [pts[-1]]
        lo, hi = min(min(a[1:3]) for a in pts), max(max(a[1:3]) for a in pts)
        pad = max((hi - lo) * .1, .5)
        lo, hi = lo - pad, hi + pad
        L, R, T, B = 62, 470, 74, 236

        def y(v):
            return T + (B - T) * (hi - v) / (hi - lo)
        for i in range(4):
            v = lo + (hi - lo) * i / 3
            p.line((L, y(v), R, y(v)), LINE)
            p.text((L - 6, y(v)), f"${v:,.{0 if hi - lo > 12 else 2}f}", DIM, SML, "rm")
        for k, color in ((2, WILD), (1, AI)):
            p.line([(L + (R - L) * i / (len(pts) - 1), y(a[k])) for i, a in enumerate(pts)], color, 2, joint="curve")
        p.text((L, 250), when(pts[0][0]), DIM, SML, "lm")
        p.text((R, 250), when(pts[-1][0]), DIM, SML, "rm")
        x = 10
        for color, name, v in ((AI, "Careful", pts[-1][1]), (WILD, "Wild", pts[-1][2])):
            p.line((x, 57, x + 16, 57), color, 3)
            text = f"{name} ${v:,.2f}"
            p.text((x + 22, 57), text, INK, SML, "lm")
            x += 40 + SML.getlength(text)

    def trades(self, p, d):
        if not d["trades"]:
            p.text((W / 2, 150), "No trades yet", DIM, TXT, "mm")
        for i, t in enumerate(self.pages(p, d["trades"], 4)):
            y = 54 + i * 51
            word = {"BUY": "Bought", "SELL": "Sold"}.get(t["kind"], "Dividend")
            p.text((10, y), f"{word} {t['sym']}", INK, MID, "lm")
            p.text((150, y), f"${t['amount']:,.2f}", INK, TXT, "lm")
            if t["profit"] is not None:
                p.text((240, y), signed(t["profit"]), tone(t["profit"]), MID, "lm")
            p.text((470, y), when(t["t"]), DIM, SML, "rm")
            for j, line in enumerate(wrap(t["why"], SML, 460, 2)):
                p.text((10, y + 15 + j * 13), line, DIM, SML, "lm")

    def why(self, p, d):
        if d["ai_error"]:
            p.text((10, 54), wrap("Last try didn't work: " + d["ai_error"], SML, 460, 1)[0], DOWN, SML, "lm")
        learned = [{"lessons": d["lessons"]}] if d.get("lessons") else []
        shown = self.pages(p, d["decisions"][:1] + learned + d["decisions"][1:], 1)
        if not shown:
            p.text((W / 2, 150), "No decisions yet", DIM, TXT, "mm")
            return
        x, y = shown[0], 72 if d["ai_error"] else 56
        if "lessons" in x:
            p.text((10, y), "What it has learned so far", INK, MID, "lm")
            lines = [line for t in x["lessons"] for line in wrap("- " + t, SML, 460, 2)]
            for j, line in enumerate(lines[:13]):
                p.text((10, y + 18 + j * 14), line, INK, SML, "lm")
            return
        p.text((10, y), f"{when(x['t'])}  -  {x['trades'] or 'no'} trade{'' if x['trades'] == 1 else 's'}" + (f"  -  {x['why_now']}" if x.get("why_now") else ""), DIM, SML, "lm")
        for j, line in enumerate(wrap(x["summary"], TXT, 460, 10)):
            p.text((10, y + 20 + j * 17), line, INK, TXT, "lm")
