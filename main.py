#!/usr/bin/env python3
"""Cutest Kitten Picture Showdown -- "Mochi", a procedural kitten portrait.

Pure Python 3.13 stdlib only: no PIL, no network, no external assets.
A hand-rolled rasterizer paints a cream-and-ginger kitten face on a warm
pastel backdrop, then a hand-rolled PNG encoder writes a 1024x1024 image.

The picture is fully deterministic: the same bytes on every run, in every
environment, whatever the output directory is.
"""

import math
import os
import struct
import sys
import zlib

SIZE = 1024

# ------------------------------------------------------------------ colours --
SKY_TOP = (255, 243, 224)      # pale cream at the top of the backdrop
SKY_BOTTOM = (255, 211, 176)   # soft peach at the bottom
HALO = (255, 198, 152)         # warm glow behind the kitten
COAT = (246, 168, 98)          # main ginger coat
COAT_PALE = (255, 208, 145)    # pale ginger highlight
COAT_DEEP = (222, 134, 62)     # deep ginger for stripes and shading
COAT_DUSK = (198, 112, 52)     # darkest ginger, used sparingly
EAR_PINK = (255, 172, 180)     # inner-ear pink
EAR_PINK_DEEP = (244, 138, 152)
SNOUT = (255, 238, 208)        # pale muzzle patch
NOSE = (238, 118, 138)         # pink nose
NOSE_SHADE = (208, 86, 106)
TONGUE = (245, 140, 160)
BLUSH_PINK = (255, 148, 158)
IRIS_HONEY = (178, 124, 46)    # honey-amber iris
IRIS_LEAF = (102, 148, 98)     # faint green wash at the bottom of the iris
PUPIL_INK = (40, 27, 22)
SNOW = (255, 255, 255)
WHISKER_GREY = (118, 86, 64)
LINER = (142, 82, 38)          # warm brown outline
BOW_RED = (235, 105, 125)      # little bow on the ear
BOW_RED_DEEP = (205, 80, 100)


# ------------------------------------------------------------------- canvas --
class Pic:
    """An RGB framebuffer with alpha-aware drawing primitives."""

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.pix = bytearray(w * h * 3)

    def set(self, x, y, col):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.pix[i] = col[0]
            self.pix[i + 1] = col[1]
            self.pix[i + 2] = col[2]

    def over(self, x, y, col, a):
        """Blend colour `col` over pixel (x, y) with coverage `a` in [0, 1]."""
        if a <= 0.0 or not (0 <= x < self.w and 0 <= y < self.h):
            return
        i = (y * self.w + x) * 3
        if a >= 1.0:
            self.pix[i] = col[0]
            self.pix[i + 1] = col[1]
            self.pix[i + 2] = col[2]
            return
        inv = 1.0 - a
        self.pix[i] = int(self.pix[i] * inv + col[0] * a + 0.5)
        self.pix[i + 1] = int(self.pix[i + 1] * inv + col[1] * a + 0.5)
        self.pix[i + 2] = int(self.pix[i + 2] * inv + col[2] * a + 0.5)


def _ramp(t):
    """Smoothstep 0 -> 1 for t in [0, 1]."""
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return t * t * (3.0 - 2.0 * t)


def _blend_col(c1, c2, t):
    return (
        int(c1[0] + (c2[0] - c1[0]) * t + 0.5),
        int(c1[1] + (c2[1] - c1[1]) * t + 0.5),
        int(c1[2] + (c2[2] - c1[2]) * t + 0.5),
    )


def _clamp01(v):
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


class XorShift:
    """Deterministic PRNG (xorshift32) so decor placement never changes."""

    def __init__(self, seed):
        self.s = seed & 0xFFFFFFFF or 1

    def next(self):
        s = self.s
        s ^= (s << 13) & 0xFFFFFFFF
        s ^= s >> 17
        s ^= (s << 5) & 0xFFFFFFFF
        self.s = s & 0xFFFFFFFF
        return self.s / 0xFFFFFFFF

    def span(self, lo, hi):
        return lo + (hi - lo) * self.next()

    def pick(self, items):
        return items[int(self.next() * len(items)) % len(items)]


# -------------------------------------------------------------- primitives --
def disc(pic, cx, cy, r, col, a=1.0, feather=1.7):
    """Filled circle with a feathered rim."""
    x0 = max(0, int(cx - r - feather - 1))
    x1 = min(pic.w - 1, int(cx + r + feather + 1))
    y0 = max(0, int(cy - r - feather - 1))
    y1 = min(pic.h - 1, int(cy + r + feather + 1))
    for y in range(y0, y1 + 1):
        dy = y - cy
        for x in range(x0, x1 + 1):
            dx = x - cx
            d = math.hypot(dx, dy)
            cov = 1.0 - _ramp((d - (r - feather)) / (2.0 * feather))
            if cov > 0.0:
                pic.over(x, y, col, a * cov)


def oval(pic, cx, cy, rx, ry, col, a=1.0, feather=1.8):
    """Filled ellipse with a feathered rim."""
    x0 = max(0, int(cx - rx - feather - 1))
    x1 = min(pic.w - 1, int(cx + rx + feather + 1))
    y0 = max(0, int(cy - ry - feather - 1))
    y1 = min(pic.h - 1, int(cy + ry + feather + 1))
    for y in range(y0, y1 + 1):
        ny = (y - cy) / ry
        for x in range(x0, x1 + 1):
            nx = (x - cx) / rx
            d = math.hypot(nx, ny)
            cov = 1.0 - _ramp((d - 0.97) / 0.06)
            if cov > 0.0:
                pic.over(x, y, col, a * cov)


def _seg_dist(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    seg2 = vx * vx + vy * vy
    if seg2 == 0:
        return math.hypot(wx, wy)
    t = (wx * vx + wy * vy) / seg2
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return math.hypot(wx - t * vx, wy - t * vy)


def tri(pic, p, q, r, col, a=1.0, feather=1.6):
    """Filled triangle; interior is solid, rim fades out over `feather` px."""
    (x1, y1), (x2, y2), (x3, y3) = p, q, r
    denom = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
    if denom == 0:
        return
    x0 = max(0, int(min(x1, x2, x3) - feather - 1))
    x1i = min(pic.w - 1, int(max(x1, x2, x3) + feather + 1))
    y0 = max(0, int(min(y1, y2, y3) - feather - 1))
    y1i = min(pic.h - 1, int(max(y1, y2, y3) + feather + 1))
    for y in range(y0, y1i + 1):
        for x in range(x0, x1i + 1):
            u = ((y2 - y3) * (x - x3) + (x3 - x2) * (y - y3)) / denom
            v = ((y3 - y1) * (x - x3) + (x1 - x3) * (y - y3)) / denom
            w = 1.0 - u - v
            if u < -0.03 or v < -0.03 or w < -0.03:
                continue
            if u >= 0.0 and v >= 0.0 and w >= 0.0:
                cov = 1.0
            else:
                d = min(
                    _seg_dist(x, y, x1, y1, x2, y2),
                    _seg_dist(x, y, x2, y2, x3, y3),
                    _seg_dist(x, y, x3, y3, x1, y1),
                )
                cov = 1.0 - _ramp(d / feather)
            if cov > 0.0:
                pic.over(x, y, col, a * cov)


def seg(pic, x0, y0, x1, y1, width, col, a=1.0):
    """Thick soft-edged line segment."""
    hw = width / 2.0
    bx0 = max(0, int(min(x0, x1) - hw - 2))
    bx1 = min(pic.w - 1, int(max(x0, x1) + hw + 2))
    by0 = max(0, int(min(y0, y1) - hw - 2))
    by1 = min(pic.h - 1, int(max(y0, y1) + hw + 2))
    for y in range(by0, by1 + 1):
        for x in range(bx0, bx1 + 1):
            d = _seg_dist(x, y, x0, y0, x1, y1)
            cov = 1.0 - _ramp((d - (hw - 0.8)) / 1.6)
            if cov > 0.0:
                pic.over(x, y, col, a * cov)


def arc(pic, cx, cy, r, a0, a1, width, col, a=1.0):
    """Arc as a chain of short segments (angles in radians)."""
    steps = max(8, int(abs(a1 - a0) * r / 6.0))
    prev = None
    for i in range(steps + 1):
        ang = a0 + (a1 - a0) * i / steps
        pt = (cx + r * math.cos(ang), cy + r * math.sin(ang))
        if prev is not None:
            seg(pic, prev[0], prev[1], pt[0], pt[1], width, col, a)
        prev = pt


def heart(pic, cx, cy, s, col, a=1.0):
    disc(pic, cx - s * 0.36, cy - s * 0.16, s * 0.42, col, a)
    disc(pic, cx + s * 0.36, cy - s * 0.16, s * 0.42, col, a)
    tri(pic, (cx - s * 0.76, cy - s * 0.02), (cx + s * 0.76, cy - s * 0.02),
        (cx, cy + s * 0.88), col, a)


def pawprint(pic, cx, cy, s, col, a=1.0):
    oval(pic, cx, cy, s * 0.60, s * 0.48, col, a)
    for dx, dy in ((-0.60, -0.60), (0.0, -0.76), (0.60, -0.60)):
        disc(pic, cx + dx * s, cy + dy * s, s * 0.23, col, a)


# ------------------------------------------------------------------ PNG -----
def _chunk(ctype, data):
    body = struct.pack(">I", len(data)) + ctype + data
    return body + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)


def png_bytes(pic):
    """Encode the framebuffer as PNG: 8-bit RGB, filter 0, zlib level 9."""
    ihdr = struct.pack(">IIBBBBB", pic.w, pic.h, 8, 2, 0, 0, 0)
    stride = pic.w * 3
    raw = bytearray()
    for y in range(pic.h):
        raw.append(0)
        raw += pic.pix[y * stride:(y + 1) * stride]
    idat = zlib.compress(bytes(raw), 9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )


# ------------------------------------------------------------- backdrop -----
def paint_backdrop(pic):
    """Cream-to-peach vertical wash with a warm radial halo."""
    cx, cy = pic.w / 2.0, pic.h * 0.44
    maxd = math.hypot(cx, cy)
    for y in range(pic.h):
        row = _blend_col(SKY_TOP, SKY_BOTTOM, y / (pic.h - 1))
        for x in range(pic.w):
            d = math.hypot(x - cx, y - cy) / maxd
            glow = 1.0 - _ramp(d / 0.85)
            pic.set(x, y, _blend_col(row, HALO, glow * 0.32))


def sprinkle_decor(pic):
    """Faint bokeh, hearts, paw prints, dots, a butterfly and a yarn ball."""
    rng = XorShift(20261203)
    # soft bokeh discs
    for _ in range(15):
        bx = rng.span(45, pic.w - 45)
        by = rng.span(45, pic.h - 45)
        br = rng.span(13, 55)
        col = rng.pick([SNOW, (255, 228, 192), (255, 202, 212)])
        disc(pic, bx, by, br, col, a=rng.span(0.09, 0.20))
    # tiny polka dots
    for _ in range(26):
        dx = rng.span(30, pic.w - 30)
        dy = rng.span(30, pic.h - 30)
        disc(pic, dx, dy, rng.span(3, 7), SNOW, a=rng.span(0.14, 0.30))
    # hearts in the corners
    for hx, hy, s in [(100, 122, 17), (924, 100, 14), (906, 896, 16), (116, 902, 13)]:
        heart(pic, hx, hy, s, (255, 168, 184), a=0.48)
    # paw prints near the bottom corners
    pawprint(pic, 152, 936, 13, (255, 188, 168), a=0.42)
    pawprint(pic, 876, 946, 12, (255, 188, 168), a=0.42)
    # a small butterfly fluttering top-left
    _butterfly(pic, 168, 210, 26)
    # a yarn ball resting bottom-right, with a loose thread
    _yarn_ball(pic, 868, 884, 52)


def _butterfly(pic, cx, cy, s):
    """Two-wing butterfly: upper wings pink, lower wings peach, dark body."""
    # upper wings
    oval(pic, cx - s * 0.52, cy - s * 0.30, s * 0.55, s * 0.42, (255, 178, 196), 0.95)
    oval(pic, cx + s * 0.52, cy - s * 0.30, s * 0.55, s * 0.42, (255, 178, 196), 0.95)
    # lower wings
    oval(pic, cx - s * 0.44, cy + s * 0.42, s * 0.40, s * 0.32, (255, 205, 170), 0.95)
    oval(pic, cx + s * 0.44, cy + s * 0.42, s * 0.40, s * 0.32, (255, 205, 170), 0.95)
    # wing dots
    disc(pic, cx - s * 0.52, cy - s * 0.30, s * 0.16, SNOW, 0.9)
    disc(pic, cx + s * 0.52, cy - s * 0.30, s * 0.16, SNOW, 0.9)
    # body + antennae
    oval(pic, cx, cy, s * 0.10, s * 0.42, (90, 60, 50), 0.95)
    seg(pic, cx - 2, cy - s * 0.38, cx - s * 0.30, cy - s * 0.72, 2.5, (90, 60, 50), 0.9)
    seg(pic, cx + 2, cy - s * 0.38, cx + s * 0.30, cy - s * 0.72, 2.5, (90, 60, 50), 0.9)


def _yarn_ball(pic, cx, cy, r):
    """A peach yarn ball: base disc, curved wrap lines, loose thread."""
    disc(pic, cx, cy, r, (255, 178, 132), 0.95)
    disc(pic, cx - r * 0.18, cy - r * 0.20, r * 0.72, (255, 198, 160), 0.6)
    for k, rr in enumerate((r * 0.82, r * 0.58, r * 0.34)):
        arc(pic, cx, cy, rr, math.pi * (0.15 + 0.22 * k), math.pi * (1.05 + 0.22 * k),
            5, (226, 140, 88), 0.55)
        arc(pic, cx, cy, rr, math.pi * (1.15 + 0.22 * k), math.pi * (1.95 + 0.22 * k),
            5, (226, 140, 88), 0.55)
    # loose thread curling away to the left
    arc(pic, cx - r - 26, cy + r * 0.55, 34, math.pi * 1.05, math.pi * 2.15, 5,
        (226, 140, 88), 0.8)
    seg(pic, cx - r * 0.92, cy + r * 0.34, cx - r - 8, cy + r * 0.62, 5,
        (226, 140, 88), 0.8)


# -------------------------------------------------------------- the kitten --
def ear(pic, cx, cy, tip_x, tip_y):
    """Pointy ear: ginger outer triangle, pink inner, pale tip tuft."""
    left = (cx - 80, cy + 54)
    right = (cx + 80, cy + 54)
    tip = (tip_x, tip_y)
    tri(pic, left, right, tip, COAT, 1.0)
    seg(pic, left[0], left[1], tip[0], tip[1], 5, COAT_DEEP, 0.5)
    seg(pic, right[0], right[1], tip[0], tip[1], 5, COAT_DEEP, 0.5)
    inner_tip = (tip_x * 0.90 + cx * 0.10, tip_y * 0.90 + cy * 0.10)
    tri(pic, (cx - 44, cy + 46), (cx + 44, cy + 46), inner_tip, EAR_PINK, 0.95)
    tri(pic, (cx - 26, cy + 42), (cx + 26, cy + 42),
        (tip_x * 0.80 + cx * 0.20, tip_y * 0.80 + cy * 0.20), EAR_PINK_DEEP, 0.7)
    tri(pic, (tip_x - 15, tip_y + 28), (tip_x + 15, tip_y + 28),
        (tip_x, tip_y - 12), COAT_PALE, 0.9)


def bow(pic, cx, cy, s):
    """Little red bow tied at the base of an ear."""
    tri(pic, (cx - s, cy - s * 0.55), (cx - s, cy + s * 0.55), (cx - s * 0.12, cy),
        BOW_RED, 0.95)
    tri(pic, (cx + s, cy - s * 0.55), (cx + s, cy + s * 0.55), (cx + s * 0.12, cy),
        BOW_RED, 0.95)
    disc(pic, cx, cy, s * 0.30, BOW_RED_DEEP, 0.95)
    disc(pic, cx - s * 0.05, cy - s * 0.06, s * 0.10, (255, 170, 180), 0.9)


def eye(pic, cx, cy):
    """One big glossy eye: brown rim, honey iris, slit pupil, sparkles."""
    oval(pic, cx, cy, 68, 78, LINER, 0.9)
    oval(pic, cx, cy, 62, 72, (255, 252, 244), 1.0)
    oval(pic, cx, cy + 3, 51, 59, IRIS_HONEY, 1.0)
    oval(pic, cx, cy + 18, 45, 40, IRIS_LEAF, 0.42)
    # radial iris fibres
    for k in range(14):
        a = math.pi * 2 * k / 14.0 + 0.11
        seg(pic, cx + 15 * math.cos(a), cy + 3 + 15 * math.sin(a),
            cx + 45 * math.cos(a), cy + 3 + 45 * math.sin(a),
            2.5, (118, 80, 24), 0.32)
    # vertical slit pupil
    oval(pic, cx, cy + 3, 17, 41, PUPIL_INK, 1.0)
    # glossy highlights
    disc(pic, cx - 21, cy - 27, 15, SNOW, 0.95)
    disc(pic, cx + 17, cy + 27, 7, SNOW, 0.85)
    # upper lash line
    arc(pic, cx, cy - 5, 63, math.pi * 1.12, math.pi * 1.88, 5, (88, 54, 30), 0.8)
    # lower lash hint
    arc(pic, cx, cy + 6, 62, math.pi * 0.18, math.pi * 0.82, 3, (150, 100, 60), 0.35)


def kitten(pic):
    """Close-up of Mochi the kitten, symmetric around x = 512."""
    # ears behind the head
    ear(pic, 328, 332, 264, 156)
    ear(pic, 696, 332, 760, 156)

    # head: big soft oval, pale crown, fluffy cheek tufts
    oval(pic, 512, 562, 332, 306, COAT, 1.0)
    oval(pic, 512, 498, 298, 248, COAT_PALE, 0.5)
    for fx, fy, fr in [
        (194, 642, 54), (212, 714, 47), (248, 778, 41),
        (830, 642, 54), (812, 714, 47), (776, 778, 41),
    ]:
        disc(pic, fx, fy, fr, COAT, 1.0)
    # soft shadow beneath the chin
    oval(pic, 512, 832, 252, 58, COAT_DUSK, 0.16)

    # bow on the right ear, drawn after the head so it sits on top
    bow(pic, 716, 300, 34)

    # forehead tabby stripes: three short arcs hugging the face
    for sx, sy, sr in [(512, 352, 58), (452, 366, 46), (572, 366, 46)]:
        arc(pic, sx, sy, sr, math.pi * 1.22, math.pi * 1.78, 13, COAT_DEEP, 0.5)
    # cheek stripes
    for sx, sy in [(232, 560), (792, 560)]:
        arc(pic, sx, sy, 34, math.pi * 1.05, math.pi * 1.95, 9, COAT_DEEP, 0.35)

    # pale muzzle patch
    oval(pic, 512, 662, 152, 98, SNOUT, 0.95)

    # eyes
    eye(pic, 386, 510)
    eye(pic, 638, 510)

    # blush cheeks
    oval(pic, 328, 642, 54, 31, BLUSH_PINK, 0.5)
    oval(pic, 696, 642, 54, 31, BLUSH_PINK, 0.5)

    # nose: rounded pink triangle with a shine dot
    tri(pic, (477, 610), (547, 610), (512, 648), NOSE, 1.0)
    disc(pic, 477, 610, 12, NOSE, 1.0)
    disc(pic, 547, 610, 12, NOSE, 1.0)
    disc(pic, 512, 648, 10, NOSE, 1.0)
    disc(pic, 499, 619, 7, (255, 206, 216), 0.9)
    # philtrum and the little "w" mouth
    seg(pic, 512, 650, 512, 668, 4, NOSE_SHADE, 0.85)
    arc(pic, 487, 664, 24, math.pi * 0.15, math.pi * 0.85, 4, NOSE_SHADE, 0.85)
    arc(pic, 537, 664, 24, math.pi * 0.15, math.pi * 0.85, 4, NOSE_SHADE, 0.85)
    # tiny tongue peeking out below the mouth
    oval(pic, 512, 700, 20, 15, TONGUE, 0.95)
    arc(pic, 512, 694, 20, math.pi * 0.05, math.pi * 0.95, 3, NOSE_SHADE, 0.6)

    # freckles on the muzzle
    for fx, fy in [(452, 668), (470, 684), (574, 668), (556, 684), (512, 690)]:
        disc(pic, fx, fy, 3.5, COAT_DUSK, 0.45)

    # whiskers: three fine lines per side
    for dy, reach in [(-15, 120), (0, 130), (15, 120)]:
        seg(pic, 390, 638 + dy, 390 - reach, 622 + dy * 2, 3, WHISKER_GREY, 0.75)
        seg(pic, 634, 638 + dy, 634 + reach, 622 + dy * 2, 3, WHISKER_GREY, 0.75)

    # fur tuft between the ears
    tri(pic, (484, 266), (540, 266), (512, 230), COAT_PALE, 0.95)
    tri(pic, (497, 266), (527, 266), (512, 242), COAT, 0.9)


def render():
    pic = Pic(SIZE, SIZE)
    paint_backdrop(pic)
    sprinkle_decor(pic)
    kitten(pic)
    return pic


# ------------------------------------------------------------ output path ---
def resolve_out():
    """ENTRY_OUT (file or dir) -> MAKEFUN_OUTPUT_DIR -> /output/entry.png.

    Falls back to ./entry.png only as a last resort.
    """
    entry_out = os.environ.get("ENTRY_OUT", "").strip()
    if entry_out:
        if entry_out.lower().endswith(".png") or os.path.isfile(entry_out):
            return entry_out
        return os.path.join(entry_out, "entry.png")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "").strip()
    if out_dir:
        return os.path.join(out_dir, "entry.png")
    return os.path.join("/output", "entry.png")


def main():
    pic = render()
    data = png_bytes(pic)
    if len(data) > 1048576:
        sys.stderr.write("warning: entry.png is %d bytes (>1 MiB)\n" % len(data))
    path = resolve_out()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    sys.stderr.write("wrote %s (%d bytes, %dx%d)\n" % (path, len(data), SIZE, SIZE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
