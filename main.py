#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted kitchen robot presents its first sourdough.

Pure-stdlib deterministic PNG renderer (own rasterizer + PNG encoder).
Draws at 2x supersampling, box-downsamples to 1024x1024.
"""
import math
import os
import random
import struct
import zlib

SS = 2
W = H = 1024
IW = W * SS
IH = H * SS


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.buf = bytearray(IW * IH * 3)

    def span(self, y, x0, x1, color, alpha=255):
        """Fill internal-pixel span [x0, x1) on row y."""
        if y < 0 or y >= IH:
            return
        x0 = max(0, x0)
        x1 = min(IW, x1)
        if x1 <= x0:
            return
        base = (y * IW + x0) * 3
        n = x1 - x0
        if alpha >= 255:
            self.buf[base:base + n * 3] = bytes(color) * n
        else:
            buf = self.buf
            ia = 255 - alpha
            r, g, b = color
            for i in range(base, base + n * 3, 3):
                buf[i] = (r * alpha + buf[i] * ia) // 255
                buf[i + 1] = (g * alpha + buf[i + 1] * ia) // 255
                buf[i + 2] = (b * alpha + buf[i + 2] * ia) // 255

    def rect(self, x, y, w, h, color, alpha=255):
        x0, x1 = int(x * SS), int((x + w) * SS)
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, x0, x1, color, alpha)

    def rrect(self, x, y, w, h, r, color, alpha=255):
        r = min(r, w / 2, h / 2)
        for yy in range(int(y * SS), int((y + h) * SS)):
            cy = yy / SS
            if cy < y + r:
                dy = (y + r) - cy
            elif cy > y + h - r:
                dy = cy - (y + h - r)
            else:
                dy = 0
            inset = r - math.sqrt(max(0.0, r * r - dy * dy)) if dy else 0
            self.span(yy, int((x + inset) * SS), int((x + w - inset) * SS),
                      color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, rot=0.0):
        if rot == 0.0:
            for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
                t = (yy / SS - cy) / ry
                if abs(t) > 1:
                    continue
                dx = rx * math.sqrt(1 - t * t)
                self.span(yy, int((cx - dx) * SS), int((cx + dx) * SS),
                          color, alpha)
            return
        ca, sa = math.cos(rot), math.sin(rot)
        ext = math.sqrt(rx * rx + ry * ry)
        for yy in range(int((cy - ext) * SS), int((cy + ext) * SS) + 1):
            py = yy / SS - cy
            run_start = None
            x_lo = int((cx - ext) * SS)
            x_hi = int((cx + ext) * SS)
            for xx in range(x_lo, x_hi + 1):
                px = xx / SS - cx
                u = px * ca + py * sa
                v = -px * sa + py * ca
                inside = (u / rx) ** 2 + (v / ry) ** 2 <= 1.0
                if inside and run_start is None:
                    run_start = xx
                elif not inside and run_start is not None:
                    self.span(yy, run_start, xx, color, alpha)
                    run_start = None
            if run_start is not None:
                self.span(yy, run_start, x_hi + 1, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def poly(self, pts, color, alpha=255):
        ys = [p[1] for p in pts]
        n = len(pts)
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            cy = yy / SS
            xs = []
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= cy < y1) or (y1 <= cy < y0):
                    xs.append(x0 + (cy - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yy, int(xs[i] * SS), int(xs[i + 1] * SS),
                          color, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=255):
        r = width / 2
        dx, dy = x1 - x0, y1 - y0
        length2 = dx * dx + dy * dy or 1.0
        for yy in range(int((min(y0, y1) - r) * SS),
                        int((max(y0, y1) + r) * SS) + 1):
            py = yy / SS
            run_start = None
            x_lo = int((min(x0, x1) - r) * SS)
            x_hi = int((max(x0, x1) + r) * SS)
            for xx in range(x_lo, x_hi + 1):
                px = xx / SS
                t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / length2))
                ddx = px - (x0 + t * dx)
                ddy = py - (y0 + t * dy)
                inside = ddx * ddx + ddy * ddy <= r * r
                if inside and run_start is None:
                    run_start = xx
                elif not inside and run_start is not None:
                    self.span(yy, run_start, xx, color, alpha)
                    run_start = None
            if run_start is not None:
                self.span(yy, run_start, x_hi + 1, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=255):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 6))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.line(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def sparkle(self, cx, cy, r, color, alpha=255):
        self.poly([(cx, cy - r), (cx + r * 0.22, cy - r * 0.22),
                   (cx + r, cy), (cx + r * 0.22, cy + r * 0.22),
                   (cx, cy + r), (cx - r * 0.22, cy + r * 0.22),
                   (cx - r, cy), (cx - r * 0.22, cy - r * 0.22)],
                  color, alpha)


# palette
CREAM = (252, 238, 214)
WALL_TOP = (250, 226, 188)
WALL_BOT = (238, 196, 152)
FLOOR = (176, 118, 78)
FLOOR_D = (150, 96, 62)
WOOD = (166, 110, 66)
WOOD_D = (128, 80, 46)
TEAL = (46, 110, 112)
TEAL_D = (30, 74, 80)
FACE = (38, 62, 70)
METAL = (244, 232, 210)
METAL_SH = (214, 196, 168)
AMBER = (255, 190, 74)
AMBER_HI = (255, 226, 150)
PINK = (244, 150, 138)
CRUST = (196, 120, 52)
CRUST_D = (156, 86, 36)
CRUST_HI = (228, 162, 84)
SCORE = (250, 226, 182)
FLOUR = (255, 252, 244)
APRON = (250, 244, 228)
APRON_SH = (226, 212, 186)
BURLAP = (198, 160, 110)
BURLAP_D = (166, 128, 82)
RED = (196, 84, 66)


def draw(c):
    rng = random.Random(20261214)

    # ---- kitchen backdrop -------------------------------------------------
    for yy in range(IH):
        t = yy / IH
        col = lerp(WALL_TOP, WALL_BOT, min(1.0, t / 0.72))
        c.span(yy, 0, IW, col)
    # floor
    c.rect(0, 736, W, H - 736, FLOOR)
    for i in range(7):
        y = 736 + i * 44
        c.rect(0, y, W, 5, FLOOR_D, 120)
    for i in range(-4, 12):
        c.line(i * 140, H, i * 140 + 90, 736, 5, FLOOR_D, 90)
    c.rect(0, 728, W, 10, WOOD_D, 160)

    # window, morning light (left)
    c.rrect(56, 84, 236, 300, 26, WOOD_D)
    c.rrect(72, 100, 204, 268, 18, (255, 236, 190))
    c.ellipse(150, 180, 86, 74, (255, 214, 130), 190)
    c.circle(150, 176, 40, (255, 228, 160))
    c.ellipse(120, 352, 110, 30, (222, 184, 134), 130)
    c.ellipse(238, 358, 90, 26, (210, 168, 118), 130)
    c.rect(166, 100, 14, 268, WOOD_D)
    c.rect(72, 226, 204, 14, WOOD_D)
    c.rrect(44, 378, 262, 20, 8, WOOD)
    # light shaft
    c.poly([(110, 390), (300, 390), (560, 760), (300, 760)],
           (255, 240, 200), 46)

    # shelf with jars (right)
    c.rrect(742, 300, 240, 18, 7, WOOD)
    c.rrect(742, 452, 240, 18, 7, WOOD)
    for jx, jh, jc in [(770, 78, (222, 170, 110)), (838, 96, (190, 120, 84)),
                       (912, 66, (232, 196, 140))]:
        c.rrect(jx, 300 - jh, 52, jh, 12, jc)
        c.rrect(jx + 6, 300 - jh - 14, 40, 16, 6, WOOD_D)
        c.rrect(jx + 8, 300 - jh + 16, 36, 26, 6, CREAM, 200)
    # hanging pans under top shelf
    for px, pr in [(796, 34), (884, 42), (956, 30)]:
        c.line(px, 318, px, 348, 7, TEAL_D)
        c.circle(px, 348 + pr, pr, (120, 124, 128))
        c.circle(px, 348 + pr, pr - 9, (150, 154, 158))
        c.ellipse(px - pr * 0.35, 348 + pr * 0.65, pr * 0.3, pr * 0.18,
                  (210, 214, 216), 170)
    # little plant on lower shelf
    c.poly([(792, 452), (806, 414), (850, 414), (864, 452)], RED)
    for a in (-0.9, -0.45, 0.0, 0.45, 0.9):
        c.line(828, 416, 828 + 44 * math.sin(a), 416 - 48 * math.cos(a),
               9, (96, 150, 92))
        c.circle(828 + 48 * math.sin(a), 414 - 52 * math.cos(a), 13,
                 (116, 170, 106))
    c.rrect(902, 404, 58, 48, 10, (222, 170, 110))
    c.rrect(908, 392, 46, 14, 6, WOOD_D)

    # small bunting tucked in the top corners only (keeps the loaf clear)
    bunt = [RED, AMBER, TEAL, PINK]
    for i in range(4):
        bx = 60 + i * 62
        c.poly([(bx - 20, 26 + i * 7), (bx + 20, 26 + i * 7),
                (bx, 66 + i * 7)], bunt[i % 4], 225)
        bx = 964 - i * 62
        c.poly([(bx - 20, 26 + i * 7), (bx + 20, 26 + i * 7),
                (bx, 66 + i * 7)], bunt[(i + 2) % 4], 225)

    # ---- flour sack, spilled (left floor) ---------------------------------
    c.ellipse(196, 922, 190, 40, (90, 58, 36), 90)          # shadow
    c.ellipse(300, 916, 150, 34, FLOUR, 235)                # spill
    c.ellipse(210, 900, 110, 30, FLOUR)
    c.ellipse(392, 928, 84, 22, FLOUR, 220)
    # tipped sack body
    c.poly([(84, 918), (96, 790), (150, 724), (252, 730), (292, 806),
            (268, 918)], BURLAP)
    c.poly([(84, 918), (96, 790), (150, 724), (176, 728), (150, 918)],
           BURLAP_D, 150)
    c.ellipse(206, 736, 62, 26, BURLAP_D)
    c.ellipse(206, 732, 50, 19, FLOUR)
    c.arc(206, 740, 60, 24, math.radians(10), math.radians(170), 9, BURLAP_D)
    c.line(150, 752, 262, 752, 7, BURLAP_D, 160)
    c.rrect(138, 796, 104, 74, 10, CREAM, 235)
    # wheat emblem on label
    c.line(190, 858, 190, 806, 6, (196, 150, 74))
    for i in range(4):
        wy = 852 - i * 12
        c.line(190, wy, 172, wy - 14, 7, (214, 170, 92))
        c.line(190, wy, 208, wy - 14, 7, (214, 170, 92))
    # flour footprints trailing to the robot
    for fx, fy, fr in [(356, 952, 17), (412, 922, 16), (362, 892, 15),
                       (428, 864, 14)]:
        c.ellipse(fx, fy, fr, fr * 0.62, FLOUR, 205)
        for t in (-0.6, 0.0, 0.6):
            c.circle(fx + fr * t, fy - fr * 0.78, 5, FLOUR, 205)

    # ---- robot shadow ------------------------------------------------------
    c.ellipse(512, 924, 196, 30, (90, 58, 36), 80)
    c.ellipse(470, 916, 104, 18, FLOUR, 130)

    # ---- arms (behind board, in front of body sides) ----------------------
    # left arm up to board, right arm up higher (board tilts)
    c.line(392, 668, 300, 470, 52, TEAL)
    c.line(300, 470, 282, 356, 46, TEAL)
    c.line(632, 668, 724, 452, 52, TEAL)
    c.line(724, 452, 742, 322, 46, TEAL)
    c.circle(300, 470, 26, TEAL_D)
    c.circle(724, 452, 26, TEAL_D)
    c.circle(398, 664, 32, TEAL_D)
    c.circle(626, 664, 32, TEAL_D)
    # flour smears on arms
    c.ellipse(316, 520, 26, 15, FLOUR, 190)
    c.ellipse(712, 500, 24, 14, FLOUR, 190)

    # ---- legs & feet --------------------------------------------------------
    c.rrect(438, 806, 52, 78, 18, TEAL_D)
    c.rrect(534, 806, 52, 78, 18, TEAL_D)
    c.rrect(416, 872, 96, 40, 18, RED)
    c.rrect(512, 872, 96, 40, 18, RED)
    c.rrect(416, 872, 96, 15, 7, (220, 120, 100))
    c.rrect(512, 872, 96, 15, 7, (220, 120, 100))
    c.ellipse(448, 886, 20, 8, FLOUR, 190)
    c.ellipse(562, 892, 16, 7, FLOUR, 175)

    # ---- body + apron -------------------------------------------------------
    c.rrect(374, 622, 276, 216, 70, METAL)
    c.ellipse(512, 838, 138, 26, METAL_SH, 160)
    # apron
    c.poly([(448, 640), (576, 640), (606, 828), (418, 828)], APRON)
    c.poly([(448, 640), (576, 640), (606, 828), (418, 828)], APRON_SH, 0)
    c.line(448, 640, 418, 828, 7, APRON_SH)
    c.line(576, 640, 606, 828, 7, APRON_SH)
    c.rrect(468, 626, 88, 30, 12, APRON)          # bib top
    c.line(452, 640, 470, 600, 12, APRON_SH)      # straps
    c.line(572, 640, 554, 600, 12, APRON_SH)
    # pocket with wooden spoon
    c.rrect(464, 744, 96, 64, 12, APRON_SH)
    c.line(548, 758, 584, 700, 13, WOOD)
    c.ellipse(590, 688, 16, 23, WOOD)
    c.ellipse(590, 688, 9, 15, WOOD_D, 160)
    c.rrect(468, 744, 88, 16, 8, APRON)
    # heart on apron
    c.circle(496, 700, 17, RED)
    c.circle(528, 700, 17, RED)
    c.poly([(480, 708), (544, 708), (512, 748)], RED)
    # flour dust all over apron
    for fx, fy, fr in [(462, 672, 26), (566, 700, 20), (448, 786, 30),
                       (584, 800, 24), (512, 820, 34), (500, 660, 16)]:
        c.ellipse(fx, fy, fr, fr * 0.6, FLOUR, 200)
    # buttons peeking beside apron
    c.circle(420, 690, 11, AMBER)
    c.circle(604, 690, 11, AMBER)

    # ---- head ---------------------------------------------------------------
    # antenna, bent from the flour battle
    c.line(512, 372, 478, 300, 13, TEAL_D)
    c.line(478, 300, 446, 282, 13, TEAL_D)
    c.circle(440, 280, 21, AMBER)
    c.circle(433, 272, 8, AMBER_HI)
    c.ellipse(440, 262, 22, 10, FLOUR, 220)       # flour on the bulb
    # ear knobs
    c.rrect(300, 492, 44, 84, 18, TEAL)
    c.rrect(680, 492, 44, 84, 18, TEAL)
    c.circle(322, 534, 15, AMBER)
    c.circle(702, 534, 15, AMBER)
    # head shell
    c.rrect(330, 368, 364, 268, 96, METAL)
    c.ellipse(512, 636, 170, 22, METAL_SH, 150)
    c.ellipse(420, 404, 110, 34, (255, 250, 238), 200)   # top sheen
    # face screen
    c.rrect(366, 410, 292, 196, 72, FACE)
    c.ellipse(452, 440, 96, 30, (120, 170, 175), 70)     # glass sheen
    # proud squinting glowing eye (left): happy arc, thick and bright
    c.arc(446, 512, 40, 34, math.radians(195), math.radians(345),
          17, AMBER)
    c.arc(446, 512, 40, 34, math.radians(215), math.radians(325),
          8, AMBER_HI)
    # hopeful round eye (right), looking up at the loaf
    c.circle(580, 496, 30, AMBER)
    c.circle(580, 496, 19, (255, 214, 120))
    c.circle(570, 484, 9, (255, 252, 240))
    c.circle(590, 506, 5, (255, 252, 240), 220)
    # raised brow over round eye, smug brow over squint
    c.arc(580, 462, 36, 20, math.radians(205), math.radians(335),
          9, AMBER_HI)
    c.line(408, 452, 486, 440, 9, AMBER_HI)
    # tiny open proud smile
    c.arc(512, 540, 34, 28, math.radians(15), math.radians(165), 11, AMBER)
    c.ellipse(512, 562, 20, 13, (120, 52, 44))
    c.ellipse(512, 568, 13, 7, PINK)
    # blush
    c.ellipse(402, 552, 26, 15, PINK, 190)
    c.ellipse(622, 552, 26, 15, PINK, 190)
    # flour war paint: face, head top, chin
    c.ellipse(398, 452, 34, 20, FLOUR, 225)
    c.ellipse(632, 470, 26, 16, FLOUR, 210)
    c.ellipse(512, 606, 44, 16, FLOUR, 200)
    c.ellipse(430, 382, 74, 24, FLOUR, 235)
    c.ellipse(560, 376, 52, 18, FLOUR, 220)
    c.circle(372, 420, 15, FLOUR, 220)
    c.circle(656, 428, 13, FLOUR, 210)
    # neck
    c.rrect(478, 626, 68, 34, 10, TEAL_D)

    # ---- board + loaf (the trophy, sliding!) --------------------------------
    # board shadow on head
    c.ellipse(512, 368, 210, 24, (120, 84, 50), 65)
    # board: long plank tilted down-left; loaf has slid toward the low end,
    # leaving the raised right end of the board bare and visible
    c.poly([(196, 372), (818, 292), (830, 330), (208, 412)], WOOD)
    c.poly([(208, 412), (830, 330), (830, 346), (208, 428)], WOOD_D)
    c.line(228, 388, 800, 310, 5, WOOD_D, 120)
    c.circle(782, 316, 9, WOOD_D, 170)
    c.circle(742, 322, 7, WOOD_D, 150)

    # loaf: domed boule, tilted, overhanging the low (left) end of the board
    rot = math.radians(-12)
    c.ellipse(458, 252, 238, 132, CRUST_D, 255, rot)          # dark crust rim
    c.ellipse(458, 240, 232, 128, CRUST, 255, rot)
    c.ellipse(452, 216, 206, 102, CRUST_HI, 255, rot)        # golden dome
    c.ellipse(430, 188, 146, 62, (240, 190, 114), 190, rot)  # sheen
    # slump: the low side sags over the board edge, blended into the loaf
    c.ellipse(286, 310, 62, 56, CRUST, 255, rot)
    c.ellipse(282, 298, 46, 40, CRUST_HI, 200, rot)
    c.ellipse(266, 350, 30, 26, CRUST, 255, rot)
    # board front lip redrawn over the loaf base so it sits IN the board
    c.poly([(196, 372), (818, 292), (830, 330), (208, 412)], WOOD, 0)
    c.poly([(330, 356), (818, 292), (830, 330), (342, 394)], WOOD)
    c.poly([(342, 394), (830, 330), (830, 346), (342, 410)], WOOD_D)
    c.line(360, 372, 800, 310, 5, WOOD_D, 120)
    # flour dusting on the dome
    c.ellipse(420, 158, 112, 30, FLOUR, 150, rot)
    c.ellipse(552, 176, 76, 24, FLOUR, 125, rot)
    # scoring: three short, separate diagonal slashes across the dome
    ca, sa = math.cos(rot), math.sin(rot)
    slash_a = rot + math.radians(38)
    ex, ey = 40 * math.cos(slash_a), 40 * math.sin(slash_a)
    for sx, sy in [(-118, -34), (-6, -58), (106, -46)]:
        cxp = 458 + sx * ca - sy * sa
        cyp = 240 + sx * sa + sy * ca
        c.line(cxp - ex, cyp - ey + 8, cxp + ex, cyp + ey + 8, 24, CRUST_D)
        c.line(cxp - ex, cyp - ey, cxp + ex, cyp + ey, 19, SCORE)
        c.line(cxp - ex * 0.7, cyp - ey * 0.7 - 4,
               cxp + ex * 0.7, cyp + ey * 0.7 - 4, 7, (255, 244, 214))
    # hands gripping the board: mitten below, fingers wrapped over the front
    for hx, hy in [(282, 410), (742, 348)]:
        c.circle(hx, hy, 30, TEAL)
        c.ellipse(hx - 8, hy - 10, 14, 9, FLOUR, 170)
        for f in (-17, 0, 17):
            c.line(hx + f, hy - 8, hx + f + 4, hy - 40, 14, TEAL)
            c.circle(hx + f + 4, hy - 42, 8, TEAL_D)
    # crumbs tumbling off the drooping edge
    for cxp, cyp, cr in [(228, 420, 11), (202, 464, 8), (244, 492, 7),
                         (196, 516, 6)]:
        c.circle(cxp, cyp, cr, CRUST_HI)
        c.circle(cxp - 2, cyp - 2, max(2, cr // 2), SCORE)
    # motion ticks above the raised end: it is SLIDING
    for mx, my in [(688, 128), (724, 168)]:
        c.line(mx, my, mx + 44, my - 12, 9, WOOD_D, 150)

    # ---- flour puffs & sparkles in the air ----------------------------------
    for px, py, pr in [(150, 560, 30), (186, 530, 22), (124, 600, 20),
                       (880, 600, 26), (846, 566, 18), (910, 646, 18),
                       (770, 150, 20), (806, 178, 14)]:
        c.circle(px, py, pr, FLOUR, 150)
    for sx, sy, sr in [(212, 140, 20), (838, 96, 24), (908, 210, 16),
                       (130, 680, 15), (884, 726, 18)]:
        c.sparkle(sx, sy, sr, AMBER, 235)
    # drifting flour specks
    for _ in range(130):
        sx = rng.uniform(40, 984)
        sy = rng.uniform(60, 900)
        c.circle(sx, sy, rng.uniform(1.6, 3.6), FLOUR, 130)

    return c


def downsample_and_vignette(c):
    out = bytearray(W * H * 3)
    buf = c.buf
    cx, cy = W / 2, H / 2
    maxd2 = cx * cx + cy * cy
    for y in range(H):
        row0 = (y * SS) * IW * 3
        row1 = (y * SS + 1) * IW * 3
        orow = y * W * 3
        dy = y - cy
        for x in range(W):
            i0 = row0 + x * SS * 3
            i1 = row1 + x * SS * 3
            dx = x - cx
            d2 = (dx * dx + dy * dy) / maxd2
            f = 1.0 - 0.30 * max(0.0, d2 - 0.28) / 0.72
            o = orow + x * 3
            for ch in range(3):
                v = (buf[i0 + ch] + buf[i0 + 3 + ch] +
                     buf[i1 + ch] + buf[i1 + 3 + ch]) // 4
                out[o + ch] = int(v * f)
    return out


def write_png(path, pixels):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw.extend(pixels[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    canvas = draw(Canvas())
    pixels = downsample_and_vignette(canvas)
    out_dir = "/output" if os.path.isdir("/output") else "."
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, pixels)
    print(f"{path} {W}x{H} {size} bytes")


if __name__ == "__main__":
    main()
