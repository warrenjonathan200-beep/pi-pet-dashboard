"""A small virtual pet for one half of the screen."""
import datetime, glob, json, math, os, queue, random, select, struct, threading, time
from PIL import Image, ImageDraw, ImageFont
import evolve

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf"
W, H = 240, 320                 # size of the pet's half
PET_X = 0                       # 0 = pet on the left, 240 = pet on the right (the stats take the other half)
SX, SY, SW, SH = 4, 34, 232, 166  # the scene inside it
BUTTONS = ("Feed", "Play", "Clean", "Sleep")
STATS = (("food", "Food", (255, 150, 60)), ("fun", "Fun", (255, 105, 160)),
         ("energy", "Energy", (255, 215, 70)), ("clean", "Clean", (90, 200, 255)))
WHITE, DIM, CARD = (255, 255, 255), (205, 215, 230), (44, 54, 72)
STAGES = ("Egg", "Glimbit", "Sunkit", "Solynx")
GROW_AT = {1: 5, 2: 12}         # level needed to leave each stage; it then waits for a tap
MOUTH = {1: (0, 107), 2: (0, 76), 3: (-22, 72)}   # where each stage holds the ball
THROWS, THROW_SECONDS = 3, 4.5   # Play: how many times it fetches the ball, and how long each takes
CROSSES = tuple((PET_X + x, y) for x, y in ((25, 30), (210, 30), (210, 290), (25, 290)))   # calibration targets, whole-screen positions


def font(size, bold=True):
    return ImageFont.truetype(FONT % ("-Bold" if bold else ""), size)


F_NAME, F_BTN, F_TINY, F_BIG = font(15), font(11), font(11, False), font(22)


def mix(a, b, k):
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


def clamp(v):
    return max(0.0, min(100.0, v))


def save_json(path, data):
    with open(path + ".tmp", "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".tmp", path)


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- touch
def fit(raw, want):
    """Work out raw -> screen conversion from calibration taps. None if the taps don't line up."""
    def solve(rows, out):
        m = [[sum(r[i] * r[j] for r in rows) for j in range(3)] + [sum(r[i] * o for r, o in zip(rows, out))]
             for i in range(3)]
        for i in range(3):
            p = max(range(i, 3), key=lambda k: abs(m[k][i]))
            if abs(m[p][i]) < 1e-9:
                return None
            m[i], m[p] = m[p], m[i]
            for k in range(3):
                if k != i:
                    q = m[k][i] / m[i][i]
                    m[k] = [a - q * b for a, b in zip(m[k], m[i])]
        return [m[i][3] / m[i][i] for i in range(3)]
    rows = [(x / 4096, y / 4096, 1) for x, y in raw]
    cal = [solve(rows, [w[k] for w in want]) for k in (0, 1)]
    if None in cal:
        return None
    for r, w in zip(rows, want):
        got = [sum(a * b for a, b in zip(c, r)) for c in cal]
        if math.hypot(got[0] - w[0], got[1] - w[1]) > 18:
            return None
    return cal


class Touch(threading.Thread):
    """Reads taps in the background and puts raw positions on a queue."""
    def __init__(self, wake):
        super().__init__(daemon=True)
        self.taps, self.wake, self.found = queue.Queue(20), wake, False

    @staticmethod
    def find():
        for p in glob.glob("/sys/class/input/event*/device/name"):
            with open(p) as f:
                if "ADS7846" in f.read():
                    return "/dev/input/" + p.split("/")[4]
        return None

    def run(self):
        while True:
            try:
                dev = self.find()
                if dev:
                    self.read(dev)
            except OSError:
                pass
            self.found = False
            time.sleep(10)

    def read(self, dev):
        size = struct.calcsize("llHHi")
        with open(dev, "rb", buffering=0) as f:
            self.found = True
            x = y = None
            points, down, sent = [], False, False
            while True:
                select.select([f], [], [])
                kind, code, value = struct.unpack("llHHi", f.read(size))[2:]
                if kind == 3 and code == 0:
                    x = value
                elif kind == 3 and code == 1:
                    y = value
                elif kind == 1 and code == 330:
                    down = bool(value)
                    if down:
                        points, sent = [], False
                elif kind == 0:
                    if down and x is not None and y is not None:
                        points.append((x, y))
                    if points and not sent and (not down or len(points) >= 6):
                        xs, ys = sorted(p[0] for p in points), sorted(p[1] for p in points)
                        sent = True
                        try:
                            self.taps.put_nowait((xs[len(xs) // 2], ys[len(ys) // 2]))
                        except queue.Full:
                            pass
                        self.wake.set()


# ---------------------------------------------------------------- pet
class Pet:
    def __init__(self, folder, wake=None, now=None):
        self.folder, self.now = folder, now or time.time
        self.touch = Touch(wake) if wake else None
        self.cal = load_json(folder + "/touch.json")
        self.cal_taps, self.cal_note, self.cal_last = [], "", 0
        self.s = {"food": 80, "fun": 80, "energy": 90, "clean": 100, "xp": 0, "level": 1, "stage": 0,
                  "cracks": 0, "asleep": False, "born": self.now(), "last": self.now(), "best": 0,
                  "day": 0, "streak": 0, "done": [], "gift": 0, "happy": 0, "slept": 0}
        self.s.update(load_json(folder + "/pet.json") or {})
        self.say_text, self.say_until = "", 0
        self.effect, self.effect_at = "", -99
        self.game = self.scene = None
        self.pops = []
        self.elsewhere = None          # called with (x, y) for every tap; returns True if it used it
        self.seen_blocked, self.sun = None, 0
        self.touched, self.petted, self.saved = -9999, -99, time.monotonic()
        if self.touch:
            self.touch.start()

    def save(self):
        self.saved = time.monotonic()
        save_json(self.folder + "/pet.json", self.s)

    def say(self, text, seconds=4):
        self.say_text, self.say_until = text, time.monotonic() + seconds

    def show(self, effect):
        self.effect, self.effect_at = effect, time.monotonic()

    def need(self):
        return 15 + 10 * self.s["level"]

    def gain(self, xp):
        s = self.s
        if s["stage"] == 0:
            return
        s["xp"] += xp
        while s["xp"] >= self.need():
            s["xp"] -= self.need()
            s["level"] += 1
            self.say(f"Level {s['level']}!")
            self.show("stars")

    def reward(self, xp):
        """Experience worth showing: gain it and float the number up."""
        self.pops = [p for p in self.pops if time.monotonic() - p[1] < 2.5] + [(f"+{xp} XP", time.monotonic())]
        self.gain(xp)

    def ready(self):
        """Grown enough to evolve, waiting for someone to tap it."""
        return self.s["level"] >= GROW_AT.get(self.s["stage"], 1e9)

    def busy(self):
        """True while something is moving fast enough to need smoother drawing."""
        return bool(self.game or self.scene)

    def evolve(self):
        self.scene = time.monotonic()
        self.s["asleep"], self.s["slept"], self.say_until = False, 0, 0

    def finish_evolving(self):
        self.scene = None
        self.s["stage"] += 1
        self.say(f"I'm {STAGES[self.s['stage']]} now!", 8)
        self.show("hearts")
        self.save()

    def goal(self, name):
        """Feed, Play and Clean all done in one day earns a bonus."""
        done = self.s["done"]
        if self.s["day"] and name not in done:
            done.append(name)
            if len(done) == 3:
                self.say("All 3 done today!", 5)
                self.show("stars")
                self.reward(25)

    def hello(self):
        """The first tap of each day, with more for days in a row."""
        s, day = self.s, datetime.date.fromtimestamp(self.now()).toordinal()
        if s["stage"] and day > s["day"]:
            s["streak"] = s["streak"] + 1 if day == s["day"] + 1 else 1
            s["day"], s["done"] = day, []
            self.say(f"{s['streak']} days in a row!" if s["streak"] > 1 else "Hello! A new day!", 4)
            self.reward(20 + 5 * min(s["streak"] - 1, 6))
            self.save()

    def tick(self, solar_watts=0, blocked=None):
        """Time passing. Never dies; it just gets sad and needs care."""
        s, now = self.s, self.now()
        hours = max(0, min(12 * 3600, now - s["last"])) / 3600
        s["last"] = now
        self.sun = solar_watts or 0
        if blocked is not None:
            if self.seen_blocked is not None and blocked > self.seen_blocked:
                self.gain((blocked - self.seen_blocked) / 100)     # 1 XP per 100 ads blocked
            self.seen_blocked = blocked
        if s["stage"] == 0 or self.scene:
            return
        self.gain(self.sun / 1000 * min(hours, .1) * 10)            # 10 XP for each kWh of solar
        slow = .4 if s["asleep"] else 1
        s["food"] = clamp(s["food"] - 5 * hours * slow)
        s["fun"] = clamp(s["fun"] - 5 * hours * slow)
        s["clean"] = clamp(s["clean"] - 3 * hours * slow)
        sunny = 8 * min(self.sun, 800) / 800                       # sunshine recharges it
        s["energy"] = clamp(s["energy"] + hours * (14 if s["asleep"] else sunny - 4))
        hour, quiet = time.localtime(now).tm_hour, time.monotonic() - self.touched > 300
        night = hour >= 22 or hour < 7
        if s["asleep"]:
            s["slept"] += hours
        else:
            if min(s[k] for k in ("food", "fun", "energy", "clean")) > 50:
                s["happy"] += min(hours, .1)
                if s["happy"] >= 1:                                # a whole hour of being well cared for
                    s["happy"] = 0
                    self.reward(3)
            if not s["gift"]:
                s["gift"] = now + random.uniform(1.5, 3) * 3600     # when the next surprise turns up
        if not s["asleep"] and quiet and not self.game and (night or s["energy"] < 5):
            s["asleep"] = True
        elif s["asleep"] and quiet and not night and s["energy"] >= 99:
            s["asleep"] = False
            self.say("Good morning!" if hour < 12 else "All rested!")
            self.rested()
        if time.monotonic() - self.saved > 900:
            self.save()

    def rested(self):
        if self.s["slept"] >= 6:
            self.reward(10)
        self.s["slept"] = 0

    def gift_here(self):
        s = self.s
        return bool(s["stage"] and s["gift"] and self.now() >= s["gift"] and not s["asleep"] and not self.game)

    def act(self, name):
        s = self.s
        if s["stage"] == 0:
            return self.say("Tap the egg!")
        if self.game:
            return
        if name == "Sleep":
            s["asleep"] = not s["asleep"]
            self.say("Good night..." if s["asleep"] else "I'm up!")
            if not s["asleep"]:
                self.rested()
        elif s["asleep"]:
            return self.say("Shh... sleeping")
        elif name == "Feed":
            if s["food"] > 92:
                return self.say("I'm full!")
            s["food"] = clamp(s["food"] + 25)
            self.say("Yum!")
            self.show("eat")
            self.reward(3)
            self.goal(name)
        elif name == "Clean":
            if s["clean"] > 92:
                return self.say("Already sparkling!")
            s["clean"] = 100.0
            self.say("Squeaky clean!")
            self.show("bubbles")
            self.reward(3)
            self.goal(name)
        elif name == "Play":
            if s["energy"] < 10:
                return self.say("Too tired...")
            self.game = {"start": time.monotonic()}
            self.say("Fetch!", 1.5)
        self.save()

    def finish_game(self):
        s = self.s
        self.game = None
        s["fun"], s["energy"] = clamp(s["fun"] + 30), clamp(s["energy"] - 6)
        self.say(random.choice(("That was fun!", "Good throw!", "I got it!")), 4)
        self.show("hearts")
        self.reward(10)
        self.goal("Play")
        self.save()

    def fetch(self, now, idle):
        """Where everything is during fetch: pet middle, facing (1 = right), hop, ball x, y (None = in its mouth)."""
        def ease(p):
            p = max(0, min(1, p))
            return p * p * (3 - 2 * p)
        turn, age = divmod(now - self.game["start"], THROW_SECONDS)
        far = (182, 168, 188)[int(turn) % 3]
        begin, home = idle if turn == 0 else 62, idle if turn >= THROWS - 1 else 62
        hop = -abs(math.sin(age * 9)) * 7
        fly = min(1, age / 1.1)
        ball = (8 + (far - 8) * fly, 142 - 105 * math.sin(math.pi * fly))
        if age < .5:
            return begin, 1, 0, ball
        if age < 1.9:
            return begin + (far - 18 - begin) * ease((age - .5) / 1.4), 1, hop, ball
        if age < 2.2:
            return far - 18, 1, 0, ball
        if age < 3.7:
            return far - 18 + (home - far + 18) * ease((age - 2.2) / 1.5), -1, hop, None
        return home, -1, 0, None

    def tap(self, x, y):
        """A tap at a position inside the pet's half."""
        self.touched = time.monotonic()
        if self.scene:
            if self.touched - self.scene > evolve.REVEAL + 3:
                self.finish_evolving()
            return
        self.hello()
        if y >= 244:
            return self.act(BUTTONS[max(0, min(3, int(x // 60)))])
        if self.game:
            return
        if SY <= y <= SY + SH:
            s = self.s
            if s["stage"] == 0:
                s["cracks"] += 1
                if s["cracks"] >= 5:
                    s["stage"], s["born"] = 1, self.now()
                    self.say("Hello! I'm Glimbit!", 8)
                    self.show("evolve")
                else:
                    self.say(("Tap... tap...", "It moved!", "A crack!", "Almost!")[s["cracks"] - 1])
                self.save()
            elif self.ready():
                self.evolve()
            elif s["asleep"]:
                self.say("Zzz...")
            elif self.gift_here():
                s["gift"] = 0
                self.say("A present!", 4)
                self.show("stars")
                self.reward(15)
                self.save()
            else:
                self.show("hearts")
                if self.touched - self.petted > 60:
                    self.petted = self.touched
                    s["fun"] = clamp(s["fun"] + 4)
                    self.reward(1)
                self.say(random.choice(("Hehe!", "That's nice!", "Again!")), 3)

    def raw_tap(self, raw):
        """A tap straight from the touchscreen."""
        if self.cal:
            r = (raw[0] / 4096, raw[1] / 4096, 1)
            x, y = (sum(a * b for a, b in zip(c, r)) for c in self.cal)
            if self.elsewhere and not self.scene and self.elsewhere(x, y):
                return
            if (x >= PET_X) if PET_X else (x < W):
                self.tap(min(max(x - PET_X, 0), W - 1), y)
            return
        if time.monotonic() - self.cal_last < .6:      # ignore bounces
            return
        self.cal_last = time.monotonic()
        self.cal_taps.append(raw)
        if len(self.cal_taps) == len(CROSSES):
            self.cal = fit(self.cal_taps, CROSSES)
            self.cal_taps = []
            if self.cal:
                save_json(self.folder + "/touch.json", self.cal)
            else:
                self.cal_note = "Let's try that again"

    def handle_touches(self):
        while self.touch and not self.touch.taps.empty():
            self.raw_tap(self.touch.taps.get_nowait())

    # ------------------------------------------------------------ drawing
    def mood(self):
        s = self.s
        if s["asleep"]:
            return "asleep"
        low = min(s[k] for k in ("food", "fun", "energy", "clean"))
        return "sad" if low < 20 else "happy" if low > 50 else "ok"

    def body(self, t, stage=None, scale=1):
        """The creature on a clear background, drawn large and shrunk so its edges are smooth."""
        k = 3
        im = Image.new("RGBA", (150 * k, 130 * k), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        mood = self.mood() if stage is None else "ok"
        stage = self.s["stage"] if stage is None else stage
        size = (max(1, round(150 * scale)), max(1, round(130 * scale)))
        eating = self.effect == "eat" and time.monotonic() - self.effect_at < 1.6

        def oval(x, y, rx, ry, c):
            d.ellipse(((x - rx) * k, (y - ry) * k, (x + rx) * k, (y + ry) * k), c)

        def poly(pts, c):
            d.polygon([(x * k, y * k) for x, y in pts], c)

        def arc(x, y, r, a, b, c, w=2):
            d.arc(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), a, b, c, w * k)
        ink = (32, 38, 60)
        if stage == 0:
            lean = 4 * math.sin(t * 5) if t % 6 < 1.2 or self.s["cracks"] else 0
            cx = 75 + lean
            oval(cx, 84, 31, 38, (250, 240, 215))
            for x, y, r in ((-12, -14, 7), (13, -2, 8), (-9, 15, 6), (9, -24, 4)):
                oval(cx + x, 84 + y, r, r, (70, 205, 175))
            for i in range(self.s["cracks"]):
                x = cx - 22 + i * 11
                d.line([(p[0] * k, p[1] * k) for p in ((x, 78), (x + 4, 84), (x + 8, 77), (x + 12, 83))], ink, 2 * k)
            return im.resize(size, Image.Resampling.BOX)
        breathe = 1.2 * math.sin(t * (1.2 if mood == "asleep" else 2.4))
        droop = 8 if mood in ("sad", "asleep") else 0
        wag = 5 * math.sin(t * (4 if mood == "happy" else 1.5))
        gold = mix((255, 180, 60), (255, 230, 120), .5 + .5 * math.sin(t * 2))

        def face(x, y, gap, big, cheeks):
            for side in (-1, 1):
                if mood == "asleep" or t % 4.3 < .22:
                    arc(x + side * gap, y - 2, big, 20, 160, ink)
                else:
                    oval(x + side * gap, y, big, big * 1.3, ink)
                    oval(x + side * gap + 1.6, y - 2.4, 1.9, 1.9, WHITE)
                oval(x + side * (gap + 7), y + 9, 4.5, 3, cheeks)
            if mood == "sad":
                arc(x, y + 17, 5, 200, 340, ink)
            elif eating:
                oval(x, y + 12, 4, 2 + 2 * abs(math.sin(t * 9)), (170, 60, 80))
            else:
                arc(x, y + 8, 5, 20, 160, ink)

        if stage == 1:            # Glimbit: a round mint cub
            fur, dark, r, cx, cy = (75, 210, 180), (40, 160, 140), 27, 72, 95
            for side in (-1, 1):
                base, tip = cx + side * r * .55, (cx + side * (r * .85 + droop), cy - r - 14 + droop * 1.6)
                poly([(base - 11, cy - r * .6), tip, (base + 11, cy - r * .6)], fur)
                poly([(base - 5, cy - r * .7), (tip[0], tip[1] + 8), (base + 5, cy - r * .7)], (255, 190, 110))
                oval(cx + side * 13, 122, 10, 6, dark)
            oval(cx, cy, r + breathe * .5, r + breathe, fur)
            oval(cx, cy + r * .42, r * .62, r * .5, (225, 250, 235))
            face(cx, cy - 3, 11, 5, (255, 150, 150))
        elif stage == 2:          # Sunkit: stands up, floppy ears, petal collar, striped curly tail
            fur, dark, cream = (250, 118, 112), (205, 74, 98), (255, 238, 215)
            for i in range(11):
                a = i / 10
                oval(90 + 38 * math.sin(a * 2.2) + wag * a, 112 - 48 * a, 9 - 2.5 * a, 8 - 2 * a, cream if i % 3 == 2 else fur)
            for side in (-1, 1):
                oval(72 + side * 13, 121, 11, 5, dark)
            oval(72, 104, 20, 20 + breathe * .5, fur)
            oval(72, 108, 12, 14, cream)
            for side in (-1, 1):
                oval(72 + side * 19, 103, 5, 9, dark)
            for i in range(9):
                a = i * math.pi / 8
                oval(72 + 25 * math.cos(a), 80 + 9 * math.sin(a), 7, 7, gold if i % 2 else (255, 236, 170))
            for side in (-1, 1):
                oval(72 + side * 29, 58 + droop * .6 + wag * .3 * side, 9, 20, dark)
                oval(72 + side * 29, 62 + droop * .6 + wag * .3 * side, 5, 13, (255, 180, 165))
            for x, y in ((-9, 32), (9, 32), (0, 27)):
                oval(72 + x, y + breathe * .5, 6, 8, gold)
            oval(72, 57 + breathe * .4, 28, 24, fur)
            oval(72, 68 + breathe * .4, 14, 9, cream)
            face(72, 56, 12, 5, (255, 200, 120))
        else:                     # Solynx: a big four-legged lynx with little suns circling it
            fur, dark, cream = (104, 84, 200), (68, 52, 146), (248, 238, 224)

            def suns(front):
                for i in range(3):
                    a = t * .9 + i * 2.094
                    if (math.sin(a) > 0) == front:
                        x, y, r = 78 + 60 * math.cos(a), 62 + 15 * math.sin(a), 5.5 + 1.5 * math.sin(a)
                        oval(x, y, r + 2, r + 2, (255, 160, 70))
                        oval(x, y, r, r, (255, 232, 130))
            suns(False)
            oval(127, 78 + wag * .5, 9, 8, fur)
            oval(132, 74 + wag * .7, 6, 6, cream)
            for x in (74, 121):
                oval(x, 108, 7, 16, dark)
            oval(92, 88, 35, 20 + breathe * .5, fur)
            oval(110, 92, 19, 20, fur)
            for x in (56, 108):
                oval(x, 107, 8, 17, fur)
                oval(x - 2, 121, 10, 5, cream)
            for i, (x, y) in enumerate(((84, 78), (97, 74), (92, 90), (108, 82), (117, 93), (104, 97))):
                v = 1.6 + .7 * math.sin(t * 3 + i * 1.7)
                oval(x, y, v, v, (255, 226, 130))
            poly([(26, 64), (32, 84), (38, 80), (43, 96), (50, 87), (57, 99), (63, 87), (72, 92), (74, 78), (84, 72), (78, 56)], cream)
            for side in (-1, 1):
                tip = (50 + side * (23 + droop), 14 + droop * 1.6)
                d.line([(p[0] * k, p[1] * k) for p in (tip, (tip[0] + side * 3, tip[1] - 9))], gold, 3 * k)
                poly([(50 + side * 5, 38), tip, (50 + side * 26, 50)], fur)
                poly([(50 + side * 12, 38), (tip[0], tip[1] + 9), (50 + side * 21, 44)], (200, 160, 240))
                poly([(50 + side * 18, 52), (50 + side * 35, 58), (50 + side * 29, 63), (50 + side * 33, 70), (50 + side * 14, 70)], cream)
            oval(50, 54 + breathe * .4, 25, 21, fur)
            oval(50, 64 + breathe * .4, 13, 9, cream)
            oval(50, 39, 4, 4, gold)
            oval(50, 60, 3, 2, (230, 110, 130))
            face(50, 53, 11, 4.5, (190, 120, 220))
            suns(True)
        return im.resize(size, Image.Resampling.BOX)

    def draw_calibration(self, d):
        d.text((120, 120), "Touch setup", WHITE, F_BIG, "mm")
        d.text((120, 148), f"Tap the middle of the + ({len(self.cal_taps) + 1} of 4)", DIM, F_TINY, "mm")
        d.text((120, 166), "A pen cap or fingernail works best", DIM, F_TINY, "mm")
        d.text((120, 190), self.cal_note, (255, 190, 90), F_TINY, "mm")
        x, y = CROSSES[len(self.cal_taps)]
        x -= PET_X
        d.line((x - 14, y, x + 14, y), (255, 215, 70), 3)
        d.line((x, y - 14, x, y + 14), (255, 215, 70), 3)

    def draw(self, t, sky=None):
        """Draw the pet's half. sky(draw, t) paints the weather and returns nothing."""
        s, now = self.s, time.monotonic()
        im = Image.new("RGB", (W, H), (6, 8, 14))
        d = ImageDraw.Draw(im)
        if not self.cal and (self.touch is None or self.touch.found):
            self.draw_calibration(d)
            return im
        if self.scene and now - self.scene >= evolve.LENGTH:
            self.finish_evolving()
        if self.scene:
            old = s["stage"]
            return evolve.draw(now - self.scene, lambda stage, scale: self.body(t, stage, scale), old, old + 1,
                               (STAGES[old], STAGES[old + 1]))
        if self.game and now - self.game["start"] >= THROWS * THROW_SECONDS:
            self.finish_game()
        # name, level and experience
        d.text((8, 13), STAGES[s["stage"]] if s["stage"] else "Mystery egg", WHITE, F_NAME, "lm")
        if s["stage"]:
            d.text((232, 13), f"Level {s['level']}", (255, 215, 70), F_BTN, "rm")
            d.rounded_rectangle((8, 25, 232, 29), 2, CARD)
            d.rounded_rectangle((8, 25, 8 + max(4, 224 * s["xp"] / self.need()), 29), 2, (255, 215, 70))
        # scene
        scene = Image.new("RGB", (SW, SH), (60, 130, 215))
        c = ImageDraw.Draw(scene)
        if sky:
            sky(scene, t)
        ground = mix(scene.getpixel((2, SH // 2)), (80, 160, 90), .55)
        c.ellipse((-70, SH - 44, SW + 70, SH + 70), ground)
        hop = -abs(math.sin(t * 5)) * 9 if self.mood() == "happy" and t % 7 < 1.3 and s["stage"] else 0
        sway = 26 * math.sin(t * .35) if s["stage"] and not s["asleep"] else 0
        px, py = round(SW / 2 - 72 + sway), round(SH - 140 + hop)
        ball, facing = False, -1
        if self.game:
            middle, facing, hop, ball = self.fetch(now, SW / 2 + sway)
            px, py = round(middle - 72), round(SH - 140 + hop)
        waiting = self.ready() and not self.game
        if waiting:
            evolve.glow(scene, px + 72, SH - 66, 88 + 10 * math.sin(t * 3), (255, 214, 90), .95)
        wide = 14 if s["stage"] == 3 else 0
        c.ellipse((px + 40 - wide, SH - 24, px + 106 + wide, SH - 14), mix(ground, (0, 0, 0), .25))
        body = self.body(t)
        if facing == 1:             # run with the tail behind it
            body = body.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            scene.paste(body, (px - 6, py), body)
        else:
            scene.paste(body, (px, py), body)
        if ball is not False:
            mx, my = MOUTH[s["stage"]]
            x, y = ball or (px + 72 + mx, py + my)
            c.ellipse((x - 9, y - 9, x + 9, y + 9), WHITE, (120, 40, 80))
            spin = t * 400 % 360 if ball and now - self.game["start"] > 0 and y < 140 else 200
            c.pieslice((x - 8, y - 8, x + 8, y + 8), spin, spin + 150, (255, 105, 160))
        for i in range(0 if not s["stage"] else 2 if s["clean"] < 25 else 1 if s["clean"] < 55 else 0):
            x, y = 22 + i * 180, SH - 16
            for w, h in ((11, 0), (8, 6), (4, 11)):
                c.ellipse((x - w, y - h - 4, x + w, y - h + 5), (125, 82, 50))
        age = now - self.effect_at
        cx = px + 72
        if age < 2.5 and self.effect == "hearts":
            for i in range(4):
                x, y = cx - 45 + i * 30 + 4 * math.sin(age * 4 + i), 70 - age * 18 - (i % 2) * 12
                for side in (-3, 3):
                    c.ellipse((x + side - 4, y - 4, x + side + 4, y + 4), (255, 90, 130))
                c.polygon(((x - 6.5, y + 1.5), (x + 6.5, y + 1.5), (x, y + 9)), (255, 90, 130))
        elif age < 1.8 and self.effect == "eat":
            x, r = cx - 40 + age * 12, max(2, 10 - age * 4)
            c.ellipse((x - r, 104 - r, x + r, 104 + r), (240, 80, 70))
            c.line((x, 104 - r, x + 3, 98 - r), (70, 160, 70), 2)
        elif age < 2.5 and self.effect == "bubbles":
            for i in range(9):
                x, y, r = cx - 60 + i * 15, 130 - age * 34 - (i * 37 % 50), 4 + i % 4
                c.ellipse((x - r, y - r, x + r, y + r), outline=(215, 240, 255), width=2)
        elif age < 4 and self.effect in ("stars", "evolve"):
            for i in range(10):
                a, r = i * math.pi / 5 + age, 34 + age * 14
                x, y = cx + r * 1.4 * math.cos(a), 92 + r * math.sin(a) * .8
                c.polygon(((x, y - 6), (x + 2, y - 2), (x + 6, y), (x + 2, y + 2), (x, y + 6), (x - 2, y + 2),
                           (x - 6, y), (x - 2, y - 2)), (255, 230, 120))
        if s["asleep"] and s["stage"]:
            for i in range(3):
                p = (t * .5 + i / 3) % 1
                c.text((cx + 32 + 26 * p, 84 - 46 * p), "z", mix(WHITE, (90, 100, 140), p), F_NAME, "mm")
        if self.gift_here() and not waiting:
            x, y = SW - 34, SH - 22 - 4 * abs(math.sin(t * 3))
            c.rectangle((x - 17, y - 20, x + 17, y + 8), (235, 80, 110))
            c.rectangle((x - 20, y - 26, x + 20, y - 17), (250, 110, 135))
            c.rectangle((x - 4, y - 26, x + 4, y + 8), (255, 226, 120))
            for side in (-1, 1):
                c.ellipse((x + side * 8 - 8, y - 37, x + side * 8 + 8, y - 25), outline=(255, 226, 120), width=3)
        for i, (word, at) in enumerate(self.pops):
            if now - at < 2.5:
                c.text((SW - 40, 76 - 16 * (now - at) + 18 * (i - len(self.pops) + 1)), word, (255, 230, 110), F_NAME, "mm",
                       stroke_width=2, stroke_fill=(40, 34, 60))
        text = self.say_text if now < self.say_until else self.wish(t)
        if text:
            w = F_NAME.getlength(text)
            f = F_NAME if w < SW - 24 else F_BTN
            w = f.getlength(text) / 2 + 9
            c.rounded_rectangle((SW / 2 - w, 25, SW / 2 + w, 47), 9, WHITE)      # below the weather line
            c.text((SW / 2, 36), text, (30, 36, 54), f, "mm")
        mask = Image.new("L", (SW, SH), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, SW - 1, SH - 1), 10, 255)
        im.paste(scene, (SX, SY), mask)
        # meters
        for i, (key, label, color) in enumerate(STATS):
            x, y = 8 + (i % 2) * 116, 211 + (i // 2) * 19
            v = s[key] if s["stage"] else 0
            d.text((x, y), label, WHITE if v >= 20 or not s["stage"] else (255, 95, 95), F_TINY, "lm")
            d.rounded_rectangle((x + 44, y - 4, x + 108, y + 4), 4, CARD)
            if v > 3:
                d.rounded_rectangle((x + 44, y - 4, x + 44 + max(8, 64 * v / 100), y + 4), 4, color)
        # buttons
        for i, name in enumerate(BUTTONS):
            x, color = 4 + i * 59, STATS[(0, 1, 3, 2)[i]][2]
            d.rounded_rectangle((x, 248, x + 55, 314), 9, mix(color, (6, 8, 14), .68 if s["stage"] else .85), color, 2)
            if name in s["done"] and s["day"] == datetime.date.fromtimestamp(self.now()).toordinal():
                d.ellipse((x + 42, 252, x + 51, 261), (255, 215, 70))      # done today
            self.icon(d, name, x + 28, 272, mix(color, (6, 8, 14), .68 if s["stage"] else .85))
            d.text((x + 28, 302), "Wake" if name == "Sleep" and s["asleep"] else name, WHITE, F_BTN, "mm")
        return im

    def wish(self, t):
        s = self.s
        if s["stage"] == 0:
            return "Tap the egg!"
        if self.ready() and not self.game:
            return "I'm ready! Tap me!"
        if self.gift_here() and t % 20 < 8:
            return "Ooh, a present!"
        if s["asleep"] or self.game or t % 20 > 6:
            return ""
        key = min(("food", "fun", "energy", "clean"), key=lambda k: s[k])
        if s[key] < 35:
            return {"food": "I'm hungry!", "fun": "Play with me?", "energy": "So sleepy...", "clean": "I need a bath!"}[key]
        return "Mmm, sunshine!" if self.sun > 50 else ""

    @staticmethod
    def icon(d, name, x, y, back):
        if name == "Feed":
            d.ellipse((x - 10, y - 8, x + 10, y + 11), (240, 80, 70))
            d.line((x, y - 7, x + 4, y - 14), (110, 200, 100), 3)
        elif name == "Play":
            d.ellipse((x - 11, y - 11, x + 11, y + 11), WHITE)
            d.pieslice((x - 11, y - 11, x + 11, y + 11), 200, 340, (255, 105, 160))
        elif name == "Clean":
            for a, b, r in ((-5, 3, 8), (8, -4, 6), (5, 9, 4)):
                d.ellipse((x + a - r, y + b - r, x + a + r, y + b + r), (215, 240, 255), (90, 200, 255), 2)
        else:
            d.ellipse((x - 11, y - 11, x + 11, y + 11), (255, 225, 120))
            d.ellipse((x - 4, y - 15, x + 16, y + 6), back)
