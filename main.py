#!/usr/bin/env python3
"""Snowman on His First Beach Job: The Melting Ice Cream Seller.

Pure-stdlib rasterizer: draws a 1024x1024 picture at 2x supersampling
on a bytearray canvas, box-downsamples, and writes a PNG with zlib.
Deterministic: no randomness anywhere.
"""
import math
import os
import struct
import zlib

SS = 2                 # supersampling factor
W = 1024 * SS          # canvas width  (2048)
H = 1024 * SS          # canvas height (2048)
px = bytearray(W * H * 3)

# palette
INK    = (23, 58, 92)      # cartoon outline navy
SNOW   = (255, 255, 255)
SNOWSH = (188, 224, 244)   # snow shadow blue
MELT   = (140, 210, 245)
PUDDLE = (92, 188, 235)
CARROT = (245, 124, 32)
CARROT_D = (214, 92, 18)
RED    = (232, 64, 78)
PINK   = (255, 150, 178)
CREAM  = (255, 246, 220)
STRAW  = (250, 205, 92)
BROWN  = (122, 78, 44)
SAND   = (252, 222, 160)
TEAL   = (32, 178, 190)


def S(v):
    return v * SS


def blend_span(y, x0, x1, col, alpha):
    """Fill horizontal span [x0, x1) on row y (canvas coords)."""
    if y < 0 or y >= H:
        return
    x0 = max(0, x0)
    x1 = min(W, x1)
    if x1 <= x0:
        return
    i = (y * W + x0) * 3
    n = x1 - x0
    if alpha >= 255:
        px[i:i + n * 3] = bytes(col) * n
    else:
        a = alpha / 255.0
        ia = 1.0 - a
        r, g, b = col
        for k in range(i, i + n * 3, 3):
            px[k] = int(px[k] * ia + r * a)
            px[k + 1] = int(px[k + 1] * ia + g * a)
            px[k + 2] = int(px[k + 2] * ia + b * a)


def rect(x, y, w, h, col, alpha=255):
    for yy in range(S(y), S(y + h)):
        blend_span(yy, S(x), S(x + w), col, alpha)


def rrect(x, y, w, h, r, col, alpha=255):
    """Rounded rectangle (1024-space coords)."""
    for yy in range(S(y), S(y + h)):
        cy = yy / SS
        if cy < y + r:
            dy = (y + r) - cy
        elif cy > y + h - r:
            dy = cy - (y + h - r)
        else:
            dy = 0
        inset = r - math.sqrt(max(0.0, r * r - dy * dy)) if dy else 0
        blend_span(yy, int(S(x + inset)), int(S(x + w - inset)), col, alpha)


def ellipse(cx, cy, rx, ry, col, alpha=255):
    for yy in range(int(S(cy - ry)), int(S(cy + ry)) + 1):
        t = ((yy / SS) - cy) / ry
        if abs(t) >= 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        blend_span(yy, int(S(cx - dx)), int(S(cx + dx)), col, alpha)


def outlined_ellipse(cx, cy, rx, ry, col, ow=5, alpha=255):
    ellipse(cx, cy, rx + ow, ry + ow, INK, alpha)
    ellipse(cx, cy, rx, ry, col, alpha)


def polygon(pts, col, alpha=255):
    """Scanline polygon fill; pts in 1024-space."""
    ys = [p[1] for p in pts]
    y0, y1 = int(S(min(ys))), int(S(max(ys)))
    n = len(pts)
    for yy in range(y0, y1 + 1):
        cy = yy / SS
        nodes = []
        for i in range(n):
            x1, yy1 = pts[i]
            x2, yy2 = pts[(i + 1) % n]
            if (yy1 <= cy < yy2) or (yy2 <= cy < yy1):
                nodes.append(x1 + (cy - yy1) / (yy2 - yy1) * (x2 - x1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            blend_span(yy, int(S(nodes[i])), int(S(nodes[i + 1])), col, alpha)


def outlined_polygon(pts, col, ow=5, alpha=255):
    polygon(pts, col, alpha)
    for i in range(len(pts)):
        line(pts[i], pts[(i + 1) % len(pts)], ow, INK, alpha)


def line(p1, p2, width, col, alpha=255):
    """Thick round-capped line by stamping circles."""
    x1, y1 = p1
    x2, y2 = p2
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(1, int(dist / 2))
    r = width / 2.0
    for i in range(steps + 1):
        t = i / steps
        ellipse(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, r, col, alpha)


def polyline(pts, width, col, alpha=255):
    for i in range(len(pts) - 1):
        line(pts[i], pts[i + 1], width, col, alpha)


def quad(p0, p1, p2, steps=24):
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        out.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    return out


def arc(cx, cy, rx, ry, a0, a1, width, col, alpha=255):
    steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 3))
    pts = [(cx + rx * math.cos(a0 + (a1 - a0) * i / steps),
            cy + ry * math.sin(a0 + (a1 - a0) * i / steps))
           for i in range(steps + 1)]
    polyline(pts, width, col, alpha)


def rot_ellipse_pts(cx, cy, rx, ry, deg, a0=0.0, a1=2 * math.pi, steps=48):
    th = math.radians(deg)
    c, s = math.cos(th), math.sin(th)
    pts = []
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        ex, ey = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + ex * c - ey * s, cy + ex * s + ey * c))
    return pts


def teardrop(cx, cy, r, col, tilt=0.0, alpha=255):
    """A water drop: round bottom, pointy top, optionally tilted."""
    pts = []
    for i in range(41):
        a = 2 * math.pi * i / 40
        # pinch the top of the circle into a point
        pinch = 1 - 0.55 * max(0.0, -math.sin(a)) ** 2
        x = r * math.cos(a) * pinch
        y = r * math.sin(a) * (1.25 if math.sin(a) < 0 else 1.0)
        th = math.radians(tilt)
        pts.append((cx + x * math.cos(th) - y * math.sin(th),
                    cy + x * math.sin(th) + y * math.cos(th)))
    outlined_polygon(pts, col, ow=3, alpha=alpha)
    ellipse(cx - r * 0.3, cy + r * 0.25, r * 0.22, r * 0.3, SNOW, 200)


# ---------------------------------------------------------------- text
FONT = {
    'I': ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    'C': ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    'E': ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    'R': ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    'A': ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    'M': ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    'F': ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    'S': ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    'T': ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    'D': ["11100", "10010", "10001", "10001", "10001", "10010", "11100"],
    'Y': ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    '!': ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    ' ': ["00000"] * 7,
}


def text_width(s, unit):
    return len(s) * 6 * unit - unit


def draw_text(s, cx, y, unit, col):
    """Centred block-letter text; y is the top. Rounded dots look hand-made."""
    x = cx - text_width(s, unit) / 2
    for ch in s:
        glyph = FONT[ch]
        for row in range(7):
            for col_i in range(5):
                if glyph[row][col_i] == '1':
                    ellipse(x + (col_i + 0.5) * unit, y + (row + 0.5) * unit,
                            unit * 0.62, unit * 0.62, col)
        x += 6 * unit


# ---------------------------------------------------------------- scene
def gradient(y0, y1, top, bottom):
    for y in range(y0, y1):
        t = (y - y0) / max(1, (y1 - y0))
        col = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        rect(0, y, 1024, 1, col)


def draw_background():
    gradient(0, 445, (96, 196, 246), (206, 242, 252))          # sky
    gradient(430, 630, (38, 186, 205), (24, 150, 196))         # sea
    gradient(612, 1024, (253, 228, 168), (246, 199, 120))      # sand

    # sun, top right, grinning at the heat it is causing
    for i in range(12):
        a = i * math.pi / 6 + 0.13
        tip = (888 + 128 * math.cos(a), 128 + 128 * math.sin(a))
        a1, a2 = a - 0.16, a + 0.16
        polygon([(888 + 82 * math.cos(a1), 128 + 82 * math.sin(a1)),
                 (888 + 82 * math.cos(a2), 128 + 82 * math.sin(a2)), tip],
                (255, 176, 32))
    outlined_ellipse(888, 128, 80, 80, (255, 205, 48), ow=5)
    ellipse(862, 116, 9, 13, INK)
    ellipse(914, 116, 9, 13, INK)
    arc(888, 132, 34, 26, 0.25, math.pi - 0.25, 7, INK)
    ellipse(838, 146, 14, 9, (255, 150, 90), 170)
    ellipse(938, 146, 14, 9, (255, 150, 90), 170)

    # clouds
    for cx, cy, sc in [(150, 100, 1.0), (520, 72, 0.75), (688, 205, 0.6)]:
        for dx, dy, r in [(-58, 8, 34), (0, -12, 46), (58, 8, 36), (0, 14, 40)]:
            ellipse(cx + dx * sc, cy + dy * sc, r * sc, r * 0.72 * sc, SNOW, 235)
    # gulls
    for cx, cy in [(300, 150), (392, 112), (640, 120)]:
        arc(cx - 20, cy, 20, 13, math.pi * 1.08, math.pi * 1.92, 5, INK)
        arc(cx + 20, cy, 20, 13, math.pi * 1.08, math.pi * 1.92, 5, INK)

    # sea foam + wavelets
    for x in range(-20, 1060, 64):
        ellipse(x, 438, 40, 13, SNOW, 220)
    for row, (wy, off) in enumerate([(492, 0), (548, 40), (596, 12)]):
        for x in range(off - 40, 1060, 118):
            arc(x, wy, 34, 10, math.pi * 1.05, math.pi * 1.95, 5, SNOW, 150)
    # wet-sand shine where sea meets beach
    for x in range(-10, 1060, 72):
        ellipse(x, 624, 46, 12, SNOW, 200)
    ellipse(512, 640, 560, 26, (255, 240, 200), 90)

    # sand speckles (fixed formula, no randomness)
    for i in range(260):
        x = (i * 173 + 41) % 1024
        y = 648 + (i * 97 + 13) % 362
        ellipse(x, y, 4, 2, (226, 176, 102), 160)


def draw_umbrella():
    # pole first, canopy over it; far left, behind the snowman
    line((96, 300), (150, 790), 11, BROWN)
    line((96, 300), (150, 790), 5, (160, 112, 66))
    cx, cy, rx, ry = 82, 300, 185, 118
    stripes = [RED, SNOW, TEAL, SNOW, RED, SNOW, TEAL]
    n = len(stripes)
    for i, col in enumerate(stripes):
        a0 = math.pi + math.pi * i / n
        a1 = math.pi + math.pi * (i + 1) / n
        pts = [(cx, cy)]
        for k in range(9):
            a = a0 + (a1 - a0) * k / 8
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        polygon(pts, col)
    arc(cx, cy, rx, ry, math.pi, 2 * math.pi, 6, INK)
    line((cx - rx, cy), (cx + rx, cy), 6, INK)
    for i in range(n + 1):                       # scalloped rim
        x = cx - rx + 2 * rx * i / n
        ellipse(x, cy + 4, 15, 11, stripes[min(i, n - 1)])
    ellipse(cx, cy - ry - 8, 10, 14, RED)
    ellipse(150, 800, 120, 20, (120, 80, 30), 60)   # shade patch


def draw_cart():
    # shadow
    ellipse(820, 918, 205, 30, (120, 80, 30), 70)
    # awning posts
    rect(676, 452, 12, 210, BROWN)
    rect(950, 452, 12, 210, BROWN)
    # cart body
    rrect(655, 638, 330, 248, 26, INK)
    rrect(662, 645, 316, 234, 22, (255, 251, 240))
    rect(662, 645, 316, 44, TEAL)                       # counter band
    rect(662, 830, 316, 49, (255, 214, 222))            # pink skirt band
    # tubs of ice cream on the counter
    for i, col in enumerate([(255, 150, 178), (168, 230, 190),
                             (255, 226, 140), (190, 170, 245)]):
        x = 706 + i * 76
        ellipse(x, 640, 34, 20, INK)
        ellipse(x, 638, 30, 17, col)
        ellipse(x - 10, 630, 9, 5, SNOW, 160)
    # sign board
    rrect(688, 706, 264, 108, 16, INK)
    rrect(695, 713, 250, 94, 13, CREAM)
    draw_text("ICE CREAM", 820, 730, 5.6, RED)
    # little cones flanking the sign words
    for cx in (722, 918):
        polygon([(cx - 13, 792), (cx + 13, 792), (cx, 828)], (232, 168, 88))
        ellipse(cx, 784, 16, 15, PINK)
    # wheels + handle
    for wx in (716, 924):
        outlined_ellipse(wx, 902, 34, 34, INK, ow=4)
        ellipse(wx, 902, 13, 13, (255, 205, 48))
    line((662, 760), (628, 806), 10, BROWN)               # push handle
    # striped awning with scalloped edge
    top_y, bot_y = 392, 478
    x0, x1 = 632, 1002
    n = 7
    for i in range(n):
        xa = x0 + (x1 - x0) * i / n
        xb = x0 + (x1 - x0) * (i + 1) / n
        inset = 26
        polygon([(xa + inset * (1 - i / n) * 0.4 + (18 if i == 0 else 0), top_y),
                 (xb - (18 if i == n - 1 else 0), top_y),
                 (xb, bot_y), (xa, bot_y)],
                RED if i % 2 == 0 else SNOW)
    polyline([(x0 + 18, top_y), (x1 - 18, top_y)], 6, INK)
    line((x0 + 18, top_y), (x0, bot_y), 6, INK)
    line((x1 - 18, top_y), (x1, bot_y), 6, INK)
    for i in range(n):
        xa = x0 + (x1 - x0) * i / n
        xb = x0 + (x1 - x0) * (i + 1) / n
        col = RED if i % 2 == 0 else SNOW
        ellipse((xa + xb) / 2, bot_y + 2, (xb - xa) / 2, 20, col)
        arc((xa + xb) / 2, bot_y + 2, (xb - xa) / 2, 20, 0, math.pi, 5, INK)
    ellipse(817, 384, 16, 16, RED)      # finial ball


def draw_cone(cx, top_y):
    """The proudly offered cone: two scoops, already dripping."""
    # cone
    outlined_polygon([(cx - 46, top_y), (cx + 46, top_y), (cx, top_y + 118)],
                     (238, 178, 96), ow=5)
    for t in (0.25, 0.5, 0.75):                       # waffle cross-hatch
        y = top_y + 118 * t
        half = 46 * (1 - t)
        line((cx - half, y), (cx + half, y), 4, (196, 132, 58))
    line((cx - 30, top_y + 6), (cx + 8, top_y + 96), 4, (196, 132, 58))
    line((cx + 30, top_y + 6), (cx - 8, top_y + 96), 4, (196, 132, 58))
    # lower scoop (mint), melting over the rim
    outlined_ellipse(cx, top_y - 18, 56, 48, (150, 228, 186), ow=5)
    for dx, ln in [(-38, 30), (-6, 44), (30, 26)]:
        rrect(cx + dx - 8, top_y + 8, 16, ln, 8, (150, 228, 186))
        ellipse(cx + dx, top_y + 8 + ln, 9, 10, (150, 228, 186))
    # top scoop (strawberry) + cherry
    outlined_ellipse(cx, top_y - 84, 48, 44, PINK, ow=5)
    ellipse(cx - 16, top_y - 100, 14, 9, SNOW, 150)
    rrect(cx + 26, top_y - 78, 15, 40, 7, PINK)
    ellipse(cx + 33, top_y - 36, 9, 10, PINK)
    outlined_ellipse(cx + 4, top_y - 132, 15, 15, RED, ow=4)
    arc(cx + 10, top_y - 146, 14, 12, -1.9, -0.4, 5, (90, 140, 60))


def draw_snowman():
    cx = 385
    # melt puddle he is standing (sinking) in
    ellipse(cx, 918, 278, 60, INK, 90)
    ellipse(cx, 912, 272, 58, PUDDLE)
    ellipse(cx - 40, 900, 200, 40, MELT)
    for rx, ry in [(150, 26), (216, 40)]:
        arc(cx, 912, rx, ry, 0.15, math.pi - 0.15, 5, SNOW, 170)
    ellipse(cx - 190, 936, 44, 12, MELT)
    ellipse(cx + 205, 930, 52, 13, MELT)

    # stick arms behind the body: left waving, right offering the cone
    polyline([(268, 566), (182, 486), (132, 392)], 15, BROWN)
    for tip in [(104, 348), (136, 340), (164, 362)]:
        line((132, 392), tip, 9, BROWN)
    polyline([(502, 566), (556, 522), (592, 512)], 15, BROWN)
    for tip in [(618, 492), (624, 522)]:
        line((592, 512), tip, 9, BROWN)

    # body: three squashed, slumping balls, shadow crescent on the right
    for bx, by, rx, ry in [(cx, 778, 198, 168), (cx, 582, 154, 146),
                           (cx, 366, 130, 120)]:
        outlined_ellipse(bx, by, rx, ry, SNOWSH, ow=6)
        ellipse(bx - 14, by - 12, rx - 16, ry - 14, SNOW)
    # slump fold where head sinks into shoulders
    arc(cx, 470, 96, 34, 0.2, math.pi - 0.2, 6, SNOWSH)

    # melt drips running down his sides
    for dx, y0, ln in [(-128, 420, 74), (122, 436, 96), (-168, 640, 88),
                       (162, 668, 70), (-96, 826, 52)]:
        rrect(cx + dx - 8, y0, 16, ln, 8, MELT, 185)
        ellipse(cx + dx, y0 + ln, 10, 11, MELT, 185)
    teardrop(cx - 196, 872, 15, MELT)
    teardrop(cx + 188, 846, 13, MELT)

    # vendor apron with red trim and a FIRST DAY badge
    polyline([(322, 532), (360, 486)], 9, RED)            # neck straps
    polyline([(448, 532), (410, 486)], 9, RED)
    apron = [(306, 528), (464, 528), (498, 806), (272, 806)]
    outlined_polygon(apron, CREAM, ow=6)
    polyline([(306, 528), (272, 806)], 10, RED)
    polyline([(464, 528), (498, 806)], 10, RED)
    line((306, 528), (464, 528), 10, RED)
    rrect(338, 716, 94, 62, 10, (255, 236, 196))          # pocket
    polyline([(338, 716), (432, 716), (432, 778), (338, 778), (338, 716)],
             5, (214, 178, 120))
    rrect(318, 574, 134, 92, 14, INK)                     # badge
    rrect(324, 580, 122, 80, 11, (255, 214, 64))
    draw_text("FIRST", 385, 592, 4.6, INK)
    draw_text("DAY!", 385, 628, 4.6, RED)
    ellipse(385, 574, 9, 9, RED)                          # badge pin

    # bow tie at his neck
    polygon([(385, 492), (332, 468), (332, 516)], RED)
    polygon([(385, 492), (438, 468), (438, 516)], RED)
    outlined_ellipse(385, 492, 15, 15, (196, 40, 58), ow=4)

    # face: brave grin, worried brows, drooping carrot
    ellipse(298, 414, 26, 16, PINK, 180)                  # cheeks
    ellipse(474, 414, 26, 16, PINK, 180)
    for ex in (338, 434):                                 # eyes, glancing up at sun
        ellipse(ex, 352, 15, 19, INK)
        ellipse(ex + 5, 344, 6, 7, SNOW)
    polyline(quad((312, 312), (338, 298), (366, 310)), 9, INK)   # brows
    polyline(quad((406, 308), (434, 296), (460, 314)), 9, INK)
    # carrot nose, wilting downwards
    nose = (quad((386, 362), (470, 384), (508, 448), 16) +
            quad((508, 448), (452, 420), (388, 398), 16))
    outlined_polygon(nose, CARROT, ow=5)
    for t in (0.3, 0.55, 0.78):
        x = 386 + (508 - 386) * t
        y = 380 + 58 * t * t
        line((x - 4, y - 12 + 10 * t), (x + 6, y + 12 - 8 * t), 5, CARROT_D)
    # open brave grin with teeth and tongue
    mouth = [(336, 424)] + [(385 + 52 * math.cos(a), 424 + 40 * math.sin(a))
                            for a in [i * math.pi / 14 for i in range(15)]]
    polygon(mouth, (122, 38, 48))
    polyline(mouth + [mouth[0]], 6, INK)
    rrect(344, 420, 82, 17, 8, SNOW)                      # teeth
    ellipse(385, 456, 30, 13, (255, 120, 140))            # tongue

    # straw hat sliding off to one side: dome, red band, then brim over both
    dome = rot_ellipse_pts(356, 256, 102, 92, -16, math.pi, 2 * math.pi, 36)
    polygon(dome + [(454, 228), (258, 284)], STRAW)
    polyline(dome, 6, INK)
    line((276, 262), (438, 216), 19, RED)                 # hat band
    brim = rot_ellipse_pts(352, 264, 172, 40, -16)
    polygon(brim, STRAW)
    polyline(brim + [brim[0]], 6, INK)
    ellipse(306, 208, 26, 12, (255, 232, 160), 170)       # hat shine
    for dx, dy in [(0, -13), (12, -4), (8, 10), (-8, 10), (-12, -4)]:
        ellipse(458 + dx, 238 + dy, 10, 10, PINK)         # flower on the brim
    ellipse(458, 238, 8, 8, (255, 205, 48))

    # sweat drops flying off: he is FINE. Totally fine.
    teardrop(238, 300, 17, MELT, tilt=-38)
    teardrop(196, 372, 14, MELT, tilt=-55)
    teardrop(540, 292, 16, MELT, tilt=40)
    teardrop(566, 382, 13, MELT, tilt=58)
    teardrop(486, 214, 12, MELT, tilt=24)

    teardrop(514, 478, 11, MELT)                          # drip off the carrot tip

    # the cone in his twig hand, offered proudly
    draw_cone(600, 500)
    line((590, 528), (620, 542), 9, BROWN)                # twig fingers grip cone
    line((590, 544), (616, 566), 9, BROWN)


def draw_foreground():
    # starfish
    cx, cy = 128, 928
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        r = 46 if i % 2 == 0 else 20
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    outlined_polygon(pts, (255, 150, 84), ow=5)
    for dx, dy in [(0, -18), (-16, 8), (16, 8), (0, 4)]:
        ellipse(cx + dx, cy + dy, 5, 5, (214, 100, 44))
    # beach ball, clear of his melting flank
    outlined_ellipse(104, 812, 42, 42, SNOW, ow=5)
    arc(104, 812, 42, 42, -1.2, 1.2, 18, RED)
    arc(104, 812, 27, 42, -1.4, 1.4, 13, TEAL)
    ellipse(90, 790, 11, 7, SNOW, 170)
    # crab, also on shift, peeking out between the cart wheels
    cx, cy = 820, 964
    for sgn in (-1, 1):
        for i in range(3):
            polyline([(cx + sgn * 34, cy + 6 + i * 8),
                      (cx + sgn * 62, cy + 16 + i * 10),
                      (cx + sgn * 78, cy + 34 + i * 8)], 8, RED)
        outlined_ellipse(cx + sgn * 66, cy - 34, 24, 20, RED, ow=4)
        polygon([(cx + sgn * 66, cy - 52), (cx + sgn * 88, cy - 66),
                 (cx + sgn * 82, cy - 38)], RED)
    outlined_ellipse(cx, cy, 48, 32, (245, 92, 84), ow=5)
    for ex in (cx - 16, cx + 16):
        line((ex, cy - 26), (ex, cy - 46), 7, RED)
        outlined_ellipse(ex, cy - 52, 11, 11, SNOW, ow=3)
        ellipse(ex, cy - 52, 5, 5, INK)
    arc(cx, cy + 2, 18, 12, 0.3, math.pi - 0.3, 5, INK)
    ellipse(cx - 28, cy + 8, 9, 6, PINK, 180)
    ellipse(cx + 28, cy + 8, 9, 6, PINK, 180)


def render():
    draw_background()
    draw_umbrella()
    draw_cart()
    draw_snowman()
    draw_foreground()


def write_png(path):
    # box-downsample 2048 -> 1024
    raw = bytearray()
    for y in range(1024):
        raw.append(0)
        row0 = (2 * y) * W * 3
        row1 = (2 * y + 1) * W * 3
        for x in range(1024):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            raw.append((px[i0] + px[i0 + 3] + px[i1] + px[i1 + 3]) >> 2)
            raw.append((px[i0 + 1] + px[i0 + 4] + px[i1 + 1] + px[i1 + 4]) >> 2)
            raw.append((px[i0 + 2] + px[i0 + 5] + px[i1 + 2] + px[i1 + 5]) >> 2)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    render()
    out_dir = os.environ.get("OUTPUT_DIR") or "/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
        write_png(os.path.join(out_dir, "entry.png"))
    except OSError:
        write_png(os.path.join(os.getcwd(), "entry.png"))


if __name__ == "__main__":
    main()
