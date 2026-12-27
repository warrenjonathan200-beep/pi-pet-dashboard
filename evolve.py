"""The evolution scene: light threads weave a cocoon, it cracks open, and the new creature appears."""
import math, random
from PIL import Image, ImageDraw, ImageFont

W, H, CX, CY = 240, 320, 120, 160
LENGTH, REVEAL = 17.0, 10.0          # seconds: the whole scene, and when the new creature appears
GOLD, PALE = (255, 205, 90), (255, 246, 205)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
F_HUGE, F_TEXT = ImageFont.truetype(FONT, 30), ImageFont.truetype(FONT, 13)
ACCENT = {1: ((30, 120, 125), (70, 185, 170)), 2: ((190, 70, 95), (240, 125, 105)), 3: ((58, 42, 130), (112, 84, 200))}
GLOW = Image.radial_gradient("L").point(lambda v: max(0, 255 - v * 2))
FADE = Image.linear_gradient("L").resize((W, H))
NIGHT = Image.composite(Image.new("RGB", (W, H), (62, 38, 98)), Image.new("RGB", (W, H), (8, 10, 32)), FADE)
rnd = random.Random(7)
SKY = [(rnd.randrange(W), rnd.randrange(210), rnd.random() * 6) for _ in range(45)]
BITS = [(rnd.randrange(W), rnd.random(), rnd.uniform(.12, .3), rnd.random() * 6, rnd.choice((GOLD, PALE, (255, 150, 170), (140, 230, 220))))
        for _ in range(34)]


def ease(p):
    p = max(0, min(1, p))
    return p * p * (3 - 2 * p)


def glow(im, x, y, r, color, strength):
    r = int(r)
    if r > 1 and strength > 0:
        mask = GLOW.resize((2 * r, 2 * r)).point(lambda v: int(v * min(1, strength)))
        im.paste(color, (int(x - r), int(y - r)), mask)


def make_cocoon():
    k = 3
    im = Image.new("RGBA", (130 * k, 170 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((5 * k, 5 * k, 125 * k, 165 * k), (236, 168, 62))
    for i in range(-9, 10):
        for lean in (-1, 1):
            pts = []
            for n in range(25):
                a = -1.45 + 2.9 * n / 24
                pts.append(((65 + 58 * math.cos(a) * math.sin(lean * a * .9 + i * .33)) * k, (85 + 78 * math.sin(a)) * k))
            d.line(pts, (255, 214, 110) if lean > 0 else (252, 232, 165), 3 * k // 2, joint="curve")
    return im.resize((130, 170), Image.Resampling.BOX)


COCOON = make_cocoon()
CRACKS = (((0, -82), (9, -52), (-7, -28), (8, -4)), ((8, -4), (30, 12), (22, 32), (40, 50)), ((8, -4), (-18, 14), (-12, 38), (-34, 56)),
          ((-7, -28), (-30, -36), (-48, -20)), ((9, -52), (32, -44), (48, -30)))


def beams(d, x, y, turn, count, near, far, width, color):
    for i in range(count):
        a = turn + i * 2 * math.pi / count
        d.polygon([(x + near * math.cos(a), y + near * math.sin(a)), (x + far * math.cos(a - width), y + far * math.sin(a - width)),
                   (x + far * math.cos(a + width), y + far * math.sin(a + width))], color)


def threads(d, age, grow, front):
    """Ribbons of light climbing around the creature; front/back halves are drawn separately."""
    for j in range(5):
        last = None
        for n in range(int(46 * grow) + 1):
            u = n / 46
            a = j * 1.257 + u * 8 + age * 1.6
            wide = 100 - 42 * ease(grow) * (1 - abs(u - .5))
            p = (CX + wide * math.sin(math.pi * (.12 + .8 * u)) * math.cos(a), 262 - 190 * u + 8 * math.sin(a))
            if last and (math.sin(a) > 0) == front:
                d.line((last, p), PALE if j % 2 else GOLD, 3 if front else 2)
            last = p
        if last and front:
            d.ellipse((last[0] - 4, last[1] - 4, last[0] + 4, last[1] + 4), (255, 255, 255))


def draw(age, body, old, new, names):
    """One picture of the scene. body(stage, scale) gives the creature on a clear background."""
    if age < REVEAL:
        im = NIGHT.copy()
        d = ImageDraw.Draw(im)
        for x, y, p in SKY:
            v = int(120 + 100 * math.sin(age * 2 + p))
            d.point((x, y), (v, v, min(255, v + 30)))
            d.point((x + 1, y), (v, v, min(255, v + 30)))
        power = ease(age / 8)
        glow(im, CX, CY + 20, 70 + 90 * power, (225, 140, 70), .25 + .6 * power)
        weave = max(0, min(1, (age - 2.2) / 3.6))
        shell = ease((age - 4.4) / 1.8)
        if age > 7.4:                                       # light breaking out
            beams(ImageDraw.Draw(im), CX, CY, age * .7, 9, 30, 60 + 180 * ease((age - 7.4) / 2.2), .11, (255, 222, 130))
        if weave and shell < 1:
            threads(d, age, weave, False)
        if shell < 1:
            pet = body(old, 1.35)
            lift = 10 * ease((age - 2) / 3)
            im.paste(pet, (round(CX - pet.width * .48), round(262 - pet.height - lift)), pet)
        if shell > 0:
            beat = max(0, math.sin((age - 6) * (3.4 + max(0, age - 6)))) ** 4 if age > 6 else 0
            size = 1 + .07 * beat
            shake = 2.5 * math.sin(age * 31) * ease((age - 7.8) / 1.5)
            c = COCOON.resize((round(130 * size), round(170 * size)))
            im.paste(c, (round(CX - c.width / 2 + shake), round(CY - c.height / 2)), c.getchannel("A").point(lambda v: int(v * shell)))
            d = ImageDraw.Draw(im)
            for i, crack in enumerate(CRACKS):
                part = ease((age - 7 - i * .45) / .6)
                if part > 0:
                    pts = [(CX + shake + x, CY + y) for x, y in crack[:1 + math.ceil(part * (len(crack) - 1))]]
                    d.line(pts, (255, 255, 255), 5, joint="curve")
        if weave and shell < 1:
            threads(ImageDraw.Draw(im), age, weave, True)
        d = ImageDraw.Draw(im)
        for x, p, v, w, color in BITS[:int(34 * power)]:       # sparks drifting up
            y = 300 - ((p + age * v) % 1) * 290
            x += 9 * math.sin(age * 2 + w)
            d.ellipse((x - 2, y - 2, x + 2, y + 2), color)
        text = f"{names[0]} feels warm..." if age < 3 else "Threads of light!" if age < 6 else "It's waking up..."
        d.text((CX, 296), text, PALE, F_TEXT, "mm")
        if age < .8:
            im = Image.blend(Image.new("RGB", (W, H)), im, ease(age / .8))
        if age > REVEAL - .7:
            im = Image.blend(im, Image.new("RGB", (W, H), (255, 252, 235)), ease((age - REVEAL + .7) / .6))
        return im
    age -= REVEAL
    low, high = ACCENT[new]
    im = Image.new("RGB", (W, H), low)
    beams(ImageDraw.Draw(im), CX, CY + 10, age * .35, 12, 0, 300, .13, high)
    glow(im, CX, CY + 10, 125, PALE, .75)
    d = ImageDraw.Draw(im)
    for i in range(2):                                      # rings spreading out
        r = (age - i * .35) * 190
        if 0 < r < 260:
            d.ellipse((CX - r, CY - r, CX + r, CY + r), outline=PALE, width=4)
    grow = min(1, age / .7)
    size = 1.45 * (1 + 1.9 * (grow - 1) ** 3 + .9 * (grow - 1) ** 2)       # springs up, a little past full size
    hop = abs(math.sin((age - 1.2) * 4)) * 14 if 1.2 < age < 3.56 else 0
    pet = body(new, max(.2, size))
    d.ellipse((CX - 58, 246, CX + 58, 262), low)
    im.paste(pet, (round(CX - pet.width * .48), round(258 - pet.height - hop)), pet)
    d = ImageDraw.Draw(im)
    for x, p, v, w, color in BITS:                          # petals falling
        y = ((p + age * v) % 1) * 340 - 10
        x += 14 * math.sin(age * 1.7 + w)
        lean = 4 * math.sin(age * 4 + w)
        d.polygon(((x - lean, y - 5), (x + 3, y), (x + lean, y + 5), (x - 3, y)), color)
    if age > .9:
        slide = round(48 * (1 - ease((age - .9) / .5)))
        d.rectangle((0, 268 + slide, W, H), (14, 18, 32))
        d.rectangle((0, 268 + slide, W, 270 + slide), GOLD)
        d.text((CX, 289 + slide), names[1], GOLD, F_HUGE, "mm")
        d.text((CX, 311 + slide), f"{names[0]} has grown up!", PALE, F_TEXT, "mm")
    if age < .7:
        im = Image.blend(Image.new("RGB", (W, H), (255, 252, 235)), im, ease(age / .7))
    return im
