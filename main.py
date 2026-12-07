#!/usr/bin/env python3
# Sky Fighter 2 - portrait vertical shooter (sequel). Android APK / desktop.
# All graphics and sounds are procedural (no asset files).
# Save data: ANDROID_PRIVATE (Android) or next to this file (desktop).

from __future__ import annotations

import argparse
import array
import json
import math
import os
import random
import sys
import threading
import traceback

import pygame

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
LW, LH = 360, 640
FPS = 60
TITLE = "Sky Fighter 2"
VERSION = "2.2.0"

INVULN_TIME = 2.0
BOMB_COOLDOWN = 0.8
MAX_SHOT = 5
MAX_MISSILE = 3
MAX_OPTION = 2
LASER_TIME = 7.0
SHIELD_TIME = 8.0
SCROLL_SPEED = 60.0
SAVE_NAME = "skyfighter2_save.json"
DEG = math.pi / 180.0


# ---------------------------------------------------------------------------
# Paths / save data
# ---------------------------------------------------------------------------

def save_dir() -> str:
    v = os.environ.get("SF2_SAVE_DIR")
    if v:
        try:
            os.makedirs(v, exist_ok=True)
            return v
        except Exception:
            pass
    for key in ("ANDROID_PRIVATE", "ANDROID_APP_PATH"):
        v = os.environ.get(key)
        if v and os.path.isdir(v):
            return v
    try:
        from android.storage import app_storage_path  # type: ignore

        p = app_storage_path()
        if p and os.path.isdir(p):
            return p
    except Exception:
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (here, os.getcwd(), os.path.expanduser("~")):
        if d and os.access(d, os.W_OK):
            return d
    return here


DIFF_NAMES = ["EASY", "NORMAL", "HARD", "INSANE"]
# EASY ~= the old v2.0 balance. NORMAL and up are clearly harder.
DIFFS = {
    "EASY": dict(hp=1.0, bhp=1.0, bspd=1.0, frate=1.0, dens=1.0, extra=0.0, gap=1.0, drop=1.0,
                 pen=1, lose_extra=0, revenge=0.0, lives=1, mult=0.8, col=(60, 170, 80)),
    "NORMAL": dict(hp=1.35, bhp=1.45, bspd=1.18, frate=1.4, dens=1.4, extra=0.35, gap=0.84, drop=0.7,
                   pen=1, lose_extra=0, revenge=0.0, lives=0, mult=1.0, col=(50, 110, 210)),
    "HARD": dict(hp=1.6, bhp=1.8, bspd=1.28, frate=1.6, dens=1.6, extra=0.55, gap=0.76, drop=0.55,
                 pen=2, lose_extra=1, revenge=0.35, lives=0, mult=1.5, col=(230, 130, 30)),
    "INSANE": dict(hp=1.9, bhp=2.2, bspd=1.42, frate=2.0, dens=2.0, extra=0.85, gap=0.66, drop=0.4,
                   pen=9, lose_extra=2, revenge=1.0, lives=-1, mult=2.0, col=(210, 40, 50)),
}


class SaveData:
    def __init__(self):
        self.path = os.path.join(save_dir(), SAVE_NAME)
        self.d = self.defaults()
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in self.d and isinstance(v, type(self.d[k])):
                        self.d[k] = v
        except Exception:
            pass
        if "falcon" not in self.d["ships"]:
            self.d["ships"].append("falcon")
        if self.d["ship"] not in self.d["ships"]:
            self.d["ship"] = "falcon"
        if self.d["diff"] not in DIFF_NAMES:
            self.d["diff"] = "NORMAL"
        if "standard" not in self.d["skins"]:
            self.d["skins"].insert(0, "standard")
        # v2.0 records had no difficulty -> they were played on the old balance (= EASY now)
        for key in ("stars", "best"):
            dd = self.d[key]
            for k in list(dd.keys()):
                if ":" not in k:
                    try:
                        v = int(dd.pop(k))
                    except Exception:
                        continue
                    nk = "EASY:" + k
                    dd[nk] = max(int(dd.get(nk, 0)), v)
        # v2.0 capped "unlocked" at 10: open WORLD 2 for players who already beat stage 10
        if self.d["unlocked"] >= 10 and self.cleared(10):
            self.d["unlocked"] = max(self.d["unlocked"], 11)
        self.d["unlocked"] = int(clamp(self.d["unlocked"], 1, 20))

    @staticmethod
    def defaults():
        return {
            "ver": 2, "coins": 0, "earned": 0, "unlocked": 1, "stars": {}, "best": {},
            "ships": ["falcon"], "ship": "falcon", "upg": {}, "sound": True,
            "clears": 0, "all_clear": False,
            "diff": "NORMAL", "skins": ["standard"], "skin": {}, "insane_clear": False,
        }

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.d, f)
            os.replace(tmp, self.path)
        except Exception:
            pass

    @property
    def diff(self):
        return self.d["diff"]

    def stars(self, s, diff=None):
        return int(self.d["stars"].get("%s:%d" % (diff or self.diff, s), 0))

    def best(self, s, diff=None):
        return int(self.d["best"].get("%s:%d" % (diff or self.diff, s), 0))

    def max_stars(self, s):
        return max(self.stars(s, d) for d in DIFF_NAMES)

    def cleared(self, s, min_diff="EASY"):
        i0 = DIFF_NAMES.index(min_diff)
        return any(self.stars(s, d) > 0 for d in DIFF_NAMES[i0:])

    def upg(self, k):
        return int(self.d["upg"].get(k, 0))

    def total_stars(self, diff=None):
        p = (diff or self.diff) + ":"
        return sum(int(v) for k, v in self.d["stars"].items() if k.startswith(p))

    def skin_of(self, ship):
        k = self.d["skin"].get(ship, "standard")
        return k if k in self.d["skins"] else "standard"


# ---------------------------------------------------------------------------
# Math helpers
# ---------------------------------------------------------------------------

def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t):
    return a + (b - a) * t


def dist2(ax, ay, bx, by):
    dx, dy = ax - bx, ay - by
    return dx * dx + dy * dy


def aim_vec(ax, ay, bx, by, speed):
    dx, dy = bx - ax, by - ay
    L = math.hypot(dx, dy) or 1.0
    return dx / L * speed, dy / L * speed


def aim_angle(ax, ay, bx, by):
    return math.degrees(math.atan2(by - ay, bx - ax))


def seg_dist2(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 <= 0:
        return dist2(px, py, ax, ay)
    t = clamp(((px - ax) * dx + (py - ay) * dy) / L2, 0.0, 1.0)
    return dist2(px, py, ax + dx * t, ay + dy * t)


# ---------------------------------------------------------------------------
# Sound effects + procedural music
# ---------------------------------------------------------------------------
SOUND_OK = False
SOUND_ON = True
SOUNDS = {}
MIX = {"rate": 22050, "ch": 1}
MUSIC = {"bytes": {}, "snd": {}, "cur": None, "want": None, "chan": None, "thread": None}


def _pack(samples):
    a = array.array("h", samples)
    if MIX["ch"] == 2:
        b = array.array("h", [0]) * (len(a) * 2)
        b[0::2] = a
        b[1::2] = a
        a = b
    return a.tobytes()


def _tone(freq, ms, vol=0.35, decay=True, sweep=0.0, noise=0.0):
    rate = MIX["rate"]
    n = max(1, int(rate * ms / 1000.0))
    out = []
    ph = 0.0
    for i in range(n):
        env = (1.0 - i / n) if decay else 1.0
        env = env * env if decay else env
        f = freq + sweep * (i / n)
        ph += 2 * math.pi * f / rate
        v = math.sin(ph)
        if noise:
            v = v * (1.0 - noise) + (random.random() * 2 - 1) * noise
        out.append(int(max(-32767, min(32767, vol * 32767 * env * v))))
    return _pack(out)


def midi_f(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def _note(freq, n, rate, vol, wave, decay_pow=1.5):
    out = [0] * n
    if freq <= 0 or n <= 0:
        return out
    period = rate / freq
    att = max(1, int(rate * 0.003))
    for i in range(n):
        ph = (i % period) / period
        if wave == "sq":
            v = 1.0 if ph < 0.25 else -0.35
        elif wave == "sq50":
            v = 0.8 if ph < 0.5 else -0.8
        else:  # triangle
            v = 4.0 * abs(ph - 0.5) - 1.0
        env = (1.0 - i / n) ** decay_pow
        if i < att:
            env *= i / att
        out[i] = int(v * env * vol * 32767)
    return out


def _drum(kind, n, rate):
    out = [0] * n
    rng = random.Random(3 if kind == "hat" else 5)
    ph = 0.0
    for i in range(n):
        t = i / n
        if kind == "kick":
            f = 120 - 80 * t
            ph += 2 * math.pi * f / rate
            out[i] = int(math.sin(ph) * (1 - t) ** 2 * 0.55 * 32767)
        elif kind == "snare":
            out[i] = int((rng.random() * 2 - 1) * (1 - t) ** 2.5 * 0.28 * 32767)
        else:
            out[i] = int((rng.random() * 2 - 1) * (1 - t) ** 4 * 0.12 * 32767)
    return out


TRACKS = {
    # name: bpm, chords (root midi, minor?), lead pattern (indexes into chord tones, -1 rest), drums
    "menu": (104, [(57, 1), (53, 0), (48, 0), (55, 0)],
             [0, -1, 2, -1, 1, -1, 3, 2, 0, -1, 2, -1, 4, 3, 2, 1], 0),
    "stage_a": (140, [(52, 1), (48, 0), (50, 0), (47, 0)],
                [0, 2, 1, 3, 2, 1, 3, 2, 0, 2, 1, 3, 4, 3, 2, 1], 1),
    "stage_b": (150, [(50, 1), (46, 0), (48, 0), (45, 0)],
                [3, 2, 0, 2, 4, 2, 1, 2, 3, 2, 0, 2, 4, 3, 1, 0], 1),
    "boss": (166, [(48, 1), (44, 0), (46, 0), (43, 0)],
             [0, 0, 3, 0, 2, 0, 4, 3, 0, 0, 3, 0, 1, 2, 3, 4], 2),
}


def _build_track(name):
    bpm, chords, pat, drums = TRACKS[name]
    rate = MIX["rate"]
    step = int(rate * 60.0 / bpm / 4)
    bars = len(chords) * 2
    total = step * 16 * bars
    out = [0] * total
    cache = {}

    def add(pos, data):
        n = min(len(data), total - pos)
        for i in range(n):
            out[pos + i] += data[i]

    def note(m, steps, wave, vol, dp=1.5):
        key = (m, steps, wave, vol)
        d = cache.get(key)
        if d is None:
            d = _note(midi_f(m), step * steps, rate, vol, wave, dp)
            cache[key] = d
        return d

    kick = _drum("kick", step * 2, rate)
    snare = _drum("snare", step * 2, rate)
    hat = _drum("hat", step, rate)
    lead_vol = 0.10 if name == "menu" else 0.085
    for bar in range(bars):
        root, minor = chords[bar % len(chords)]
        third = 3 if minor else 4
        tones = [root + 12, root + 12 + third, root + 19, root + 24, root + 24 + third]
        base = bar * 16 * step
        variant = bar >= len(chords)
        for s in range(16):
            pos = base + s * step
            idx = pat[s]
            if variant and name != "menu" and s % 4 == 3:
                idx = (idx + 1) % 5 if idx >= 0 else idx
            if idx >= 0:
                out_m = tones[idx] + (12 if name == "menu" else 0)
                add(pos, note(out_m, 2 if name == "menu" else 1, "sq" if name != "menu" else "tri", lead_vol))
            if s % 2 == 0:
                bm = root - 12 + (12 if (drums and s % 4 == 2) else 0)
                add(pos, note(bm, 2, "tri", 0.22 if drums else 0.16, 0.6))
            if drums:
                if s % 4 == 0:
                    add(pos, kick)
                if s % 8 == 4:
                    add(pos, snare)
                if s % 2 == 1 or drums == 2:
                    add(pos, hat)
            elif s == 0:
                pad = note(root, 16, "tri", 0.06, 0.3)
                add(pos, pad)
    for i in range(total):
        v = out[i]
        out[i] = 32767 if v > 32767 else -32767 if v < -32767 else v
    return _pack(out)


def _music_worker():
    for name in ("menu", "stage_a", "boss", "stage_b"):
        try:
            MUSIC["bytes"][name] = _build_track(name)
        except Exception:
            traceback.print_exc()


def init_sound():
    global SOUND_OK
    SOUND_OK = False
    SOUNDS.clear()
    try:
        pygame.mixer.pre_init(22050, -16, 1, 1024)
        pygame.mixer.init()
        info = pygame.mixer.get_init()
        if info is None:
            return
        freq, size, ch = info
        if abs(size) != 16:
            return
        MIX["rate"] = int(freq)
        MIX["ch"] = 2 if ch >= 2 else 1
        pygame.mixer.set_num_channels(16)
        pygame.mixer.set_reserved(1)
        MUSIC["chan"] = pygame.mixer.Channel(0)

        def snd(freq, ms, vol=0.35, **kw):
            return pygame.mixer.Sound(buffer=_tone(freq, ms, vol, **kw))

        SOUNDS["shot"] = snd(880, 35, 0.10)
        SOUNDS["explode"] = snd(90, 260, 0.38, sweep=-70, noise=0.65)
        SOUNDS["explode2"] = snd(60, 600, 0.5, sweep=-40, noise=0.7)
        SOUNDS["power"] = snd(520, 180, 0.3, sweep=500)
        SOUNDS["coin"] = snd(1320, 70, 0.16, sweep=500)
        SOUNDS["bomb"] = snd(50, 600, 0.55, sweep=-30, noise=0.5)
        SOUNDS["hit"] = snd(200, 120, 0.3, sweep=-120, noise=0.3)
        SOUNDS["warn"] = snd(330, 420, 0.3, sweep=-60, decay=False)
        SOUNDS["dead"] = snd(110, 600, 0.42, sweep=-80, noise=0.4)
        SOUNDS["clear"] = snd(523, 500, 0.3, sweep=520)
        SOUNDS["missile"] = snd(300, 90, 0.10, sweep=300, noise=0.3)
        SOUNDS["laser"] = snd(1500, 60, 0.07, sweep=-600)
        SOUNDS["beam"] = snd(180, 300, 0.25, sweep=200, noise=0.2)
        SOUNDS["click"] = snd(700, 50, 0.2, sweep=200)
        SOUNDS["buy"] = snd(660, 260, 0.28, sweep=660)
        SOUNDS["deny"] = snd(160, 160, 0.25)
        SOUND_OK = True
        th = threading.Thread(target=_music_worker, daemon=True)
        MUSIC["thread"] = th
        th.start()
    except Exception:
        SOUND_OK = False


def play(name, vol=None):
    if not SOUND_OK or not SOUND_ON:
        return
    s = SOUNDS.get(name)
    if not s:
        return
    try:
        if vol is not None:
            s.set_volume(vol)
        s.play()
    except Exception:
        pass


def play_music(name):
    MUSIC["want"] = name


def music_tick():
    if not SOUND_OK:
        return
    ch = MUSIC["chan"]
    if ch is None:
        return
    want = MUSIC["want"] if SOUND_ON else None
    if want == MUSIC["cur"]:
        return
    try:
        if want is None:
            ch.stop()
            MUSIC["cur"] = None
            return
        snd = MUSIC["snd"].get(want)
        if snd is None:
            data = MUSIC["bytes"].get(want)
            if data is None:
                return  # still generating
            snd = pygame.mixer.Sound(buffer=data)
            snd.set_volume(0.55)
            MUSIC["snd"][want] = snd
        ch.stop()
        ch.play(snd, loops=-1)
        MUSIC["cur"] = want
    except Exception:
        MUSIC["cur"] = want


# ---------------------------------------------------------------------------
# Sprites (procedural, cached)
# ---------------------------------------------------------------------------
SPRITES = {}
_FONT_CACHE = {}


def get_font(size: int) -> pygame.font.Font:
    size = max(10, int(size))
    f = _FONT_CACHE.get(size)
    if f is None:
        f = pygame.font.Font(None, size)
        _FONT_CACHE[size] = f
    return f


def _surf(w, h, color=None):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    if color:
        s.fill(color)
    return s


def P(s, col, pts):
    pygame.draw.polygon(s, col, pts)


def C(s, col, c, r, w=0):
    pygame.draw.circle(s, col, (int(c[0]), int(c[1])), int(r), w)


def E(s, col, rect, w=0):
    pygame.draw.ellipse(s, col, rect, w)


def mirror(pts, cx):
    return [(2 * cx - x, y) for x, y in pts]


# --- player ships ----------------------------------------------------------

def make_falcon():
    s = _surf(36, 42)
    cx, cy = 18, 22
    P(s, (30, 70, 140), [(cx, cy + 6), (2, cy + 14), (cx, cy - 2)])
    P(s, (30, 70, 140), [(cx, cy + 6), (34, cy + 14), (cx, cy - 2)])
    P(s, (200, 220, 240), [(cx, cy - 2), (1, cy + 10), (8, cy + 12), (cx, cy + 6)])
    P(s, (200, 220, 240), [(cx, cy - 2), (35, cy + 10), (28, cy + 12), (cx, cy + 6)])
    P(s, (40, 90, 190), [(1, cy + 10), (0, cy + 8), (8, cy + 12)])
    P(s, (40, 90, 190), [(35, cy + 10), (36, cy + 8), (28, cy + 12)])
    P(s, (180, 200, 220), [(cx, cy + 10), (cx - 7, cy + 18), (cx, cy + 15), (cx + 7, cy + 18)])
    P(s, (240, 248, 255), [(cx, 2), (cx - 5, cy + 8), (cx, cy + 16), (cx + 5, cy + 8)])
    P(s, (160, 190, 220), [(cx, 2), (cx + 5, cy + 8), (cx, cy + 16)])
    E(s, (80, 200, 255), (cx - 4, cy - 8, 8, 12))
    E(s, (200, 245, 255), (cx - 3, cy - 7, 5, 6))
    pygame.draw.rect(s, (40, 40, 50), (cx - 3, cy + 15, 6, 4))
    return s


def make_viper():
    s = _surf(34, 44)
    cx = 17
    body = [(cx, 1), (cx - 4, 18), (1, 34), (cx - 3, 35), (cx, 41)]
    P(s, (150, 20, 30), body + mirror(body[::-1], cx))
    left = [(cx, 4), (cx - 3, 19), (5, 32), (cx, 30)]
    P(s, (235, 70, 70), left)
    P(s, (190, 40, 45), mirror(left, cx))
    fin = [(cx - 2, 24), (cx - 10, 41), (cx - 4, 38)]
    P(s, (250, 240, 240), fin)
    P(s, (250, 240, 240), mirror(fin, cx))
    pygame.draw.line(s, (255, 255, 255), (4, 33), (cx - 4, 22), 1)
    pygame.draw.line(s, (255, 255, 255), (30, 33), (cx + 4, 22), 1)
    E(s, (255, 210, 80), (cx - 3, 11, 6, 11))
    E(s, (255, 255, 220), (cx - 2, 12, 3, 4))
    return s


def make_titan():
    s = _surf(46, 44)
    cx = 23
    wing = [(cx, 12), (1, 26), (2, 34), (cx, 30)]
    P(s, (60, 110, 50), wing)
    P(s, (45, 90, 40), mirror(wing, cx))
    P(s, (120, 170, 90), [(1, 26), (cx - 6, 20), (cx - 6, 24), (2, 31)])
    P(s, (100, 150, 80), mirror([(1, 26), (cx - 6, 20), (cx - 6, 24), (2, 31)], cx))
    for ex in (cx - 9, cx + 9):
        pygame.draw.rect(s, (70, 80, 70), (ex - 4, 18, 8, 22), border_radius=3)
        pygame.draw.rect(s, (40, 40, 45), (ex - 3, 38, 6, 4))
    P(s, (150, 190, 120), [(cx, 2), (cx - 6, 14), (cx - 6, 36), (cx + 6, 36), (cx + 6, 14)])
    P(s, (110, 150, 90), [(cx, 2), (cx + 6, 14), (cx + 6, 36), (cx, 36)])
    E(s, (255, 200, 80), (cx - 4, 10, 8, 12))
    E(s, (255, 250, 210), (cx - 2, 11, 3, 5))
    pygame.draw.rect(s, (230, 200, 60), (3, 30, 6, 3))
    pygame.draw.rect(s, (230, 200, 60), (37, 30, 6, 3))
    return s


def make_phantom():
    s = _surf(44, 34)
    cx = 22
    half = [(cx, 2), (1, 24), (6, 28), (12, 25), (17, 30), (cx, 26)]
    P(s, (70, 40, 120), half)
    P(s, (50, 25, 95), mirror(half, cx))
    P(s, (130, 90, 200), [(cx, 4), (cx - 8, 16), (cx, 20)])
    P(s, (100, 60, 170), [(cx, 4), (cx + 8, 16), (cx, 20)])
    pygame.draw.line(s, (220, 150, 255), (2, 24), (cx, 3), 1)
    pygame.draw.line(s, (220, 150, 255), (42, 24), (cx, 3), 1)
    E(s, (255, 120, 230), (cx - 3, 9, 6, 9))
    E(s, (255, 230, 255), (cx - 2, 10, 3, 4))
    return s


def make_thrust(col=(255, 220, 80)):
    s = _surf(14, 16)
    P(s, col + (220,), [(7, 0), (2, 14), (12, 14)])
    P(s, (255, 255, 220, 240), [(7, 2), (5, 12), (9, 12)])
    return s


def make_option():
    s = _surf(16, 16)
    C(s, (40, 120, 200), (8, 8), 7)
    C(s, (120, 220, 255), (8, 8), 5)
    C(s, (240, 255, 255), (7, 6), 2)
    C(s, (255, 255, 255), (8, 8), 7, 1)
    return s


# --- enemies ---------------------------------------------------------------

def make_scout():
    s = _surf(28, 28)
    cx = 14
    P(s, (180, 40, 40), [(cx, 26), (cx - 5, 10), (cx, 2), (cx + 5, 10)])
    P(s, (140, 20, 20), [(cx, 26), (cx + 5, 10), (cx, 2)])
    P(s, (220, 70, 70), [(cx, 14), (2, 8), (cx, 10)])
    P(s, (220, 70, 70), [(cx, 14), (26, 8), (cx, 10)])
    C(s, (255, 200, 80), (cx, 16), 2)
    return s


def make_zigzag():
    s = _surf(30, 26)
    cx = 15
    P(s, (160, 60, 200), [(cx, 24), (cx - 6, 10), (cx, 1), (cx + 6, 10)])
    P(s, (90, 30, 140), [(1, 6), (cx, 12), (7, 16)])
    P(s, (90, 30, 140), [(29, 6), (cx, 12), (23, 16)])
    P(s, (220, 160, 255), [(cx - 3, 8), (cx, 2), (cx + 3, 8)])
    return s


def make_fighter():
    s = _surf(32, 32)
    cx = 16
    P(s, (230, 140, 30), [(cx, 30), (cx - 6, 12), (cx, 2), (cx + 6, 12)])
    P(s, (200, 90, 20), [(cx, 30), (cx + 6, 12), (cx, 2)])
    P(s, (255, 190, 80), [(1, 10), (cx, 16), (8, 18), (4, 8)])
    P(s, (255, 190, 80), [(31, 10), (cx, 16), (24, 18), (28, 8)])
    C(s, (40, 20, 10), (cx, 18), 3)
    C(s, (255, 80, 40), (cx, 18), 2)
    return s


def make_bomber():
    s = _surf(44, 32)
    cx = 22
    E(s, (50, 110, 60), (4, 8, 36, 16))
    E(s, (70, 150, 80), (8, 6, 28, 14))
    pygame.draw.rect(s, (40, 80, 50), (2, 12, 8, 8), border_radius=2)
    pygame.draw.rect(s, (40, 80, 50), (34, 12, 8, 8), border_radius=2)
    P(s, (180, 220, 160), [(cx, 4), (cx - 6, 14), (cx + 6, 14)])
    C(s, (20, 40, 20), (12, 16), 3)
    C(s, (20, 40, 20), (32, 16), 3)
    return s


def make_diver():
    s = _surf(26, 30)
    cx = 13
    P(s, (40, 180, 200), [(cx, 2), (cx - 7, 22), (cx, 28), (cx + 7, 22)])
    P(s, (20, 90, 120), [(cx, 2), (cx + 7, 22), (cx, 28)])
    P(s, (180, 240, 255), [(1, 14), (cx, 10), (cx, 16)])
    P(s, (180, 240, 255), [(25, 14), (cx, 10), (cx, 16)])
    return s


def make_heli():
    s = _surf(34, 40)
    cx = 17
    pygame.draw.rect(s, (70, 90, 60), (cx - 2, 2, 4, 16))
    pygame.draw.rect(s, (90, 110, 70), (cx - 7, 4, 14, 3))
    E(s, (90, 120, 70), (cx - 9, 14, 18, 24))
    E(s, (120, 160, 90), (cx - 6, 16, 12, 16))
    E(s, (150, 220, 255), (cx - 5, 28, 10, 8))
    pygame.draw.rect(s, (50, 60, 45), (cx - 14, 22, 6, 10), border_radius=2)
    pygame.draw.rect(s, (50, 60, 45), (cx + 8, 22, 6, 10), border_radius=2)
    return s


def make_turret_base():
    s = _surf(30, 30)
    pygame.draw.rect(s, (80, 80, 90), (2, 2, 26, 26), border_radius=5)
    pygame.draw.rect(s, (110, 110, 120), (4, 4, 22, 22), border_radius=4)
    C(s, (60, 60, 70), (15, 15), 9)
    C(s, (150, 60, 50), (15, 15), 6)
    for p in ((5, 5), (25, 5), (5, 25), (25, 25)):
        C(s, (60, 60, 60), p, 2)
    return s


def make_mine():
    s = _surf(26, 26)
    c = (13, 13)
    for i in range(8):
        a = i * math.pi / 4
        pygame.draw.line(s, (90, 90, 100), c, (13 + math.cos(a) * 12, 13 + math.sin(a) * 12), 3)
    C(s, (70, 70, 80), c, 8)
    C(s, (110, 110, 120), (11, 11), 4)
    C(s, (255, 60, 50), c, 3)
    return s


def make_sniper():
    s = _surf(26, 40)
    cx = 13
    P(s, (50, 55, 70), [(cx, 39), (cx - 4, 14), (cx, 1), (cx + 4, 14)])
    P(s, (35, 38, 50), [(cx, 39), (cx + 4, 14), (cx, 1)])
    P(s, (80, 85, 105), [(1, 12), (cx, 18), (cx, 12)])
    P(s, (80, 85, 105), [(25, 12), (cx, 18), (cx, 12)])
    C(s, (255, 40, 40), (cx, 30), 3)
    return s


def make_carrier():
    s = _surf(64, 70)
    cx = 32
    P(s, (90, 100, 115), [(cx, 68), (6, 46), (8, 8), (cx, 2), (56, 8), (58, 46)])
    P(s, (70, 78, 92), [(cx, 68), (58, 46), (56, 8), (cx, 2)])
    pygame.draw.rect(s, (40, 45, 55), (cx - 8, 12, 16, 40))
    for y in range(16, 50, 8):
        pygame.draw.line(s, (220, 200, 60), (cx - 6, y), (cx + 6, y), 1)
    pygame.draw.rect(s, (130, 140, 155), (2, 24, 10, 18), border_radius=3)
    pygame.draw.rect(s, (130, 140, 155), (52, 24, 10, 18), border_radius=3)
    C(s, (255, 90, 60), (cx, 58), 4)
    return s


def make_saucer():
    s = _surf(32, 24)
    E(s, (120, 130, 150), (1, 8, 30, 12))
    E(s, (170, 180, 200), (4, 9, 24, 7))
    E(s, (120, 255, 160), (10, 2, 12, 10))
    E(s, (220, 255, 230), (12, 3, 5, 4))
    for x in (6, 12, 20, 26):
        C(s, (255, 230, 80), (x, 15), 1)
    return s


def make_rock(r, seed):
    rng = random.Random(seed)
    d = r * 2 + 4
    s = _surf(d, d)
    c = d / 2
    pts = []
    for i in range(10):
        a = i * math.pi * 2 / 10
        rr = r * rng.uniform(0.72, 1.0)
        pts.append((c + math.cos(a) * rr, c + math.sin(a) * rr))
    P(s, (110, 95, 85), pts)
    P(s, (140, 125, 110), [(x - 2, y - 2) for x, y in pts[5:]] + [(c, c)])
    for _ in range(3):
        C(s, (85, 72, 65), (c + rng.uniform(-r / 2, r / 2), c + rng.uniform(-r / 2, r / 2)), max(2, r // 5))
    return s


def make_gunship():
    s = _surf(84, 64)
    cx = 42
    P(s, (60, 65, 80), [(cx, 62), (4, 30), (10, 14), (cx, 4), (74, 14), (80, 30)])
    P(s, (45, 48, 60), [(cx, 62), (80, 30), (74, 14), (cx, 4)])
    pygame.draw.rect(s, (90, 95, 110), (8, 24, 16, 20), border_radius=3)
    pygame.draw.rect(s, (90, 95, 110), (60, 24, 16, 20), border_radius=3)
    pygame.draw.rect(s, (30, 30, 35), (13, 40, 6, 8))
    pygame.draw.rect(s, (30, 30, 35), (65, 40, 6, 8))
    E(s, (255, 170, 60), (cx - 8, 22, 16, 18))
    E(s, (255, 240, 200), (cx - 4, 25, 6, 6))
    pygame.draw.line(s, (200, 60, 50), (cx - 30, 16), (cx + 30, 16), 2)
    return s


def make_phoenix():
    s = _surf(38, 30)
    cx = 19
    wing = [(cx, 10), (1, 2), (6, 14), (2, 20), (cx - 4, 18)]
    P(s, (230, 90, 20), wing)
    P(s, (230, 90, 20), mirror(wing, cx))
    P(s, (255, 190, 50), [(cx, 12), (8, 8), (cx - 4, 16)])
    P(s, (255, 190, 50), mirror([(cx, 12), (8, 8), (cx - 4, 16)], cx))
    P(s, (255, 230, 120), [(cx, 29), (cx - 4, 12), (cx, 4), (cx + 4, 12)])
    C(s, (255, 255, 255), (cx, 22), 2)
    return s


def make_icer():
    s = _surf(30, 30)
    c = 15
    P(s, (120, 200, 240), [(c, 1), (c + 6, c), (c, 29), (c - 6, c)])
    P(s, (180, 230, 255), [(1, c), (c, c - 5), (29, c), (c, c + 5)])
    P(s, (230, 250, 255), [(c, 5), (c + 3, c), (c, 25), (c - 3, c)])
    C(s, (40, 120, 220), (c, c), 3)
    return s


# --- bosses ----------------------------------------------------------------

def make_boss(i):
    if i == 1:  # CRIMSON HAWK
        w, h = 110, 76
        s = _surf(w, h)
        cx = w // 2
        P(s, (160, 30, 30), [(cx, h - 4), (8, 34), (cx, 4), (w - 8, 34)])
        P(s, (110, 15, 15), [(cx, h - 4), (w - 8, 34), (cx, 4)])
        wing = [(2, 22), (cx, 38), (22, 50), (6, 34)]
        P(s, (210, 60, 60), wing)
        P(s, (190, 50, 50), mirror(wing, cx))
        pygame.draw.rect(s, (40, 40, 50), (cx - 26, 30, 12, 12), border_radius=2)
        pygame.draw.rect(s, (40, 40, 50), (cx + 14, 30, 12, 12), border_radius=2)
        E(s, (80, 220, 255), (cx - 8, 16, 16, 20))
        E(s, (220, 250, 255), (cx - 5, 18, 6, 6))
        C(s, (255, 220, 80), (cx - 20, 36), 3)
        C(s, (255, 220, 80), (cx + 20, 36), 3)
        pygame.draw.line(s, (255, 200, 120), (6, 30), (cx - 10, 42), 2)
        pygame.draw.line(s, (255, 200, 120), (w - 6, 30), (cx + 10, 42), 2)
        return s
    if i == 2:  # SAND SCORPION
        w, h = 124, 96
        s = _surf(w, h)
        cx = w // 2
        for side in (-1, 1):
            for k in range(3):
                x0 = cx + side * 22
                pygame.draw.line(s, (120, 80, 40), (x0, 30 + k * 12), (cx + side * 52, 24 + k * 16), 4)
            claw = [(cx + side * 30, 60), (cx + side * 56, 70), (cx + side * 50, 92), (cx + side * 40, 76), (cx + side * 34, 88)]
            P(s, (190, 130, 60), claw)
        E(s, (200, 150, 80), (cx - 26, 14, 52, 66))
        E(s, (230, 185, 110), (cx - 18, 20, 36, 50))
        for k in range(4):
            pygame.draw.circle(s, (170, 110, 50), (cx, 10 - k * 0 + k * 2), max(2, 9 - k * 2))
        pygame.draw.arc(s, (150, 95, 40), (cx - 30, -24, 60, 50), math.pi * 0.0, math.pi, 6)
        C(s, (255, 60, 40), (cx - 8, 64), 4)
        C(s, (255, 60, 40), (cx + 8, 64), 4)
        C(s, (255, 230, 120), (cx, 44), 7)
        return s
    if i == 3:  # SKY WHALE
        w, h = 176, 92
        s = _surf(w, h)
        cx = w // 2
        E(s, (90, 110, 140), (14, 8, 148, 76))
        E(s, (120, 145, 180), (24, 12, 128, 56))
        E(s, (160, 185, 215), (40, 16, 70, 22))
        P(s, (70, 90, 120), [(4, 20), (26, 36), (26, 56), (4, 72)])
        P(s, (70, 90, 120), [(w - 4, 20), (w - 26, 36), (w - 26, 56), (w - 4, 72)])
        pygame.draw.rect(s, (60, 60, 75), (cx - 26, 54, 52, 22), border_radius=6)
        for x in range(cx - 20, cx + 21, 10):
            C(s, (255, 220, 120), (x, 65), 3)
        C(s, (255, 90, 60), (cx, 84), 5)
        pygame.draw.line(s, (60, 75, 100), (20, 46), (w - 20, 46), 2)
        return s
    if i == 4:  # THUNDERBIRD
        w, h = 150, 84
        s = _surf(w, h)
        cx = w // 2
        wing = [(cx, 30), (2, 8), (14, 30), (4, 44), (26, 46), (16, 62), (cx - 10, 52)]
        P(s, (30, 40, 90), wing)
        P(s, (25, 32, 75), mirror(wing, cx))
        bolt = [(20, 14), (40, 30), (32, 32), (52, 44), (36, 36), (44, 34)]
        pygame.draw.lines(s, (255, 230, 60), False, bolt, 3)
        pygame.draw.lines(s, (255, 230, 60), False, mirror(bolt, cx), 3)
        P(s, (60, 80, 160), [(cx, h - 2), (cx - 14, 30), (cx, 4), (cx + 14, 30)])
        P(s, (45, 60, 130), [(cx, h - 2), (cx + 14, 30), (cx, 4)])
        E(s, (255, 240, 120), (cx - 6, 34, 12, 16))
        C(s, (255, 255, 255), (cx, 40), 3)
        return s
    if i == 5:  # LEVIATHAN battleship (bow down)
        w, h = 200, 92
        s = _surf(w, h)
        cx = w // 2
        hull = [(10, 18), (w - 10, 18), (w - 2, 44), (w - 30, 80), (cx, 90), (30, 80), (2, 44)]
        P(s, (80, 88, 100), hull)
        P(s, (105, 115, 128), [(18, 22), (w - 18, 22), (w - 10, 44), (w - 34, 74), (cx, 82), (34, 74), (10, 44)])
        pygame.draw.rect(s, (60, 65, 75), (cx - 20, 26, 40, 34), border_radius=4)
        pygame.draw.rect(s, (140, 150, 165), (cx - 14, 30, 28, 10))
        for ox in (-60, -30, 30, 60):
            C(s, (50, 55, 65), (cx + ox, 44), 10)
            C(s, (130, 140, 150), (cx + ox, 44), 6)
            pygame.draw.line(s, (30, 30, 35), (cx + ox, 44), (cx + ox, 58), 3)
        C(s, (255, 80, 60), (cx, 70), 6)
        pygame.draw.line(s, (220, 200, 60), (14, 20), (w - 14, 20), 2)
        return s
    if i == 6:  # MAGMA DRAKE
        w, h = 156, 104
        s = _surf(w, h)
        cx = w // 2
        wing = [(cx - 10, 30), (2, 6), (12, 34), (4, 52), (24, 50), (20, 70), (cx - 14, 56)]
        P(s, (110, 20, 15), wing)
        P(s, (95, 15, 12), mirror(wing, cx))
        for k in range(3):
            pygame.draw.line(s, (255, 120, 30), (cx - 12, 34), (8 + k * 8, 14 + k * 18), 2)
            pygame.draw.line(s, (255, 120, 30), (cx + 12, 34), (w - 8 - k * 8, 14 + k * 18), 2)
        E(s, (150, 35, 20), (cx - 20, 14, 40, 70))
        E(s, (60, 15, 10), (cx - 12, 22, 24, 50))
        pygame.draw.line(s, (255, 150, 40), (cx, 24), (cx, 70), 3)
        P(s, (150, 35, 20), [(cx - 14, 76), (cx, h - 2), (cx + 14, 76)])
        C(s, (255, 220, 60), (cx - 7, 84), 3)
        C(s, (255, 220, 60), (cx + 7, 84), 3)
        P(s, (220, 200, 180), [(cx - 18, 18), (cx - 26, 2), (cx - 12, 14)])
        P(s, (220, 200, 180), [(cx + 18, 18), (cx + 26, 2), (cx + 12, 14)])
        return s
    if i == 7:  # FROST FORTRESS
        w, h = 156, 104
        s = _surf(w, h)
        cx, cy = w // 2, h // 2
        hexp = [(cx + math.cos(a * math.pi / 3) * 62, cy + math.sin(a * math.pi / 3) * 46) for a in range(6)]
        P(s, (90, 150, 200), hexp)
        hexi = [(cx + math.cos(a * math.pi / 3) * 46, cy + math.sin(a * math.pi / 3) * 34) for a in range(6)]
        P(s, (150, 200, 235), hexi)
        for a in range(6):
            ang = a * math.pi / 3 + math.pi / 6
            x, y = cx + math.cos(ang) * 58, cy + math.sin(ang) * 48
            P(s, (220, 245, 255), [(x, y - 12), (x + 6, y), (x, y + 12), (x - 6, y)])
        C(s, (40, 110, 200), (cx, cy), 14)
        C(s, (200, 240, 255), (cx, cy), 8)
        C(s, (255, 255, 255), (cx - 3, cy - 3), 3)
        return s
    if i == 8:  # STAR MANTIS
        w, h = 150, 104
        s = _surf(w, h)
        cx = w // 2
        for side in (-1, 1):
            arm = [(cx + side * 14, 40), (cx + side * 56, 20), (cx + side * 70, 50), (cx + side * 62, 90), (cx + side * 54, 56), (cx + side * 20, 54)]
            P(s, (60, 140, 80), arm)
            pygame.draw.lines(s, (180, 255, 160), False, [(cx + side * 56, 22), (cx + side * 68, 50), (cx + side * 61, 86)], 2)
        E(s, (90, 50, 130), (cx - 22, 10, 44, 80))
        E(s, (140, 90, 190), (cx - 14, 18, 28, 50))
        P(s, (90, 50, 130), [(cx - 10, 86), (cx, h - 2), (cx + 10, 86)])
        E(s, (255, 80, 200), (cx - 16, 22, 12, 10))
        E(s, (255, 80, 200), (cx + 4, 22, 12, 10))
        C(s, (200, 255, 220), (cx, 56), 6)
        return s
    if i == 9:  # VOID CORE
        w, h = 128, 128
        s = _surf(w, h)
        c = (64, 64)
        C(s, (40, 20, 60), c, 54)
        C(s, (70, 30, 100), c, 46)
        pygame.draw.circle(s, (160, 90, 220), c, 54, 3)
        for k in range(8):
            a = k * math.pi / 4
            pygame.draw.line(s, (120, 60, 170), (64 + math.cos(a) * 30, 64 + math.sin(a) * 30), (64 + math.cos(a) * 52, 64 + math.sin(a) * 52), 3)
        C(s, (20, 5, 30), c, 26)
        C(s, (255, 60, 180), c, 16)
        C(s, (255, 200, 240), c, 7)
        return s
    # 10: EMPEROR DREADNOUGHT
    w, h = 236, 124
    s = _surf(w, h)
    cx = w // 2
    hull = [(6, 30), (40, 8), (w - 40, 8), (w - 6, 30), (w - 20, 80), (cx + 40, 100), (cx, 122), (cx - 40, 100), (20, 80)]
    P(s, (45, 45, 60), hull)
    P(s, (70, 70, 90), [(16, 32), (46, 14), (w - 46, 14), (w - 16, 32), (w - 28, 76), (cx + 36, 94), (cx, 112), (cx - 36, 94), (28, 76)])
    pygame.draw.lines(s, (220, 180, 60), True, hull, 2)
    for ox in (-88, -50, 50, 88):
        C(s, (35, 35, 45), (cx + ox, 52), 13)
        C(s, (140, 130, 150), (cx + ox, 52), 8)
        pygame.draw.line(s, (25, 25, 30), (cx + ox, 52), (cx + ox, 70), 4)
    pygame.draw.rect(s, (30, 30, 40), (cx - 24, 24, 48, 60), border_radius=8)
    C(s, (120, 10, 20), (cx, 60), 20)
    C(s, (255, 50, 60), (cx, 60), 12)
    C(s, (255, 200, 200), (cx - 3, 56), 4)
    for x in range(30, w - 29, 22):
        C(s, (255, 220, 120), (x, 20), 2)
    return s


# --- bullets / items -------------------------------------------------------

def make_bullet(color, r, core=None):
    d = r * 2 + 2
    s = _surf(d, d)
    C(s, color, (r + 1, r + 1), r)
    C(s, core or (255, 255, 255), (r + 1, r + 1), max(1, r // 2))
    return s


def make_needle(color):
    s = _surf(8, 18)
    E(s, color, (1, 0, 6, 18))
    E(s, (255, 255, 255), (3, 3, 2, 12))
    return s


def make_shard():
    s = _surf(12, 16)
    P(s, (140, 210, 255), [(6, 0), (11, 8), (6, 16), (1, 8)])
    P(s, (240, 255, 255), [(6, 3), (8, 8), (6, 13), (4, 8)])
    return s


def make_saw():
    s = _surf(26, 26)
    for k in range(10):
        a = k * math.pi / 5
        P(s, (200, 200, 210), [(13 + math.cos(a) * 12, 13 + math.sin(a) * 12), (13 + math.cos(a + 0.5) * 8, 13 + math.sin(a + 0.5) * 8), (13 + math.cos(a - 0.3) * 8, 13 + math.sin(a - 0.3) * 8)])
    C(s, (160, 160, 175), (13, 13), 9)
    C(s, (255, 60, 40), (13, 13), 4)
    return s


def make_missile(col):
    s = _surf(8, 18)
    pygame.draw.rect(s, col, (2, 3, 4, 12), border_radius=2)
    P(s, (255, 255, 255), [(4, 0), (1, 5), (7, 5)])
    P(s, (255, 200, 60), [(4, 18), (2, 14), (6, 14)])
    return s


ITEM_COLORS = {
    "P": ((40, 80, 255), "P"), "M": ((240, 130, 30), "M"), "L": ((240, 200, 40), "L"),
    "S": ((40, 200, 90), "S"), "B": ((220, 60, 40), "B"), "O": ((40, 200, 220), "O"),
    "1": ((255, 90, 170), "1UP"),
}


def make_item(kind):
    s = _surf(24, 24)
    col, letter = ITEM_COLORS[kind]
    C(s, col, (12, 12), 11)
    C(s, tuple(min(255, c + 70) for c in col), (12, 9), 6)
    C(s, col, (12, 12), 8)
    C(s, (255, 255, 255), (12, 12), 11, 2)
    img = get_font(13 if len(letter) > 1 else 18).render(letter, True, (255, 255, 255))
    s.blit(img, (12 - img.get_width() // 2, 12 - img.get_height() // 2 + 1))
    return s


def make_coin(r):
    s = _surf(r * 2 + 2, r * 2 + 2)
    C(s, (200, 140, 20), (r + 1, r + 1), r)
    C(s, (255, 215, 60), (r + 1, r + 1), r - 1)
    C(s, (255, 245, 170), (r, r), max(1, r // 2))
    pygame.draw.circle(s, (170, 110, 10), (r + 1, r + 1), r, 1)
    return s


# --- v2.1 enemies ----------------------------------------------------------

def make_tank():
    s = _surf(32, 34)
    pygame.draw.rect(s, (60, 55, 40), (2, 2, 7, 30), border_radius=2)
    pygame.draw.rect(s, (60, 55, 40), (23, 2, 7, 30), border_radius=2)
    for y in range(4, 32, 5):
        pygame.draw.line(s, (35, 32, 25), (2, y), (8, y), 1)
        pygame.draw.line(s, (35, 32, 25), (23, y), (29, y), 1)
    pygame.draw.rect(s, (150, 130, 80), (7, 5, 18, 24), border_radius=3)
    pygame.draw.rect(s, (180, 160, 100), (9, 7, 14, 10), border_radius=2)
    return s


def make_drone():
    s = _surf(18, 18)
    P(s, (200, 60, 60), [(9, 17), (1, 4), (9, 8), (17, 4)])
    P(s, (255, 120, 90), [(9, 14), (5, 6), (9, 8), (13, 6)])
    C(s, (255, 240, 120), (9, 9), 2)
    return s


def make_laserbot():
    s = _surf(34, 34)
    C(s, (70, 70, 90), (17, 15), 14)
    C(s, (110, 110, 140), (17, 13), 10)
    pygame.draw.rect(s, (50, 50, 60), (13, 22, 8, 11), border_radius=2)
    C(s, (255, 60, 200), (17, 30), 4)
    pygame.draw.line(s, (160, 160, 190), (3, 15), (31, 15), 2)
    return s


def make_spinner():
    s = _surf(32, 32)
    for i in range(4):
        a = i * math.pi / 2 + math.pi / 4
        P(s, (200, 170, 40), [(16, 16), (16 + math.cos(a) * 15 - math.sin(a) * 4, 16 + math.sin(a) * 15 + math.cos(a) * 4), (16 + math.cos(a) * 15, 16 + math.sin(a) * 15)])
    C(s, (90, 80, 30), (16, 16), 8)
    C(s, (255, 230, 90), (16, 16), 4)
    return s


def make_wisp():
    s = _surf(28, 30)
    for r, a in ((13, 60), (10, 120), (7, 220)):
        C(s, (120, 255, 200, a), (14, 13), r)
    P(s, (120, 255, 200, 140), [(6, 18), (14, 29), (22, 18)])
    C(s, (255, 255, 255), (11, 12), 2)
    C(s, (255, 255, 255), (17, 12), 2)
    return s


def make_jelly():
    s = _surf(30, 36)
    E(s, (200, 90, 220, 200), (2, 2, 26, 18))
    E(s, (255, 170, 255, 220), (7, 4, 12, 7))
    for k in range(5):
        x = 5 + k * 5
        pygame.draw.lines(s, (220, 120, 240, 200), False, [(x, 16), (x - 2, 24), (x + 1, 30), (x - 1, 35)], 2)
    return s


def make_boss2x(i):
    if i == 11:  # DUNE WORM
        w, h = 130, 116
        s = _surf(w, h)
        cx = w // 2
        for k in range(5, 0, -1):
            r = 18 + k * 2
            C(s, (150 - k * 8, 110 - k * 6, 60), (cx + math.sin(k) * 18, 12 + (5 - k) * 12), r)
            pygame.draw.circle(s, (100, 70, 40), (int(cx + math.sin(k) * 18), int(12 + (5 - k) * 12)), r, 2)
        C(s, (170, 130, 75), (cx, 76), 38)
        C(s, (60, 20, 15), (cx, 80), 26)
        for k in range(12):
            a = k * math.pi / 6
            x, y = cx + math.cos(a) * 24, 80 + math.sin(a) * 24
            P(s, (240, 230, 200), [(x, y), (cx + math.cos(a + 0.15) * 15, 80 + math.sin(a + 0.15) * 15), (cx + math.cos(a - 0.15) * 15, 80 + math.sin(a - 0.15) * 15)])
        C(s, (255, 120, 40), (cx, 80), 8)
        return s
    if i == 12:  # NEON SENTINEL
        w, h = 156, 104
        s = _surf(w, h)
        cx = w // 2
        body = [(cx, 100), (20, 60), (6, 20), (40, 4), (w - 40, 4), (w - 6, 20), (w - 20, 60)]
        P(s, (25, 20, 45), body)
        pygame.draw.lines(s, (0, 255, 255), True, body, 3)
        pygame.draw.lines(s, (255, 40, 200), True, [(cx, 86), (34, 56), (24, 24), (w - 24, 24), (w - 34, 56)], 2)
        for ox in (-30, 30):
            C(s, (255, 255, 160), (cx + ox, 40), 10)
            C(s, (255, 255, 255), (cx + ox, 40), 5)
        C(s, (255, 40, 200), (cx, 66), 8)
        return s
    if i == 13:  # JUNGLE HYDRA
        w, h = 176, 116
        s = _surf(w, h)
        cx = w // 2
        E(s, (40, 100, 40), (cx - 50, 4, 100, 56))
        for ox in (-56, 0, 56):
            pygame.draw.line(s, (50, 120, 45), (cx + ox * 0.4, 40), (cx + ox, 84), 16)
            E(s, (60, 140, 50), (cx + ox - 18, 76, 36, 32))
            P(s, (230, 220, 180), [(cx + ox - 10, 104), (cx + ox - 6, 114), (cx + ox - 2, 104)])
            P(s, (230, 220, 180), [(cx + ox + 2, 104), (cx + ox + 6, 114), (cx + ox + 10, 104)])
            C(s, (255, 220, 40), (cx + ox - 8, 86), 4)
            C(s, (255, 220, 40), (cx + ox + 8, 86), 4)
        for k in range(6):
            C(s, (90, 170, 70), (cx - 35 + k * 14, 20), 5)
        return s
    if i == 14:  # ABYSS KRAKEN
        w, h = 156, 134
        s = _surf(w, h)
        cx = w // 2
        for k in range(8):
            x0 = cx - 42 + k * 12
            pts = [(x0, 50)]
            for j in range(1, 7):
                pts.append((x0 + math.sin(j * 0.9 + k) * 10 + (k - 3.5) * j * 3, 50 + j * 13))
            pygame.draw.lines(s, (150, 40, 90), False, pts, 7)
            pygame.draw.lines(s, (220, 100, 150), False, pts, 2)
        E(s, (130, 30, 90), (cx - 44, 2, 88, 64))
        E(s, (180, 60, 130), (cx - 32, 8, 50, 28))
        for ox in (-16, 16):
            C(s, (255, 230, 60), (cx + ox, 44), 9)
            pygame.draw.rect(s, (20, 0, 10), (cx + ox - 2, 37, 4, 14))
        return s
    if i == 15:  # AURORA SERAPH
        w, h = 176, 106
        s = _surf(w, h)
        cx = w // 2
        cols = [(80, 255, 170), (90, 200, 255), (200, 120, 255)]
        for k in range(3):
            for side in (-1, 1):
                wing = [(cx + side * 12, 40 + k * 10), (cx + side * (86 - k * 12), 10 + k * 26), (cx + side * (70 - k * 14), 40 + k * 22), (cx + side * 14, 56 + k * 8)]
                P(s, cols[k] + (190,), wing)
        pygame.draw.ellipse(s, (255, 250, 200), (cx - 22, 2, 44, 12), 3)
        P(s, (240, 250, 255), [(cx, 104), (cx - 14, 40), (cx, 18), (cx + 14, 40)])
        C(s, (120, 255, 220), (cx, 50), 7)
        return s
    if i == 16:  # LUNAR TITAN
        w, h = 164, 112
        s = _surf(w, h)
        cx = w // 2
        for side in (-1, 1):
            pygame.draw.rect(s, (120, 120, 130), (cx + side * 52 - 18, 20, 36, 40), border_radius=8)
            pygame.draw.rect(s, (80, 80, 90), (cx + side * 62 - 7, 50, 14, 56), border_radius=3)
            C(s, (40, 40, 50), (cx + side * 62, 104), 6)
        pygame.draw.rect(s, (150, 150, 160), (cx - 34, 10, 68, 76), border_radius=10)
        pygame.draw.rect(s, (100, 100, 110), (cx - 24, 22, 48, 40), border_radius=6)
        E(s, (90, 230, 255), (cx - 16, 30, 32, 16))
        pygame.draw.rect(s, (230, 200, 60), (cx - 30, 70, 60, 6))
        return s
    if i == 17:  # FORGE OVERLORD
        w, h = 184, 112
        s = _surf(w, h)
        cx = w // 2
        pygame.draw.rect(s, (55, 50, 50), (8, 10, w - 16, 80), border_radius=10)
        for x in range(12, w - 12, 16):
            P(s, (230, 190, 30), [(x, 86), (x + 8, 86), (x + 16, 90), (x + 8, 90)])
        for ox in (-56, 56):
            for k in range(8):
                a = k * math.pi / 4
                pygame.draw.line(s, (120, 115, 110), (cx + ox, 44), (cx + ox + math.cos(a) * 24, 44 + math.sin(a) * 24), 6)
            C(s, (150, 145, 140), (cx + ox, 44), 17)
            C(s, (60, 55, 55), (cx + ox, 44), 6)
        C(s, (255, 110, 20), (cx, 52), 22)
        C(s, (255, 220, 120), (cx, 52), 11)
        pygame.draw.rect(s, (80, 75, 75), (cx - 12, 88, 24, 22))
        return s
    if i == 18:  # VOID WRAITH
        w, h = 124, 124
        s = _surf(w, h)
        cx = w // 2
        pts = [(cx, 4), (cx + 40, 30), (cx + 56, 80), (cx + 40, 120), (cx + 24, 100), (cx + 10, 122), (cx - 6, 100), (cx - 22, 120), (cx - 40, 102), (cx - 56, 80), (cx - 40, 30)]
        P(s, (35, 10, 55), pts)
        pygame.draw.lines(s, (170, 80, 255), True, pts, 2)
        E(s, (10, 0, 20), (cx - 26, 22, 52, 40))
        for ox in (-12, 12):
            E(s, (255, 60, 220), (cx + ox - 6, 36, 12, 8))
        return s
    if i == 19:  # EVENT HORIZON
        w, h = 156, 156
        s = _surf(w, h)
        c = (78, 78)
        for k, col in enumerate([(255, 120, 30, 90), (255, 170, 60, 140), (255, 230, 150, 200)]):
            pygame.draw.ellipse(s, col, (6 + k * 8, 56 + k * 4, 144 - k * 16, 44 - k * 8), 6 - k)
        C(s, (255, 200, 120), c, 40)
        C(s, (0, 0, 0), c, 36)
        pygame.draw.circle(s, (255, 120, 40), c, 37, 2)
        pygame.draw.arc(s, (255, 240, 200), (12, 60, 132, 36), math.pi, 2 * math.pi, 4)
        return s
    # 20 OMEGA EMPEROR
    w, h = 244, 132
    s = _surf(w, h)
    cx = w // 2
    hull = [(4, 40), (50, 6), (w - 50, 6), (w - 4, 40), (w - 24, 92), (cx + 50, 110), (cx, 130), (cx - 50, 110), (24, 92)]
    P(s, (230, 225, 210), hull)
    P(s, (180, 170, 150), [(16, 42), (56, 14), (w - 56, 14), (w - 16, 42), (w - 32, 86), (cx + 44, 102), (cx, 120), (cx - 44, 102), (32, 86)])
    pygame.draw.lines(s, (255, 200, 40), True, hull, 3)
    for ox in (-96, -60, 60, 96):
        C(s, (60, 50, 40), (cx + ox, 58), 13)
        C(s, (255, 200, 40), (cx + ox, 58), 7)
    for side in (-1, 1):
        P(s, (200, 30, 40), [(cx + side * 20, 20), (cx + side * 46, 2), (cx + side * 40, 30)])
    C(s, (120, 0, 20), (cx, 64), 24)
    C(s, (255, 40, 60), (cx, 64), 15)
    C(s, (255, 230, 230), (cx - 4, 59), 5)
    return s


# --- skins -----------------------------------------------------------------
SKINS = [
    dict(key="standard", name="STANDARD", ramp=None, bullet=None, trail=None, cond=("free", 0)),
    dict(key="crimson", name="CRIMSON", ramp=[(60, 0, 10), (190, 30, 40), (255, 180, 170)], bullet=(255, 90, 90), trail=(255, 80, 60), cond=("coins", 200)),
    dict(key="emerald", name="EMERALD", ramp=[(0, 50, 20), (40, 170, 80), (190, 255, 200)], bullet=(110, 255, 140), trail=(80, 255, 140), cond=("coins", 200)),
    dict(key="midnight", name="MIDNIGHT", ramp=[(10, 10, 40), (60, 50, 150), (180, 170, 255)], bullet=(170, 140, 255), trail=(120, 100, 255), cond=("coins", 400)),
    dict(key="sakura", name="SAKURA", ramp=[(90, 30, 60), (240, 130, 180), (255, 230, 245)], bullet=(255, 160, 210), trail=(255, 180, 220), cond=("coins", 400)),
    dict(key="camo", name="CAMO", ramp=[(40, 50, 25), (100, 110, 60), (190, 180, 130)], bullet=(220, 230, 120), trail=(160, 170, 110), cond=("coins", 600)),
    dict(key="gold", name="GOLD", ramp=[(90, 60, 0), (225, 175, 30), (255, 248, 180)], bullet=(255, 220, 60), trail=(255, 210, 60), cond=("coins", 3000)),
    dict(key="flame", name="FLAME", ramp=[(110, 10, 0), (255, 100, 0), (255, 240, 130)], bullet=(255, 140, 40), trail="fire", cond=("clear", 6)),
    dict(key="ice", name="ICE", ramp=[(20, 80, 140), (120, 210, 255), (245, 255, 255)], bullet=(160, 240, 255), trail="ice", cond=("stars3", 7)),
    dict(key="neon", name="NEON", fx="neon", ramp=[(15, 10, 35), (40, 20, 70), (0, 255, 255)], bullet=(0, 255, 230), trail=(255, 40, 220), cond=("clear", 12)),
    dict(key="aurora", name="AURORA", fx="grad", ramp=[(20, 60, 60), (80, 255, 170), (220, 255, 240)], ramp2=[(40, 10, 70), (190, 110, 255), (250, 230, 255)], bullet=(140, 255, 210), trail=(170, 140, 255), cond=("clear", 15)),
    dict(key="stealth", name="STEALTH", ramp=[(8, 8, 10), (42, 45, 52), (110, 115, 125)], alpha=190, bullet=(210, 210, 220), trail=(90, 90, 100), cond=("nomiss_late", 10)),
    dict(key="rainbow", name="RAINBOW", fx="rainbow", ramp=None, bullet="rainbow", trail="rainbow", cond=("allstars_w1", 0)),
    dict(key="dragon", name="DRAGON", fx="dragon", ramp=[(15, 45, 15), (60, 150, 55), (210, 245, 130)], bullet=(255, 100, 30), trail="fire", cond=("hard_clear", 10)),
    dict(key="phoenix", name="PHOENIX", fx="phoenix", ramp=[(120, 20, 0), (255, 120, 20), (255, 245, 170)], bullet=(255, 200, 80), trail="fire", cond=("clear", 20)),
    dict(key="cyber", name="CYBER", fx="cyber", ramp=[(0, 30, 30), (0, 170, 150), (190, 255, 240)], bullet=(0, 255, 180), trail=(0, 255, 200), cond=("clear", 21)),
    dict(key="void", name="VOID", ramp=[(0, 0, 0), (70, 0, 110), (225, 130, 255)], bullet=(200, 90, 255), trail=(150, 40, 220), cond=("insane_clear", 0)),
    dict(key="platinum", name="PLATINUM", ramp=[(70, 75, 85), (190, 195, 205), (255, 255, 255)], bullet=(235, 240, 255), trail=(220, 230, 255), cond=("earned", 20000)),
]
SKIN_BY_KEY = {s["key"]: s for s in SKINS}


def skin_cond_text(sk):
    c, v = sk["cond"]
    return {
        "free": "FREE",
        "coins": "%d COINS" % v,
        "clear": "CLEAR %s" % ("EX-1" if v == 21 else "STAGE %d" % v),
        "stars3": "3 STARS ON STAGE %d" % v,
        "nomiss_late": "NO-MISS CLEAR OF STAGE %d+" % v,
        "allstars_w1": "ALL 30 STARS IN WORLD 1",
        "hard_clear": "CLEAR STAGE %d ON HARD+" % v,
        "insane_clear": "CLEAR ANY STAGE ON INSANE",
        "earned": "EARN %d COINS IN TOTAL" % v,
    }[c]


def skin_cond_met(sk, save):
    c, v = sk["cond"]
    if c == "free":
        return True
    if c == "coins":
        return False
    if c == "clear":
        return save.cleared(v)
    if c == "stars3":
        return save.max_stars(v) >= 3
    if c == "nomiss_late":
        return any(save.max_stars(n) >= 3 for n in range(v, 21))
    if c == "allstars_w1":
        return all(save.max_stars(n) >= 3 for n in range(1, 11))
    if c == "hard_clear":
        return save.cleared(v, "HARD")
    if c == "insane_clear":
        return bool(save.d.get("insane_clear"))
    if c == "earned":
        return save.d["earned"] >= v
    return False


def ship_cond_text(sh):
    c, v = sh["cond"]
    if c == "clear":
        return "CLEAR %s" % ("EX-%d" % (v - MAIN_STAGES) if v > MAIN_STAGES else "STAGE %d" % v)
    if c == "hard":
        return "CLEAR STAGE %d ON HARD+" % v
    if c == "insane":
        return "CLEAR ANY STAGE ON INSANE"
    return ""


def ship_cond_met(sh, save):
    cd = sh.get("cond")
    if not cd:
        return False
    c, v = cd
    if c == "clear":
        return save.cleared(v)
    if c == "hard":
        return save.cleared(v, "HARD")
    if c == "insane":
        return bool(save.d.get("insane_clear"))
    return False


def wrap_text(s_, size, width):
    f = get_font(size)
    lines, cur = [], ""
    for w in s_.split():
        t = (cur + " " + w).strip()
        if f.size(t)[0] <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def hue_col(h, s=100, v=100):
    c = pygame.Color(0, 0, 0)
    c.hsva = (h % 360, s, v, 100)
    return (c.r, c.g, c.b)


def _ramp(ramp, t):
    t = clamp(t, 0.0, 1.0)
    if t < 0.5:
        a, b, f = ramp[0], ramp[1], t * 2
    else:
        a, b, f = ramp[1], ramp[2], (t - 0.5) * 2
    return (int(lerp(a[0], b[0], f)), int(lerp(a[1], b[1], f)), int(lerp(a[2], b[2], f)))


def skin_ship(ship, skin):
    if skin == "standard" or skin not in SKIN_BY_KEY:
        return SPRITES[ship]
    key = "ship:%s:%s" % (ship, skin)
    img = SPRITES.get(key)
    if img is not None:
        return img
    sk = SKIN_BY_KEY[skin]
    base = SPRITES[ship]
    w, h = base.get_size()
    out = base.copy()
    fx = sk.get("fx")
    alpha = sk.get("alpha")
    out.lock()
    for y in range(h):
        for x in range(w):
            r, g, b, a = out.get_at((x, y))
            if a == 0:
                continue
            lum = (r * 0.3 + g * 0.59 + b * 0.11) / 255.0
            if fx == "rainbow":
                col = hue_col(y / h * 320 + x * 3, 75, 45 + 55 * lum)
            elif fx == "neon":
                edge = False
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    xx, yy = x + dx, y + dy
                    if not (0 <= xx < w and 0 <= yy < h) or base.get_at((xx, yy))[3] == 0:
                        edge = True
                        break
                col = sk["ramp"][2] if edge else ((255, 40, 220) if lum > 0.8 else _ramp(sk["ramp"][:2] + [sk["ramp"][1]], lum))
            elif fx == "grad":
                c1, c2 = _ramp(sk["ramp"], lum), _ramp(sk["ramp2"], lum)
                f = y / h
                col = (int(lerp(c1[0], c2[0], f)), int(lerp(c1[1], c2[1], f)), int(lerp(c1[2], c2[2], f)))
            else:
                col = _ramp(sk["ramp"], lum)
            if lum > 0.93 and fx != "neon":
                col = ((col[0] + 255) // 2, (col[1] + 255) // 2, (col[2] + 255) // 2)
            out.set_at((x, y), col + ((alpha if alpha else a),))
    out.unlock()
    cx = w // 2
    if fx == "dragon":
        for side in (-1, 1):
            P(out, (200, 40, 30), [(cx + side * 3, h * 0.35), (cx + side * 9, h * 0.12), (cx + side * 6, h * 0.4)])
            P(out, (220, 60, 30), [(cx + side * (w // 2 - 1), h * 0.62), (cx + side * (w // 2 - 6), h * 0.45), (cx + side * (w // 2 - 9), h * 0.66)])
    elif fx == "phoenix":
        for side in (-1, 1):
            for k in range(3):
                P(out, (255, 200 - k * 50, 40), [(cx + side * (w // 2 - 2 - k * 4), h * 0.55 + k * 3), (cx + side * (w // 2 - k * 4), h * 0.85 + k * 2), (cx + side * (w // 2 - 6 - k * 4), h * 0.7)])
    elif fx == "cyber":
        for yy in range(4, h, 6):
            for xx in range(w):
                if out.get_at((xx, yy))[3] > 0 and xx % 2 == 0:
                    out.set_at((xx, yy), (0, 255, 200, 255))
    SPRITES[key] = out
    return out


def skin_life(ship, skin):
    key = "life:%s:%s" % (ship, skin)
    img = SPRITES.get(key)
    if img is None:
        sp = skin_ship(ship, skin)
        sc = 18.0 / sp.get_height()
        img = pygame.transform.smoothscale(sp, (max(8, int(sp.get_width() * sc)), 18))
        SPRITES[key] = img
    return img


def skin_trail_col(skin, t):
    sk = SKIN_BY_KEY.get(skin)
    if not sk or not sk["trail"]:
        return None
    tr = sk["trail"]
    if tr == "rainbow":
        return hue_col(t * 360)
    if tr == "fire":
        return random.choice([(255, 90, 20), (255, 160, 40), (255, 230, 120)])
    if tr == "ice":
        return random.choice([(160, 230, 255), (230, 250, 255), (120, 200, 255)])
    return tr


def skin_thrust(ship_thrust, skin):
    sk = SKIN_BY_KEY.get(skin)
    if not sk or not sk["trail"] or sk["trail"] in ("rainbow", "ice"):
        return SPRITES[ship_thrust] if not sk or sk["trail"] != "ice" else _thrust_cached((150, 230, 255))
    if sk["trail"] == "fire":
        return _thrust_cached((255, 120, 30))
    return _thrust_cached(sk["trail"])


def _thrust_cached(col):
    key = "thrust:%d,%d,%d" % col
    img = SPRITES.get(key)
    if img is None:
        img = make_thrust(col)
        SPRITES[key] = img
    return img


PB_SHAPES = {"pbullet": 3, "pbullet2": 3, "pbullet_t": 4, "pbullet_p": 3, "pbullet_v": -1,
             "pbullet_h": 5, "pbullet_a": 3, "pbullet_c": -1, "pbullet_l": 3, "pbullet_f": 5, "pbullet_o": 4}


def skin_bullet(base, skin, t=0.0):
    sk = SKIN_BY_KEY.get(skin)
    if not sk or not sk["bullet"] or base not in PB_SHAPES:
        return base
    col = sk["bullet"]
    tag = skin
    if col == "rainbow":
        i = int(t * 8) % 8
        col = hue_col(i * 45)
        tag = "rainbow%d" % i
    key = "%s@%s" % (base, tag)
    if key not in SPRITES:
        r = PB_SHAPES[base]
        if base == "pbullet2":
            col = tuple(min(255, c + 60) for c in col)
        SPRITES[key] = make_needle(col) if r < 0 else make_bullet(col, r)
    return key


# --- v2.2 new fighters -------------------------------------------------------
def make_nova():
    s = _surf(54, 50)
    cx = 27
    wing = [(cx, 10), (1, 36), (3, 47), (cx, 38)]
    P(s, (70, 70, 84), wing)
    P(s, (52, 52, 64), mirror(wing, cx))
    for dx, h in ((-19, 30), (-11, 36), (11, 36), (19, 30)):
        pygame.draw.rect(s, (205, 110, 40), (cx + dx - 3, 50 - h - 4, 7, h), border_radius=2)
        pygame.draw.rect(s, (60, 40, 30), (cx + dx - 2, 46 - 2, 5, 4))
        pygame.draw.rect(s, (255, 190, 90), (cx + dx - 3, 50 - h - 4, 3, 5))
    body = [(cx, 1), (cx - 8, 15), (cx - 8, 44), (cx + 8, 44), (cx + 8, 15)]
    P(s, (205, 205, 215), body)
    P(s, (150, 150, 165), [(cx, 1), (cx + 8, 15), (cx + 8, 44), (cx, 44)])
    pygame.draw.rect(s, (255, 200, 40), (cx - 8, 30, 16, 4))
    pygame.draw.rect(s, (255, 200, 40), (cx - 8, 38, 16, 3))
    E(s, (255, 130, 40), (cx - 4, 9, 8, 14))
    E(s, (255, 235, 180), (cx - 2, 10, 4, 6))
    return s


def make_aegis():
    s = _surf(46, 48)
    cx = 23
    wing = [(cx, 14), (1, 28), (3, 41), (cx, 35)]
    P(s, (30, 130, 140), wing)
    P(s, (22, 100, 112), mirror(wing, cx))
    plate = [(cx - 4, 18), (5, 27), (8, 36), (cx - 4, 30)]
    P(s, (235, 245, 250), plate)
    P(s, (190, 215, 225), mirror(plate, cx))
    pygame.draw.lines(s, (255, 215, 80), False, [(2, 29), (4, 40)], 2)
    pygame.draw.lines(s, (255, 215, 80), False, [(44, 29), (42, 40)], 2)
    body = [(cx, 1), (cx - 6, 16), (cx - 5, 42), (cx, 46), (cx + 5, 42), (cx + 6, 16)]
    P(s, (245, 248, 252), body)
    P(s, (185, 205, 220), [(cx, 1), (cx + 6, 16), (cx + 5, 42), (cx, 46)])
    P(s, (255, 215, 80), [(cx, 27), (cx - 6, 31), (cx - 4, 38), (cx, 41), (cx + 4, 38), (cx + 6, 31)])
    P(s, (30, 130, 140), [(cx, 30), (cx - 3, 33), (cx - 2, 37), (cx, 38), (cx + 2, 37), (cx + 3, 33)])
    E(s, (90, 240, 255), (cx - 3, 7, 6, 11))
    E(s, (230, 255, 255), (cx - 2, 8, 3, 4))
    return s


def make_chrono():
    s = _surf(42, 50)
    cx = 21
    body = [(cx, 1), (cx - 5, 20), (cx - 4, 46), (cx + 4, 46), (cx + 5, 20)]
    P(s, (40, 60, 130), body)
    P(s, (28, 42, 100), [(cx, 1), (cx + 5, 20), (cx + 4, 46), (cx, 46)])
    wing = [(cx - 3, 22), (1, 42), (7, 46), (cx - 3, 38)]
    P(s, (60, 100, 190), wing)
    P(s, (45, 80, 160), mirror(wing, cx))
    for wx in (6, 36):
        pygame.draw.circle(s, (20, 30, 70), (wx, 38), 6)
        pygame.draw.circle(s, (120, 230, 255), (wx, 38), 6, 2)
        pygame.draw.line(s, (255, 255, 255), (wx, 38), (wx, 34), 1)
        pygame.draw.line(s, (255, 255, 255), (wx, 38), (wx + 3, 38), 1)
    pygame.draw.circle(s, (120, 230, 255), (cx, 30), 4, 1)
    E(s, (110, 235, 255), (cx - 3, 9, 6, 12))
    E(s, (235, 255, 255), (cx - 2, 10, 3, 5))
    return s


def make_storm():
    s = _surf(46, 48)
    cx = 23
    wing = [(cx, 12), (1, 24), (11, 27), (3, 36), (14, 38), (cx, 34)]
    P(s, (50, 50, 70), wing)
    P(s, (38, 38, 56), mirror(wing, cx))
    bolt = [(8, 20), (14, 26), (10, 28), (16, 36), (6, 29), (10, 27)]
    P(s, (255, 235, 60), bolt)
    P(s, (255, 235, 60), mirror(bolt, cx))
    body = [(cx, 1), (cx - 6, 17), (cx - 5, 41), (cx + 5, 41), (cx + 6, 17)]
    P(s, (255, 215, 50), body)
    P(s, (205, 165, 30), [(cx, 1), (cx + 6, 17), (cx + 5, 41), (cx, 41)])
    pygame.draw.line(s, (255, 255, 255), (cx - 10, 4), (cx - 5, 18), 1)
    pygame.draw.line(s, (255, 255, 255), (cx + 10, 4), (cx + 5, 18), 1)
    C(s, (190, 240, 255), (cx - 10, 4), 2)
    C(s, (190, 240, 255), (cx + 10, 4), 2)
    pygame.draw.rect(s, (40, 40, 50), (cx - 3, 38, 6, 6))
    E(s, (60, 70, 120), (cx - 3, 10, 6, 11))
    E(s, (200, 230, 255), (cx - 2, 11, 3, 4))
    return s


def make_drake():
    s = _surf(54, 52)
    cx = 27
    wing = [(cx - 4, 22), (1, 8), (6, 24), (8, 12), (13, 29), (16, 21), (21, 36), (cx - 4, 36)]
    P(s, (150, 25, 20), wing)
    P(s, (115, 18, 16), mirror(wing, cx))
    for pts in ([(cx - 4, 22), (1, 8)], [(cx - 4, 24), (8, 12)], [(cx - 5, 28), (16, 21)]):
        pygame.draw.line(s, (255, 150, 60), pts[0], pts[1], 1)
        pygame.draw.line(s, (255, 150, 60), (2 * cx - pts[0][0], pts[0][1]), (2 * cx - pts[1][0], pts[1][1]), 1)
    P(s, (230, 90, 25), [(cx, 12), (cx - 7, 28), (cx - 4, 44), (cx, 50), (cx + 4, 44), (cx + 7, 28)])
    P(s, (180, 55, 20), [(cx, 12), (cx + 7, 28), (cx + 4, 44), (cx, 50)])
    for k in range(4):
        P(s, (255, 200, 80), [(cx, 22 + k * 6), (cx - 3, 26 + k * 6), (cx + 3, 26 + k * 6)])
    P(s, (240, 110, 30), [(cx, 1), (cx - 6, 12), (cx - 3, 18), (cx + 3, 18), (cx + 6, 12)])
    P(s, (250, 230, 190), [(cx - 5, 9), (cx - 9, 1), (cx - 3, 6)])
    P(s, (250, 230, 190), [(cx + 5, 9), (cx + 9, 1), (cx + 3, 6)])
    E(s, (255, 235, 60), (cx - 5, 8, 4, 3))
    E(s, (255, 235, 60), (cx + 1, 8, 4, 3))
    return s


def make_singularity():
    s = _surf(48, 48)
    cx, cy = 24, 25
    P(s, (110, 50, 180), [(cx, 1), (cx - 5, 14), (cx + 5, 14)])
    wing = [(cx - 12, cy), (1, 40), (cx - 8, 34)]
    P(s, (90, 40, 150), wing)
    P(s, (70, 30, 120), mirror(wing, cx))
    pygame.draw.ellipse(s, (60, 20, 100), (1, cy - 8, 46, 16))
    pygame.draw.ellipse(s, (210, 120, 255), (1, cy - 8, 46, 16), 3)
    pygame.draw.ellipse(s, (255, 190, 255), (5, cy - 5, 38, 10), 1)
    C(s, (40, 12, 70), (cx, cy), 13)
    C(s, (150, 80, 220), (cx, cy), 13, 2)
    C(s, (0, 0, 0), (cx, cy), 8)
    C(s, (255, 230, 255), (cx - 3, cy - 3), 2)
    pygame.draw.rect(s, (30, 20, 50), (cx - 4, 41, 8, 5))
    return s


NEW_SHIPS = [
    dict(key="nova", name="NOVA", desc="Heavy bomber: 3-9 way cannons", speed=215, hit=6, lives=1, bombs=3,
         stats=(1, 5, 4), price=6000, clear=0, thrust="thrust_o", engines=(-11, 11), cond=("clear", 12),
         skill=dict(name="HELLFIRE", desc="4s of non-stop heavy barrage in all forward directions. Invincible while firing.",
                    dur=4.0, rate=1 / 24.0, col=(255, 140, 40))),
    dict(key="aegis", name="AEGIS", desc="Twin pulse guns, +2 lives", speed=250, hit=5, lives=2, bombs=3,
         stats=(3, 3, 5), price=8000, clear=0, thrust="thrust_c", engines=(0,), cond=("clear", 15),
         skill=dict(name="MIRROR BARRIER", desc="5s barrier reflects every enemy bullet back as a shot. Invincible.",
                    dur=5.0, rate=1 / 28.0, col=(90, 240, 255))),
    dict(key="chrono", name="CHRONO", desc="Rapid needles + homing lasers", speed=285, hit=4, lives=0, bombs=3,
         stats=(5, 4, 2), price=15000, clear=0, thrust="thrust_c", engines=(0,), cond=("clear", 20),
         skill=dict(name="TIME SLOW", desc="5s: enemies and bullets slow to 30%. You shoot faster and deal more damage.",
                    dur=5.0, rate=1 / 30.0, col=(120, 200, 255))),
    dict(key="storm", name="STORM", desc="Chain-lightning shots", speed=265, hit=5, lives=0, bombs=4,
         stats=(4, 4, 3), price=10000, clear=0, thrust="thrust_y", engines=(0,), cond=("hard", 10),
         skill=dict(name="THUNDER GOD", desc="3.5s: lightning strikes enemies all over the screen again and again.",
                    dur=3.5, rate=1 / 26.0, col=(255, 235, 60))),
    dict(key="drake", name="DRAKE", desc="Explosive fireballs, +1 life", speed=255, hit=5, lives=1, bombs=3,
         stats=(3, 5, 3), price=12000, clear=0, thrust="thrust_r", engines=(0,), cond=("clear", 21),
         skill=dict(name="DRAGON BREATH", desc="4s flame breath burns enemies and bullets in front of you.",
                    dur=4.0, rate=1 / 26.0, col=(255, 110, 30))),
    dict(key="singularity", name="SINGULARITY", desc="Seeking gravity orbs, +1 life, 5 bombs", speed=245, hit=4, lives=1, bombs=5,
         stats=(3, 4, 4), price=25000, clear=0, thrust="thrust_v", engines=(0,), cond=("clear", 22),
         skill=dict(name="BLACK HOLE", desc="5s black hole sucks in bullets and enemies and crushes them.",
                    dur=5.0, rate=1 / 34.0, col=(190, 90, 255))),
]


def build_sprites():
    SPRITES.clear()
    SPRITES["falcon"] = make_falcon()
    SPRITES["viper"] = make_viper()
    SPRITES["titan"] = make_titan()
    SPRITES["phantom"] = make_phantom()
    SPRITES["thrust"] = make_thrust()
    SPRITES["thrust_p"] = make_thrust((255, 120, 230))
    SPRITES["thrust_o"] = make_thrust((255, 150, 40))
    SPRITES["thrust_c"] = make_thrust((90, 220, 255))
    SPRITES["thrust_y"] = make_thrust((255, 235, 70))
    SPRITES["thrust_r"] = make_thrust((255, 80, 40))
    SPRITES["thrust_v"] = make_thrust((200, 90, 255))
    for k, f in (("nova", make_nova), ("aegis", make_aegis), ("chrono", make_chrono), ("storm", make_storm),
                 ("drake", make_drake), ("singularity", make_singularity)):
        SPRITES[k] = f()
    SPRITES["option"] = make_option()
    for k, f in (("scout", make_scout), ("zigzag", make_zigzag), ("fighter", make_fighter),
                 ("bomber", make_bomber), ("diver", make_diver), ("heli", make_heli),
                 ("turret", make_turret_base), ("mine", make_mine), ("sniper", make_sniper),
                 ("carrier", make_carrier), ("saucer", make_saucer), ("gunship", make_gunship),
                 ("phoenix", make_phoenix), ("icer", make_icer), ("tank", make_tank),
                 ("drone", make_drone), ("laserbot", make_laserbot), ("spinner", make_spinner),
                 ("wisp", make_wisp), ("jelly", make_jelly)):
        SPRITES[k] = f()
    SPRITES["rock"] = make_rock(17, 11)
    SPRITES["pebble"] = make_rock(9, 23)
    for i in range(1, 11):
        SPRITES["boss%d" % i] = make_boss(i)
    for i in range(11, 21):
        SPRITES["boss%d" % i] = make_boss2x(i)
    SPRITES["pbullet"] = make_bullet((120, 230, 255), 3)
    SPRITES["pbullet2"] = make_bullet((255, 240, 80), 3, (255, 255, 220))
    SPRITES["pbullet_v"] = make_needle((255, 90, 90))
    SPRITES["pbullet_t"] = make_bullet((150, 255, 120), 4, (240, 255, 220))
    SPRITES["pbullet_p"] = make_bullet((230, 120, 255), 3, (255, 230, 255))
    SPRITES["pmissile"] = make_missile((230, 230, 240))
    SPRITES["pbullet_h"] = make_bullet((255, 150, 40), 5, (255, 240, 180))
    SPRITES["pbullet_a"] = make_bullet((120, 255, 230), 3, (240, 255, 255))
    SPRITES["pbullet_c"] = make_needle((120, 200, 255))
    SPRITES["pbullet_l"] = make_bullet((255, 240, 60), 3, (255, 255, 220))
    SPRITES["pbullet_f"] = make_bullet((255, 100, 20), 5, (255, 240, 120))
    SPRITES["pbullet_o"] = make_bullet((190, 90, 255), 4, (255, 220, 255))
    SPRITES["ebullet"] = make_bullet((255, 70, 60), 5, (255, 220, 180))
    SPRITES["ebullet2"] = make_bullet((255, 160, 40), 6, (255, 220, 200))
    SPRITES["ebullet3"] = make_bullet((220, 80, 255), 6, (255, 200, 255))
    SPRITES["ebig"] = make_bullet((255, 60, 120), 10, (255, 210, 230))
    SPRITES["efire"] = make_bullet((255, 120, 20), 6, (255, 240, 120))
    SPRITES["eneedle"] = make_needle((255, 60, 60))
    SPRITES["eshard"] = make_shard()
    SPRITES["emissile"] = make_missile((200, 60, 60))
    SPRITES["esaw"] = make_saw()
    SPRITES["ecyan"] = make_bullet((40, 230, 255), 6, (220, 255, 255))
    SPRITES["egreen"] = make_bullet((90, 255, 120), 6, (230, 255, 230))
    for k in ITEM_COLORS:
        SPRITES["item_" + k] = make_item(k)
    SPRITES["coin"] = make_coin(6)
    SPRITES["coin_big"] = make_coin(9)
    for k in [sh["key"] for sh in SHIPS]:
        sp = SPRITES[k]
        sc = 18.0 / sp.get_height()
        SPRITES["life_" + k] = pygame.transform.smoothscale(sp, (max(8, int(sp.get_width() * sc)), 18))


def flash_sprite(key, col=(255, 255, 255)):
    k = (key, col)
    img = _FLASH_CACHE.get(k)
    if img is None:
        img = SPRITES[key].copy()
        img.fill(col, special_flags=pygame.BLEND_RGB_ADD)
        _FLASH_CACHE[k] = img
    return img


_FLASH_CACHE = {}


def draw_star(surf, cx, cy, r, filled=True, col=(255, 215, 60)):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    if filled:
        pygame.draw.polygon(surf, col, pts)
        pygame.draw.polygon(surf, (150, 100, 10), pts, 1)
    else:
        pygame.draw.polygon(surf, (60, 60, 70), pts)
        pygame.draw.polygon(surf, (140, 140, 150), pts, 1)


def draw_coin_icon(surf, x, y):
    sp = SPRITES["coin"]
    surf.blit(sp, (int(x), int(y)))


# ---------------------------------------------------------------------------
# Stage data
# ---------------------------------------------------------------------------
STAGES = [
    dict(name="BLUE SKY", sub="Coastal Patrol", theme="sea", music="stage_a", length=55, mid=False,
         light=["scout", "zigzag", "fighter"], heavy=["bomber"],
         forms=["line", "sine2", "v", "zig", "hover", "line", "sweep"]),
    dict(name="SUNSET CANYON", sub="Desert Raid", theme="desert", music="stage_a", length=58, mid=False,
         light=["scout", "fighter", "diver"], heavy=["bomber", "heli"],
         forms=["line", "v", "dive", "turrets", "hover", "heli", "zig", "sweep"]),
    dict(name="SEA OF CLOUDS", sub="Above the Clouds", theme="clouds", music="stage_b", length=62, mid=True,
         light=["fighter", "zigzag", "diver"], heavy=["bomber", "heli"],
         forms=["sweep", "sine2", "carrier", "dive", "v", "hover", "mines"]),
    dict(name="STORM FRONT", sub="Into the Thunder", theme="storm", music="stage_a", length=62, mid=False,
         light=["fighter", "diver", "zigzag"], heavy=["heli", "sniper"],
         forms=["dive", "snipers", "mines", "zig", "line", "hover", "sweep"]),
    dict(name="OCEAN FLEET", sub="Naval Assault", theme="ocean", music="stage_b", length=64, mid=True,
         light=["scout", "fighter", "diver"], heavy=["bomber", "heli"],
         forms=["turrets", "turrets", "heli", "sweep", "line", "hover", "carrier"]),
    dict(name="VOLCANO", sub="Rivers of Fire", theme="volcano", music="stage_b", length=64, mid=True,
         light=["fighter", "phoenix", "diver"], heavy=["heli", "bomber"],
         forms=["phoenix", "turrets", "dive", "hover", "line", "sweep", "phoenix"]),
    dict(name="FROZEN SEA", sub="Arctic Front", theme="arctic", music="stage_a", length=66, mid=False,
         light=["icer", "fighter", "scout"], heavy=["sniper", "bomber"],
         forms=["icers", "turrets", "mines", "snipers", "v", "sweep", "line"]),
    dict(name="STRATOSPHERE", sub="Edge of Space", theme="space", music="stage_b", length=66, mid=True,
         light=["saucer", "diver", "fighter"], heavy=["sniper", "bomber"],
         forms=["saucers", "dive", "snipers", "carrier", "sweep", "v", "saucers"]),
    dict(name="ASTEROID BELT", sub="Rock Storm", theme="asteroid", music="stage_a", length=68, mid=False,
         light=["saucer", "icer", "diver"], heavy=["sniper", "bomber"],
         forms=["rocks", "rocks", "saucers", "mines", "icers", "dive", "snipers"]),
    dict(name="SKY FORTRESS", sub="Final Battle", theme="fortress", music="stage_b", length=72, mid=True,
         light=["fighter", "diver", "saucer", "zigzag"], heavy=["heli", "sniper", "bomber"],
         forms=["turrets", "turrets", "sweep", "snipers", "carrier", "dive", "hover", "mines", "saucers"]),
    # ---- WORLD 2 (v2.1) ----
    dict(name="DUNE SEA", sub="Sandstorm Run", theme="dunes", music="stage_a", length=70, mid=False,
         light=["scout", "fighter", "diver", "drone"], heavy=["bomber", "heli"],
         forms=["tanks", "swarm", "line", "dive", "hover", "sweep", "tanks"]),
    dict(name="NIGHT CITY", sub="Neon Skyline", theme="city", music="stage_b", length=72, mid=True,
         light=["fighter", "zigzag", "drone"], heavy=["sniper", "laserbot"],
         forms=["laserbots", "swarm", "zig", "snipers", "sweep", "turrets", "line"]),
    dict(name="JUNGLE", sub="Green Hell", theme="jungle", music="stage_a", length=72, mid=False,
         light=["fighter", "wisp", "diver"], heavy=["heli", "bomber"],
         forms=["wisps", "heli", "tanks", "dive", "hover", "sine2", "wisps"]),
    dict(name="ABYSS", sub="Deep Trench", theme="abyss", music="stage_b", length=74, mid=True,
         light=["jelly", "wisp", "scout"], heavy=["bomber", "spinner"],
         forms=["jellies", "wisps", "spinners", "mines", "sine2", "jellies", "hover"]),
    dict(name="AURORA", sub="Polar Lights", theme="aurora", music="stage_a", length=74, mid=False,
         light=["icer", "wisp", "fighter"], heavy=["sniper", "spinner"],
         forms=["icers", "wisps", "spinners", "snipers", "v", "sweep"]),
    dict(name="MOON BASE", sub="Lunar Assault", theme="moon", music="stage_b", length=76, mid=True,
         light=["saucer", "drone", "diver"], heavy=["laserbot", "sniper"],
         forms=["tanks", "saucers", "laserbots", "swarm", "rocks", "dive", "turrets"]),
    dict(name="MECHA FACTORY", sub="Assembly Line", theme="factory", music="stage_a", length=76, mid=True,
         light=["drone", "fighter", "zigzag"], heavy=["laserbot", "spinner", "bomber"],
         forms=["turrets", "tanks", "swarm", "laserbots", "spinners", "carrier", "zig"]),
    dict(name="DARK NEBULA", sub="Into the Void", theme="nebula", music="stage_b", length=78, mid=False,
         light=["wisp", "saucer", "jelly"], heavy=["spinner", "sniper"],
         forms=["wisps", "jellies", "saucers", "spinners", "snipers", "mines", "dive"]),
    dict(name="BLACK HOLE", sub="Event Horizon", theme="blackhole", music="stage_a", length=78, mid=True,
         light=["saucer", "drone", "diver", "wisp"], heavy=["spinner", "laserbot"],
         forms=["rocks", "swarm", "spinners", "saucers", "laserbots", "wisps", "jellies"]),
    dict(name="CITADEL", sub="The Last Stand", theme="citadel", music="stage_b", length=82, mid=True,
         light=["fighter", "drone", "saucer", "wisp"], heavy=["laserbot", "spinner", "sniper", "bomber"],
         forms=["turrets", "tanks", "laserbots", "swarm", "spinners", "snipers", "carrier", "wisps", "dive"]),
    # ---- EXTRA ----
    dict(name="BOSS RUSH I", sub="Bosses 1-10, back to back", theme="fortress", music="boss", length=0, mid=False,
         light=[], heavy=[], forms=[], rush=list(range(1, 11))),
    dict(name="BOSS RUSH II", sub="Bosses 11-20, back to back", theme="citadel", music="boss", length=0, mid=False,
         light=[], heavy=[], forms=[], rush=list(range(11, 21))),
]
NUM_STAGES = len(STAGES)
MAIN_STAGES = 20
WORLDS = [("WORLD 1", list(range(1, 11))), ("WORLD 2", list(range(11, 21))), ("EXTRA", [21, 22])]


def stage_label(n):
    return "EX-%d" % (n - MAIN_STAGES) if n > MAIN_STAGES else "STAGE %d" % n


def eff_stage(n):
    return 10 if n == 21 else 20 if n == 22 else n

BOSS_DEFS = {
    1: dict(name="CRIMSON HAWK", hp=380, y=105, vx=75, phases=2),
    2: dict(name="SAND SCORPION", hp=480, y=110, vx=50, phases=2),
    3: dict(name="SKY WHALE", hp=640, y=105, vx=28, phases=2),
    4: dict(name="THUNDERBIRD", hp=700, y=100, vx=105, phases=2),
    5: dict(name="LEVIATHAN", hp=880, y=95, vx=22, phases=2),
    6: dict(name="MAGMA DRAKE", hp=950, y=105, vx=60, phases=2),
    7: dict(name="FROST FORTRESS", hp=1050, y=105, vx=38, phases=2),
    8: dict(name="STAR MANTIS", hp=1150, y=105, vx=70, phases=3),
    9: dict(name="VOID CORE", hp=1250, y=110, vx=45, phases=3),
    10: dict(name="EMPEROR DREADNOUGHT", hp=1900, y=100, vx=32, phases=3),
    11: dict(name="DUNE WORM", hp=1350, y=100, vx=55, phases=2),
    12: dict(name="NEON SENTINEL", hp=1450, y=100, vx=60, phases=2),
    13: dict(name="JUNGLE HYDRA", hp=1600, y=100, vx=35, phases=3),
    14: dict(name="ABYSS KRAKEN", hp=1700, y=100, vx=30, phases=3),
    15: dict(name="AURORA SERAPH", hp=1700, y=100, vx=70, phases=2),
    16: dict(name="LUNAR TITAN", hp=1800, y=100, vx=35, phases=2),
    17: dict(name="FORGE OVERLORD", hp=1900, y=100, vx=30, phases=3),
    18: dict(name="VOID WRAITH", hp=2000, y=105, vx=50, phases=3),
    19: dict(name="EVENT HORIZON", hp=2100, y=110, vx=25, phases=3),
    20: dict(name="OMEGA EMPEROR", hp=2600, y=100, vx=28, phases=3),
}

SHIPS = [
    dict(key="falcon", name="FALCON", desc="Balanced all-rounder", speed=270, hit=5, lives=0, bombs=3,
         stats=(3, 3, 3), price=0, clear=0, thrust="thrust"),
    dict(key="viper", name="VIPER", desc="Fast, focused heavy shot", speed=320, hit=5, lives=0, bombs=2,
         stats=(5, 4, 2), price=1000, clear=3, thrust="thrust"),
    dict(key="titan", name="TITAN", desc="Wide spread, +1 life, +1 bomb", speed=230, hit=6, lives=1, bombs=4,
         stats=(2, 3, 5), price=2000, clear=5, thrust="thrust"),
    dict(key="phantom", name="PHANTOM", desc="Homing shots, tiny hitbox", speed=290, hit=3, lives=0, bombs=3,
         stats=(4, 4, 3), price=3500, clear=8, thrust="thrust_p"),
]
SHIPS.extend(NEW_SHIPS)
for _sh in SHIPS:
    _sh.setdefault("engines", (-9, 9) if _sh["key"] == "titan" else (0,))
    if "cond" not in _sh and _sh["clear"]:
        _sh["cond"] = ("clear", _sh["clear"])
SHIP_BY_KEY = {s["key"]: s for s in SHIPS}

UPGRADES = [
    dict(key="armor", name="ARMOR", desc="+1 life at start", costs=[300, 700]),
    dict(key="bombs", name="BOMB STOCK", desc="+1 bomb at start", costs=[200, 500]),
    dict(key="power", name="START POWER", desc="Shot level +1 at start", costs=[250, 600]),
    dict(key="missile", name="MISSILE POD", desc="Start with missiles", costs=[300, 700]),
    dict(key="magnet", name="MAGNET", desc="Bigger pickup range", costs=[150, 300, 500]),
    dict(key="shield", name="SHIELD", desc="Start with shield, longer", costs=[200, 450]),
]


# ---------------------------------------------------------------------------
# Backgrounds
# ---------------------------------------------------------------------------
THEME_COLORS = {
    "sea": ((18, 80, 150), (40, 130, 190)),
    "desert": ((150, 80, 50), (200, 120, 70)),
    "clouds": ((110, 165, 230), (225, 232, 250)),
    "storm": ((22, 26, 42), (55, 60, 80)),
    "ocean": ((8, 35, 80), (16, 62, 112)),
    "volcano": ((30, 10, 8), (70, 24, 14)),
    "arctic": ((70, 120, 170), (120, 170, 210)),
    "space": ((3, 3, 14), (22, 10, 42)),
    "asteroid": ((8, 4, 14), (30, 16, 34)),
    "fortress": ((38, 42, 52), (58, 62, 74)),
    "dunes": ((200, 140, 70), (230, 185, 110)),
    "city": ((8, 8, 22), (24, 22, 44)),
    "jungle": ((14, 55, 20), (30, 85, 35)),
    "abyss": ((2, 8, 28), (4, 26, 58)),
    "aurora": ((8, 18, 40), (20, 46, 72)),
    "moon": ((44, 44, 52), (78, 78, 88)),
    "factory": ((44, 40, 36), (66, 58, 50)),
    "nebula": ((14, 0, 24), (44, 6, 50)),
    "blackhole": ((0, 0, 0), (14, 4, 20)),
    "citadel": ((30, 24, 42), (56, 44, 72)),
}
NEW_THEMES = ("dunes", "city", "jungle", "abyss", "aurora", "moon", "factory", "nebula", "blackhole", "citadel")
TH = LH


def _gradient(top, bot, w=LW, h=LH):
    s = pygame.Surface((w, h))
    for y in range(h):
        t = y / max(1, h - 1)
        pygame.draw.line(s, (int(lerp(top[0], bot[0], t)), int(lerp(top[1], bot[1], t)), int(lerp(top[2], bot[2], t))), (0, y), (w, y))
    return s


def _puff(s, x, y, w, col, rng):
    n = max(3, int(w / 16))
    for i in range(n):
        px = x + (i - n / 2) * w / n + rng.uniform(-4, 4)
        r = w / n * rng.uniform(0.9, 1.4)
        py = y + rng.uniform(-r * 0.3, r * 0.3)
        for oy in (-TH, 0, TH):
            pygame.draw.circle(s, col, (int(px), int(py + oy)), int(r))


def _wrap(fn, y):
    for oy in (-TH, 0, TH):
        fn(y + oy)


def make_static(theme):
    top, bot = THEME_COLORS[theme]
    s = _gradient(top, bot)
    rng = random.Random(sum(map(ord, theme)))
    if theme == "space":
        for _ in range(140):
            c = rng.randint(80, 200)
            s.set_at((rng.randrange(LW), rng.randrange(LH)), (c, c, min(255, c + 30)))
        pygame.draw.circle(s, (40, 70, 140), (300, 560), 150)
        pygame.draw.circle(s, (60, 110, 190), (290, 548), 140)
        pygame.draw.circle(s, (90, 150, 220), (280, 540), 118)
        for k in range(5):
            pygame.draw.arc(s, (230, 240, 255), (160 + k * 6, 420 + k * 5, 240 - k * 12, 240 - k * 10), 1.9, 3.0, 2)
        glow = _surf(LW, LH)
        pygame.draw.circle(glow, (120, 180, 255, 40), (290, 548), 162, 10)
        s.blit(glow, (0, 0))
    elif theme == "asteroid":
        neb = _surf(LW, LH)
        for _ in range(9):
            pygame.draw.circle(neb, (rng.randint(80, 160), 30, rng.randint(120, 200), 26),
                               (rng.randrange(LW), rng.randrange(LH)), rng.randint(60, 140))
        s.blit(neb, (0, 0))
        for _ in range(120):
            c = rng.randint(70, 180)
            s.set_at((rng.randrange(LW), rng.randrange(LH)), (c, c, c))
    elif theme in ("nebula", "blackhole", "aurora", "citadel", "abyss"):
        neb = _surf(LW, LH)
        if theme == "nebula":
            for _ in range(14):
                pygame.draw.circle(neb, (rng.randint(120, 220), rng.randint(20, 70), rng.randint(120, 220), 22),
                                   (rng.randrange(LW), rng.randrange(LH)), rng.randint(50, 150))
        elif theme == "blackhole":
            cx, cy = 180, 200
            for k in range(26, 0, -1):
                col = (255, int(90 + k * 5), int(20 + k * 3), 10 + k * 3)
                pygame.draw.ellipse(neb, col, (cx - k * 9, cy - k * 2.6, k * 18, k * 5.2), 3)
            pygame.draw.circle(neb, (0, 0, 0, 255), (cx, cy), 34)
            pygame.draw.circle(neb, (255, 170, 80, 200), (cx, cy), 36, 2)
        elif theme == "aurora":
            for k in range(3):
                pts = [(x, 60 + k * 70 + math.sin(x / 50.0 + k) * 30) for x in range(-10, LW + 20, 10)]
                for w, a in ((40, 26), (22, 50), (8, 90)):
                    pygame.draw.lines(neb, ((80, 255, 170), (110, 200, 255), (200, 120, 255))[k] + (a,), False, pts, w)
        elif theme == "citadel":
            for y in range(0, 180):
                pygame.draw.line(neb, (160, 60, 200, int(70 * (1 - y / 180))), (0, y), (LW, y))
        else:
            for y in range(0, LH, 2):
                pygame.draw.line(neb, (0, 0, 0, int(120 * y / LH)), (0, y), (LW, y))
        s.blit(neb, (0, 0))
        if theme in ("nebula", "blackhole", "aurora"):
            for _ in range(110):
                c = rng.randint(80, 210)
                s.set_at((rng.randrange(LW), rng.randrange(LH)), (c, c, min(255, c + 30)))
    elif theme == "desert":
        haze = _surf(LW, LH)
        for y in range(0, 200):
            a = int(110 * (1 - y / 200))
            pygame.draw.line(haze, (255, 140, 60, a), (0, y), (LW, y))
        s.blit(haze, (0, 0))
    return s


def make_tile_new(theme, s, rng):
    if theme == "dunes":
        for _ in range(6):
            y0 = rng.uniform(0, TH)
            ph = rng.uniform(0, 6)
            pts = [(x, y0 + math.sin(x / 55.0 + ph) * 24) for x in range(-10, LW + 20, 15)]
            _wrap(lambda yy, pts=pts, y0=y0: (pygame.draw.lines(s, (170, 110, 55, 220), False, [(px, py - y0 + yy + 6) for px, py in pts], 12),
                                              pygame.draw.lines(s, (245, 205, 140, 200), False, [(px, py - y0 + yy) for px, py in pts], 4)), y0)
        for _ in range(8):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            _wrap(lambda yy, x=x: pygame.draw.circle(s, (150, 110, 70, 255), (int(x), int(yy)), 6), y)
    elif theme == "city":
        for row in range(0, TH, 64):
            for col in range(0, LW, 60):
                w, h = rng.randint(30, 50), rng.randint(30, 52)
                x, y = col + rng.randint(2, 8), row + rng.randint(2, 8)
                pygame.draw.rect(s, (30, 30, 50, 255), (x + 4, y + 4, w, h))
                pygame.draw.rect(s, (45, 45, 70, 255), (x, y, w, h))
                for k in range(rng.randint(2, 6)):
                    c = rng.choice([(255, 220, 120), (120, 220, 255), (255, 80, 200)])
                    pygame.draw.rect(s, c + (255,), (x + rng.randint(3, w - 6), y + rng.randint(3, h - 6), 3, 3))
        for x in (0, 58, 178, 298):
            pygame.draw.rect(s, (15, 15, 25, 255), (x + 52, 0, 8, TH))
            for y in range(0, TH, 26):
                pygame.draw.rect(s, (255, 230, 150, 200), (x + 55, y, 2, 10))
    elif theme == "jungle":
        pts = [(170 + math.sin(y / 70.0) * 60, y) for y in range(-20, TH + 21, 20)]
        pygame.draw.lines(s, (40, 90, 110, 255), False, pts, 26)
        pygame.draw.lines(s, (70, 140, 160, 255), False, pts, 14)
        for _ in range(26):
            x, y, r = rng.uniform(0, LW), rng.uniform(0, TH), rng.uniform(16, 36)
            c = rng.choice([(20, 80, 25), (35, 110, 35), (50, 130, 40)])

            def tree(yy, x=x, r=r, c=c):
                pygame.draw.circle(s, (8, 35, 10, 255), (int(x + 4), int(yy + 5)), int(r))
                pygame.draw.circle(s, c + (255,), (int(x), int(yy)), int(r))
                pygame.draw.circle(s, tuple(min(255, v + 40) for v in c) + (255,), (int(x - r * 0.3), int(yy - r * 0.3)), int(r * 0.45))
            _wrap(tree, y)
    elif theme == "abyss":
        for _ in range(10):
            x = rng.uniform(0, LW)
            y = rng.uniform(0, TH)
            pts = [(x + math.sin(k * 0.8) * 8, y - k * 14) for k in range(8)]
            _wrap(lambda yy, pts=pts, y=y: pygame.draw.lines(s, (20, 90, 70, 200), False, [(px, py - y + yy) for px, py in pts], 5), y)
        for _ in range(50):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            c = rng.choice([(80, 255, 230), (200, 120, 255), (120, 180, 255)])
            _wrap(lambda yy, x=x, c=c: pygame.draw.circle(s, c + (200,), (int(x), int(yy)), 2), y)
    elif theme == "aurora":
        for _ in range(10):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            r = rng.uniform(26, 60)
            pts = [(x + math.cos(a) * r * rng.uniform(0.6, 1.0), math.sin(a) * r * rng.uniform(0.5, 0.9)) for a in [i * math.pi / 4 for i in range(8)]]

            def floe(yy, pts=pts):
                pp = [(px, py + yy) for px, py in pts]
                pygame.draw.polygon(s, (60, 90, 120, 255), [(px + 3, py + 4) for px, py in pp])
                pygame.draw.polygon(s, (150, 190, 220, 255), pp)
            _wrap(floe, y)
    elif theme == "moon":
        for _ in range(22):
            x, y, r = rng.uniform(0, LW), rng.uniform(0, TH), rng.uniform(8, 34)

            def crater(yy, x=x, r=r):
                pygame.draw.circle(s, (55, 55, 62, 255), (int(x), int(yy)), int(r))
                pygame.draw.circle(s, (100, 100, 110, 255), (int(x - 2), int(yy - 2)), int(r * 0.8))
                pygame.draw.circle(s, (68, 68, 76, 255), (int(x + 1), int(yy + 1)), int(r * 0.6))
            _wrap(crater, y)
        for y in range(40, TH, 160):
            pygame.draw.rect(s, (130, 130, 140, 255), (20, y, 60, 30), border_radius=6)
            pygame.draw.rect(s, (80, 200, 255, 255), (30, y + 8, 40, 6))
    elif theme == "factory":
        for x in (40, 180, 320):
            pygame.draw.rect(s, (35, 32, 30, 255), (x - 22, 0, 44, TH))
            for y in range(0, TH, 14):
                pygame.draw.line(s, (70, 66, 60, 255), (x - 22, y), (x + 22, y), 3)
        for y in range(30, TH, 90):
            pygame.draw.rect(s, (110, 100, 90, 255), (0, y, LW, 10))
            pygame.draw.rect(s, (150, 140, 120, 255), (0, y + 2, LW, 3))
        for _ in range(10):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            _wrap(lambda yy, x=x: pygame.draw.circle(s, (230, 190, 30, 255), (int(x), int(yy)), 4), y)
    elif theme in ("nebula", "blackhole"):
        for _ in range(60):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            c = rng.randint(150, 255)
            _wrap(lambda yy, x=x, c=c: s.fill((c, c, 255, 255), (int(x), int(yy), 1, 1)), y)
    elif theme == "citadel":
        for y in range(0, TH, 40):
            pygame.draw.line(s, (30, 22, 40, 255), (0, y), (LW, y), 2)
        for i in range(30):
            x, y = rng.randrange(0, LW, 40), rng.randrange(0, TH, 40)
            pygame.draw.rect(s, (75, 60, 95, 255), (x + 2, y + 2, 36, 36))
            pygame.draw.rect(s, (55, 44, 72, 255), (x + 6, y + 6, 28, 28))
            if i % 4 == 0:
                pygame.draw.rect(s, (230, 190, 60, 255), (x + 16, y + 16, 8, 8))
        for x in (40, 320):
            pygame.draw.rect(s, (200, 160, 50, 255), (x - 6, 0, 12, TH))
            pygame.draw.rect(s, (255, 220, 120, 255), (x - 2, 0, 3, TH))
    return s


def make_tile(theme):
    rng = random.Random(len(theme) * 977 + 5)
    s = _surf(LW, TH)
    if theme in NEW_THEMES:
        return make_tile_new(theme, s, rng)
    if theme in ("sea", "ocean"):
        for _ in range(40 if theme == "sea" else 55):
            x, y, w = rng.uniform(-10, LW), rng.uniform(0, TH), rng.uniform(20, 70)
            col = (190, 225, 240, 120) if theme == "sea" else (150, 190, 220, 90)
            _wrap(lambda yy: pygame.draw.line(s, col, (int(x), int(yy)), (int(x + w), int(yy)), 1), y)
        if theme == "sea":
            for _ in range(6):
                x, y = rng.uniform(30, LW - 30), rng.uniform(0, TH)
                w, h = rng.uniform(40, 90), rng.uniform(26, 50)

                def isl(yy, x=x, w=w, h=h):
                    r = pygame.Rect(0, 0, int(w + 10), int(h + 8))
                    r.center = (int(x), int(yy))
                    pygame.draw.ellipse(s, (220, 205, 150, 255), r)
                    pygame.draw.ellipse(s, (40, 130, 60, 255), r.inflate(-12, -10))
                    pygame.draw.ellipse(s, (70, 165, 80, 255), r.inflate(-26, -22))
                _wrap(isl, y)
        else:
            for _ in range(5):
                x, y = rng.uniform(40, LW - 40), rng.uniform(0, TH)

                def ship(yy, x=x):
                    pygame.draw.line(s, (200, 230, 250, 110), (x, yy + 30), (x - 26, yy + 90), 2)
                    pygame.draw.line(s, (200, 230, 250, 110), (x, yy + 30), (x + 26, yy + 90), 2)
                    pygame.draw.polygon(s, (60, 66, 78, 255), [(x, yy - 34), (x + 9, yy - 18), (x + 9, yy + 26), (x, yy + 34), (x - 9, yy + 26), (x - 9, yy - 18)])
                    pygame.draw.rect(s, (90, 96, 108, 255), (x - 5, yy - 10, 10, 20))
                _wrap(ship, y)
    elif theme == "desert":
        for _ in range(3):
            y0 = rng.uniform(0, TH)
            pts = [(x, y0 + math.sin(x / 40.0 + y0) * 18) for x in range(-10, LW + 20, 20)]
            _wrap(lambda yy, pts=pts, y0=y0: pygame.draw.lines(s, (120, 60, 35, 200), False, [(px, py - y0 + yy) for px, py in pts], 10), y0)
        for _ in range(9):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            w, h = rng.uniform(40, 90), rng.uniform(30, 60)

            def mesa(yy, x=x, w=w, h=h):
                pygame.draw.ellipse(s, (90, 45, 30, 255), (x - w / 2 + 6, yy - h / 2 + 10, w, h))
                pygame.draw.ellipse(s, (170, 95, 55, 255), (x - w / 2, yy - h / 2, w, h))
                pygame.draw.ellipse(s, (200, 125, 75, 255), (x - w / 2 + 8, yy - h / 2 + 5, w - 16, h - 14))
            _wrap(mesa, y)
        for _ in range(30):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            _wrap(lambda yy, x=x: pygame.draw.line(s, (130, 70, 40, 160), (x, yy), (x + rng.uniform(-14, 14), yy + 10), 1), y)
    elif theme in ("clouds", "storm"):
        col = (255, 255, 255, 230) if theme == "clouds" else (70, 75, 98, 220)
        sh = (180, 200, 230, 170) if theme == "clouds" else (35, 38, 55, 200)
        for _ in range(10):
            x, y, w = rng.uniform(-20, LW + 20), rng.uniform(0, TH), rng.uniform(80, 170)
            _puff(s, x + 6, y + 8, w, sh, random.Random(int(x * 13 + y)))
            _puff(s, x, y, w, col, random.Random(int(x * 13 + y)))
    elif theme == "volcano":
        for _ in range(14):
            x, y, r = rng.uniform(0, LW), rng.uniform(0, TH), rng.uniform(10, 34)
            _wrap(lambda yy, x=x, r=r: pygame.draw.circle(s, (45, 20, 15, 255), (int(x), int(yy)), int(r)), y)
        for k in range(2):
            x0 = 80 + k * 190
            pts = [(x0 + math.sin(y / 60.0 + k * 2) * 40, y) for y in range(-20, TH + 21, 20)]
            pygame.draw.lines(s, (200, 50, 10, 255), False, pts, 18)
            pygame.draw.lines(s, (255, 140, 20, 255), False, pts, 10)
            pygame.draw.lines(s, (255, 230, 120, 255), False, pts, 3)
        for _ in range(4):
            x, y = rng.uniform(30, LW - 30), rng.uniform(0, TH)

            def crater(yy, x=x):
                pygame.draw.circle(s, (255, 110, 20, 120), (int(x), int(yy)), 26)
                pygame.draw.circle(s, (60, 25, 15, 255), (int(x), int(yy)), 20)
                pygame.draw.circle(s, (255, 160, 40, 255), (int(x), int(yy)), 10)
            _wrap(crater, y)
    elif theme == "arctic":
        for _ in range(12):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            r = rng.uniform(26, 60)
            pts = [(x + math.cos(a) * r * rng.uniform(0.6, 1.0), math.sin(a) * r * rng.uniform(0.5, 0.9)) for a in [i * math.pi / 4 for i in range(8)]]

            def floe(yy, pts=pts):
                pp = [(px, py + yy) for px, py in pts]
                pygame.draw.polygon(s, (170, 205, 230, 255), [(px + 3, py + 4) for px, py in pp])
                pygame.draw.polygon(s, (240, 248, 255, 255), pp)
            _wrap(floe, y)
    elif theme in ("space", "asteroid"):
        for _ in range(60):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            c = rng.randint(150, 255)
            _wrap(lambda yy, x=x, c=c: s.fill((c, c, 255, 255), (int(x), int(yy), 1, 1)), y)
        if theme == "asteroid":
            for _ in range(10):
                x, y, r = rng.uniform(0, LW), rng.uniform(0, TH), rng.uniform(8, 26)
                _wrap(lambda yy, x=x, r=r: pygame.draw.circle(s, (55, 45, 55, 255), (int(x), int(yy)), int(r)), y)
    elif theme == "fortress":
        for y in range(0, TH, 40):
            pygame.draw.line(s, (30, 32, 40, 255), (0, y), (LW, y), 2)
        for i in range(30):
            x, y = rng.randrange(0, LW, 40), rng.randrange(0, TH, 40)
            pygame.draw.rect(s, (70, 74, 88, 255), (x + 2, y + 2, 36, 36))
            pygame.draw.rect(s, (52, 55, 66, 255), (x + 6, y + 6, 28, 28))
            if i % 3 == 0:
                for k in range(3):
                    pygame.draw.line(s, (30, 30, 36, 255), (x + 9, y + 12 + k * 7), (x + 31, y + 12 + k * 7), 3)
        for x in (60, 300):
            pygame.draw.rect(s, (90, 95, 110, 255), (x - 8, 0, 16, TH))
            pygame.draw.rect(s, (120, 125, 140, 255), (x - 4, 0, 4, TH))
        for _ in range(14):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            col = (255, 60, 50, 255) if rng.random() < 0.5 else (80, 220, 255, 255)
            _wrap(lambda yy, x=x, col=col: pygame.draw.circle(s, col, (int(x), int(yy)), 3), y)
    return s


def make_tile2(theme):
    rng = random.Random(len(theme) * 31 + 2)
    s = _surf(LW, TH)
    if theme in ("sea", "ocean", "desert", "arctic", "fortress", "clouds", "storm"):
        col = {
            "sea": (255, 255, 255, 70), "ocean": (230, 240, 255, 55), "desert": (255, 190, 170, 60),
            "arctic": (255, 255, 255, 80), "fortress": (200, 205, 220, 45), "clouds": (255, 255, 255, 140),
            "storm": (40, 44, 60, 150),
        }[theme]
        for _ in range(7 if theme not in ("clouds", "storm") else 9):
            x, y, w = rng.uniform(-30, LW + 30), rng.uniform(0, TH), rng.uniform(60, 130)
            _puff(s, x, y, w, col, random.Random(int(x * 7 + y)))
    elif theme in ("jungle", "abyss", "dunes", "moon", "city"):
        col = {"jungle": (200, 255, 210, 50), "abyss": (60, 120, 200, 40), "dunes": (255, 230, 180, 50),
               "moon": (200, 200, 210, 25), "city": (120, 110, 160, 35)}[theme]
        for _ in range(6):
            x, y, w = rng.uniform(-30, LW + 30), rng.uniform(0, TH), rng.uniform(60, 130)
            _puff(s, x, y, w, col, random.Random(int(x * 7 + y)))
    elif theme in ("space", "asteroid", "nebula", "blackhole"):
        for _ in range(26):
            x, y = rng.uniform(0, LW), rng.uniform(0, TH)
            _wrap(lambda yy, x=x: s.fill((255, 255, 255, 255), (int(x), int(yy), 2, 2)), y)
    return s


class Background:
    def __init__(self, theme):
        self.theme = theme
        self.static = make_static(theme)
        self.tile = make_tile(theme)
        self.tile2 = make_tile2(theme)
        self.scroll = 0.0
        self.scroll2 = 0.0
        self.parts = []
        self.flash = 0.0
        self.bolt = None
        self.next_bolt = 3.0
        rng = random.Random(9)
        kind = {"storm": "rain", "volcano": "ember", "arctic": "snow", "sea": "sparkle",
                "ocean": "sparkle", "desert": "dust", "fortress": "dust", "dunes": "dust", "city": "rain",
                "jungle": "sparkle", "abyss": "bubble", "aurora": "snow", "moon": "dust", "factory": "ember",
                "nebula": "sparkle", "blackhole": "streak", "citadel": "ember"}.get(theme)
        self.kind = kind
        n = {"rain": 70, "ember": 40, "snow": 60, "sparkle": 30, "dust": 25, "bubble": 30, "streak": 30}.get(kind, 0)
        for _ in range(n):
            self.parts.append([rng.uniform(0, LW), rng.uniform(0, LH), rng.uniform(0.6, 1.4)])

    def update(self, dt, speed=1.0):
        self.scroll = (self.scroll + SCROLL_SPEED * dt * speed) % TH
        self.scroll2 = (self.scroll2 + SCROLL_SPEED * 1.9 * dt * speed) % TH
        k = self.kind
        for p in self.parts:
            if k == "rain":
                p[0] -= 60 * dt * p[2]
                p[1] += 520 * dt * p[2]
            elif k == "ember":
                p[0] += math.sin(p[1] * 0.03) * 20 * dt
                p[1] -= 50 * dt * p[2] - SCROLL_SPEED * dt * speed * 0.3
            elif k == "snow":
                p[0] += math.sin(p[1] * 0.02 + p[2]) * 25 * dt
                p[1] += 70 * dt * p[2] * speed
            elif k == "bubble":
                p[0] += math.sin(p[1] * 0.05 + p[2] * 3) * 15 * dt
                p[1] -= 45 * dt * p[2]
            elif k == "streak":
                dx, dy = 180 - p[0], 200 - p[1]
                L = math.hypot(dx, dy) or 1
                p[0] += dx / L * 140 * dt * p[2]
                p[1] += dy / L * 140 * dt * p[2]
                if L < 40:
                    p[0], p[1] = random.choice([(-5, random.uniform(0, LH)), (LW + 5, random.uniform(0, LH)), (random.uniform(0, LW), LH + 5)])
            else:
                p[1] += 90 * dt * p[2] * speed
            if p[1] > LH + 10:
                p[1] = -10
                p[0] = random.uniform(0, LW)
            elif p[1] < -10:
                p[1] = LH + 10
                p[0] = random.uniform(0, LW)
            if p[0] < -10:
                p[0] += LW + 20
        if self.theme == "storm":
            self.flash = max(0.0, self.flash - dt)
            self.next_bolt -= dt
            if self.next_bolt <= 0:
                self.next_bolt = random.uniform(2.5, 6.0)
                self.flash = 0.25
                x = random.uniform(30, LW - 30)
                pts = [(x, 0)]
                y = 0
                while y < LH * 0.6:
                    y += random.uniform(20, 50)
                    x += random.uniform(-30, 30)
                    pts.append((x, y))
                self.bolt = pts

    def draw(self, surf):
        surf.blit(self.static, (0, 0))
        y = int(self.scroll)
        surf.blit(self.tile, (0, y - TH))
        surf.blit(self.tile, (0, y))
        k = self.kind
        for p in self.parts:
            x, yy = int(p[0]), int(p[1])
            if k == "rain":
                pygame.draw.line(surf, (150, 170, 210), (x, yy), (x + 3, yy - 12), 1)
            elif k == "ember":
                surf.fill((255, int(120 + 100 * (p[2] - 0.6)), 40), (x, yy, 2, 2))
            elif k == "snow":
                pygame.draw.circle(surf, (255, 255, 255), (x, yy), 2 if p[2] > 1 else 1)
            elif k == "sparkle":
                surf.fill((220, 240, 255) if self.theme != "jungle" else (230, 255, 120), (x, yy, 2, 1))
            elif k == "bubble":
                pygame.draw.circle(surf, (140, 200, 255), (x, yy), 3 if p[2] > 1 else 2, 1)
            elif k == "streak":
                surf.fill((255, 200, 140), (x, yy, 2, 2))
            else:
                surf.fill((200, 170, 140) if self.theme == "desert" else (150, 155, 170), (x, yy, 1, 1))
        y2 = int(self.scroll2)
        surf.blit(self.tile2, (0, y2 - TH))
        surf.blit(self.tile2, (0, y2))
        if self.theme == "storm" and self.flash > 0:
            a = int(140 * self.flash / 0.25)
            fl = _surf(LW, LH, (200, 210, 255, a))
            surf.blit(fl, (0, 0))
            if self.bolt and self.flash > 0.12:
                pygame.draw.lines(surf, (255, 255, 220), False, self.bolt, 3)
                pygame.draw.lines(surf, (255, 255, 255), False, self.bolt, 1)


# ---------------------------------------------------------------------------
# Entities
# ---------------------------------------------------------------------------
g_player_pos = [LW * 0.5, LH * 0.8]
ROTATE_KEYS = {"pmissile", "emissile", "eneedle", "pbullet_v", "eshard", "esaw", "pbullet_c"}
_ROT_CACHE = {}


def rotated(key, vx, vy):
    ang = math.degrees(math.atan2(vx, -vy))  # 0 = up
    b = int(round(ang / 22.5)) % 16
    k = (key, b)
    img = _ROT_CACHE.get(k)
    if img is None:
        img = pygame.transform.rotate(SPRITES[key], -b * 22.5)
        _ROT_CACHE[k] = img
    return img


class Particle:
    __slots__ = ("x", "y", "vx", "vy", "life", "max_life", "r", "color")

    def __init__(self, x, y, vx, vy, life, r, color):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.life = life
        self.max_life = life
        self.r = r
        self.color = color

    def update(self, dt):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vx *= 0.98
        self.vy = self.vy * 0.98 + 20 * dt
        self.life -= dt
        return self.life > 0

    def draw(self, surf):
        t = self.life / self.max_life
        r = max(1, int(self.r * t))
        col = tuple(max(0, min(255, int(c * t + 30))) for c in self.color)
        pygame.draw.circle(surf, col, (int(self.x), int(self.y)), r)


class Bullet:
    __slots__ = ("x", "y", "vx", "vy", "r", "dmg", "key", "owner", "dead", "t", "ax", "ay",
                 "split", "home", "turn", "stop", "aimed", "maxspd", "curve", "bounce", "fx")

    def __init__(self, x, y, vx, vy, r, dmg, key, owner, ax=0.0, ay=0.0, split=None, home=0.0,
                 turn=0.0, stop=None, maxspd=0.0, curve=0.0, bounce=0, fx=None):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.r, self.dmg, self.key, self.owner = r, dmg, key, owner
        self.dead = False
        self.t = 0.0
        self.ax, self.ay = ax, ay
        self.split = split
        self.home = home
        self.turn = turn
        self.stop = stop
        self.aimed = False
        self.maxspd = maxspd
        self.curve = curve
        self.bounce = bounce
        self.fx = fx

    def update(self, dt, tx=None, ty=None):
        self.t += dt
        if self.stop:
            ts, ta, sp = self.stop
            if self.t >= ta and not self.aimed and tx is not None:
                self.vx, self.vy = aim_vec(self.x, self.y, tx, ty, sp)
                self.aimed = True
            elif ts <= self.t < ta:
                self.vx *= 0.85
                self.vy *= 0.85
        if self.home > 0 and tx is not None:
            if self.owner == "e":
                self.home -= dt
            a = math.atan2(self.vy, self.vx)
            b = math.atan2(ty - self.y, tx - self.x)
            d = (b - a + math.pi) % (2 * math.pi) - math.pi
            mx = self.turn * dt
            a += clamp(d, -mx, mx)
            sp = math.hypot(self.vx, self.vy)
            self.vx, self.vy = math.cos(a) * sp, math.sin(a) * sp
        if self.curve:
            a = self.curve * DEG * dt
            ca, sa = math.cos(a), math.sin(a)
            self.vx, self.vy = self.vx * ca - self.vy * sa, self.vx * sa + self.vy * ca
            if self.t > 3.0:
                self.curve *= 0.97
        if self.ax or self.ay:
            self.vx += self.ax * dt
            self.vy += self.ay * dt
            if self.maxspd and self.vy > self.maxspd:
                self.vy = self.maxspd
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.bounce > 0 and (self.x < 8 or self.x > LW - 8):
            self.bounce -= 1
            self.vx = -self.vx
            self.x = clamp(self.x, 8, LW - 8)
        m = 40
        if self.x < -m or self.x > LW + m or self.y < -60 or self.y > LH + m:
            self.dead = True
        return not self.dead

    def draw(self, surf):
        if self.key.split("@")[0] in ROTATE_KEYS:
            sp = rotated(self.key, self.vx, self.vy)
        else:
            sp = SPRITES[self.key]
        surf.blit(sp, (int(self.x - sp.get_width() / 2), int(self.y - sp.get_height() / 2)))


class Item:
    def __init__(self, x, y, kind, vx=0.0, vy=-40.0):
        self.x, self.y, self.kind = x, y, kind
        self.vx, self.vy = vx, vy
        self.t = 0.0
        self.dead = False
        self.r = 12 if kind not in ("C", "G") else 9
        self.pull = False

    def update(self, dt, px, py, magnet, attract):
        self.t += dt
        if not self.pull and (attract or (px is not None and dist2(self.x, self.y, px, py) < magnet * magnet)):
            self.pull = True
        if self.pull and px is not None:
            vx, vy = aim_vec(self.x, self.y, px, py, 420)
            self.x += vx * dt
            self.y += vy * dt
        else:
            self.vx *= 0.96
            self.vy = min(75.0, self.vy + 140 * dt)
            self.x += self.vx * dt + (math.sin(self.t * 3) * 18 * dt if self.kind not in ("C", "G") else 0)
            self.y += self.vy * dt
            self.x = clamp(self.x, 8, LW - 8)
        if self.y > LH + 20:
            self.dead = True
        return not self.dead

    def draw(self, surf):
        if self.kind == "C":
            sp = SPRITES["coin"]
        elif self.kind == "G":
            sp = SPRITES["coin_big"]
        else:
            sp = SPRITES["item_" + self.kind]
            pulse = 1.0 + 0.08 * math.sin(self.t * 8)
            sp = pygame.transform.scale(sp, (int(sp.get_width() * pulse), int(sp.get_height() * pulse)))
        if self.kind in ("C", "G"):
            w = max(2, int(sp.get_width() * abs(math.cos(self.t * 5))))
            sp = pygame.transform.scale(sp, (w, sp.get_height()))
        surf.blit(sp, (int(self.x - sp.get_width() / 2), int(self.y - sp.get_height() / 2)))


class Beam:
    """Telegraphed laser hazard (enemy)."""

    def __init__(self, x, y, ang, length, width, warn, active, spin=0.0, follow=None, ox=0.0, oy=0.0,
                 col=(255, 80, 200)):
        self.x, self.y, self.ang = x, y, ang
        self.length, self.width = length, width
        self.warn, self.active_t = warn, active
        self.spin = spin
        self.follow, self.ox, self.oy = follow, ox, oy
        self.col = col
        self.t = 0.0
        self.dead = False
        self.sounded = False

    @property
    def active(self):
        return self.warn <= self.t < self.warn + self.active_t

    def end(self):
        a = self.ang * DEG
        return self.x + math.cos(a) * self.length, self.y + math.sin(a) * self.length

    def update(self, dt):
        self.t += dt
        if self.follow is not None:
            if self.follow.dead:
                self.dead = True
                return False
            self.x, self.y = self.follow.x + self.ox, self.follow.y + self.oy
        if self.t >= self.warn:
            self.ang += self.spin * dt
            if not self.sounded:
                self.sounded = True
                play("beam", 0.25)
        if self.t >= self.warn + self.active_t:
            self.dead = True
        return not self.dead

    def hits(self, px, py, pr):
        if not self.active:
            return False
        ex, ey = self.end()
        return seg_dist2(px, py, self.x, self.y, ex, ey) <= (self.width * 0.5 + pr) ** 2

    def draw(self, surf, glow):
        ex, ey = self.end()
        p0, p1 = (int(self.x), int(self.y)), (int(ex), int(ey))
        if self.t < self.warn:
            if int(self.t * 14) % 2 == 0:
                pygame.draw.line(glow, self.col + (120,), p0, p1, 2)
            if self.spin:
                # arrows show which way the beam will sweep
                a = self.ang * DEG
                sgn = 1 if self.spin > 0 else -1
                nx, ny = -math.sin(a) * sgn, math.cos(a) * sgn
                dx, dy = math.cos(a), math.sin(a)
                for fr in (0.25, 0.45, 0.65):
                    cx = self.x + dx * self.length * fr
                    cy = self.y + dy * self.length * fr
                    if not (0 <= cx <= LW and 0 <= cy <= LH):
                        continue
                    tip = (cx + nx * 26, cy + ny * 26)
                    pygame.draw.polygon(glow, self.col + (200,), [tip, (cx + nx * 8 + dx * 10, cy + ny * 8 + dy * 10), (cx + nx * 8 - dx * 10, cy + ny * 8 - dy * 10)])
                    pygame.draw.line(glow, self.col + (200,), (cx, cy), (cx + nx * 10, cy + ny * 10), 3)
            return
        k = 1.0 - max(0.0, (self.t - self.warn - self.active_t + 0.15) / 0.15)
        w = max(2, int(self.width * k))
        pygame.draw.line(glow, self.col + (90,), p0, p1, w + 10)
        pygame.draw.line(surf, self.col, p0, p1, w)
        pygame.draw.line(surf, (255, 255, 255), p0, p1, max(1, w // 3))


ENEMY_STATS = {
    "scout": dict(hp=2, score=100, r=10, speed=95, coin=1),
    "zigzag": dict(hp=3, score=150, r=11, speed=105, coin=1),
    "fighter": dict(hp=4, score=200, r=12, speed=85, coin=1),
    "bomber": dict(hp=12, score=500, r=17, speed=55, coin=3),
    "diver": dict(hp=3, score=200, r=10, speed=130, coin=1),
    "heli": dict(hp=8, score=350, r=14, speed=70, coin=2),
    "turret": dict(hp=7, score=300, r=13, speed=0, coin=2),
    "mine": dict(hp=4, score=150, r=11, speed=45, coin=1),
    "sniper": dict(hp=6, score=400, r=12, speed=80, coin=2),
    "carrier": dict(hp=40, score=1500, r=26, speed=32, coin=8),
    "saucer": dict(hp=5, score=300, r=13, speed=120, coin=2),
    "rock": dict(hp=8, score=200, r=16, speed=60, coin=1),
    "pebble": dict(hp=2, score=80, r=8, speed=90, coin=0),
    "gunship": dict(hp=90, score=4000, r=30, speed=50, coin=15),
    "phoenix": dict(hp=5, score=350, r=13, speed=140, coin=2),
    "icer": dict(hp=6, score=300, r=12, speed=75, coin=2),
    "tank": dict(hp=10, score=400, r=14, speed=0, coin=2),
    "drone": dict(hp=1.5, score=80, r=8, speed=150, coin=0),
    "laserbot": dict(hp=14, score=600, r=15, speed=70, coin=3),
    "spinner": dict(hp=12, score=500, r=14, speed=45, coin=2),
    "wisp": dict(hp=4, score=250, r=11, speed=70, coin=1),
    "jelly": dict(hp=6, score=300, r=12, speed=40, coin=1),
}
HEAVY_KINDS = ("bomber", "heli", "carrier", "sniper", "tank", "laserbot", "spinner", "gunship")


class Enemy:
    boss = False

    def __init__(self, kind, x, y, hp_mul=1.0, **kw):
        st = ENEMY_STATS[kind]
        self.kind = kind
        self.x, self.y = float(x), float(y)
        self.t = 0.0
        self.dead = False
        self.flash = 0.0
        self.shoot_t = kw.get("shoot_delay", 0.6 + random.random() * 0.6)
        self.base_x = self.x
        self.phase = 0
        self.vx = kw.get("vx", 0.0)
        self.vy = kw.get("vy", 0.0)
        self.amp = kw.get("amp", 40)
        self.freq = kw.get("freq", 2.4)
        self.pattern = kw.get("pattern", "down")
        self.drop = kw.get("drop", None)
        self.hover_y = kw.get("hy", 90 + random.random() * 60)
        self.stay = kw.get("stay", 9.0)
        self.hp = st["hp"] * hp_mul
        self.max_hp = self.hp
        self.score = st["score"]
        self.coin = st["coin"]
        self.r = st["r"]
        self.sprite_key = kind
        self.speed = kw.get("speed") or st["speed"]
        self.leave = False
        self.burst_n = 0
        self.burst_t = 0.0
        self.aim_ang = 90.0
        self.lock = None
        self.cx = self.cy = self.la = 0.0
        self.hull = kw.get("hull", False)
        self.mid = kind == "gunship"
        self.entered = False

    def hurt(self, dmg):
        self.hp -= dmg
        self.flash = 0.06
        if self.hp <= 0:
            self.dead = True
            return True
        return False

    def collide(self, x, y, r):
        return dist2(x, y, self.x, self.y) <= (r + self.r) ** 2

    def update(self, dt, g):
        self.t += dt
        self.flash = max(0.0, self.flash - dt)
        p = self.pattern
        pl = g.player
        if p == "down":
            self.y += self.speed * dt
        elif p == "sine":
            self.y += self.speed * dt
            self.x = self.base_x + math.sin(self.t * self.freq) * self.amp
        elif p == "zigzag":
            self.y += self.speed * dt
            self.x += self.vx * dt
            if self.x < 18 or self.x > LW - 18:
                self.vx *= -1
                self.x = clamp(self.x, 18, LW - 18)
        elif p == "dive":
            if self.t < 0.4:
                self.y += self.speed * 0.5 * dt
            elif not self.leave:
                if self.vy == 0 and self.vx == 0:
                    self.vx, self.vy = aim_vec(self.x, self.y, pl.x, pl.y + 40, self.speed * 1.5)
                self.x += self.vx * dt
                self.y += self.vy * dt
                if self.y > pl.y - 10:
                    self.leave = True
                    self.vy = abs(self.vy) * 0.7 + 40
            else:
                self.x += self.vx * 0.4 * dt
                self.y += self.vy * dt
        elif p == "hover":
            if self.t > self.stay:
                if self.kind in ("carrier", "sniper", "gunship"):
                    self.y -= self.speed * 1.5 * dt
                else:
                    self.y += self.speed * 1.2 * dt
            elif self.y < self.hover_y:
                self.y += self.speed * dt
            else:
                self.x = self.base_x + math.sin((self.t - 1.0) * 0.8) * min(70, self.amp)
        elif p == "sweep":
            self.x += self.vx * dt
            self.y += self.speed * 0.22 * dt
            if 0 < self.x < LW:
                self.entered = True
        elif p == "ground":
            self.y += SCROLL_SPEED * dt
        elif p == "loop":
            if self.phase == 0:
                self.y += self.speed * dt
                if self.y >= self.hover_y:
                    self.phase = 1
                    side = 1 if self.x < LW / 2 else -1
                    self.cx, self.cy = self.x + side * 55, self.y
                    self.la = math.pi if side == 1 else 0.0
                    self.vx = side
            elif self.phase == 1:
                self.la += 2.0 * dt * self.vx
                self.x = self.cx + math.cos(self.la) * 55
                self.y = self.cy + math.sin(self.la) * 55
                if self.t > 5.5:
                    self.phase = 2
            else:
                self.y += self.speed * dt
        elif p == "drift":
            self.x += self.vx * dt
            self.y += self.speed * dt
        elif p == "tank":
            self.y += SCROLL_SPEED * dt
            self.x += self.vx * dt
            if self.x < 20 or self.x > LW - 20:
                self.vx *= -1
                self.x = clamp(self.x, 20, LW - 20)
        elif p == "drone":
            if self.vx == 0 and self.vy == 0:
                self.vy = self.speed
            if 0.5 < self.t < 2.3 and not pl.hidden:
                a = math.atan2(self.vy, self.vx)
                b = math.atan2(pl.y - self.y, pl.x - self.x)
                d = (b - a + math.pi) % (2 * math.pi) - math.pi
                a += clamp(d, -2.2 * dt, 2.2 * dt)
                self.vx, self.vy = math.cos(a) * self.speed, math.sin(a) * self.speed
            self.x += self.vx * dt
            self.y += self.vy * dt
        self._shoot(dt * g.frate, g)
        if self.y > LH + 50 or self.x < -60 or self.x > LW + 60 or (self.t > 3 and self.y < -90):
            if p != "sweep" or self.entered or self.t > 6:
                self.dead = True
                self.score = 0
                self.coin = 0
                self.drop = None

    def _shoot(self, dt, g):
        k = self.kind
        pl = g.player
        if k == "turret" or k == "sniper":
            self.aim_ang = aim_angle(self.x, self.y, pl.x, pl.y)
        if self.burst_n > 0:
            self.burst_t -= dt
            if self.burst_t <= 0:
                self.burst_n -= 1
                self.burst_t = 0.12
                g.aimed(self.x, self.y + 10, 190, "ebullet")
        if self.lock is not None:
            self.lock -= dt
            if self.lock <= 0:
                self.lock = None
                a = self.aim_ang * DEG
                g.eb(self.x, self.y, math.cos(a) * 330, math.sin(a) * 330, "eneedle", r=4)
        self.shoot_t -= dt
        if self.shoot_t > 0:
            return
        if self.y < 4 or self.y > LH - 150:
            self.shoot_t = 0.3
            return
        if k == "scout":
            self.shoot_t = 1.8 + random.random() * 0.8
            g.eb(self.x, self.y + 8, 0, 160, "ebullet")
        elif k == "zigzag":
            self.shoot_t = 1.4
            g.eb(self.x, self.y + 8, 0, 180, "ebullet")
        elif k == "fighter":
            self.shoot_t = 1.3
            g.aimed(self.x, self.y + 6, 170, "ebullet2")
        elif k == "bomber":
            self.shoot_t = 1.6
            g.fan(self.x, self.y + 8, 90, 80, 5, 150, "ebullet")
        elif k == "diver":
            self.shoot_t = 99
            g.eb(self.x, self.y + 8, 0, 210, "ebullet")
        elif k == "heli":
            self.shoot_t = 2.0
            self.burst_n = 3
            self.burst_t = 0.0
        elif k == "turret":
            self.shoot_t = 1.8
            a = self.aim_ang * DEG
            g.eb(self.x + math.cos(a) * 14, self.y + math.sin(a) * 14, math.cos(a) * 165, math.sin(a) * 165, "ebullet2")
        elif k == "sniper":
            self.shoot_t = 2.6
            self.lock = 0.8
        elif k == "carrier":
            self.shoot_t = 2.8
            g.fan(self.x, self.y + 20, 90, 40, 3, 130, "ebullet2")
            for side in (-1, 1):
                g.spawn_enemy("scout", self.x + side * 26, self.y + 10, pattern="sine", amp=30, speed=110, drop=None)
        elif k == "saucer":
            self.shoot_t = 0.32
            if self.phase == 1:
                a = self.t * 160
                for arm in (0, 180):
                    g.eb_ang(self.x, self.y, a + arm, 120, "ebullet3")
        elif k == "gunship":
            if self.phase == 0:
                self.phase = 1
                self.shoot_t = 1.0
                return
            self.phase += 1
            if self.phase % 3 == 0:
                self.shoot_t = 1.1
                g.ring(self.x, self.y + 10, 12, 120, "ebullet3", off=self.t * 30)
            else:
                self.shoot_t = 0.9
                g.fan(self.x, self.y + 20, 90, 70, 7, 160, "ebullet2")
                for ox in (-26, 26):
                    g.aimed(self.x + ox, self.y + 14, 180, "ebullet")
        elif k == "phoenix":
            self.shoot_t = 0.22
            if self.t > 0.4:
                g.eb(self.x, self.y, random.uniform(-30, 30), 30, "efire", ay=90, maxspd=150)
        elif k == "icer":
            self.shoot_t = 2.2
            vx, vy = aim_vec(self.x, self.y, pl.x, pl.y, 130)
            g.eb(self.x, self.y + 8, vx, vy, "eshard", r=5, split=(0.6, 3, "eshard", 140, 50))
        elif k == "tank":
            self.shoot_t = 2.3
            self.burst_n = 3
            self.burst_t = 0.0
        elif k == "drone":
            self.shoot_t = 99
            if self.t > 0.6:
                g.aimed(self.x, self.y, 200, "ebullet")
            else:
                self.shoot_t = 0.7 - self.t
        elif k == "laserbot":
            self.shoot_t = 4.2
            g.beam(self.x, self.y + 16, 90, LH, 14, 1.1, 0.9, follow=self, oy=16, col=(255, 60, 200))
            self.stay += 1.0
        elif k == "spinner":
            self.shoot_t = 0.3
            a = self.t * 110
            for arm in range(4):
                g.eb_ang(self.x, self.y, a + arm * 90, 115, "ebullet2")
        elif k == "wisp":
            self.shoot_t = 1.9
            g.ring(self.x, self.y, 5, 140, "ecyan", off=random.uniform(0, 72), stop=(0.35, 0.9, 190))
        elif k == "jelly":
            self.shoot_t = 2.6
            g.aimed(self.x, self.y + 10, 130, "ebullet3")
        else:
            self.shoot_t = 99

    def draw(self, surf):
        sp = SPRITES[self.sprite_key]
        x, y = int(self.x - sp.get_width() / 2), int(self.y - sp.get_height() / 2)
        if self.hull:
            pygame.draw.polygon(surf, (60, 66, 78), [(self.x, self.y - 30), (self.x + 16, self.y - 12), (self.x + 16, self.y + 22), (self.x, self.y + 32), (self.x - 16, self.y + 22), (self.x - 16, self.y - 12)])
        if self.flash > 0:
            surf.blit(flash_sprite(self.sprite_key, (90, 90, 90)), (x, y))
        else:
            surf.blit(sp, (x, y))
        if self.kind == "turret":
            a = self.aim_ang * DEG
            pygame.draw.line(surf, (40, 40, 45), (self.x, self.y), (self.x + math.cos(a) * 16, self.y + math.sin(a) * 16), 5)
            pygame.draw.circle(surf, (170, 70, 60), (int(self.x), int(self.y)), 5)
        elif self.kind == "heli":
            a = self.t * 25
            for k in (0, math.pi / 2):
                dx, dy = math.cos(a + k) * 18, math.sin(a + k) * 18
                pygame.draw.line(surf, (30, 30, 30), (self.x - dx, self.y - 2 - dy), (self.x + dx, self.y - 2 + dy), 2)
        elif self.kind == "sniper" and self.lock is not None:
            a = self.aim_ang * DEG
            if int(self.lock * 20) % 2 == 0:
                pygame.draw.line(surf, (255, 40, 40), (self.x, self.y), (self.x + math.cos(a) * 700, self.y + math.sin(a) * 700), 1)
        elif self.kind == "mine":
            if int(self.t * 4) % 2 == 0:
                pygame.draw.circle(surf, (255, 200, 80), (int(self.x), int(self.y)), 3)
        elif self.kind == "tank":
            a = aim_angle(self.x, self.y, g_player_pos[0], g_player_pos[1]) * DEG
            pygame.draw.line(surf, (60, 55, 40), (self.x, self.y), (self.x + math.cos(a) * 17, self.y + math.sin(a) * 17), 5)
            pygame.draw.circle(surf, (120, 105, 65), (int(self.x), int(self.y)), 7)


class Boss(Enemy):
    boss = True

    def __init__(self, num, hp_mul=1.0):
        bd = BOSS_DEFS[num]
        self.num = num
        self.kind = "boss%d" % num
        self.name = bd["name"]
        self.x, self.y = LW * 0.5, -70.0
        self.t = 0.0
        self.dead = False
        self.flash = 0.0
        self.hp = bd["hp"] * hp_mul
        self.max_hp = self.hp
        self.score = 5000 + num * 2500
        self.coin = 40 + num * 6
        self.sprite_key = self.kind
        sp = SPRITES[self.sprite_key]
        self.rx, self.ry = sp.get_width() * 0.40, sp.get_height() * 0.38
        self.r = max(self.rx, self.ry)
        self.ty = bd["y"]
        self.vx = bd["vx"]
        self.nphases = bd["phases"]
        self.phase = 0  # 0 entering
        self.tm = {}
        self.dt = 0.0
        self.drop = None
        self.invuln = 0.0
        self.dying = 0.0
        self.mid = False
        self.hull = False
        self.dash = 0.0
        self.pt = 0.0
        self.pattern = "boss"
        self.hold = 0.0
        self.coin = 0
        self.lock = None
        self.burst_n = 0

    def collide(self, x, y, r):
        dx = (x - self.x) / (self.rx + r)
        dy = (y - self.y) / (self.ry + r)
        return dx * dx + dy * dy <= 1.0

    def hurt(self, dmg):
        if self.phase == 0 or self.invuln > 0 or self.dying > 0:
            return False
        self.hp -= dmg
        self.flash = 0.05
        if self.hp <= 0:
            self.hp = 0
            return True
        return False

    def every(self, key, interval, first=None):
        t = self.tm.get(key)
        if t is None:
            t = interval * 0.5 if first is None else first
        t -= self.dt
        if t <= 0:
            self.tm[key] = max(0.02, t + interval)
            return True
        self.tm[key] = t
        return False

    def update(self, dt, g):
        self.t += dt
        self.dt = dt
        self.flash = max(0.0, self.flash - dt)
        self.invuln = max(0.0, self.invuln - dt)
        if self.phase == 0:
            self.y += 60 * dt
            if self.y >= self.ty:
                self.y = self.ty
                self.phase = 1
                self.pt = 0.0
            return
        self.pt += dt
        self.dt = dt * g.frate
        # phase transitions
        ratio = self.hp / max(1, self.max_hp)
        want = 1
        if self.nphases == 2 and ratio < 0.5:
            want = 2
        elif self.nphases == 3:
            want = 3 if ratio < 0.33 else 2 if ratio < 0.66 else 1
        if want > self.phase:
            self.phase = want
            self.pt = 0.0
            self.tm.clear()
            self.invuln = 1.0
            g.phase_change(self)
        # movement
        spd = self.vx * (1.0 + 0.25 * (self.phase - 1))
        if self.dash > 0:
            self.dash -= dt
            spd *= 2.6
        if self.hold > 0:
            self.hold -= dt
            spd *= 0.25
        self.x += spd * dt
        margin = min(LW / 2 - 10, self.rx + 10)
        if self.x < margin or self.x > LW - margin:
            self.vx *= -1
            self.x = clamp(self.x, margin, LW - margin)
        self.y = self.ty + math.sin(self.t * 1.3) * 10
        getattr(self, "atk%d" % self.num)(g, self.phase)

    # --- attack patterns ---
    def atk1(self, g, ph):  # CRIMSON HAWK
        x, y = self.x, self.y + 24
        if ph == 1:
            if self.every("fan", 0.9):
                g.fan(x, y, 90, 50, 3, 160, "ebullet2")
            if self.every("aim", 1.5):
                g.aimed(x, y, 170, "ebullet")
        else:
            if self.every("fan", 0.6):
                g.fan(x, y, 90, 90, 6, 175, "ebullet2")
            if self.every("aim", 1.6):
                g.aimed(x, y, 190, "ebullet", n=3, spread=16)
            if self.every("dash", 3.0):
                self.dash = 0.8

    def atk2(self, g, ph):  # SAND SCORPION - sprinklers
        x, y = self.x, self.y + 30
        if ph == 1:
            if self.every("spr", 0.09):
                g.eb_ang(x, y, 90 + 60 * math.sin(self.t * 1.7), 170, "ebullet2")
            if self.every("aim", 2.0):
                g.aimed(x, y, 200, "ebullet", n=3, spread=12)
        else:
            if self.every("spr", 0.11):
                a = 55 * math.sin(self.t * 2.0)
                g.eb_ang(x - 30, y, 90 + a, 175, "ebullet2")
                g.eb_ang(x + 30, y, 90 - a, 175, "ebullet2")
            if self.every("ring", 1.8):
                g.ring(x, self.y - 30, 14, 130, "ebullet3", off=self.t * 40)

    def atk3(self, g, ph):  # SKY WHALE
        x, y = self.x, self.y + 20
        if ph == 1:
            if self.every("ring", 1.6):
                g.ring(x, y, 14, 115, "ebullet3", off=self.t * 25)
            if self.every("drones", 4.0, 2.0):
                for side in (-1, 1):
                    g.spawn_enemy("scout", x + side * 70, y, pattern="sine", amp=30, speed=110, drop=None)
            if self.every("aim", 2.2):
                g.aimed(x, y + 20, 170, "ebullet2", n=2, spread=10)
        else:
            if self.every("ring", 1.2):
                g.ring(x, y, 16, 120, "ebullet3", off=(self.t * 37) % 360)
            if self.every("bomb", 2.0):
                for ox in (-50, 50):
                    g.eb(x + ox, y + 20, ox * 0.6, 110, "ebig", r=9, split=(0.9, 8, "ebullet", 140, 0))

    def atk4(self, g, ph):  # THUNDERBIRD - lightning columns
        x, y = self.x, self.y + 20
        px = g.player.x
        if ph == 1:
            if self.every("bolt", 2.4, 1.2):
                g.beam(px, 0, 90, LH, 26, 0.85, 0.35, col=(255, 240, 90))
            if self.every("fan", 1.0):
                g.fan(x, y, 90, 40, 3, 170, "ebullet")
        else:
            if self.every("bolt", 2.1, 0.8):
                for ox in (-75, 0, 75):
                    g.beam(clamp(px + ox, 10, LW - 10), 0, 90, LH, 24, 0.9, 0.35, col=(255, 240, 90))
            if self.every("aim", 0.55):
                g.aimed(x, y, 230, "ebullet")
            if self.every("ring", 3.0):
                g.ring(x, y, 10, 130, "ebullet2")

    def atk5(self, g, ph):  # LEVIATHAN
        cx = self.x
        turrets = [(cx - 60, self.y + 4), (cx - 30, self.y + 4), (cx + 30, self.y + 4), (cx + 60, self.y + 4)]
        if ph == 1:
            if self.every("tur", 0.55):
                i = int(self.t / 0.55) % 4
                tx, ty = turrets[i]
                g.aimed(tx, ty + 12, 175, "ebullet2")
            if self.every("fan", 2.4):
                g.fan(cx, self.y + 40, 90, 100, 9, 150, "ebullet")
        else:
            if self.every("tur", 1.0):
                for tx, ty in turrets:
                    g.aimed(tx, ty + 12, 180, "ebullet2")
            if self.every("msl", 1.9):
                for ox in (-80, 80):
                    g.eb(cx + ox, self.y + 10, ox * 0.5, 60, "emissile", r=5, home=1.6, turn=1.8)
            if self.every("wall", 3.2, 1.5):
                g.wall(self.y + 40, 110)

    def atk6(self, g, ph):  # MAGMA DRAKE
        x, y = self.x, self.y + 40
        if ph == 1:
            if self.every("meteor", 0.4):
                g.eb(random.uniform(10, LW - 10), -10, random.uniform(-20, 20), 60, "efire", ay=110, maxspd=260)
            if self.every("aim", 1.3):
                g.aimed(x, y, 190, "efire", n=3, spread=14)
        else:
            if self.every("spiral", 0.08):
                a = self.t * 210
                g.eb_ang(x, self.y, a, 140, "efire")
                g.eb_ang(x, self.y, a + 180, 140, "efire")
            if self.every("meteor", 0.6):
                g.eb(random.uniform(10, LW - 10), -10, 0, 60, "efire", ay=110, maxspd=240)

    def atk7(self, g, ph):  # FROST FORTRESS
        x, y = self.x, self.y + 30
        if ph == 1:
            if self.every("shard", 1.1):
                for off in (-25, 0, 25):
                    a = (aim_angle(x, y, g.player.x, g.player.y) + off) * DEG
                    g.eb(x, y, math.cos(a) * 130, math.sin(a) * 130, "eshard", r=5, split=(0.7, 3, "eshard", 150, 40))
            if self.every("ring", 2.6):
                g.ring(x, self.y, 12, 95, "ebullet3")
        else:
            if self.every("wall", 2.3, 1.0):
                g.wall(self.y + 50, 105, spr="eshard")
            if self.every("big", 1.4):
                vx, vy = aim_vec(x, y, g.player.x, g.player.y, 120)
                g.eb(x, y, vx, vy, "ebig", r=9, split=(0.8, 8, "eshard", 140, 0))

    def atk8(self, g, ph):  # STAR MANTIS
        x, y = self.x, self.y + 20
        if ph == 1:
            if self.every("spiral", 0.1):
                a = self.t * 150
                g.eb_ang(x, y, a, 145, "ebullet3")
                g.eb_ang(x, y, a + 180, 145, "ebullet3")
            if self.every("aim", 2.0):
                g.aimed(x, y, 190, "ebullet", n=3, spread=14)
        elif ph == 2:
            if self.every("beam", 5.5, 0.5):
                # straight down first, then sweeps toward the player's side: cross it during the warning
                spin = 36 if g.player.x < x else -36
                g.beam(x, y, 90, 760, 14, 1.2, 2.2, spin=spin, follow=self, oy=20)
                self.hold = 3.4
            if self.every("spiral", 0.16):
                g.eb_ang(x, y, -self.t * 120, 130, "ebullet3")
            if self.every("aim", 1.6):
                g.aimed(x, y, 200, "ebullet2", n=2, spread=10)
        else:
            if self.every("beam", 6.0, 0.5):
                # two beams close in from the sides: stay below the boss
                g.beam(x, y, 45, 760, 12, 1.2, 2.6, spin=14, follow=self, oy=20)
                g.beam(x, y, 135, 760, 12, 1.2, 2.6, spin=-14, follow=self, oy=20)
                self.hold = 3.8
            if self.every("aim", 1.2):
                g.aimed(x, y, 200, "ebullet", n=3, spread=12)
            if self.every("ring", 2.4):
                g.ring(x, y, 12, 120, "ebullet3", off=self.t * 50)

    def atk9(self, g, ph):  # VOID CORE
        x, y = self.x, self.y
        if ph == 1:
            if self.every("flower", 0.13):
                a = self.t * 90
                for k in range(5):
                    g.eb_ang(x, y, a + k * 72, 130, "ebullet3")
        elif ph == 2:
            if self.every("stop", 1.5):
                for k in range(12):
                    a = (k * 30 + self.t * 20) * DEG
                    g.eb(x, y, math.cos(a) * 170, math.sin(a) * 170, "ebullet2", stop=(0.5, 1.1, 210))
            if self.every("rocks", 3.0):
                g.spawn_enemy("rock", random.uniform(40, LW - 40), -20, pattern="drift", vx=random.uniform(-30, 30), drop=None)
        else:
            if self.every("spiral", 0.07):
                a = self.t * 170
                for k in range(3):
                    g.eb_ang(x, y, a + k * 120, 140, "ebullet3")
            if self.every("ring", 1.8):
                g.ring(x, y, 16, 110, "ebullet2", off=self.t * 33)

    def atk10(self, g, ph):  # EMPEROR DREADNOUGHT
        cx, y = self.x, self.y
        turrets = [(cx - 88, y - 8), (cx - 50, y - 8), (cx + 50, y - 8), (cx + 88, y - 8)]
        if ph == 1:
            if self.every("tur", 1.0):
                for tx, ty in turrets:
                    g.aimed(tx, ty + 18, 175, "ebullet2")
            if self.every("fan", 2.2):
                g.fan(cx, y + 50, 90, 110, 9, 150, "ebullet")
            if self.every("wall", 3.6, 2.0):
                g.wall(y + 60, 110)
        elif ph == 2:
            if self.every("beam", 6.5, 0.6):
                # side cannons fire straight down, then sweep outward: get between them
                g.beam(cx - 88, y, 90, 760, 12, 1.2, 3.0, spin=14, follow=self, ox=-88)
                g.beam(cx + 88, y, 90, 760, 12, 1.2, 3.0, spin=-14, follow=self, ox=88)
                self.hold = 4.3
            if self.every("spiral", 0.12):
                g.eb_ang(cx, y + 30, self.t * 140, 135, "ebullet3")
            if self.every("msl", 2.4):
                for ox in (-50, 50):
                    g.eb(cx + ox, y, ox * 0.6, 50, "emissile", r=5, home=1.6, turn=1.8)
        else:
            if self.every("spiral", 0.09):
                a = self.t * 190
                for k in range(3):
                    g.eb_ang(cx, y + 30, a + k * 120, 145, "ebullet3")
            if self.every("aim", 1.0):
                g.aimed(cx, y + 40, 220, "ebullet", n=3, spread=14)
            if self.every("bomb", 2.6):
                for ox in (-88, 88):
                    g.eb(cx + ox, y, 0, 120, "ebig", r=9, split=(0.8, 8, "ebullet2", 140, 0))
            if self.every("dash", 4.0):
                self.dash = 0.6

    # ----- v2.1 bosses -----
    def _geyser(self, g, x):
        g.beam(clamp(x, 14, LW - 14), LH + 10, -90, 330, 30, 0.95, 0.45, col=(255, 200, 90))

    def atk11(self, g, ph):  # DUNE WORM
        x, y = self.x, self.y + 40
        px = g.player.x
        if ph == 1:
            if self.every("fan", 1.0):
                g.fan(x, y, 90, 70, 5, 165, "ebullet2")
            if self.every("gey", 2.4, 1.5):
                self._geyser(g, px)
            if self.every("aim", 1.7):
                g.aimed(x, y, 200, "ebullet", n=3, spread=12)
        else:
            if self.every("spiral", 0.1):
                a = self.t * 170
                g.eb_ang(x, y, a, 140, "ebullet2")
                g.eb_ang(x, y, a + 180, 140, "ebullet2")
            if self.every("gey", 2.6, 1.0):
                self._geyser(g, px)
                self._geyser(g, px + random.choice((-1, 1)) * 95)
            if self.every("aim", 1.5):
                g.aimed(x, y, 210, "ebullet", n=3, spread=14)
            if self.every("dash", 4.0):
                self.dash = 0.7

    def atk12(self, g, ph):  # NEON SENTINEL
        x, y = self.x, self.y + 30
        p = g.player
        if ph == 1:
            if self.every("hlaser", 3.2, 1.6):
                g.beam(0, p.y, 0, LW, 14, 1.15, 0.5, col=(0, 255, 255))
            if self.every("ring", 1.4):
                g.ring(x, y, 14, 120, "ecyan", off=self.t * 30)
            if self.every("aim", 1.1):
                g.aimed(x, y, 200, "ebullet3")
        else:
            if self.every("grid", 4.6, 1.0):
                for ox in (-110, 110):
                    g.beam(clamp(p.x + ox, 10, LW - 10), 0, 90, LH, 12, 1.2, 0.8, col=(255, 40, 200))
                g.beam(0, p.y, 0, LW, 14, 1.35, 0.6, col=(0, 255, 255))
                self.hold = 2.0
            if self.every("ring", 1.15):
                g.ring(x, y, 16, 120, "ecyan", off=-self.t * 40)
            if self.every("aim", 1.3):
                g.aimed(x, y, 210, "ebullet3", n=3, spread=12)

    def atk13(self, g, ph):  # JUNGLE HYDRA
        heads = [(self.x - 56, self.y + 40), (self.x, self.y + 40), (self.x + 56, self.y + 40)]
        if ph == 1:
            if self.every("head", 0.45):
                i = int(self.t / 0.45) % 3
                hx, hy = heads[i]
                g.aimed(hx, hy, 190, "egreen")
            if self.every("fan", 2.0):
                g.fan(self.x, self.y + 40, 90, 90, 7, 150, "ebullet2")
        elif ph == 2:
            if self.every("vine", 2.8, 1.2):
                g.wall(self.y + 60, 110, "egreen")
            if self.every("spiral", 0.14):
                g.eb_ang(heads[0][0], heads[0][1], self.t * 130, 130, "egreen")
                g.eb_ang(heads[2][0], heads[2][1], -self.t * 130, 130, "egreen")
            if self.every("aim", 1.6):
                g.aimed(heads[1][0], heads[1][1], 200, "ebullet", n=3, spread=14)
        else:
            if self.every("spiral", 0.11):
                for i, (hx, hy) in enumerate(heads):
                    g.eb_ang(hx, hy, self.t * (120 if i != 1 else -150) + i * 120, 135, "egreen")
            if self.every("ring", 1.9):
                g.ring(self.x, self.y + 30, 14, 115, "ebullet2", off=self.t * 20)
            if self.every("aim", 2.0):
                g.aimed(heads[1][0], heads[1][1], 210, "ebullet", n=5, spread=11)

    def atk14(self, g, ph):  # ABYSS KRAKEN
        x, y = self.x, self.y + 44
        if ph == 1:
            if self.every("curl", 0.24):
                side = 1 if int(self.t / 0.24) % 2 else -1
                g.eb_ang(x + side * 30, y, 90 + side * 40, 130, "ebullet3", curve=-side * 32)
            if self.every("aim", 1.5):
                g.aimed(x, y, 190, "ebullet2", n=2, spread=10)
        elif ph == 2:
            if self.every("ink", 1.9):
                vx, vy = aim_vec(x, y, g.player.x, g.player.y, 110)
                g.eb(x, y, vx, vy, "ebig", r=9, split=(0.9, 10, "ebullet3", 130, 0))
            if self.every("tent", 0.55):
                sgn = 1 if int(self.t / 0.55) % 2 else -1
                g.fan(x, y, 90, 120, 6, 125, "ebullet2", curve=sgn * 22)
        else:
            if self.every("spiral", 0.12):
                a = self.t * 100
                for k in range(4):
                    g.eb_ang(x, self.y, a + k * 90, 125, "ebullet3", curve=22)
            if self.every("ink", 2.4):
                for ox in (-50, 50):
                    vx, vy = aim_vec(x + ox, y, g.player.x, g.player.y, 105)
                    g.eb(x + ox, y, vx, vy, "ebig", r=9, split=(1.0, 8, "ebullet2", 130, 0))

    def atk15(self, g, ph):  # AURORA SERAPH
        x, y = self.x, self.y + 20
        if ph == 1:
            if self.every("curt", 0.13):
                a = 30 * math.sin(self.t * 1.1)
                g.eb_ang(x - 60, y, 90 + a, 130, "egreen", curve=18)
                g.eb_ang(x + 60, y, 90 - a, 130, "ecyan", curve=-18)
            if self.every("stop", 2.0):
                g.ring(x, y, 10, 160, "ebullet3", off=self.t * 17, stop=(0.45, 1.05, 200))
        else:
            if self.every("wing", 0.09):
                d = 40 + 30 * math.sin(self.t * 1.3)
                g.eb_ang(x, y, 90 - d, 135, "egreen", curve=14)
                g.eb_ang(x, y, 90 + d, 135, "ecyan", curve=-14)
            if self.every("stop", 1.6):
                g.ring(x, y, 14, 170, "ebullet3", off=self.t * 23, stop=(0.45, 1.05, 210))
            if self.every("aim", 1.4):
                g.aimed(x, y, 210, "ebullet", n=3, spread=12)

    def atk16(self, g, ph):  # LUNAR TITAN
        x, y = self.x, self.y + 50
        p = g.player

        def boulder(ox):
            bx = x + ox
            vx = clamp((p.x - bx) / 1.7, -140, 140)
            g.eb(bx, y, vx, -170, "ebig", r=9, ay=230, maxspd=260, split=(1.7, 6, "ebullet2", 120, 0))
        if ph == 1:
            if self.every("lob", 1.3):
                boulder(-62 if int(self.t / 1.3) % 2 else 62)
            if self.every("ring", 2.0):
                g.ring(x, self.y, 12, 120, "ebullet2", off=self.t * 15)
            if self.every("aim", 1.6):
                g.aimed(x, y, 190, "ebullet", n=3, spread=12)
        else:
            if self.every("meteor", 0.3):
                g.eb(random.uniform(10, LW - 10), -10, random.uniform(-15, 15), 60, "ebullet2", ay=150, maxspd=270)
            if self.every("lob", 1.05):
                boulder(random.choice((-62, 62)))
            if self.every("aim", 1.3):
                g.aimed(x, y, 210, "ebullet", n=3, spread=12)
            if self.every("dash", 3.5):
                self.dash = 0.6

    def atk17(self, g, ph):  # FORGE OVERLORD
        x, y = self.x, self.y + 30
        if ph == 1:
            if self.every("saw", 1.7):
                for side in (-1, 1):
                    g.eb(x + side * 56, self.y, side * 110, 115, "esaw", r=9, bounce=3)
            if self.every("fan", 1.3):
                g.fan(x, y + 20, 90, 60, 5, 165, "ebullet2")
        elif ph == 2:
            if self.every("press", 2.6, 1.0):
                g.wall(self.y + 60, 120, "ebullet2")
            if self.every("saw", 2.1):
                side = random.choice((-1, 1))
                g.eb(x + side * 56, self.y, side * 130, 120, "esaw", r=9, bounce=4)
            if self.every("aim", 1.2):
                g.aimed(x, y, 210, "ebullet", n=2, spread=10)
        else:
            if self.every("beam", 6.5, 0.6):
                g.beam(x - 56, self.y, 90, 760, 12, 1.2, 3.0, spin=13, follow=self, ox=-56)
                g.beam(x + 56, self.y, 90, 760, 12, 1.2, 3.0, spin=-13, follow=self, ox=56)
                self.hold = 4.3
            if self.every("saw", 1.9):
                for side in (-1, 1):
                    g.eb(x + side * 56, self.y, side * 120, 120, "esaw", r=9, bounce=3)
            if self.every("spiral", 0.13):
                g.eb_ang(x, y, self.t * 150, 130, "ebullet2")

    def _teleport(self, g):
        g.burst(self.x, self.y, 30, (190, 90, 255), 200, 0.5, 4)
        margin = self.rx + 14
        nx = random.uniform(margin, LW - margin)
        if abs(nx - self.x) < 60:
            nx = LW - nx
        self.x = clamp(nx, margin, LW - margin)
        g.burst(self.x, self.y, 30, (255, 120, 255), 200, 0.5, 4)
        self.flash = 0.2
        play("laser", 0.3)

    def atk18(self, g, ph):  # VOID WRAITH
        x, y = self.x, self.y + 20
        tp = {1: 4.0, 2: 3.2, 3: 2.6}[ph]
        if self.every("tp", tp, tp * 0.7):
            self._teleport(g)
            g.ring(self.x, self.y + 20, 14 + ph * 2, 170, "ebullet3", off=random.uniform(0, 30), stop=(0.4, 1.0 + ph * 0.1, 200))
        if ph == 1:
            if self.every("spiral", 0.16):
                g.eb_ang(x, y, self.t * 140, 130, "ebullet3", curve=25)
        elif ph == 2:
            if self.every("spiral", 0.14):
                g.eb_ang(x, y, self.t * 140, 130, "ebullet3", curve=25)
                g.eb_ang(x, y, self.t * 140 + 180, 130, "ebullet3", curve=25)
            if self.every("aim", 1.5):
                g.aimed(x, y, 210, "ebullet", n=3, spread=12)
        else:
            if self.every("spiral", 0.1):
                a = self.t * 120
                for k in range(4):
                    g.eb_ang(x, y, a + k * 90, 125, "ebullet3", curve=(36 if k % 2 else -36))
            if self.every("aim", 1.8):
                g.aimed(x, y, 220, "ebullet", n=3, spread=12)

    def atk19(self, g, ph):  # EVENT HORIZON
        x, y = self.x, self.y
        g.pull = (x, y, 22.0 * ph)
        if ph == 1:
            if self.every("arms", 0.11):
                a = self.t * 110
                for k in range(3):
                    g.eb_ang(x, y, a + k * 120, 120, "ebullet3", curve=28)
            if self.every("aim", 1.6):
                g.aimed(x, y + 30, 200, "ebullet2", n=2, spread=10)
        elif ph == 2:
            if self.every("ring", 1.6):
                g.ring(x, y, 18, 105, "ebullet2", off=self.t * 21, curve=-24)
            if self.every("beam", 5.6, 0.8):
                spin = 34 if g.player.x < x else -34
                g.beam(x, y + 30, 90, 760, 14, 1.25, 2.2, spin=spin, follow=self, oy=30, col=(255, 160, 60))
                self.hold = 3.5
            if self.every("aim", 1.4):
                g.aimed(x, y + 30, 210, "ebullet", n=3, spread=12)
        else:
            if self.every("arms", 0.09):
                a = self.t * 130
                for k in range(4):
                    g.eb_ang(x, y, a + k * 90, 125, "ebullet3", curve=30)
            if self.every("ring", 2.2):
                g.ring(x, y, 16, 110, "ebullet2", off=self.t * 13, curve=-20)
            if self.every("beam", 6.8, 1.5):
                g.beam(x, y + 30, 50, 760, 12, 1.25, 2.6, spin=12, follow=self, oy=30, col=(255, 160, 60))
                g.beam(x, y + 30, 130, 760, 12, 1.25, 2.6, spin=-12, follow=self, oy=30, col=(255, 160, 60))
                self.hold = 3.9

    def atk20(self, g, ph):  # OMEGA EMPEROR
        cx, y = self.x, self.y
        p = g.player
        cannons = [(cx - 96, y - 6), (cx - 60, y - 6), (cx + 60, y - 6), (cx + 96, y - 6)]
        if ph == 1:
            if self.every("can", 0.95):
                for tx, ty in cannons:
                    g.aimed(tx, ty + 14, 185, "ebullet2")
            if self.every("fan", 2.2):
                g.fan(cx, y + 60, 90, 120, 11, 150, "ebullet")
            if self.every("saw", 3.0):
                for side in (-1, 1):
                    g.eb(cx + side * 96, y, side * 120, 110, "esaw", r=9, bounce=2)
        elif ph == 2:
            if self.every("hlaser", 4.2, 1.2):
                g.beam(0, p.y, 0, LW, 14, 1.2, 0.5, col=(255, 60, 80))
            if self.every("curt", 0.15):
                a = 30 * math.sin(self.t * 1.2)
                g.eb_ang(cx - 96, y, 90 + a, 130, "egreen", curve=16)
                g.eb_ang(cx + 96, y, 90 - a, 130, "ecyan", curve=-16)
            if self.every("stop", 2.2):
                g.ring(cx, y + 40, 14, 170, "ebullet3", off=self.t * 19, stop=(0.45, 1.05, 210))
            if self.every("msl", 2.6):
                for ox in (-60, 60):
                    g.eb(cx + ox, y, ox * 0.6, 50, "emissile", r=5, home=1.6, turn=1.8)
        else:
            g.pull = (cx, y, 30.0)
            if self.every("spiral", 0.085):
                a = self.t * 180
                for k in range(3):
                    g.eb_ang(cx, y + 40, a + k * 120, 140, "ebullet3")
            if self.every("ink", 2.5):
                for ox in (-96, 96):
                    g.eb(cx + ox, y, 0, 120, "ebig", r=9, split=(0.8, 8, "ebullet2", 140, 0))
            if self.every("beam", 7.2, 1.5):
                g.beam(cx - 96, y, 90, 760, 12, 1.2, 3.0, spin=13, follow=self, ox=-96)
                g.beam(cx + 96, y, 90, 760, 12, 1.2, 3.0, spin=-13, follow=self, ox=96)
                self.hold = 4.3
            if self.every("aim", 1.7):
                g.aimed(cx, y + 50, 220, "ebullet", n=5, spread=10)

    def draw(self, surf):
        sp = SPRITES[self.sprite_key]
        x, y = int(self.x - sp.get_width() / 2), int(self.y - sp.get_height() / 2)
        if self.dying > 0 and int(self.dying * 20) % 2 == 0:
            surf.blit(flash_sprite(self.sprite_key, (160, 70, 20)), (x, y))
        elif self.invuln > 0 and int(self.invuln * 16) % 2 == 0:
            surf.blit(flash_sprite(self.sprite_key, (140, 140, 140)), (x, y))
        elif self.flash > 0 and int(self.t * 30) % 2 == 0:
            surf.blit(flash_sprite(self.sprite_key, (70, 70, 70)), (x, y))
        else:
            surf.blit(sp, (x, y))
        if self.num == 9:
            for k in range(6):
                a = self.t * 1.6 + k * math.pi / 3
                ox, oy = math.cos(a) * 70, math.sin(a) * 70
                pygame.draw.circle(surf, (200, 120, 255), (int(self.x + ox), int(self.y + oy)), 6)
                pygame.draw.circle(surf, (255, 230, 255), (int(self.x + ox), int(self.y + oy)), 3)
        if self.num == 19:
            for k in range(10):
                a = -self.t * 2.4 + k * math.pi / 5
                rr = 52 + 10 * math.sin(self.t * 3 + k)
                pygame.draw.circle(surf, (255, 190, 110), (int(self.x + math.cos(a) * rr), int(self.y + math.sin(a) * rr * 0.35)), 3)
        if self.phase >= 2 and self.dying <= 0:
            # damage sparks
            if random.random() < 0.3:
                pygame.draw.circle(surf, (255, 200, 80), (int(self.x + random.uniform(-self.rx, self.rx)), int(self.y + random.uniform(-self.ry, self.ry))), 2)


def _fire_nova(pl, g, x, y, w):
    pl.fire_t = 0.17
    angs = {1: [-5, 0, 5], 2: [-9, -3, 3, 9], 3: [-12, -6, 0, 6, 12], 4: [-18, -12, -6, 0, 6, 12, 18],
            5: [-24, -18, -12, -6, 0, 6, 12, 18, 24]}[w]
    for a in angs:
        r = (a - 90) * DEG
        g.pb(x, y, math.cos(r) * 500, math.sin(r) * 500, "pbullet_h", dmg=1.7, r=5)
    play("shot", 0.12)


def _fire_aegis(pl, g, x, y, w):
    pl.fire_t = 0.09
    offs = {1: [-5, 5], 2: [-8, 0, 8], 3: [-11, -4, 4, 11], 4: [-12, -6, 0, 6, 12], 5: [-14, -7, 0, 7, 14]}[w]
    for o in offs:
        g.pb(x + o, y, 0, -580, "pbullet_a", dmg=1.2, r=3)
    if w >= 4:
        for sd in (-1, 1):
            g.pb(x + sd * 16, y + 6, sd * 110, -540, "pbullet_a", dmg=1.1, r=3)
    if w >= 5:
        for sd in (-1, 1):
            g.pb(x + sd * 20, y + 8, sd * 230, -480, "pbullet_a", dmg=1.0, r=3)
    play("shot", 0.12)


def _fire_chrono(pl, g, x, y, w):
    pl.fire_t = 0.055
    pl.shots_n += 1
    offs = {1: [0], 2: [-4, 4], 3: [-7, 0, 7], 4: [-10, -3, 3, 10], 5: [-12, -6, 0, 6, 12]}[w]
    for o in offs:
        g.pb(x + o, y, 0, -720, "pbullet_c", dmg=0.75, r=3)
    if w >= 2 and pl.shots_n % 3 == 0:
        for sd in (-1, 1):
            g.pb(x + sd * 12, y + 6, sd * 140, -420, "pbullet_c", dmg=0.9, r=3, home=1.0, turn=7.0)
    if pl.shots_n % 2 == 0:
        play("shot", 0.1)


def _fire_storm(pl, g, x, y, w):
    pl.fire_t = 0.11
    angs = {1: [0], 2: [-4, 4], 3: [-8, 0, 8], 4: [-12, -4, 4, 12], 5: [-14, -7, 0, 7, 14]}[w]
    for a in angs:
        r = (a - 90) * DEG
        g.pb(x, y, math.cos(r) * 560, math.sin(r) * 560, "pbullet_l", dmg=1.1, r=3, fx="chain")
    play("shot", 0.12)


def _fire_drake(pl, g, x, y, w):
    pl.fire_t = 0.15
    angs = {1: [0], 2: [-6, 6], 3: [-10, 0, 10], 4: [-15, -7, 0, 7, 15], 5: [-22, -14, -7, 0, 7, 14, 22]}[w]
    for a in angs:
        r = (a - 90) * DEG
        g.pb(x, y, math.cos(r) * 470, math.sin(r) * 470, "pbullet_f", dmg=1.4, r=5, fx="splash")
    play("shot", 0.12)


def _fire_singularity(pl, g, x, y, w):
    pl.fire_t = 0.13
    n = min(5, w + 1)
    for i in range(n):
        a = (-90 + (i - (n - 1) / 2) * 13) * DEG
        g.pb(x, y, math.cos(a) * 400, math.sin(a) * 400, "pbullet_o", dmg=1.3, r=4, home=1.0, turn=4.5)
    play("shot", 0.12)


NEW_SHIP_FIRE = {"nova": _fire_nova, "aegis": _fire_aegis, "chrono": _fire_chrono, "storm": _fire_storm,
                 "drake": _fire_drake, "singularity": _fire_singularity}


class Player:
    def __init__(self, ship_key, save, D=None):
        D = D or DIFFS["EASY"]
        sh = SHIP_BY_KEY.get(ship_key, SHIPS[0])
        self.ship = sh
        self.key = sh["key"]
        self.skin = save.skin_of(self.key)
        self.pen = D["pen"]
        self.lose_extra = D["lose_extra"]
        self.speed = sh["speed"]
        self.hit_r = sh["hit"]
        self.lives = max(1, 3 + sh["lives"] + save.upg("armor") + D["lives"])
        self.bombs = sh["bombs"] + save.upg("bombs")
        self.shot = 1 + save.upg("power")
        self.missile = save.upg("missile")
        self.options = 0
        self.laser = 0.0
        self.laser_on = False
        self.shield_dur = SHIELD_TIME + 3 * save.upg("shield")
        self.shield = self.shield_dur if save.upg("shield") > 0 else 0.0
        self.magnet = 45 + 35 * save.upg("magnet")
        self.invuln = 0.0
        self.fire_t = 0.0
        self.msl_t = 0.0
        self.msl_side = 1
        self.opt_t = 0.0
        self.snd_t = 0.0
        self.skill = sh.get("skill")
        self.skill_dur = self.skill["dur"] if self.skill else 0.0
        self.skill_rate = self.skill["rate"] if self.skill else 0.0
        self.skill_ch = 0.5 if self.skill else 0.0
        self.skill_t = 0.0
        self.nv_t = 0.0
        self.shots_n = 0
        self.dead = False
        self.hidden = False
        self.respawn_t = 0.0
        self.t = 0.0
        self.reset_pos()
        self.opt_pos = [[self.x - 28, self.y + 12], [self.x + 28, self.y + 12]]

    def reset_pos(self):
        self.x = LW * 0.5
        self.y = LH * 0.80

    def update(self, dt, g, keys, want_dx, want_dy, firing):
        self.t += dt
        self.laser_on = False
        if self.hidden:
            self.respawn_t -= dt
            if self.respawn_t <= 0 and not self.dead:
                self.hidden = False
                self.reset_pos()
                self.invuln = INVULN_TIME
            return
        kx = (1 if keys[pygame.K_RIGHT] or keys[pygame.K_d] else 0) - (1 if keys[pygame.K_LEFT] or keys[pygame.K_a] else 0)
        ky = (1 if keys[pygame.K_DOWN] or keys[pygame.K_s] else 0) - (1 if keys[pygame.K_UP] or keys[pygame.K_w] else 0)
        if kx or ky:
            L = math.hypot(kx, ky) or 1
            self.x += (kx / L) * self.speed * dt
            self.y += (ky / L) * self.speed * dt
        self.x += want_dx
        self.y += want_dy
        self.x = clamp(self.x, 14, LW - 14)
        self.y = clamp(self.y, 40, LH - 28)
        self.invuln = max(0.0, self.invuln - dt)
        self.shield = max(0.0, self.shield - dt)
        self.laser = max(0.0, self.laser - dt)
        if self.skill:
            if self.skill_t > 0:
                self.skill_t = max(0.0, self.skill_t - dt)
            else:
                self.skill_ch = min(1.0, self.skill_ch + self.skill_rate * dt)
            if self.skill_t > 0 and self.key == "nova":
                self.nv_t -= dt
                if self.nv_t <= 0:
                    self.nv_t = 0.085
                    sw = math.sin(self.t * 3) * 6
                    for i in range(11):
                        a = (-90 + (i - 5) * 13 + sw) * DEG
                        g.pb(self.x, self.y - 14, math.cos(a) * 540, math.sin(a) * 540, "pbullet_h", dmg=1.5, r=5)
                    play("shot", 0.1)
        if self.skin != "standard" and len(g.particles) < 240:
            col = skin_trail_col(self.skin, self.t * 0.6)
            if col:
                sp = SPRITES[self.key]
                for ox in self.ship["engines"]:
                    g.particles.append(Particle(self.x + ox + random.uniform(-2, 2), self.y + sp.get_height() / 2 + 2,
                                                random.uniform(-15, 15), random.uniform(110, 160), 0.32, 3, col))
        for i, op in enumerate(self.opt_pos):
            tx = self.x + (-28 if i == 0 else 28)
            ty = self.y + 12 + math.sin(self.t * 4 + i * 3) * 3
            op[0] = lerp(op[0], tx, min(1.0, dt * 9))
            op[1] = lerp(op[1], ty, min(1.0, dt * 9))
        self.fire_t -= dt
        self.msl_t -= dt
        self.opt_t -= dt
        self.snd_t -= dt
        auto = firing or keys[pygame.K_SPACE] or keys[pygame.K_z]
        if not auto:
            return
        if self.laser > 0:
            self.laser_on = True
            if self.snd_t <= 0:
                self.snd_t = 0.12
                play("laser", 0.12)
        elif self.fire_t <= 0:
            self._fire(g)
            if self.key == "chrono" and self.skill_t > 0:
                self.fire_t *= 0.65
        if self.missile > 0 and self.msl_t <= 0:
            self.msl_t = (0.0, 0.7, 0.5, 0.38)[self.missile]
            for side in ((-1, 1) if self.missile >= 2 else (self.msl_side,)):
                g.pb(self.x + side * 10, self.y, side * 120, -200, "pmissile", dmg=3.0, r=4, home=1.0, turn=5.0)
            self.msl_side *= -1
            play("missile", 0.12)
        if self.options > 0 and self.opt_t <= 0:
            self.opt_t = 0.14
            for i in range(self.options):
                ox, oy = self.opt_pos[i]
                g.pb(ox, oy - 8, 0, -520, "pbullet", dmg=1.0, r=3)

    def _fire(self, g):
        w = self.shot
        k = self.key
        y = self.y - 16
        x = self.x
        if k in NEW_SHIP_FIRE:
            NEW_SHIP_FIRE[k](self, g, x, y, w)
        elif k == "viper":
            self.fire_t = 0.085
            offs = {1: [-4, 4], 2: [-7, 0, 7], 3: [-11, -4, 4, 11], 4: [-11, -4, 4, 11], 5: [-12, -6, 0, 6, 12]}[w]
            for o in offs:
                g.pb(x + o, y, 0, -620, "pbullet_v", dmg=1.1, r=3)
            if w >= 4:
                for s in (-1, 1):
                    g.pb(x + s * 16, y + 6, s * 70, -600, "pbullet_v", dmg=1.1, r=3)
        elif k == "titan":
            self.fire_t = 0.14
            angs = {1: [-8, 0, 8], 2: [-16, -8, 0, 8, 16], 3: [-24, -12, -4, 4, 12, 24],
                    4: [-30, -20, -10, 0, 10, 20, 30], 5: [-36, -27, -18, -9, 0, 9, 18, 27, 36]}[w]
            for a in angs:
                r = (a - 90) * DEG
                g.pb(x, y, math.cos(r) * 480, math.sin(r) * 480, "pbullet_t", dmg=1.3, r=4)
        elif k == "phantom":
            self.fire_t = 0.15
            n = w + 1
            for i in range(n):
                a = (-90 + (i - (n - 1) / 2) * 14) * DEG
                g.pb(x, y, math.cos(a) * 430, math.sin(a) * 430, "pbullet_p", dmg=1.0, r=3, home=1.0, turn=6.0)
        else:
            self.fire_t = (0.0, 0.12, 0.115, 0.11, 0.105, 0.10)[w]
            if w == 1:
                g.pb(x, y, 0, -480, "pbullet")
            elif w == 2:
                g.pb(x - 7, y, 0, -500, "pbullet")
                g.pb(x + 7, y, 0, -500, "pbullet")
            else:
                g.pb(x, y, 0, -540, "pbullet2")
                g.pb(x - 9, y + 4, -40 if w >= 4 else 0, -520, "pbullet")
                g.pb(x + 9, y + 4, 40 if w >= 4 else 0, -520, "pbullet")
                if w >= 4:
                    g.pb(x - 14, y + 8, -120, -470, "pbullet")
                    g.pb(x + 14, y + 8, 120, -470, "pbullet")
                if w >= 5:
                    g.pb(x - 18, y + 10, -220, -430, "pbullet2")
                    g.pb(x + 18, y + 10, 220, -430, "pbullet2")
        play("shot", 0.12)

    def hit(self):
        if self.hidden or self.invuln > 0:
            return False
        if self.shield > 0:
            self.shield = 0
            self.invuln = 1.0
            play("hit")
            return False
        self.lives -= 1
        self.shot = max(1, self.shot - self.pen)
        if self.lose_extra >= 1:
            self.missile = max(0, self.missile - 1)
        if self.lose_extra >= 2:
            self.missile = 0
            self.options = 0
        self.laser = 0.0
        play("dead")
        self.hidden = True
        if self.lives <= 0:
            self.lives = 0
            self.dead = True
            return True
        self.respawn_t = 1.0
        return False

    def draw(self, surf):
        if self.hidden:
            return
        for i in range(self.options):
            op = self.opt_pos[i]
            sp = SPRITES["option"]
            surf.blit(sp, (int(op[0] - 8), int(op[1] - 8)))
        if self.invuln > 0 and self.skill_t <= 0 and int(self.t * 12) % 2 == 0:
            return
        sp = skin_ship(self.key, self.skin)
        th = skin_thrust(self.ship["thrust"], self.skin)
        flicker = 1.0 + 0.25 * math.sin(self.t * 30)
        ths = pygame.transform.scale(th, (th.get_width(), max(8, int(th.get_height() * flicker))))
        if len(self.ship["engines"]) > 1:
            for ox in self.ship["engines"]:
                surf.blit(ths, (int(self.x + ox - ths.get_width() / 2), int(self.y + sp.get_height() / 2 - 8)))
        else:
            surf.blit(ths, (int(self.x - ths.get_width() / 2), int(self.y + sp.get_height() / 2 - 6)))
        surf.blit(sp, (int(self.x - sp.get_width() / 2), int(self.y - sp.get_height() / 2)))
        if self.skill_t > 0:
            col = self.skill["col"]
            if self.key == "aegis":
                rr = 54
                ring = _surf(rr * 2 + 4, rr * 2 + 4)
                pygame.draw.circle(ring, col + (50,), (rr + 2, rr + 2), rr)
                for k in range(6):
                    a0 = self.t * 1.5 + k * math.pi / 3
                    pygame.draw.arc(ring, col + (230,), (2, 2, rr * 2, rr * 2), a0, a0 + 0.7, 3)
                pygame.draw.circle(ring, (255, 255, 255, 200), (rr + 2, rr + 2), rr, 2)
                surf.blit(ring, (int(self.x - rr - 2), int(self.y - rr - 2)))
            elif self.key == "nova":
                gl = _surf(90, 90)
                pygame.draw.circle(gl, col + (70 + int(40 * math.sin(self.t * 25)),), (45, 45), 38)
                surf.blit(gl, (int(self.x - 45), int(self.y - 45)))
            elif self.key == "chrono":
                for k in range(3):
                    ph = (self.t * 1.2 + k / 3.0) % 1.0
                    rr = 14 + int(ph * 50)
                    ring = _surf(rr * 2 + 4, rr * 2 + 4)
                    pygame.draw.circle(ring, col + (int(200 * (1 - ph)),), (rr + 2, rr + 2), rr, 2)
                    surf.blit(ring, (int(self.x - rr - 2), int(self.y - rr - 2)))
        if self.shield > 0:
            a = 120 + int(80 * math.sin(self.t * 8))
            rr = 24 + int(2 * math.sin(self.t * 6))
            ring = _surf(rr * 2 + 4, rr * 2 + 4)
            pygame.draw.circle(ring, (80, 255, 160, a // 3), (rr + 2, rr + 2), rr)
            pygame.draw.circle(ring, (80, 255, 160, a), (rr + 2, rr + 2), rr, 2)
            surf.blit(ring, (int(self.x - rr - 2), int(self.y - rr - 2)))


# ---------------------------------------------------------------------------
# Stage timelines
# ---------------------------------------------------------------------------

def build_timeline(sn, D=None):
    D = D or DIFFS["EASY"]
    sd = STAGES[sn - 1]
    rng = random.Random(1000 + sn * 7)
    ev = []

    def add(t, name, **kw):
        ev.append((t, name, kw))

    if sd.get("rush"):
        add(1.5, "warn", num=sd["rush"][0])
        add(4.5, "boss", num=sd["rush"][0])
        return ev

    def one(t, kind, x, y=-24, **kw):
        add(t, "one", kind=kind, x=x, y=y, **kw)

    def f_line(t):
        kind = rng.choice(sd["light"])
        n = rng.randint(4, 6)
        dx = (LW - 60) / max(1, n - 1)
        pat = rng.choice(["down", "sine"])
        for i in range(n):
            one(t + i * 0.05, kind, 30 + i * dx, pattern=pat, amp=30)

    def f_sine2(t):
        kind = rng.choice(sd["light"])
        for col, amp in ((80, 50), (280, -50)):
            for i in range(4):
                one(t + i * 0.3 + (0.4 if col > 200 else 0), kind, col, pattern="sine", amp=amp, speed=100)

    def f_v(t):
        kind = rng.choice(sd["light"])
        n = 5 + (sn > 5) * 2
        x = rng.uniform(120, 240)
        for i in range(n):
            off = (i - (n - 1) / 2)
            one(t + abs(off) * 0.25, kind, x + off * 30, pattern="down")

    def f_zig(t):
        kind = "zigzag" if "zigzag" in sd["light"] else rng.choice(sd["light"])
        for i in range(5):
            one(t + i * 0.35, kind, 40 + i * 70, pattern="zigzag", vx=(90 + sn * 4) * (1 if i % 2 == 0 else -1))

    def f_dive(t):
        kind = "diver" if "diver" in sd["light"] else rng.choice(sd["light"])
        n = rng.randint(3, 5)
        for i in range(n):
            one(t + i * 0.35, kind, rng.uniform(30, LW - 30), pattern="dive")

    def f_hover(t):
        kind = rng.choice(sd["heavy"])
        for x in (100, 260):
            one(t + (0.4 if x > 200 else 0), kind, x, pattern="hover", amp=50, drop="auto")

    def f_heli(t):
        for i, x in enumerate((70, 180, 290)):
            one(t + i * 0.5, "heli", x, pattern="hover", amp=30, hy=90 + i * 25)

    def f_sweep(t):
        kind = rng.choice(sd["light"])
        y = rng.uniform(70, 170)
        for i in range(5):
            one(t + i * 0.28, kind, -20, y=y, pattern="sweep", vx=150, speed=60)
        for i in range(5):
            one(t + 1.6 + i * 0.28, kind, LW + 20, y=y + 50, pattern="sweep", vx=-150, speed=60)

    def f_turrets(t):
        n = rng.randint(2, 3)
        xs = rng.sample([50, 110, 180, 250, 310], n)
        for i, x in enumerate(xs):
            one(t + i * 0.6, "turret", x, y=-20, pattern="ground")

    def f_mines(t):
        for i in range(5):
            one(t + i * 0.5, "mine", rng.uniform(30, LW - 30), pattern="down")

    def f_carrier(t):
        one(t, "carrier", rng.uniform(120, 240), y=-40, pattern="hover", hy=105, stay=13, amp=60, drop="auto")

    def f_saucers(t):
        for i, x in enumerate((80, 280, 180)):
            one(t + i * 0.7, "saucer", x, pattern="loop", hy=130 + i * 30)

    def f_rocks(t):
        for i in range(6):
            one(t + i * 0.4, "rock", rng.uniform(30, LW - 30), y=-24, pattern="drift", vx=rng.uniform(-30, 30), speed=rng.uniform(50, 80))

    def f_phoenix(t):
        for i in range(3):
            one(t + i * 0.45, "phoenix", rng.uniform(40, LW - 40), pattern="dive")

    def f_icers(t):
        for i, x in enumerate((70, 180, 290)):
            one(t + i * 0.3, "icer", x, pattern="sine", amp=30, speed=70)

    def f_snipers(t):
        for x in (60, 300):
            one(t + (0.5 if x > 200 else 0), "sniper", x, pattern="hover", amp=20, hy=70, stay=8)

    def f_tanks(t):
        n = rng.randint(2, 3)
        xs = rng.sample([50, 120, 180, 240, 310], n)
        for i, x in enumerate(xs):
            one(t + i * 0.5, "tank", x, y=-20, pattern="tank", vx=rng.choice((-40, 40)))

    def f_swarm(t):
        x0 = rng.uniform(60, LW - 60)
        for i in range(8):
            one(t + i * 0.18, "drone", clamp(x0 + rng.uniform(-50, 50), 20, LW - 20), pattern="drone",
                drop=None if i % 4 else "auto_small")

    def f_laserbots(t):
        for i, x in enumerate(rng.sample([70, 140, 220, 290], 2)):
            one(t + i * 0.8, "laserbot", x, pattern="hover", amp=12, hy=95 + i * 20, stay=8.5, drop="auto")

    def f_spinners(t):
        for i, x in enumerate((100, 260)):
            one(t + i * 0.9, "spinner", x, pattern="hover", amp=40, hy=120 + i * 30, stay=6, drop="auto")

    def f_wisps(t):
        for i, x in enumerate((60, 140, 220, 300)):
            one(t + i * 0.35, "wisp", x, pattern="sine", amp=50, speed=70)

    def f_jellies(t):
        for i in range(4):
            one(t + i * 0.45, "jelly", rng.uniform(40, LW - 40), pattern="drift", vx=rng.uniform(-25, 25), speed=rng.uniform(35, 50))

    forms = {"line": f_line, "sine2": f_sine2, "v": f_v, "zig": f_zig, "dive": f_dive, "hover": f_hover,
             "heli": f_heli, "sweep": f_sweep, "turrets": f_turrets, "mines": f_mines, "carrier": f_carrier,
             "saucers": f_saucers, "rocks": f_rocks, "phoenix": f_phoenix, "icers": f_icers, "snipers": f_snipers,
             "tanks": f_tanks, "swarm": f_swarm, "laserbots": f_laserbots, "spinners": f_spinners,
             "wisps": f_wisps, "jellies": f_jellies}
    length = sd["length"]
    gap = max(2.3, 4.0 - min(sn, 14) * 0.12) * D["gap"]
    extra = min(0.95, (0.35 if sn >= 6 else 0.0) + (0.15 if sn >= 11 else 0.0) + D["extra"])
    t = 2.6
    mid_t = length * 0.5 if sd["mid"] else None
    while t < length:
        if mid_t is not None and t >= mid_t:
            add(t, "mid")
            mid_t = None
            t += 9.0
            continue
        forms[rng.choice(sd["forms"])](t)
        if rng.random() < extra:
            forms[rng.choice(sd["forms"])](t + gap * 0.5)
        t += gap * rng.uniform(0.85, 1.2)
    add(length + 1.5, "warn")
    add(length + 4.5, "boss")
    ev.sort(key=lambda e: e[0])
    return ev


# ---------------------------------------------------------------------------
# Game
# ---------------------------------------------------------------------------
BOMB_BTN = pygame.Rect(LW - 70, LH - 82, 58, 58)
SKILL_BTN = pygame.Rect(LW - 136, LH - 82, 58, 58)
PAUSE_BTN = pygame.Rect(LW - 38, 30, 30, 30)
EB_RADIUS = {"ebullet": 4, "ebullet2": 5, "ebullet3": 5, "ebig": 9, "efire": 5, "eneedle": 3,
             "eshard": 4, "emissile": 4, "esaw": 9, "ecyan": 5, "egreen": 5}


class Game:
    def __init__(self, demo=False, god=False):
        global SOUND_ON
        self.demo = demo
        self.god = god
        self.ai = demo
        self.save = SaveData()
        SOUND_ON = bool(self.save.d.get("sound", True))
        self.bgs = {}
        self.bg = self.get_bg("clouds")
        self.state = "title"
        self.state_t = 0.0
        self.stage = 1
        self.D = DIFFS[self.save.diff]
        self.frate = 1.0
        self.dens = 1.0
        self.pull = None
        self.rush = None
        self.rush_i = 0
        self.warn_name = ""
        self.bolts = []
        self.hole = None
        self.sk_tm = 0.0
        self.page = 0
        self.sk_ship = 0
        self.sk_idx = 0
        self.pskin = "standard"
        n_new = len(self.check_skin_unlocks()) + len(self.check_ship_unlocks())
        if n_new:
            self.save.save()
        self.player = Player(self.save.d["ship"], self.save, self.D)
        self.enemies = []
        self.p_bullets = []
        self.e_bullets = []
        self.items = []
        self.particles = []
        self.beams = []
        self.timeline = []
        self.tl_i = 0
        self.stage_t = 0.0
        self.boss = None
        self.boss_t = 0.0
        self.boss_seen = False
        self.midboss = None
        self.warn_t = 0.0
        self.msg = ""
        self.msg_t = 0.0
        self.flash = 0.0
        self.bomb_cool = 0.0
        self.shake = 0.0
        self._shake = (0, 0)
        self.firing = False
        self.want_dx = 0.0
        self.want_dy = 0.0
        self.pointers = {}
        self.score = 0
        self.coins_run = 0
        self.misses = 0
        self.misses_boss = 0
        self.result = None
        self.over_t = 0.0
        self.clear_t = 0.0
        self.attract = False
        self.h_idx = next((i for i, s in enumerate(SHIPS) if s["key"] == self.save.d["ship"]), 0)
        self.hangar_back = "select"
        self.coin_snd_t = 0.0
        self.hp_mul = 1.0
        self.bspd = 1.0
        self.theme = "clouds"
        self.total_t = 0.0
        self.toast = ""
        self.toast_t = 0.0
        self.paused_from = "playing"
        self.title_jets = []
        play_music("menu")

    # ----- helpers -----
    def get_bg(self, theme):
        bg = self.bgs.get(theme)
        if bg is None:
            bg = Background(theme)
            self.bgs[theme] = bg
        return bg

    def set_state(self, s):
        if self.state == "paused" and s != "paused":
            try:
                pygame.mixer.unpause()
            except Exception:
                pass
        self.state = s
        self.state_t = 0.0
        self.pointers.clear()
        self.firing = False
        if s in ("title", "select", "hangar", "skins"):
            play_music("menu")
            if s != "hangar" or self.theme == "clouds":
                self.bg = self.get_bg("clouds")
                self.theme = "clouds"

    def show_toast(self, text):
        self.toast = text
        self.toast_t = 2.0

    def pb(self, x, y, vx, vy, key="pbullet", dmg=1.0, r=3, home=0.0, turn=0.0, fx=None):
        if len(self.p_bullets) > 240:
            return
        if self.pskin != "standard":
            key = skin_bullet(key, self.pskin, self.total_t)
        self.p_bullets.append(Bullet(x, y, vx, vy, r, dmg, key, "p", home=home, turn=turn, fx=fx))

    def eb(self, x, y, vx, vy, key="ebullet", r=None, **kw):
        if len(self.e_bullets) > 400:
            return
        s = self.bspd
        if r is None:
            r = EB_RADIUS.get(key, 5)
        self.e_bullets.append(Bullet(x, y, vx * s, vy * s, r, 1, key, "e", **kw))

    def eb_ang(self, x, y, ang, spd, key="ebullet", **kw):
        a = ang * DEG
        self.eb(x, y, math.cos(a) * spd, math.sin(a) * spd, key, **kw)

    def ring(self, x, y, n, spd, key="ebullet", off=0.0, **kw):
        n = max(1, int(round(n * self.dens)))
        for i in range(n):
            self.eb_ang(x, y, off + i * 360.0 / n, spd, key, **kw)

    def fan(self, x, y, center, spread, n, spd, key="ebullet", **kw):
        if n <= 1:
            self.eb_ang(x, y, center, spd, key, **kw)
            return
        if n >= 3:
            n = int(round(n * (1.0 + (self.dens - 1.0) * 0.6)))
        for i in range(n):
            self.eb_ang(x, y, center - spread / 2 + spread * i / (n - 1), spd, key, **kw)

    def aimed(self, x, y, spd, key="ebullet", n=1, spread=0.0, **kw):
        a = aim_angle(x, y, self.player.x, self.player.y)
        self.fan(x, y, a, spread * (n - 1), n, spd, key, **kw)

    def wall(self, y, spd, spr="ebullet2"):
        gap_c = clamp(self.player.x + random.uniform(-90, 90), 50, LW - 50)
        gap_w = 78
        x = 8
        while x < LW:
            if abs(x - gap_c) > gap_w / 2:
                self.eb(x, y, 0, spd, spr)
            x += 22

    def beam(self, x, y, ang, length, width, warn, active, spin=0.0, follow=None, ox=0.0, oy=0.0, col=(255, 80, 200)):
        self.beams.append(Beam(x, y, ang, length, width, warn, active, spin, follow, ox, oy, col))

    def burst(self, x, y, n=12, color=(255, 180, 40), speed=140, life=0.45, r=3):
        for _ in range(n):
            if len(self.particles) > 260:
                return
            a = random.random() * math.pi * 2
            v = speed * (0.4 + random.random())
            self.particles.append(Particle(x, y, math.cos(a) * v, math.sin(a) * v, life * (0.5 + random.random()), r, color))

    def pick_drop(self, kind, big=False):
        chance = 0.6 if big or kind in ("bomber", "heli", "carrier", "gunship", "sniper") else 0.12
        if random.random() > chance * self.D["drop"]:
            return None
        p = self.player
        w = [("P", 40 + (30 if p.shot < 3 else 0) - (35 if p.shot >= MAX_SHOT else 0)),
             ("M", 14 if p.missile < MAX_MISSILE else 2), ("L", 9), ("S", 10), ("B", 10),
             ("O", 9 if p.options < MAX_OPTION else 0), ("1", 3)]
        tot = sum(max(0, v) for _, v in w)
        r = random.uniform(0, tot)
        for k, v in w:
            r -= max(0, v)
            if r <= 0:
                return k
        return "P"

    def spawn_enemy(self, kind, x, y=-24, **kw):
        if len(self.enemies) > 48:
            return None
        drop = kw.pop("drop", "auto_small")
        e = Enemy(kind, x, y, hp_mul=self.hp_mul, **kw)
        if drop == "auto":
            e.drop = self.pick_drop(kind, big=True)
        elif drop == "auto_small":
            e.drop = self.pick_drop(kind)
        else:
            e.drop = drop
        if kind == "turret" and self.theme == "ocean":
            e.hull = True
        self.enemies.append(e)
        return e

    # ----- stage flow -----
    def stage_open(self, n):
        if n <= MAIN_STAGES:
            return n <= self.save.d["unlocked"]
        if n == 21:
            return self.save.cleared(10)
        return self.save.cleared(20)

    def start_stage(self, n):
        n = int(clamp(n, 1, NUM_STAGES))
        self.stage = n
        sd = STAGES[n - 1]
        self.D = D = DIFFS[self.save.diff]
        self.theme = sd["theme"]
        self.bg = self.get_bg(self.theme)
        self.player = Player(self.save.d["ship"], self.save, D)
        self.pskin = self.player.skin
        self.rush = list(sd["rush"]) if sd.get("rush") else None
        self.rush_i = 0
        self.pull = None
        self.bolts = []
        self.hole = None
        self.sk_tm = 0.0
        if self.rush:
            self.player.shot = max(self.player.shot, 3)
            self.player.missile = max(self.player.missile, 1)
        if self.demo and self.god:
            self.player.lives = max(self.player.lives, 5)
        self.enemies = []
        self.p_bullets = []
        self.e_bullets = []
        self.items = []
        self.particles = []
        self.beams = []
        self.timeline = build_timeline(n, D)
        self.tl_i = 0
        self.stage_t = 0.0
        self.boss = None
        self.boss_t = 0.0
        self.boss_seen = False
        self.midboss = None
        self.warn_t = 0.0
        self.score = 0
        self.coins_run = 0
        self.misses = 0
        self.misses_boss = 0
        self.result = None
        self.flash = 0.0
        self.shake = 0.0
        self.over_t = 0.0
        self.clear_t = 0.0
        self.attract = False
        en = eff_stage(n)
        self.hp_mul = (1.0 + 0.08 * (en - 1)) * D["hp"]
        self.bspd = min(2.0, (1.0 + 0.02 * (en - 1)) * D["bspd"])
        self.frate = D["frate"] * (1.0 + 0.012 * (en - 1))
        self.dens = D["dens"]
        self.msg = ""
        self.msg_t = 0.0
        self.player.invuln = 1.5
        self.set_state("playing")
        play_music(sd["music"])

    def _do_event(self, name, kw):
        if name == "one":
            kind = kw.pop("kind")
            x = kw.pop("x")
            y = kw.pop("y", -24)
            self.spawn_enemy(kind, x, y, **kw)
        elif name == "mid":
            self.midboss = self.spawn_enemy("gunship", LW * 0.5, -40, pattern="hover", hy=120, stay=999,
                                            amp=80, drop="P", speed=60)
            self.msg = "MID BOSS"
            self.msg_t = 1.8
            play("warn", 0.25)
        elif name == "warn":
            self.warn_t = 3.0
            self.warn_name = BOSS_DEFS[kw.get("num", self.stage)]["name"]
            play("warn")
            play_music("boss")
        elif name == "boss":
            num = kw.get("num", self.stage)
            self.boss = Boss(num, self.D["bhp"] * (0.55 if self.rush else 1.0))
            self.enemies.append(self.boss)
            self.boss_seen = True
            self.boss_t = 0.0

    def phase_change(self, boss):
        self.flash = 0.2
        self.shake = 0.4
        for b in self.e_bullets:
            self.burst(b.x, b.y, 1, (255, 200, 255), 40, 0.3, 2)
        self.e_bullets.clear()
        self.burst(boss.x, boss.y, 30, (255, 200, 80), 220, 0.6, 4)
        play("explode2", 0.5)
        self.msg = "PHASE %d" % boss.phase
        self.msg_t = 1.4

    # ----- v2.2 skills -----
    def _dmg(self, e, dmg):
        if e.dead or (e.boss and e.dying > 0):
            return
        if e.hurt(dmg):
            self._kill_enemy(e)

    def _bolt(self, x0, y0, x1, y1):
        pts = [(x0, y0)]
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 28))
        for i in range(1, n):
            t = i / float(n)
            pts.append((lerp(x0, x1, t) + random.uniform(-9, 9), lerp(y0, y1, t) + random.uniform(-9, 9)))
        pts.append((x1, y1))
        if len(self.bolts) < 60:
            self.bolts.append([pts, 0.18])

    def _bullet_fx(self, b, e, live):
        if b.fx == "chain":
            others = sorted((o for o in live if o is not e and not o.dead and dist2(o.x, o.y, e.x, e.y) < 95 * 95 and o.y > 0),
                            key=lambda o: dist2(o.x, o.y, e.x, e.y))[:2]
            for o in others:
                self._bolt(e.x, e.y, o.x, o.y)
                self._dmg(o, b.dmg * 0.7)
        elif b.fx == "splash":
            self.burst(b.x, b.y, 8, (255, 140, 30), 120, 0.3, 3)
            for o in live:
                if o is not e and not o.dead and o.y > 0 and dist2(o.x, o.y, b.x, b.y) < (36 + (o.rx if o.boss else o.r)) ** 2:
                    self._dmg(o, b.dmg * 0.6)

    def use_skill(self):
        p = self.player
        if self.state != "playing" or p.hidden or p.dead or not p.skill:
            return False
        if p.skill_ch < 1.0 or p.skill_t > 0:
            return False
        p.skill_ch = 0.0
        p.skill_t = p.skill_dur
        self.sk_tm = 0.0
        if p.key in ("nova", "aegis"):
            p.invuln = max(p.invuln, p.skill_dur + 0.3)
        if p.key == "singularity":
            self.hole = (p.x, clamp(p.y - 230, 120, LH - 220))
        self.flash = 0.25
        self.shake = 0.3
        play("bomb", 0.5)
        self.msg = p.skill["name"]
        self.msg_t = 1.4
        self.skill_uses = getattr(self, "skill_uses", 0) + 1
        return True

    def _skills(self, dt):
        p = self.player
        self.bolts = [[pts, t - dt] for pts, t in self.bolts if t - dt > 0]
        if p.hidden or p.dead or not p.skill:
            return
        if p.skill_t <= 0:
            self.hole = None
            return
        k = p.key
        live = [e for e in self.enemies if not e.dead and not (e.boss and e.dying > 0) and e.y > -10]
        if k == "aegis":
            for b in self.e_bullets:
                if not b.dead and dist2(b.x, b.y, p.x, p.y) < 56 * 56:
                    b.dead = True
                    dx, dy = b.x - p.x, b.y - p.y
                    L = math.hypot(dx, dy) or 1.0
                    if len(self.p_bullets) < 260:
                        self.p_bullets.append(Bullet(b.x, b.y, dx / L * 400, dy / L * 400, 4, 2.0, "pbullet_a", "p"))
        elif k == "storm":
            self.sk_tm -= dt
            if self.sk_tm <= 0:
                self.sk_tm = 0.13
                cand = [e for e in live if e.y > 10]
                random.shuffle(cand)
                for e in cand[:3]:
                    self._bolt(e.x + random.uniform(-30, 30), 0, e.x, e.y)
                    self.burst(e.x, e.y, 5, (255, 240, 120), 120, 0.3, 3)
                    self._dmg(e, 8.0 if e.boss else 10.0)
                if cand:
                    play("beam", 0.08)
                else:
                    self._bolt(random.uniform(20, LW - 20), 0, random.uniform(20, LW - 20), random.uniform(150, 450))
        elif k == "drake":
            fx0, fy0 = p.x, p.y - 14
            for e in live:
                dy = fy0 - e.y
                if 0 < dy < 330:
                    er = e.rx if e.boss else e.r
                    if abs(e.x - fx0) < 22 + dy * 0.17 + er:
                        self._dmg(e, 95.0 * dt)
            for b in self.e_bullets:
                dy = fy0 - b.y
                if 0 < dy < 330 and abs(b.x - fx0) < 22 + dy * 0.17:
                    b.dead = True
            if len(self.particles) < 240:
                for _ in range(3):
                    d = random.uniform(30, 320)
                    self.particles.append(Particle(fx0 + random.uniform(-1, 1) * (14 + d * 0.15), fy0 - d,
                                                   random.uniform(-20, 20), -random.uniform(40, 120), 0.25, 4,
                                                   random.choice([(255, 90, 20), (255, 170, 40), (255, 230, 110)])))
        elif k == "singularity" and self.hole:
            hx, hy = self.hole
            for b in self.e_bullets:
                d2 = dist2(b.x, b.y, hx, hy)
                if d2 < 180 * 180:
                    if d2 < 22 * 22:
                        b.dead = True
                        continue
                    dx, dy = hx - b.x, hy - b.y
                    L = math.sqrt(d2) or 1.0
                    b.x += dx / L * 240 * dt
                    b.y += dy / L * 240 * dt
            for e in live:
                d2 = dist2(e.x, e.y, hx, hy)
                if e.boss:
                    if d2 < 110 * 110:
                        self._dmg(e, 38.0 * dt)
                elif d2 < 180 * 180:
                    L = math.sqrt(d2) or 1.0
                    e.x += (hx - e.x) / L * 130 * dt
                    e.y += (hy - e.y) / L * 130 * dt
                    if d2 < 90 * 90:
                        self._dmg(e, 50.0 * dt)
            if len(self.particles) < 240 and random.random() < 0.7:
                a = random.uniform(0, 6.283)
                rr = random.uniform(60, 130)
                self.particles.append(Particle(hx + math.cos(a) * rr, hy + math.sin(a) * rr,
                                               -math.cos(a) * 160 - math.sin(a) * 90, -math.sin(a) * 160 + math.cos(a) * 90,
                                               0.5, 3, (200, 110, 255)))

    def _draw_skill_fx(self, surf):
        p = self.player
        for pts, t in self.bolts:
            if len(pts) > 1:
                pygame.draw.lines(surf, (255, 240, 120), False, pts, 4)
                pygame.draw.lines(surf, (255, 255, 255), False, pts, 1)
        if not p.skill or p.skill_t <= 0 or p.hidden:
            return
        k = p.key
        if k == "drake":
            fl = _surf(LW, LH)
            x0, y0 = p.x, p.y - 14
            for sc, col in ((1.0, (255, 60, 20, 90)), (0.75, (255, 140, 30, 140)), (0.5, (255, 230, 120, 190))):
                wob = math.sin(self.total_t * 40) * 6 * sc
                L = 330 * sc
                w = (22 + 330 * 0.17) * sc
                pygame.draw.polygon(fl, col, [(x0 - 6 * sc, y0), (x0 - w + wob, y0 - L), (x0 + w - wob, y0 - L), (x0 + 6 * sc, y0)])
            surf.blit(fl, (0, 0))
        elif k == "singularity" and self.hole:
            hx, hy = self.hole
            gl = _surf(LW, LH)
            pygame.draw.circle(gl, (150, 60, 220, 40), (int(hx), int(hy)), 170)
            for i in range(4):
                ph = (self.total_t * 1.3 + i * 0.25) % 1.0
                rr = int(170 * (1 - ph))
                pygame.draw.circle(gl, (200, 120, 255, int(160 * ph)), (int(hx), int(hy)), max(2, rr), 2)
            surf.blit(gl, (0, 0))
            for i in range(3):

                pygame.draw.ellipse(surf, (255, 170, 80), (int(hx - 34 + i * 2), int(hy - 9 - i * 2), 68 - i * 4, 18 + i * 4), 2)
            pygame.draw.circle(surf, (0, 0, 0), (int(hx), int(hy)), 22)
            pygame.draw.circle(surf, (230, 150, 255), (int(hx), int(hy)), 23, 2)
        elif k == "chrono":
            ov = _surf(LW, LH, (20, 60, 130, 55))
            surf.blit(ov, (0, 0))
        elif k == "storm":
            ov = _surf(LW, 34, (20, 20, 50, 170))
            surf.blit(ov, (0, 26))
            if int(self.total_t * 20) % 3 == 0:
                surf.blit(_surf(LW, LH, (255, 255, 200, 40)), (0, 0))

    def _draw_skill_btn(self, surf):
        p = self.player
        if not p.skill:
            return
        r = SKILL_BTN
        ov = _surf(r.w + 4, r.h + 4)
        c = (r.w // 2 + 2, r.h // 2 + 2)
        col = p.skill["col"]
        ready = p.skill_ch >= 1.0 and p.skill_t <= 0 and not p.hidden
        pygame.draw.circle(ov, (20, 25, 45, 170), c, r.w // 2)
        if p.skill_t > 0:
            fr = p.skill_t / max(0.01, p.skill_dur)
            pygame.draw.circle(ov, col + (150,), c, int(r.w // 2 * fr) + 2)
        else:
            fr = p.skill_ch
            if fr > 0:
                pygame.draw.arc(ov, col + (255,), (2, 2, r.w, r.h), math.pi / 2, math.pi / 2 + 2 * math.pi * fr, 6)
        pulse = 200 + int(55 * math.sin(self.total_t * 10)) if ready else 150
        pygame.draw.circle(ov, (255, 255, 255, pulse), c, r.w // 2, 2)
        lab = get_font(15).render("SKILL", True, (255, 255, 255))
        ov.blit(lab, (c[0] - lab.get_width() // 2, c[1] - 9))
        if ready:
            lab = get_font(12).render("READY", True, (255, 240, 120))
            ov.blit(lab, (c[0] - lab.get_width() // 2, c[1] + 4))
        else:
            lab = get_font(12).render("%d%%" % int(fr * 100) if p.skill_t <= 0 else "ON", True, (200, 210, 230))
            ov.blit(lab, (c[0] - lab.get_width() // 2, c[1] + 4))
        surf.blit(ov, (r.x - 2, r.y - 2))

    def use_bomb(self):
        if self.state != "playing" or self.player.hidden or self.player.dead:
            return
        if self.player.bombs <= 0 or self.bomb_cool > 0:
            return
        self.player.bombs -= 1
        self.bomb_cool = BOMB_COOLDOWN
        self.player.invuln = max(self.player.invuln, 1.5)
        self.flash = 0.4
        self.shake = 0.35
        play("bomb")
        for b in self.e_bullets:
            if random.random() < 0.3:
                self.items.append(Item(b.x, b.y, "C", 0, 0))
        self.e_bullets.clear()
        self.beams = [bm for bm in self.beams if bm.t >= bm.warn + 99]
        for e in list(self.enemies):
            if e.dead:
                continue
            if e.boss:
                if e.dying <= 0 and e.hurt(30):
                    self._kill_enemy(e)
                continue
            killed = e.hurt(30)
            self.burst(e.x, e.y, 8, (255, 220, 80))
            if killed:
                self._kill_enemy(e, by_bomb=True)
        for _ in range(30):
            self.burst(random.uniform(0, LW), random.uniform(0, LH), 3, (255, 240, 180), 80, 0.35, 2)

    def _drop_coins(self, x, y, n, big=0):
        for _ in range(min(n, 30)):
            self.items.append(Item(x + random.uniform(-8, 8), y + random.uniform(-8, 8), "C",
                                   random.uniform(-70, 70), random.uniform(-110, -20)))
        for _ in range(big):
            self.items.append(Item(x + random.uniform(-30, 30), y, "G", random.uniform(-90, 90), random.uniform(-140, -40)))

    def _kill_enemy(self, e, by_bomb=False):
        if e.boss:
            if e.dying > 0:
                return
            e.dying = 2.2
            e.hp = 0
            self.e_bullets.clear()
            self.beams.clear()
            play("explode2")
            self.shake = 0.6
            for o in self.enemies:
                if not o.boss and not o.dead:
                    o.dead = True
                    self.burst(o.x, o.y, 8, (255, 160, 40))
            return
        e.dead = True
        self.score += e.score
        if self.player.skill and self.player.skill_t <= 0:
            self.player.skill_ch = min(1.0, self.player.skill_ch + (0.04 if e.kind in HEAVY_KINDS else 0.012))
        big = e.kind in ("carrier", "gunship", "bomber")
        self.burst(e.x, e.y, 22 if big else 10, (255, 160, 40), 180 if big else 150, 0.6 if big else 0.4, 4 if big else 3)
        play("explode2" if e.kind in ("carrier", "gunship") else "explode", 0.35)
        if e.kind == "gunship":
            self.shake = 0.4
            self.flash = 0.15
            self._drop_coins(e.x, e.y, 6, big=2)
            for i, k in enumerate(["P", self.pick_drop("gunship", True) or "B"]):
                self.items.append(Item(e.x + (i - 0.5) * 30, e.y, k))
            if self.midboss is e:
                self.midboss = None
        else:
            if e.coin:
                self._drop_coins(e.x, e.y, e.coin)
            if e.drop:
                self.items.append(Item(e.x, e.y, e.drop))
        p = self.player
        rv = self.D["revenge"]
        if rv > 0 and not by_bomb and not p.hidden and e.y < p.y - 120 and e.y > 0:
            if random.random() < rv:
                self.aimed(e.x, e.y, 150, "ebullet")
            if rv >= 1.0 and e.kind in HEAVY_KINDS:
                self.ring(e.x, e.y, 6, 110, "ebullet3", off=random.uniform(0, 60))
        if e.kind == "jelly" and not by_bomb:
            self.ring(e.x, e.y, 6, 110, "ebullet3", off=random.uniform(0, 60))
        if e.kind == "mine" and not by_bomb:
            self.ring(e.x, e.y, 8, 120, "ebullet", off=random.uniform(0, 45))
        elif e.kind == "rock":
            for s in (-1, 1):
                self.spawn_enemy("pebble", e.x + s * 8, e.y, pattern="drift", vx=s * 60, speed=90, drop=None)

    def _boss_dead(self, e):
        e.dead = True
        self.score += e.score
        self.burst(e.x, e.y, 60, (255, 210, 90), 260, 0.9, 5)
        self.burst(e.x, e.y, 40, (255, 90, 40), 160, 1.1, 4)
        play("explode2")
        self.flash = 0.4
        self.shake = 0.8
        self._drop_coins(e.x, e.y, 20 if not self.rush else 8, big=(2 + e.num // 2) if not self.rush else 1)
        for i, k in enumerate(["P", "B", "S"] if not self.rush else ["P", self.pick_drop("gunship", True) or "S"]):
            self.items.append(Item(e.x + (i - 1) * 28, e.y, k))
        self.boss = None
        self.msg = ""
        self.pull = None
        if self.rush:
            self.rush_i += 1
            if self.rush_i < len(self.rush):
                num = self.rush[self.rush_i]
                self.timeline.append((self.stage_t + 2.5, "warn", {"num": num}))
                self.timeline.append((self.stage_t + 5.5, "boss", {"num": num}))
                self.msg = "BOSS %d / %d DOWN" % (self.rush_i, len(self.rush))
                self.msg_t = 2.0
                return
        self.attract = True
        self.clear_t = 2.6

    def _apply_item(self, kind):
        p = self.player
        if kind in ("C", "G"):
            self.coins_run += 1 if kind == "C" else 10
            self.score += 10 if kind == "C" else 100
            if self.coin_snd_t <= 0:
                play("coin", 0.18)
                self.coin_snd_t = 0.06
            return
        play("power")
        txt = ""
        if kind == "P":
            if p.shot < MAX_SHOT:
                p.shot += 1
                txt = "POWER UP" if p.shot < MAX_SHOT else "MAX POWER"
            else:
                self.score += 1000
                txt = "+1000"
        elif kind == "M":
            if p.missile < MAX_MISSILE:
                p.missile += 1
                txt = "MISSILE LV%d" % p.missile
            else:
                self.score += 1000
                txt = "+1000"
        elif kind == "L":
            p.laser = min(LASER_TIME * 1.6, p.laser + LASER_TIME)
            txt = "LASER!"
        elif kind == "S":
            p.shield = p.shield_dur
            txt = "SHIELD"
        elif kind == "B":
            p.bombs = min(9, p.bombs + 1)
            txt = "BOMB +1"
        elif kind == "O":
            if p.options < MAX_OPTION:
                p.options += 1
                txt = "OPTION +1"
            else:
                self.score += 1000
                txt = "+1000"
        elif kind == "1":
            p.lives = min(9, p.lives + 1)
            txt = "1UP"
        self.msg = txt
        self.msg_t = 1.0

    def _player_hit(self):
        p = self.player
        if p.hidden or p.invuln > 0:
            return
        if p.shield > 0:
            p.hit()
            return
        self.misses += 1
        if self.boss is not None:
            self.misses_boss += 1
        self.burst(p.x, p.y, 24, (255, 90, 80), 180, 0.6, 3)
        self.shake = 0.35
        if self.god:
            p.invuln = 1.2
            play("hit")
            return
        if p.hit():
            self.over_t = 1.6
            self.burst(p.x, p.y, 40, (255, 200, 80), 220, 0.9, 4)
        else:
            self.e_bullets = [b for b in self.e_bullets if dist2(b.x, b.y, p.x, p.y) > 90 * 90]

    def check_ship_unlocks(self):
        sv = self.save.d
        new = []
        for sh in SHIPS:
            if sh["key"] not in sv["ships"] and ship_cond_met(sh, self.save):
                sv["ships"].append(sh["key"])
                new.append(sh["name"])
        return new

    def check_skin_unlocks(self):
        sv = self.save.d
        new = []
        for sk in SKINS:
            if sk["key"] in sv["skins"] or sk["cond"][0] == "coins":
                continue
            if skin_cond_met(sk, self.save):
                sv["skins"].append(sk["key"])
                new.append(sk["name"])
        return new

    def finish_stage(self):
        sv = self.save.d
        n = self.stage
        D = self.D
        dn = self.save.diff
        stars = 3 if self.misses == 0 else 2 if self.misses <= 2 else 1
        clear_bonus = 50 + 25 * eff_stage(n)
        star_bonus = 30 * stars
        self.score += 3000 * eff_stage(n) + (5000 if self.misses == 0 else 0)
        self.score = int(self.score * D["mult"])
        coins = int((self.coins_run + clear_bonus + star_bonus) * D["mult"])
        old_best = self.save.best(n)
        new_record = self.score > old_best
        sv["coins"] += coins
        sv["earned"] += coins
        sv["clears"] += 1
        key = "%s:%d" % (dn, n)
        if stars > self.save.stars(n):
            sv["stars"][key] = stars
        if new_record:
            sv["best"][key] = self.score
        unlocked_new = 0
        if n < MAIN_STAGES:
            if sv["unlocked"] < n + 1:
                unlocked_new = n + 1
            sv["unlocked"] = max(sv["unlocked"], n + 1)
        if n == MAIN_STAGES:
            sv["all_clear"] = True
        if dn == "INSANE":
            sv["insane_clear"] = True
        new_skins = self.check_skin_unlocks()
        new_ships = self.check_ship_unlocks()
        self.save.save()
        extra_open = "EX-1" if n == 10 else "EX-2" if n == MAIN_STAGES else ""
        self.result = dict(clear=True, stars=stars, score=self.score, best=max(old_best, self.score),
                           record=new_record, coins=coins, collected=self.coins_run, bonus=coins - self.coins_run,
                           misses=self.misses, unlocked=unlocked_new, ships=new_ships, skins=new_skins,
                           extra=extra_open, final=(n == MAIN_STAGES or n == NUM_STAGES),
                           has_next=(n < NUM_STAGES and self.stage_open(n + 1)))
        self.set_state("result")
        play("clear")
        play_music("menu")

    def game_over(self):
        sv = self.save.d
        sv["coins"] += self.coins_run
        sv["earned"] += self.coins_run
        old_best = self.save.best(self.stage)
        if self.score > old_best:
            sv["best"]["%s:%d" % (self.save.diff, self.stage)] = self.score
        self.check_skin_unlocks()
        self.save.save()
        self.result = dict(clear=False, score=self.score, best=max(old_best, self.score), coins=self.coins_run,
                           record=self.score > old_best, misses=self.misses)
        self.set_state("gameover")
        play_music("menu")

    # ----- update -----
    def update(self, dt, keys):
        dt = min(dt, 0.05)
        self.total_t += dt
        self.state_t += dt
        self.msg_t = max(0.0, self.msg_t - dt)
        self.toast_t = max(0.0, self.toast_t - dt)
        self.flash = max(0.0, self.flash - dt)
        self.shake = max(0.0, self.shake - dt)
        self.bomb_cool = max(0.0, self.bomb_cool - dt)
        self.coin_snd_t = max(0.0, self.coin_snd_t - dt)
        if self.state == "paused":
            return
        self.bg.update(dt, 1.0 if self.state == "playing" else 0.6)
        if self.state in ("title", "select", "hangar", "skins"):
            self._update_title_jets(dt)
            return
        if self.state in ("result", "gameover"):
            self.particles = [pt for pt in self.particles if pt.update(dt)]
            return
        self._update_play(dt, keys)

    def _update_title_jets(self, dt):
        if random.random() < dt * 0.8 and len(self.title_jets) < 4:
            k = random.choice(["scout", "fighter", "zigzag", "diver"])
            self.title_jets.append([random.uniform(20, LW - 20), -30, random.uniform(-30, 30), random.uniform(90, 160), k])
        for j in self.title_jets:
            j[0] += j[2] * dt
            j[1] += j[3] * dt
        self.title_jets = [j for j in self.title_jets if j[1] < LH + 40]

    def _update_play(self, dt, keys):
        p = self.player
        if self.ai:
            self._demo_ai(dt)
        p.update(dt, self, keys, self.want_dx, self.want_dy, self.firing)
        self.want_dx = self.want_dy = 0.0
        if self.pull is not None and not p.hidden:
            bx, by, st = self.pull
            dx, dy = bx - p.x, by - p.y
            L = math.hypot(dx, dy) or 1.0
            p.x = clamp(p.x + dx / L * st * dt, 14, LW - 14)
            p.y = clamp(p.y + dy / L * st * dt, 40, LH - 28)
        self.pull = None
        g_player_pos[0], g_player_pos[1] = p.x, p.y
        edt = dt * (0.3 if (p.key == "chrono" and p.skill_t > 0) else 1.0)
        self._skills(dt)

        if not p.dead:
            self.stage_t += dt
            while self.tl_i < len(self.timeline) and self.timeline[self.tl_i][0] <= self.stage_t:
                _t, name, kw = self.timeline[self.tl_i]
                self.tl_i += 1
                self._do_event(name, dict(kw))
        self.warn_t = max(0.0, self.warn_t - dt)
        if self.boss is not None:
            self.boss_t += dt

        for e in list(self.enemies):
            if e.dead:
                continue
            if e.boss and e.dying > 0:
                e.dying -= dt
                e.t += dt
                if random.random() < dt * 14:
                    self.burst(e.x + random.uniform(-e.rx, e.rx), e.y + random.uniform(-e.ry, e.ry), 10,
                               (255, random.randint(120, 220), 50), 150, 0.5, 4)
                    play("explode", 0.3)
                if e.dying <= 0:
                    self._boss_dead(e)
                continue
            e.update(edt, self)

        px, py = (p.x, p.y) if not p.hidden else (None, None)
        live = [e for e in self.enemies if not e.dead and not (e.boss and e.dying > 0)]
        for b in self.p_bullets:
            if b.home > 0:
                tgt = None
                bd = 1e12
                for e in live:
                    if e.y < b.y + 20 and e.y > -10:
                        d = dist2(b.x, b.y, e.x, e.y)
                        if d < bd:
                            tgt, bd = e, d
                if tgt is not None:
                    b.update(dt, tgt.x, tgt.y)
                else:
                    b.update(dt)
            else:
                b.update(dt)
        new_b = []
        for b in self.e_bullets:
            if b.home > 0 or b.stop:
                b.update(edt, p.x, p.y)
            else:
                b.update(edt)
            if b.split and b.t >= b.split[0] and not b.dead:
                b.dead = True
                _, n, key, spd, spread = b.split
                if spread == 0:
                    off = random.uniform(0, 360)
                    for i in range(n):
                        a = (off + i * 360.0 / n) * DEG
                        new_b.append((b.x, b.y, math.cos(a) * spd, math.sin(a) * spd, key))
                else:
                    base = math.degrees(math.atan2(b.vy, b.vx))
                    for i in range(n):
                        a = (base - spread / 2 + spread * i / max(1, n - 1)) * DEG
                        new_b.append((b.x, b.y, math.cos(a) * spd, math.sin(a) * spd, key))
        for x, y, vx, vy, key in new_b:
            self.eb(x, y, vx, vy, key)
        for bm in self.beams:
            bm.update(edt)
        for it in self.items:
            it.update(dt, px, py, p.magnet, self.attract)
        self.particles = [pt for pt in self.particles if pt.update(dt)]

        # player bullets vs enemies
        for b in self.p_bullets:
            if b.dead:
                continue
            for e in live:
                if e.dead:
                    continue
                if e.collide(b.x, b.y, b.r):
                    b.dead = True
                    if e.hurt(b.dmg):
                        self._kill_enemy(e)
                    else:
                        self.burst(b.x, b.y, 2, (255, 255, 200), 60, 0.2, 2)
                    if b.fx:
                        self._bullet_fx(b, e, live)
                    break
        # laser
        if p.laser_on and not p.hidden:
            w = 12 + 2 * p.shot
            dps = 45 + 10 * p.shot
            for e in live:
                if e.dead or e.y > p.y:
                    continue
                er = e.rx if e.boss else e.r
                if abs(e.x - p.x) < w / 2 + er:
                    if e.hurt(dps * dt):
                        self._kill_enemy(e)
                    elif random.random() < 0.3:
                        self.burst(p.x + random.uniform(-w / 2, w / 2), e.y + (e.ry if e.boss else e.r) * 0.5, 2, (180, 255, 255), 90, 0.25, 2)

        # hazards vs player
        if not p.hidden and not p.dead and self.state == "playing":
            pr = p.hit_r
            for b in self.e_bullets:
                if b.dead:
                    continue
                if dist2(b.x, b.y, p.x, p.y) <= (b.r + pr) ** 2:
                    b.dead = True
                    self._player_hit()
                    break
            if not p.hidden:
                for bm in self.beams:
                    if bm.hits(p.x, p.y, pr * 0.8):
                        self._player_hit()
                        break
            if not p.hidden:
                for e in live:
                    if e.dead:
                        continue
                    if e.boss:
                        dx = (p.x - e.x) / (e.rx * 0.7)
                        dy = (p.y - e.y) / (e.ry * 0.7)
                        hit = dx * dx + dy * dy <= 1
                    else:
                        hit = dist2(e.x, e.y, p.x, p.y) <= (pr + max(7, e.r * 0.6)) ** 2
                    if hit:
                        if not e.boss and e.kind != "gunship" and e.kind != "carrier":
                            e.hurt(999)
                            self._kill_enemy(e)
                        self._player_hit()
                        break
        if not p.hidden:
            for it in self.items:
                if not it.dead and dist2(it.x, it.y, p.x, p.y) <= (it.r + p.hit_r + 10) ** 2:
                    it.dead = True
                    self._apply_item(it.kind)

        self.p_bullets = [b for b in self.p_bullets if not b.dead]
        self.e_bullets = [b for b in self.e_bullets if not b.dead]
        self.beams = [bm for bm in self.beams if not bm.dead]
        self.items = [it for it in self.items if not it.dead]
        self.enemies = [e for e in self.enemies if not e.dead]

        if p.dead:
            self.over_t -= dt
            if self.over_t <= 0:
                self.game_over()
            return
        if self.state == "playing" and self.tl_i >= len(self.timeline) and self.boss is None and self.boss_seen:
            if not self.enemies:
                self.clear_t -= dt
                if self.clear_t <= 0 and (not self.items or self.clear_t < -2.5):
                    self.set_state("clear")
                    play("clear")
        elif self.state == "clear":
            if self.state_t > 2.6:
                self.finish_stage()

    # ----- demo AI -----
    def _demo_ai(self, dt):
        """Auto-pilot for the automatic play test: samples nearby positions and picks the safest."""
        p = self.player
        if p.hidden:
            self.firing = False
            return
        self.firing = True
        target_x = LW * 0.5
        home_y = LH * 0.80
        target = None
        if self.boss is not None and self.boss.phase > 0:
            target = self.boss
        else:
            best = 1e9
            for e in self.enemies:
                if e.dead or e.y < 0 or e.y > p.y - 60:
                    continue
                d = abs(e.x - p.x) + (p.y - e.y) * 0.15
                if d < best:
                    target, best = e, d
        if target is not None:
            target_x = target.x
        item = None
        bd = 170 * 170
        for it in self.items:
            if it.y < LH - 20 and it.y > p.y - 220 and it.kind not in ("C", "G"):
                d = dist2(p.x, p.y, it.x, it.y)
                if d < bd:
                    item, bd = it, d
        bullets = [b for b in self.e_bullets if dist2(b.x, b.y, p.x, p.y) < 190 * 190]
        best_c = None
        best_s = 1e18
        danger = 0
        for dx in (-70, -40, -20, -8, 0, 8, 20, 40, 70):
            for dy in (-30, 0, 30):
                cx = clamp(p.x + dx, 16, LW - 16)
                cy = clamp(p.y + dy, LH * 0.42, LH - 30)
                dist = math.hypot(cx - p.x, cy - p.y)
                sc = 0.0
                for b in bullets:
                    rr = b.r + p.hit_r + 7
                    for k in (1, 2, 3, 4, 5, 6):
                        t = k * 0.07
                        f = min(1.0, t * p.speed / dist) if dist > 0 else 1.0
                        px = p.x + (cx - p.x) * f
                        py = p.y + (cy - p.y) * f
                        bx = b.x + b.vx * t
                        by = b.y + b.vy * t
                        d2 = dist2(px, py, bx, by)
                        if d2 < rr * rr:
                            sc += 4000.0 / k
                            break
                        elif d2 < (rr + 18) ** 2:
                            sc += 60.0 / k
                for bm in self.beams:
                    if bm.active or bm.warn - bm.t < 0.6:
                        ex, ey = bm.end()
                        lim = bm.width / 2 + p.hit_r + 14
                        if seg_dist2(cx, cy, bm.x, bm.y, ex, ey) < lim * lim:
                            sc += 6000
                        if bm.spin:
                            rem = bm.warn + bm.active_t - max(bm.t, bm.warn)
                            a_end = bm.ang + bm.spin * rem
                            lo, hi = min(bm.ang, a_end), max(bm.ang, a_end)
                            ca = math.degrees(math.atan2(cy - bm.y, cx - bm.x))
                            if lo - 8 <= ca <= hi + 8:
                                sc += 2500
                for e in self.enemies:
                    if e.dead:
                        continue
                    if e.boss:
                        ddx = (cx - e.x) / (e.rx * 0.8 + 20)
                        ddy = (cy - e.y) / (e.ry * 0.8 + 20)
                        if ddx * ddx + ddy * ddy < 1:
                            sc += 5000
                    elif dist2(e.x, e.y, p.x, p.y) < 200 * 200:
                        if e.pattern == "dive" and e.t >= 0.4 and not e.leave:
                            evx, evy = e.vx, e.vy
                            if evx == 0 and evy == 0:
                                evx, evy = aim_vec(e.x, e.y, p.x, p.y + 40, e.speed * 1.5)
                        elif e.pattern in ("down", "sine", "zigzag", "drift", "dive"):
                            evx, evy = e.vx if e.pattern in ("zigzag", "drift") else 0.0, e.speed
                        else:
                            evx, evy = 0.0, 0.0
                        rr = e.r * 0.6 + p.hit_r + 14
                        for k in (0, 1, 2, 3, 4, 5, 6):
                            t = k * 0.07
                            f = min(1.0, t * p.speed / dist) if dist > 0 else 1.0
                            if dist2(p.x + (cx - p.x) * f, p.y + (cy - p.y) * f, e.x + evx * t, e.y + evy * t) < rr * rr:
                                sc += 3000.0 / (k + 1)
                                break
                if item is not None:
                    sc += math.hypot(cx - item.x, cy - item.y) * 0.8
                else:
                    sc += abs(cx - target_x) * 0.7 + abs(cy - home_y) * 0.4
                sc += dist * 0.05
                if sc < best_s:
                    best_s, best_c = sc, (cx, cy)
        if best_s > 2000:
            danger = 1
        tx, ty = best_c
        maxstep = p.speed * dt
        dx, dy = tx - p.x, ty - p.y
        L = math.hypot(dx, dy)
        if L > maxstep and L > 0:
            dx, dy = dx / L * maxstep, dy / L * maxstep
        self.want_dx, self.want_dy = dx, dy
        if danger and best_s > 3500 and p.bombs > 0 and self.bomb_cool <= 0 and p.invuln <= 0 and p.shield <= 0:
            self.use_bomb()
        if p.skill and p.skill_ch >= 1.0 and p.skill_t <= 0 and not p.hidden:
            nlive = sum(1 for e in self.enemies if not e.dead and e.y > 0)
            if (self.boss is not None and self.boss.phase > 0) or best_s > 1500 or nlive >= 5 or (self.midboss is not None):
                self.use_skill()

    # ----- UI / buttons -----
    def buttons(self):
        B = []
        s = self.state

        def add(rect, action, label, col=(50, 110, 200), en=True, size=24, style="btn"):
            B.append(dict(r=pygame.Rect(rect), a=action, label=label, col=col, en=en, size=size, style=style))

        if s == "title":
            add((70, 384, 220, 58), "start", "START", (230, 120, 30), size=34)
            add((70, 452, 220, 48), "hangar", "HANGAR", (50, 110, 200), size=26)
            add((110, 512, 140, 36), "sound", "SOUND: %s" % ("ON" if SOUND_ON else "OFF"), (70, 80, 100), size=18)
        elif s == "select":
            for i, dn in enumerate(DIFF_NAMES):
                sel = self.save.diff == dn
                add((14 + i * 84, 58, 80, 30), "diff:" + dn, dn, DIFFS[dn]["col"] if sel else (60, 64, 80), size=17)
            for i, (wn, _st) in enumerate(WORLDS):
                ok = i == 0 or (i == 1 and self.save.d["unlocked"] >= 11) or (i == 2 and self.save.cleared(10))
                add((14 + i * 112, 94, 108, 28), "page:%d" % i, wn, (230, 120, 30) if self.page == i else (70, 80, 110), en=ok, size=17)
            for j, n in enumerate(WORLDS[self.page][1]):
                col, row = j % 2, j // 2
                add((14 + col * 172, 128 + row * 78, 160, 72), "stage:%d" % n, "", en=self.stage_open(n), style="card")
            add((14, 574, 160, 50), "hangar", "HANGAR", (50, 110, 200))
            add((186, 574, 160, 50), "title", "TITLE", (90, 95, 115))
        elif s == "hangar":
            add((12, 112, 36, 64), "ship_prev", "<", (70, 80, 110), size=30)
            add((312, 112, 36, 64), "ship_next", ">", (70, 80, 110), size=30)
            nsh = len(SHIPS)
            tw = min(34, 336 // nsh)
            for i in range(nsh):
                add((12 + i * tw, 62, tw - 2, 30), "ship:%d" % i, "", style="card")
            sh = SHIPS[self.h_idx]
            owned = sh["key"] in self.save.d["ships"]
            if owned:
                sel = self.save.d["ship"] == sh["key"]
                add((20, 290, 170, 30), "ship_act", "SELECTED" if sel else "SELECT",
                    (40, 150, 80) if sel else (50, 110, 200), size=20)
            else:
                ok = self.save.d["coins"] >= sh["price"]
                add((20, 290, 170, 30), "ship_act", "BUY %d" % sh["price"], (220, 150, 30), en=ok, size=20)
            add((200, 290, 140, 30), "skins", "SKINS", (170, 60, 190), size=19)
            for i, u in enumerate(UPGRADES):
                lv = self.save.upg(u["key"])
                y = 376 + i * 32
                if lv >= len(u["costs"]):
                    add((262, y, 80, 28), "upg:" + u["key"], "MAX", (70, 70, 80), en=False, size=18)
                else:
                    c = u["costs"][lv]
                    add((262, y, 80, 28), "upg:" + u["key"], str(c), (220, 150, 30), en=self.save.d["coins"] >= c, size=18)
            add((100, 584, 160, 44), "back", "BACK", (90, 95, 115))
        elif s == "skins":
            add((14, 50, 44, 40), "sk_prev", "<", (70, 80, 110), size=28)
            add((302, 50, 44, 40), "sk_next", ">", (70, 80, 110), size=28)
            for i, sk in enumerate(SKINS):
                c, r = i % 4, i // 4
                add((14 + c * 84, 98 + r * 74, 80, 70), "skin:%d" % i, "", style="card")
            sk = SKINS[self.sk_idx]
            owned = sk["key"] in self.save.d["skins"]
            ship = SHIPS[self.sk_ship]["key"]
            if owned:
                eq = self.save.skin_of(ship) == sk["key"]
                add((100, 528, 160, 42), "skin_act", "EQUIPPED" if eq else "EQUIP", (40, 150, 80) if eq else (50, 110, 200), size=22)
            elif sk["cond"][0] == "coins":
                add((100, 528, 160, 42), "skin_act", "BUY %d" % sk["cond"][1], (220, 150, 30),
                    en=self.save.d["coins"] >= sk["cond"][1], size=22)
            else:
                add((100, 528, 160, 42), "skin_act", "LOCKED", (90, 90, 100), en=False, size=22)
            add((100, 584, 160, 44), "skins_back", "BACK", (90, 95, 115))
        elif s == "playing":
            add(PAUSE_BTN, "pause", "II", (40, 40, 60), size=20, style="small")
        elif s == "paused":
            add((80, 262, 200, 54), "resume", "RESUME", (40, 150, 80), size=28)
            add((80, 330, 200, 48), "retry", "RETRY", (50, 110, 200))
            add((80, 392, 200, 48), "map", "STAGE SELECT", (90, 95, 115), size=22)
        elif s == "result":
            if self.result and self.result.get("has_next"):
                add((40, 470, 280, 54), "next", "NEXT STAGE", (230, 120, 30), size=30)
            add((40, 532, 135, 44), "retry", "RETRY", (50, 110, 200))
            add((185, 532, 135, 44), "hangar", "HANGAR", (50, 110, 200))
            add((40, 584, 280, 42), "map", "STAGE SELECT", (90, 95, 115), size=22)
        elif s == "gameover":
            add((60, 424, 240, 54), "retry", "RETRY", (230, 120, 30), size=30)
            add((60, 486, 115, 46), "hangar", "HANGAR", (50, 110, 200), size=22)
            add((185, 486, 115, 46), "map", "MAP", (90, 95, 115), size=22)
        return B

    def find_button(self, action):
        for b in self.buttons():
            if b["a"] == action:
                return b
        return None

    def do_action(self, a):
        global SOUND_ON
        sv = self.save.d
        if a == "start" or a == "map":
            self.set_state("select")
        elif a == "title":
            self.set_state("title")
        elif a == "hangar":
            self.hangar_back = self.state if self.state in ("title", "select", "result", "gameover") else "select"
            self.h_idx = next((i for i, s in enumerate(SHIPS) if s["key"] == sv["ship"]), 0)
            self.set_state("hangar")
            play_music("menu")
        elif a == "back":
            self.set_state(self.hangar_back)
        elif a == "sound":
            SOUND_ON = not SOUND_ON
            sv["sound"] = SOUND_ON
            self.save.save()
            if not SOUND_ON:
                try:
                    if MUSIC["chan"] is not None:
                        MUSIC["chan"].stop()
                except Exception:
                    pass
                MUSIC["cur"] = None
        elif a.startswith("stage:"):
            n = int(a.split(":")[1])
            if self.stage_open(n):
                self.start_stage(n)
            else:
                play("deny")
                self.show_toast("CLEAR %s FIRST" % ("STAGE %d" % (n - 1) if n <= MAIN_STAGES else "STAGE %d" % (10 if n == 21 else 20)))
        elif a.startswith("diff:"):
            dn = a.split(":")[1]
            if dn in DIFF_NAMES:
                sv["diff"] = dn
                self.D = DIFFS[dn]
                self.save.save()
        elif a.startswith("page:"):
            pg = int(a.split(":")[1])
            if 0 <= pg < len(WORLDS):
                self.page = pg
        elif a == "skins":
            self.sk_ship = self.h_idx
            cur = self.save.skin_of(SHIPS[self.sk_ship]["key"])
            self.sk_idx = next((i for i, k in enumerate(SKINS) if k["key"] == cur), 0)
            self.set_state("skins")
        elif a == "skins_back":
            self.h_idx = self.sk_ship
            self.set_state("hangar")
        elif a == "sk_prev":
            self.sk_ship = (self.sk_ship - 1) % len(SHIPS)
        elif a == "sk_next":
            self.sk_ship = (self.sk_ship + 1) % len(SHIPS)
        elif a.startswith("skin:"):
            self.sk_idx = int(a.split(":")[1]) % len(SKINS)
        elif a == "skin_act":
            sk = SKINS[self.sk_idx]
            ship = SHIPS[self.sk_ship]["key"]
            if sk["key"] in sv["skins"]:
                sv["skin"][ship] = sk["key"]
                self.save.save()
                self.show_toast("%s: %s" % (SHIPS[self.sk_ship]["name"], sk["name"]))
            elif sk["cond"][0] == "coins" and sv["coins"] >= sk["cond"][1]:
                sv["coins"] -= sk["cond"][1]
                sv["skins"].append(sk["key"])
                sv["skin"][ship] = sk["key"]
                self.save.save()
                play("buy")
                self.show_toast("%s SKIN UNLOCKED!" % sk["name"])
            else:
                play("deny")
                self.show_toast("NEED: " + skin_cond_text(sk))
        elif a.startswith("ship:"):
            self.h_idx = int(a.split(":")[1]) % len(SHIPS)
        elif a == "ship_prev":
            self.h_idx = (self.h_idx - 1) % len(SHIPS)
        elif a == "ship_next":
            self.h_idx = (self.h_idx + 1) % len(SHIPS)
        elif a == "ship_act":
            sh = SHIPS[self.h_idx]
            if sh["key"] in sv["ships"]:
                sv["ship"] = sh["key"]
                self.save.save()
            elif sv["coins"] >= sh["price"]:
                sv["coins"] -= sh["price"]
                sv["ships"].append(sh["key"])
                sv["ship"] = sh["key"]
                self.save.save()
                play("buy")
                self.show_toast("%s UNLOCKED!" % sh["name"])
            else:
                play("deny")
                self.show_toast("NOT ENOUGH COINS")
        elif a.startswith("upg:"):
            k = a.split(":")[1]
            u = next(u for u in UPGRADES if u["key"] == k)
            lv = self.save.upg(k)
            if lv < len(u["costs"]) and sv["coins"] >= u["costs"][lv]:
                sv["coins"] -= u["costs"][lv]
                sv["upg"][k] = lv + 1
                self.save.save()
                play("buy")
                self.show_toast("%s LV%d" % (u["name"], lv + 1))
            else:
                play("deny")
        elif a == "pause":
            if self.state == "playing":
                self.set_state("paused")
                try:
                    pygame.mixer.pause()
                except Exception:
                    pass
        elif a == "resume":
            self.state = "playing"
            self.state_t = 99.0
            self.pointers.clear()
            self.firing = False
            try:
                pygame.mixer.unpause()
            except Exception:
                pass
        elif a == "retry":
            try:
                pygame.mixer.unpause()
            except Exception:
                pass
            self.start_stage(self.stage)
        elif a == "next":
            if self.stage < NUM_STAGES and self.stage_open(self.stage + 1):
                self.start_stage(self.stage + 1)

    def click(self, action):
        """Tap the center of a button (used by the auto tester)."""
        b = self.find_button(action)
        if b is None:
            return False
        self.state_t = max(self.state_t, 1.0)
        self.pointer_down("t", b["r"].centerx, b["r"].centery)
        self.pointer_up("t", b["r"].centerx, b["r"].centery)
        return True

    def back_key(self):
        s = self.state
        if s in ("playing", "clear"):
            if s == "playing":
                self.do_action("pause")
        elif s == "paused":
            self.do_action("resume")
        elif s == "hangar":
            self.do_action("back")
        elif s == "skins":
            self.do_action("skins_back")
        elif s in ("select", "result", "gameover"):
            self.set_state("title" if s == "select" else "select")
        elif s == "title":
            return "quit"
        return None

    def pointer_down(self, pid, lx, ly):
        if self.state in ("playing", "clear"):
            if self.state == "playing" and PAUSE_BTN.inflate(12, 12).collidepoint(lx, ly):
                play("click")
                self.do_action("pause")
                return
            if self.player.skill and SKILL_BTN.inflate(10, 10).collidepoint(lx, ly):
                self.pointers[pid] = {"kind": "bomb"}
                self.use_skill()
            elif BOMB_BTN.inflate(10, 10).collidepoint(lx, ly):
                self.pointers[pid] = {"kind": "bomb"}
                self.use_bomb()
            else:
                self.pointers[pid] = {"kind": "move", "last": (lx, ly)}
                self.firing = True
            return
        if self.state_t < 0.25:
            return
        for b in self.buttons():
            if b["r"].collidepoint(lx, ly):
                if b["en"]:
                    play("click")
                    self.do_action(b["a"])
                elif b["a"].startswith("stage:"):
                    self.do_action(b["a"])
                else:
                    play("deny")
                    if b["a"] == "ship_act":
                        sh = SHIPS[self.h_idx]
                        self.show_toast("NEED %d COINS OR %s" % (sh["price"], ship_cond_text(sh)) if sh.get("cond") else "NEED %d COINS" % sh["price"])
                    elif b["a"] == "skin_act":
                        self.show_toast("NEED: " + skin_cond_text(SKINS[self.sk_idx]))
                    elif b["a"].startswith("page:"):
                        self.show_toast("CLEAR STAGE %d FIRST" % (10 if b["a"] == "page:1" else 10))
                return

    def pointer_move(self, pid, lx, ly):
        info = self.pointers.get(pid)
        if not info or info.get("kind") != "move":
            return
        lx0, ly0 = info["last"]
        self.want_dx += (lx - lx0) * 1.15
        self.want_dy += (ly - ly0) * 1.15
        info["last"] = (lx, ly)

    def pointer_up(self, pid, lx, ly):
        self.pointers.pop(pid, None)
        if not any(v.get("kind") == "move" for v in self.pointers.values()):
            self.firing = False

    def keydown(self, key):
        if key in (pygame.K_b, pygame.K_x, pygame.K_LSHIFT, pygame.K_RSHIFT):
            self.use_bomb()
        if key in (pygame.K_c, pygame.K_v):
            self.use_skill()
        if key in (pygame.K_p,):
            if self.state == "playing":
                self.do_action("pause")
            elif self.state == "paused":
                self.do_action("resume")
        if key == pygame.K_RETURN:
            if self.state == "title":
                self.do_action("start")
            elif self.state == "select":
                self.start_stage(self.save.d["unlocked"])
            elif self.state == "result":
                self.do_action("next" if self.result.get("has_next") else "map")
            elif self.state == "gameover":
                self.do_action("retry")
        if key == pygame.K_ESCAPE:
            return self.back_key()
        return None

    # ----- drawing -----
    def draw(self, surf):
        ox = oy = 0
        if self.shake > 0:
            mag = 4 * min(1.0, self.shake / 0.3)
            ox = int(random.uniform(-mag, mag))
            oy = int(random.uniform(-mag, mag))
        self._shake = (ox, oy)
        self.bg.draw(surf)
        s = self.state
        if s in ("title", "select", "hangar", "skins"):
            for j in self.title_jets:
                sp = pygame.transform.rotate(SPRITES[j[4]], 0)
                surf.blit(sp, (int(j[0] - sp.get_width() / 2), int(j[1])))
            if s == "title":
                self._draw_title(surf)
            elif s == "select":
                self._draw_select(surf)
            elif s == "skins":
                self._draw_skins(surf)
            else:
                self._draw_hangar(surf)
        else:
            self._draw_scene(surf)
            self._draw_hud(surf)
            if s == "playing" or s == "clear":
                self._draw_overlays(surf)
                self._draw_bomb_btn(surf)
            elif s == "paused":
                self._dim(surf, 150)
                text(surf, "PAUSED", 52, (255, 255, 255), LW // 2, 180)
            elif s == "result":
                self._draw_result(surf)
            elif s == "gameover":
                self._draw_gameover(surf)
        for b in self.buttons():
            if b["style"] != "card":
                draw_button(surf, b)
        if self.toast_t > 0 and self.toast:
            img = get_font(22).render(self.toast, True, (255, 255, 255))
            r = img.get_rect(center=(LW // 2, LH - 120)).inflate(24, 14)
            box = _surf(r.w, r.h, (0, 0, 0, 190))
            surf.blit(box, r.topleft)
            surf.blit(img, img.get_rect(center=r.center))

    def _dim(self, surf, a):
        surf.blit(_surf(LW, LH, (0, 0, 10, a)), (0, 0))

    def _draw_scene(self, surf):
        for it in self.items:
            it.draw(surf)
        for e in self.enemies:
            if e.pattern == "ground":
                e.draw(surf)
        for e in self.enemies:
            if e.pattern != "ground":
                e.draw(surf)
        p = self.player
        if p.laser_on and not p.hidden:
            w = 12 + 2 * p.shot
            fl = 1.0 + 0.15 * math.sin(self.total_t * 40)
            glow = _surf(int(w * 2.4), int(p.y))
            gw = glow.get_width()
            pygame.draw.rect(glow, (80, 220, 255, 70), (0, 0, gw, int(p.y)))
            surf.blit(glow, (int(p.x - gw / 2), 0))
            pygame.draw.rect(surf, (90, 230, 255), (int(p.x - w * fl / 2), 0, int(w * fl), int(p.y - 14)))
            pygame.draw.rect(surf, (230, 255, 255), (int(p.x - w * 0.22), 0, max(2, int(w * 0.44)), int(p.y - 14)))
            pygame.draw.circle(surf, (230, 255, 255), (int(p.x), int(p.y - 16)), int(w * 0.7))
        for b in self.p_bullets:
            b.draw(surf)
        p.draw(surf)
        for b in self.e_bullets:
            b.draw(surf)
        if self.beams:
            glow = _surf(LW, LH)
            for bm in self.beams:
                bm.draw(surf, glow)
            surf.blit(glow, (0, 0))
        self._draw_skill_fx(surf)
        for pt in self.particles:
            pt.draw(surf)
        if self.flash > 0:
            a = int(190 * min(1.0, self.flash / 0.25))
            surf.blit(_surf(LW, LH, (255, 255, 230, a)), (0, 0))

    def _draw_hud(self, surf):
        bar = _surf(LW, 26, (0, 0, 0, 120))
        surf.blit(bar, (0, 0))
        text(surf, "SCORE %d" % self.score, 20, (255, 255, 255), 8, 5, "l", False)
        text(surf, "%s  %s" % (stage_label(self.stage), self.save.diff), 17, DIFFS[self.save.diff]["col"] if self.save.diff != "EASY" else (180, 220, 255), LW // 2, 6, "c", False)
        cimg = get_font(20).render(str(self.coins_run), True, (255, 220, 80))
        surf.blit(cimg, (LW - cimg.get_width() - 8, 5))
        draw_coin_icon(surf, LW - cimg.get_width() - 26, 6)
        if self.rush:
            frac = self.rush_i / float(len(self.rush))
        else:
            length = STAGES[self.stage - 1]["length"] + 4.5
            frac = clamp(self.stage_t / length, 0, 1)
        pygame.draw.rect(surf, (40, 40, 50), (0, 26, LW, 3))
        pygame.draw.rect(surf, (255, 200, 60) if frac < 1 else (255, 70, 60), (0, 26, int(LW * frac), 3))
        p = self.player
        icon = skin_life(p.key, p.skin)
        for i in range(min(p.lives, 8)):
            surf.blit(icon, (6 + i * (icon.get_width() + 3), 33))
        info = "SHOT %d   MSL %d   OPT %d" % (p.shot, p.missile, p.options)
        text(surf, info, 16, (150, 230, 255), 8, LH - 20, "l", True)
        if p.laser > 0:
            text(surf, "LASER", 14, (255, 240, 120), 8, LH - 36, "l", True)
            pygame.draw.rect(surf, (40, 40, 40), (52, LH - 34, 90, 7))
            pygame.draw.rect(surf, (90, 230, 255), (52, LH - 34, int(90 * min(1, p.laser / LASER_TIME)), 7))
        if p.shield > 0:
            text(surf, "SHIELD", 14, (120, 255, 170), 150 if p.laser > 0 else 8, LH - 36, "l", True)
        tgt = None
        name = ""
        if self.boss is not None and self.boss.phase > 0 and self.boss.dying <= 0:
            tgt, name = self.boss, self.boss.name
        elif self.midboss is not None and not self.midboss.dead and self.midboss.y > 0:
            tgt, name = self.midboss, "MID BOSS"
        if tgt is not None:
            bw, bh = 250, 9
            bx, by = (LW - bw) // 2, 80
            text(surf, name, 18, (255, 210, 210), LW // 2, 63)
            pygame.draw.rect(surf, (40, 0, 0), (bx - 2, by - 2, bw + 4, bh + 4), border_radius=3)
            fr = clamp(tgt.hp / max(1, tgt.max_hp), 0, 1)
            col = (230, 50, 40) if fr > 0.33 else (255, 140, 30)
            pygame.draw.rect(surf, col, (bx, by, int(bw * fr), bh), border_radius=2)
            if tgt.boss:
                marks = [0.5] if tgt.nphases == 2 else [0.66, 0.33]
                for m in marks:
                    pygame.draw.line(surf, (255, 255, 255), (bx + int(bw * m), by - 2), (bx + int(bw * m), by + bh + 1), 1)

    def _draw_overlays(self, surf):
        sd = STAGES[self.stage - 1]
        if self.state == "clear":
            text(surf, "STAGE CLEAR!", 50, (255, 230, 80), LW // 2, 230)
            text(surf, "BOSS DEFEATED", 24, (255, 255, 255), LW // 2, 280)
            return
        if self.stage_t < 3.2:
            a = int(170 * min(1.0, (3.2 - self.stage_t) / 0.6))
            surf.blit(_surf(LW, 110, (0, 0, 20, a)), (0, 215))
            text(surf, "%s  -  %s" % (stage_label(self.stage), self.save.diff), 26, (180, 220, 255), LW // 2, 226)
            text(surf, sd["name"], 46, (255, 240, 200), LW // 2, 252)
            text(surf, sd["sub"], 20, (220, 220, 230), LW // 2, 294)
        elif self.warn_t > 0:
            on = int(self.warn_t * 4) % 2 == 0
            for y in (226, 336):
                band = _surf(LW, 22, (200, 0, 0, 150))
                off = int(self.total_t * 120) % 40
                for x in range(-40, LW + 40, 40):
                    pygame.draw.polygon(band, (255, 220, 0, 170), [(x + off, 0), (x + off + 14, 0), (x + off + 4, 22), (x + off - 10, 22)])
                surf.blit(band, (0, y))
            if on:
                text(surf, "WARNING", 58, (255, 60, 50), LW // 2, 258)
            text(surf, (self.warn_name or BOSS_DEFS[min(self.stage, MAIN_STAGES)]["name"]) + " APPROACHING", 20, (255, 220, 200), LW // 2, 308)
        elif self.msg_t > 0 and self.msg:
            text(surf, self.msg, 34, (255, 240, 200), LW // 2, int(LH * 0.32))

    def _draw_bomb_btn(self, surf):
        r = BOMB_BTN
        ov = _surf(r.w + 4, r.h + 4)
        c = (r.w // 2 + 2, r.h // 2 + 2)
        p = self.player
        ready = p.bombs > 0 and self.bomb_cool <= 0 and not p.hidden
        col = (210, 60, 50, 170) if ready else (80, 80, 90, 120)
        pygame.draw.circle(ov, col, c, r.w // 2)
        pygame.draw.circle(ov, (255, 255, 255, 200), c, r.w // 2, 2)
        lab = get_font(16).render("BOMB", True, (255, 255, 255))
        ov.blit(lab, (c[0] - lab.get_width() // 2, c[1] - 13))
        n = get_font(20).render(str(p.bombs), True, (255, 230, 80))
        ov.blit(n, (c[0] - n.get_width() // 2, c[1] + 3))
        surf.blit(ov, (r.x - 2, r.y - 2))
        self._draw_skill_btn(surf)

    def _draw_title(self, surf):
        self._dim(surf, 60)
        text(surf, "SKY FIGHTER", 58, (255, 245, 210), LW // 2, 58)
        big = get_font(150)
        for dx, dy, col in ((4, 5, (90, 20, 10)), (-2, 0, (200, 60, 30)), (2, 0, (200, 60, 30)), (0, -2, (200, 60, 30)), (0, 2, (200, 60, 30))):
            img = big.render("2", True, col)
            surf.blit(img, (LW // 2 - img.get_width() // 2 + dx, 98 + dy))
        img = big.render("2", True, (255, 210, 60))
        surf.blit(img, (LW // 2 - img.get_width() // 2, 98))
        img2 = big.render("2", True, (255, 245, 170))
        clip = img2.subsurface((0, 0, img2.get_width(), img2.get_height() // 2))
        surf.blit(clip, (LW // 2 - img.get_width() // 2, 98))
        bob = math.sin(self.state_t * 2.2) * 6
        shk = self.save.d["ship"]
        skn = self.save.skin_of(shk)
        base = skin_ship(shk, skn)
        sp = pygame.transform.smoothscale(base, (int(base.get_width() * 1.8), int(base.get_height() * 1.8)))
        th = skin_thrust(SHIP_BY_KEY[shk]["thrust"], skn)
        ths = pygame.transform.scale(th, (20, int(24 + 6 * math.sin(self.state_t * 30))))
        surf.blit(ths, (LW // 2 - 10, int(300 + bob + sp.get_height() / 2 - 8)))
        surf.blit(sp, (LW // 2 - sp.get_width() // 2, int(300 + bob - sp.get_height() / 2)))
        text(surf, "22 STAGES - 20 BOSSES - 10 FIGHTERS - 18 SKINS", 14, (200, 225, 255), LW // 2, 236)
        sv = self.save.d
        text(surf, "%s  STARS %d/%d   COINS %d" % (self.save.diff, self.save.total_stars(), NUM_STAGES * 3, sv["coins"]), 17, (255, 220, 100), LW // 2, 560)
        text(surf, "Drag to move - hold to fire - BOMB button", 16, (210, 225, 235), LW // 2, 588)
        text(surf, "v" + VERSION, 15, (150, 170, 190), LW // 2, 618)

    def _thumb(self, theme):
        key = "thumb_" + theme
        t = SPRITES.get(key)
        if t is None:
            bg = self.get_bg(theme)
            full = pygame.Surface((LW, LH))
            full.blit(bg.static, (0, 0))
            full.blit(bg.tile, (0, 0))
            full.blit(bg.tile2, (0, 0))
            crop = full.subsurface((0, 240, LW, 162)).copy()
            t = pygame.transform.smoothscale(crop, (160, 72))
            SPRITES[key] = t
        return t

    def _draw_select(self, surf):
        self._dim(surf, 110)
        text(surf, "STAGE SELECT", 30, (255, 245, 210), LW // 2, 4)
        sv = self.save.d
        draw_star(surf, 24, 44, 8)
        text(surf, "%d / %d" % (self.save.total_stars(), NUM_STAGES * 3), 18, (255, 230, 120), 36, 36, "l")
        cimg = get_font(20).render(str(sv["coins"]), True, (255, 220, 80))
        surf.blit(cimg, (LW - cimg.get_width() - 12, 36))
        draw_coin_icon(surf, LW - cimg.get_width() - 30, 38)
        text(surf, "DIFFICULTY", 13, (200, 210, 230), LW // 2, 42)
        for b in self.buttons():
            if b["style"] != "card":
                continue
            n = int(b["a"].split(":")[1])
            r = b["r"]
            sd = STAGES[n - 1]
            surf.blit(self._thumb(sd["theme"]), r.topleft)
            shade = _surf(r.w, r.h)
            for y in range(r.h):
                pygame.draw.line(shade, (0, 0, 0, int(40 + 120 * y / r.h)), (0, y), (r.w, y))
            surf.blit(shade, r.topleft)
            text(surf, stage_label(n), 16, (200, 225, 255) if n <= MAIN_STAGES else (255, 150, 120), r.x + 8, r.y + 4, "l")
            text(surf, sd["name"], 21 if len(sd["name"]) < 13 else 18, (255, 255, 255), r.x + 8, r.y + 20, "l")
            if b["en"]:
                st = self.save.stars(n)
                for k in range(3):
                    draw_star(surf, r.x + 16 + k * 20, r.y + 56, 8, k < st)
                best = self.save.best(n)
                if best:
                    text(surf, str(best), 15, (255, 230, 150), r.right - 6, r.y + 49, "r")
                for k, dn in enumerate(DIFF_NAMES):
                    if self.save.stars(n, dn) > 0:
                        pygame.draw.rect(surf, DIFFS[dn]["col"], (r.x + 84 + k * 9, r.y + 38, 7, 7))
                if st == 0:
                    pulse = int(127 + 127 * math.sin(self.state_t * 6))
                    pygame.draw.rect(surf, (255, 220, pulse // 2), r, 3, border_radius=8)
                    text(surf, "NEW", 16, (255, 240, 120), r.right - 6, r.y + 5, "r")
                else:
                    pygame.draw.rect(surf, (230, 235, 255), r, 2, border_radius=8)
            else:
                surf.blit(_surf(r.w, r.h, (0, 0, 0, 160)), r.topleft)
                lx, ly = r.right - 30, r.y + 44
                pygame.draw.rect(surf, (200, 200, 210), (lx - 9, ly - 2, 18, 14), border_radius=2)
                pygame.draw.arc(surf, (200, 200, 210), (lx - 7, ly - 13, 14, 18), 0, math.pi, 3)
                text(surf, "LOCKED", 16, (190, 190, 200), r.x + 8, r.y + 50, "l")
                pygame.draw.rect(surf, (90, 90, 100), r, 2, border_radius=8)
        if self.page == 2:
            hint = "EX-1: clear STAGE 10   EX-2: clear STAGE 20"
        else:
            hint = "3 stars = no miss   2 stars = 2 miss or less"
        text(surf, hint, 15, (210, 220, 235), LW // 2, 520)
        D = DIFFS[self.save.diff]
        text(surf, "%s: enemy HP x%.2f  bullets x%.2f  coins x%.1f" % (self.save.diff, D["hp"], D["bspd"], D["mult"]), 14, D["col"] if self.save.diff != "EASY" else (150, 230, 160), LW // 2, 542)

    def _draw_hangar(self, surf):
        self._dim(surf, 120)
        sv = self.save.d
        text(surf, "HANGAR", 36, (255, 245, 210), LW // 2, 8)
        cimg = get_font(24).render(str(sv["coins"]), True, (255, 220, 80))
        surf.blit(cimg, (LW - cimg.get_width() - 12, 14))
        draw_coin_icon(surf, LW - cimg.get_width() - 30, 16)
        panel = _surf(340, 284, (10, 20, 40, 170))
        surf.blit(panel, (10, 56))
        pygame.draw.rect(surf, (120, 160, 220), (10, 56, 340, 284), 2, border_radius=8)
        sh = SHIPS[self.h_idx]
        owned = sh["key"] in sv["ships"]
        for b in self.buttons():
            if not b["a"].startswith("ship:"):
                continue
            i = int(b["a"].split(":")[1])
            r = b["r"]
            own_i = SHIPS[i]["key"] in sv["ships"]
            pygame.draw.rect(surf, (28, 38, 70) if i != self.h_idx else (60, 80, 140), r, border_radius=5)
            im = skin_ship(SHIPS[i]["key"], sv["skin"].get(SHIPS[i]["key"], "standard") if SHIPS[i]["key"] in sv["ships"] else "standard")
            sc = min((r.h - 4) / float(im.get_height()), (r.w - 4) / float(im.get_width()))
            im = pygame.transform.smoothscale(im, (max(4, int(im.get_width() * sc)), max(4, int(im.get_height() * sc))))
            if not own_i:
                im = im.copy()
                im.fill((0, 0, 0, 150), special_flags=pygame.BLEND_RGBA_MULT)
            surf.blit(im, (r.centerx - im.get_width() // 2, r.centery - im.get_height() // 2))
            if sv["ship"] == SHIPS[i]["key"]:
                pygame.draw.rect(surf, (90, 230, 120), r, 2, border_radius=5)
            elif i == self.h_idx:
                pygame.draw.rect(surf, (255, 255, 255), r, 2, border_radius=5)
        base = skin_ship(sh["key"], self.save.skin_of(sh["key"]))
        sc = min(1.7, 74.0 / base.get_height())
        sp = pygame.transform.smoothscale(base, (int(base.get_width() * sc), int(base.get_height() * sc)))
        if not owned:
            sp = sp.copy()
            sp.fill((0, 0, 0, 150), special_flags=pygame.BLEND_RGBA_MULT)
        bob = math.sin(self.state_t * 2.5) * 3
        surf.blit(sp, (LW // 2 - sp.get_width() // 2, int(134 + bob - sp.get_height() / 2)))
        text(surf, sh["name"], 28, (255, 255, 255), LW // 2, 174)
        text(surf, sh["desc"], 15, (200, 220, 240), LW // 2, 205)
        rows = (("POWER", sh["stats"][1], "%d" % sh["stats"][1]), ("SPEED", sh["stats"][0], "%d" % sh["speed"]),
                ("BOMB", min(5, sh["bombs"]), "%d" % sh["bombs"]), ("ARMOR", sh["stats"][2], "HP%d" % (3 + sh["lives"])))
        for i, (lab, v, num) in enumerate(rows):
            y = 226 + i * 15
            text(surf, lab, 14, (180, 200, 220), 20, y, "l", False)
            for k in range(5):
                col = (90, 220, 255) if k < v else (50, 60, 80)
                pygame.draw.rect(surf, col, (74 + k * 20, y + 2, 17, 9), border_radius=2)
            text(surf, num, 12, (255, 235, 150), 180, y + 1, "r", False)
        skl = sh.get("skill")
        if skl:
            text(surf, "SKILL: " + skl["name"], 14, skl["col"], 190, 226, "l", False)
            for i, ln in enumerate(wrap_text(skl["desc"], 12, 156)[:5]):
                text(surf, ln, 12, (205, 215, 232), 190, 242 + i * 12, "l", False)
        else:
            text(surf, "NO SKILL", 14, (150, 160, 180), 190, 226, "l", False)
            text(surf, "Classic fighter.", 12, (170, 180, 200), 190, 242, "l", False)
        if not owned:
            text(surf, "or %s to unlock free" % ship_cond_text(sh), 13, (255, 220, 150), LW // 2, 324)
        panel2 = _surf(340, 228, (10, 20, 40, 170))
        surf.blit(panel2, (10, 344))
        pygame.draw.rect(surf, (120, 160, 220), (10, 344, 340, 228), 2, border_radius=8)
        text(surf, "UPGRADES", 20, (255, 230, 150), LW // 2, 349)
        for i, u in enumerate(UPGRADES):
            y = 376 + i * 32
            lv = self.save.upg(u["key"])
            text(surf, u["name"], 18, (255, 255, 255), 20, y, "l", False)
            text(surf, u["desc"], 13, (170, 190, 210), 20, y + 15, "l", False)
            for k in range(len(u["costs"])):
                col = (255, 210, 60) if k < lv else (60, 65, 80)
                pygame.draw.rect(surf, col, (196 + k * 20, y + 8, 16, 10), border_radius=2)

    def _draw_skins(self, surf):
        self._dim(surf, 130)
        sv = self.save.d
        text(surf, "SKINS", 34, (255, 245, 210), LW // 2, 8)
        cimg = get_font(22).render(str(sv["coins"]), True, (255, 220, 80))
        surf.blit(cimg, (LW - cimg.get_width() - 12, 16))
        draw_coin_icon(surf, LW - cimg.get_width() - 30, 18)
        text(surf, "%d/%d" % (len([k for k in sv["skins"] if k in SKIN_BY_KEY]), len(SKINS)), 18, (255, 160, 240), 12, 16, "l")
        ship = SHIPS[self.sk_ship]
        text(surf, ship["name"], 26, (255, 255, 255), LW // 2, 52)
        text(surf, "skins work on every fighter", 13, (180, 200, 220), LW // 2, 78)
        eq = self.save.skin_of(ship["key"])
        for b in self.buttons():
            if b["style"] != "card":
                continue
            i = int(b["a"].split(":")[1])
            sk = SKINS[i]
            r = b["r"]
            owned = sk["key"] in sv["skins"]
            pygame.draw.rect(surf, (20, 26, 50), r, border_radius=8)
            img = skin_ship(ship["key"], sk["key"])
            sc = min(44.0 / img.get_height(), 60.0 / img.get_width())
            img = pygame.transform.smoothscale(img, (max(4, int(img.get_width() * sc)), max(4, int(img.get_height() * sc))))
            if sk["bullet"]:
                bc = sk["bullet"] if sk["bullet"] != "rainbow" else hue_col(self.state_t * 120)
                for k in range(3):
                    pygame.draw.circle(surf, bc, (r.x + 9, r.y + 10 + k * 11), 3)
            surf.blit(img, (r.centerx - img.get_width() // 2, r.y + 4))
            text(surf, sk["name"], 12, (255, 255, 255), r.centerx, r.bottom - 17, "c", False)
            if not owned:
                surf.blit(_surf(r.w, r.h, (0, 0, 0, 140)), r.topleft)
                lx, ly = r.right - 14, r.y + 12
                pygame.draw.rect(surf, (210, 210, 220), (lx - 6, ly, 12, 9), border_radius=2)
                pygame.draw.arc(surf, (210, 210, 220), (lx - 5, ly - 8, 10, 12), 0, math.pi, 2)
                if sk["cond"][0] == "coins":
                    text(surf, str(sk["cond"][1]), 12, (255, 220, 80), r.centerx, r.y + 30, "c")
            if sk["key"] == eq:
                pygame.draw.rect(surf, (90, 230, 120), r, 3, border_radius=8)
            if i == self.sk_idx:
                pulse = int(180 + 70 * math.sin(self.state_t * 6))
                pygame.draw.rect(surf, (255, pulse, 60), r.inflate(4, 4), 2, border_radius=9)
            else:
                pygame.draw.rect(surf, (90, 100, 130), r, 1, border_radius=8)
        sk = SKINS[self.sk_idx]
        panel = _surf(340, 50, (10, 20, 40, 190))
        surf.blit(panel, (10, 472))
        pygame.draw.rect(surf, (200, 140, 230), (10, 472, 340, 50), 2, border_radius=8)
        big = skin_ship(ship["key"], sk["key"])
        sc = 40.0 / big.get_height()
        big = pygame.transform.smoothscale(big, (int(big.get_width() * sc), 40))
        surf.blit(big, (22, 477))
        text(surf, sk["name"], 20, (255, 255, 255), 74, 476, "l", False)
        owned = sk["key"] in sv["skins"]
        cond = "OWNED" if owned else "UNLOCK: " + skin_cond_text(sk)
        text(surf, cond, 14, (150, 255, 170) if owned else (255, 220, 150), 74, 500, "l", False)

    def _draw_result(self, surf):
        r = self.result or {}
        self._dim(surf, 150)
        panel = _surf(320, 384, (10, 20, 45, 200))
        surf.blit(panel, (20, 70))
        pygame.draw.rect(surf, (255, 210, 90), (20, 70, 320, 384), 2, border_radius=10)
        final = r.get("final")
        text(surf, "ALL CLEAR!" if final else "STAGE CLEAR!", 46, (255, 225, 80), LW // 2, 84)
        text(surf, "%s  %s  [%s]" % (stage_label(self.stage), STAGES[self.stage - 1]["name"], self.save.diff), 19, (200, 220, 255), LW // 2, 128)
        for k in range(3):
            appear = 0.4 + k * 0.35
            if self.state_t >= appear:
                sc = min(1.0, (self.state_t - appear) / 0.18)
                sc = sc * (1.0 + 0.25 * math.sin(min(1.0, sc) * math.pi))
                draw_star(surf, 110 + k * 70, 180, int(26 * sc) + 1, k < r.get("stars", 0))
        y = 222
        text(surf, "SCORE  %d" % r.get("score", 0), 28, (255, 255, 255), LW // 2, y)
        if r.get("record") and int(self.state_t * 3) % 2 == 0:
            text(surf, "NEW RECORD!", 20, (255, 120, 90), LW // 2, y + 26)
        text(surf, "BEST  %d" % r.get("best", 0), 20, (255, 220, 120), LW // 2, y + 48)
        text(surf, "COINS +%d" % r.get("coins", 0), 26, (255, 215, 60), LW // 2, y + 74)
        text(surf, "(collected %d + bonus %d)" % (r.get("collected", 0), r.get("bonus", 0)), 15, (210, 210, 220), LW // 2, y + 98)
        text(surf, "MISS  %d" % r.get("misses", 0), 20, (220, 220, 230), LW // 2, y + 118)
        yy = y + 146
        if r.get("unlocked"):
            text(surf, "STAGE %d UNLOCKED!" % r["unlocked"], 22, (120, 255, 160), LW // 2, yy)
            yy += 24
        if r.get("extra"):
            text(surf, "EXTRA %s UNLOCKED!" % r["extra"], 20, (255, 150, 120), LW // 2, yy)
            yy += 22
        for nm in r.get("ships", []):
            text(surf, "NEW FIGHTER: %s!" % nm, 20, (120, 220, 255), LW // 2, yy)
            yy += 22
        for nm in r.get("skins", [])[:3]:
            text(surf, "NEW SKIN: %s!" % nm, 20, (255, 160, 240), LW // 2, yy)
            yy += 22
        if final:
            text(surf, "THANK YOU FOR PLAYING!", 22, (255, 200, 230), LW // 2, yy)
            if random.random() < 0.3:
                self.burst(random.uniform(30, LW - 30), random.uniform(80, 300), 12,
                           random.choice([(255, 220, 80), (120, 220, 255), (255, 120, 200)]), 160, 0.8, 3)

    def _draw_gameover(self, surf):
        r = self.result or {}
        self._dim(surf, 160)
        text(surf, "GAME OVER", 56, (255, 80, 70), LW // 2, 170)
        text(surf, "%s  %s  [%s]" % (stage_label(self.stage), STAGES[self.stage - 1]["name"], self.save.diff), 19, (200, 220, 255), LW // 2, 226)
        text(surf, "SCORE  %d" % r.get("score", 0), 28, (255, 255, 255), LW // 2, 258)
        text(surf, "BEST  %d" % r.get("best", 0), 20, (255, 220, 120), LW // 2, 290)
        text(surf, "COINS +%d (kept)" % r.get("coins", 0), 22, (255, 215, 60), LW // 2, 318)
        text(surf, "TIP: buy upgrades in the HANGAR!", 17, (200, 230, 255), LW // 2, 370)
        if self.save.diff != "EASY":
            text(surf, "Too hard? Try an easier difficulty.", 15, (200, 230, 255), LW // 2, 394)


def text(surf, s, size, col, x, y, align="c", shadow=True):
    f = get_font(size)
    img = f.render(s, True, col)
    if align == "c":
        x -= img.get_width() // 2
    elif align == "r":
        x -= img.get_width()
    if shadow:
        surf.blit(f.render(s, True, (0, 0, 0)), (int(x) + 2, int(y) + 2))
    surf.blit(img, (int(x), int(y)))
    return img.get_width()


def draw_button(surf, b):
    r = b["r"]
    col = b["col"] if b["en"] else (70, 72, 82)
    if b["style"] == "small":
        ov = _surf(r.w, r.h)
        pygame.draw.rect(ov, (0, 0, 0, 120), (0, 0, r.w, r.h), border_radius=6)
        pygame.draw.rect(ov, (255, 255, 255, 170), (0, 0, r.w, r.h), 2, border_radius=6)
        pygame.draw.rect(ov, (255, 255, 255, 220), (r.w // 2 - 6, 8, 4, r.h - 16))
        pygame.draw.rect(ov, (255, 255, 255, 220), (r.w // 2 + 2, 8, 4, r.h - 16))
        surf.blit(ov, r.topleft)
        return
    sh = _surf(r.w, r.h, (0, 0, 0, 110))
    surf.blit(sh, (r.x, r.y + 3))
    pygame.draw.rect(surf, col, r, border_radius=10)
    light = tuple(min(255, c + 45) for c in col)
    pygame.draw.rect(surf, light, (r.x + 3, r.y + 3, r.w - 6, r.h // 2 - 2), border_radius=8)
    pygame.draw.rect(surf, (255, 255, 255) if b["en"] else (120, 120, 130), r, 2, border_radius=10)
    f = get_font(b["size"])
    img = f.render(b["label"], True, (255, 255, 255) if b["en"] else (160, 160, 170))
    surf.blit(f.render(b["label"], True, (0, 0, 0)), (r.centerx - img.get_width() // 2 + 1, r.centery - img.get_height() // 2 + 2))
    surf.blit(img, (r.centerx - img.get_width() // 2, r.centery - img.get_height() // 2 + 1))


# ---------------------------------------------------------------------------
# Display / letterbox
# ---------------------------------------------------------------------------

class View:
    def __init__(self, window):
        self.window = window
        self.logical = pygame.Surface((LW, LH))
        self.rect = pygame.Rect(0, 0, LW, LH)
        self.scale = 1.0
        self.layout()

    def layout(self):
        try:
            ww, wh = self.window.get_size()
        except Exception:
            ww, wh = LW, LH
        if ww <= 0 or wh <= 0:
            ww, wh = LW, LH
        sc = min(ww / LW, wh / LH)
        gw, gh = max(1, int(LW * sc)), max(1, int(LH * sc))
        self.scale = sc
        self.rect = pygame.Rect((ww - gw) // 2, (wh - gh) // 2, gw, gh)

    def present(self, game):
        self.layout()
        self.window.fill((0, 0, 0))
        ox, oy = getattr(game, "_shake", (0, 0))
        if self.rect.size == (LW, LH) and not ox and not oy:
            self.window.blit(self.logical, self.rect.topleft)
        else:
            scaled = pygame.transform.scale(self.logical, self.rect.size)
            self.window.blit(scaled, (self.rect.x + int(ox * self.scale), self.rect.y + int(oy * self.scale)))

    def to_logical(self, sx, sy):
        self.layout()
        if self.scale <= 0:
            return sx, sy
        return (sx - self.rect.x) / self.scale, (sy - self.rect.y) / self.scale


def make_window():
    size = os.environ.get("SHOOTER_WINDOW")
    if size:
        w, h = map(int, size.lower().split("x"))
        return pygame.display.set_mode((w, h))
    if os.environ.get("SDL_VIDEODRIVER", "") == "dummy":
        return pygame.display.set_mode((LW, LH))
    try:
        w = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        if w.get_width() <= 1 or w.get_height() <= 1:
            raise RuntimeError("bad fullscreen size")
        return w
    except Exception:
        return pygame.display.set_mode((LW, LH))


def capture(surf, path, scale=2):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    img = pygame.transform.scale(surf, (LW * scale, LH * scale)) if scale != 1 else surf
    pygame.image.save(img, path)
    return path


# ---------------------------------------------------------------------------
# Automatic play test (headless)
# ---------------------------------------------------------------------------

class AutoTester:
    SHIP_PLAN = {1: "falcon", 2: "viper", 3: "titan", 4: "phantom", 5: "nova", 6: "aegis",
                 7: "chrono", 8: "storm", 9: "drake", 10: "singularity", 11: "nova", 12: "aegis",
                 13: "chrono", 14: "storm", 15: "drake", 16: "singularity", 17: "falcon", 18: "nova",
                 19: "chrono", 20: "storm", 21: "drake", 22: "singularity"}
    SKIN_PLAN = [("falcon", "gold"), ("viper", "crimson"), ("titan", "emerald"), ("phantom", "sakura"),
                 ("nova", "emerald"), ("aegis", "sakura"), ("chrono", "crimson"), ("storm", "midnight"),
                 ("drake", "camo"), ("singularity", "gold")]

    def plan(self, st, default=None):
        return self.force or self.SHIP_PLAN.get(st, default)

    def __init__(self, game, stages, shot, log, gameover_test=True, diff="NORMAL", cont=False, force=None):
        self.force = force
        self.diff = diff
        self.cont = cont
        self.skins_done = False
        self.pages_shot = set()
        self.g = game
        self.stages = list(stages)
        self.i = 0
        self.shot = shot
        self.log = log
        self.done = False
        self.ok = True
        self.records = []
        self.mode = "stages"
        self.gameover_test = gameover_test
        self.paused_done = False
        self.touch = None
        self.touch_ok = None
        self.upg_bought = False
        self.errors = []

    def cur(self):
        return self.stages[self.i] if self.i < len(self.stages) else None

    def fail(self, msg):
        self.ok = False
        self.errors.append(msg)
        self.log("FAIL: " + msg)

    def tick(self, dt):
        g = self.g
        s = g.state
        st = self.cur()
        if s == "title":
            if g.state_t > 1.0:
                self.shot("01_title")
                g.click("start")
        elif s == "select":
            if g.state_t < 0.8:
                return
            if g.save.diff != self.diff:
                g.click("diff:" + self.diff)
                return
            self.shot("02_select")
            if self.mode == "gameover":
                if g.page != 0:
                    g.click("page:0")
                    return
                g.click("stage:3")
                return
            if st is None:
                return
            pg = next(i for i, (_n, lst) in enumerate(WORLDS) if st in lst)
            if g.page != pg:
                g.click("page:%d" % pg)
                return
            if pg not in self.pages_shot:
                self.pages_shot.add(pg)
                self.shot("02_select_page%d_%s" % (pg + 1, g.save.diff))
            want = self.plan(st, "falcon")
            if g.save.d["ship"] != want:
                g.click("hangar")
                return
            if not g.click("stage:%d" % st):
                self.fail("no button for stage %d" % st)
                self.done = True
        elif s == "hangar":
            if g.state_t < 0.5:
                return
            want = self.plan(st, "falcon")
            if SHIPS[g.h_idx]["key"] != want:
                g.click("ship:%d" % next(i for i, x in enumerate(SHIPS) if x["key"] == want))
                return
            if not self.upg_bought:
                self.shot("03_hangar")
                for k in ("power", "magnet", "bombs"):
                    g.click("upg:" + k)
                self.upg_bought = True
            if not self.skins_done:
                g.click("skins")
                return
            if g.save.d["ship"] != want:
                g.click("ship_act")
                if g.save.d["ship"] != want:
                    self.fail("could not select ship %s" % want)
                    g.save.d["ship"] = want
                self.shot("04_hangar_%s" % want)
                return
            g.click("back")
        elif s == "skins":
            if g.state_t < 0.5:
                return
            if not self.skins_done:
                self.shot("05_skins_before")
                for ship, sk in self.SKIN_PLAN:
                    g.sk_ship = next(i for i, x in enumerate(SHIPS) if x["key"] == ship)
                    g.click("skin:%d" % next(i for i, x in enumerate(SKINS) if x["key"] == sk))
                    g.click("skin_act")
                    if g.save.skin_of(ship) != sk:
                        self.fail("could not buy/equip skin %s on %s" % (sk, ship))
                # show a locked achievement skin in the info panel
                g.sk_ship = 0
                g.click("skin:%d" % next(i for i, x in enumerate(SKINS) if x["key"] == "dragon"))
                self.skins_done = True
                self.log("skins: bought+equipped %s" % self.SKIN_PLAN)
                return
            self.shot("05_skins")
            g.click("skins_back")
        elif s in ("playing", "clear"):
            self._play(dt)
        elif s == "paused":
            if g.state_t > 0.5:
                self.shot("stage%02d_pause" % g.stage)
                g.click("resume")
        elif s == "result":
            if g.state_t < 1.6:
                return
            r = g.result
            self.shot("stage%02d_result" % g.stage)
            self.records.append(dict(stage=g.stage, ship=g.player.key, skin=g.player.skin, skills=getattr(g, "skill_uses", 0), time=round(g.stage_t, 1),
                                     boss_time=round(g.boss_t, 1), misses=r["misses"], stars=r["stars"],
                                     score=r["score"], coins=r["coins"]))
            self.log("CLEAR stage=%d diff=%s ship=%s skin=%s t=%.1fs boss=%.1fs miss=%d(boss %d) stars=%d score=%d coins=%d skills=%d newskins=%s newships=%s" % (
                g.stage, g.save.diff, g.player.key, g.player.skin, g.stage_t, g.boss_t, r["misses"], g.misses_boss, r["stars"], r["score"], r["coins"], getattr(g, "skill_uses", 0), r.get("skins"), r.get("ships")))
            self.i += 1
            nxt = self.cur()
            if nxt is None:
                if self.gameover_test:
                    self.mode = "gameover"
                    g.click("map")
                else:
                    self.done = True
            elif nxt == g.stage + 1 and self.plan(nxt) == g.save.d["ship"] and r.get("has_next"):
                g.click("next")
            else:
                g.click("map")
        elif s == "gameover":
            if g.state_t < 1.2:
                return
            self.shot("gameover")
            if self.cont and self.mode != "gameover":
                self.records.append(dict(stage=g.stage, ship=g.player.key, gameover=True, misses=g.misses, skills=getattr(g, "skill_uses", 0),
                                         time=round(g.stage_t, 1)))
                self.log("GAMEOVER stage=%d ship=%s t=%.1fs miss=%d boss_reached=%s" % (
                    g.stage, g.player.key, g.stage_t, g.misses, g.boss_seen))
                self.i += 1
                if self.cur() is None:
                    self.done = True
                else:
                    g.click("map")
                return
            if self.mode == "gameover":
                self.log("GAMEOVER screen ok (stage %d, score %d)" % (g.stage, g.score))
                g.click("map")
                self.done = True
            else:
                self.fail("unexpected game over at stage %d" % g.stage)
                self.done = True

    def _play(self, dt):
        g = self.g
        p = g.player
        tag = "stage%02d" % g.stage
        if self.mode == "gameover":
            g.ai = False
            g.god = False
            g.firing = False
            if p.lives > 1:
                p.lives = 1
            p.shield = 0
            if g.stage_t > 400:
                self.fail("gameover test timeout")
                self.done = True
            return
        g.ai = True
        # touch drag test right after the stage starts, while the ship is still invulnerable
        if g.stage == self.stages[0] and 0.2 <= g.stage_t < 1.3 and self.touch_ok is None:
            g.ai = False
            if self.touch is None:
                self.touch = p.x
                g.pointer_down("f", 100, 500)
                self.tx = 100
            else:
                self.tx += 2
                g.pointer_move("f", self.tx, 500)
            return
        if self.touch is not None and self.touch_ok is None:
            g.pointer_up("f", self.tx, 500)
            moved = p.x - self.touch
            self.touch_ok = moved > 20 or p.x >= LW - 15
            self.log("touch drag test: moved %.1fpx -> %s" % (moved, "OK" if self.touch_ok else "NG"))
            if not self.touch_ok:
                self.fail("touch drag did not move the ship")
        if g.stage_t >= 14 and g.state == "playing":
            self.shot(tag + "_play")
            self.shot("ship_%s_play" % p.key)
        if p.skill and p.skill_t > 0 and p.skill_dur - p.skill_t > 0.8:
            self.shot("skill_%s" % p.key)
            self.shot("skill_%s_stage%02d" % (p.key, g.stage))
        if g.boss is not None and g.boss.phase >= 1 and g.boss_t > 7:
            self.shot(tag + "_boss")
        if g.boss is not None and g.boss.phase >= 2 and g.boss.pt > 3:
            self.shot(tag + "_boss_p%d" % g.boss.phase)
        if any(bm.active for bm in g.beams):
            self.shot(tag + "_beam")
        if g.midboss is not None and g.midboss.y > 100:
            self.shot(tag + "_midboss")
        if g.boss is not None and g.stage > MAIN_STAGES and g.rush_i >= 1 and g.boss.phase >= 1:
            self.shot(tag + "_rush%02d" % (g.rush_i + 1))
        if g.stage == self.stages[0] and g.stage_t > 20 and not self.paused_done:
            self.paused_done = True
            g.click("pause")
        if g.stage_t > 600:
            self.fail("stage %d timeout (boss hp %s)" % (g.stage, g.boss.hp if g.boss else None))
            self.done = True


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def run(autotest=False, fast=False, god=True, stages=None, shots_dir=None, timeout=0.0, gameover_test=True,
        diff="NORMAL", cont=False, ship=None, allships=False):
    pygame.init()
    pygame.display.set_caption(TITLE)
    try:
        init_sound()
    except Exception:
        pass
    build_sprites()
    window = make_window()
    view = View(window)
    game = Game(demo=autotest, god=autotest and god)
    clock = pygame.time.Clock()
    running = True
    last_finger = -10.0
    t_abs = 0.0
    frame = 0
    captured = []
    logs = []

    def log(msg):
        logs.append(msg)
        print(msg, flush=True)

    def shot(tag):
        if not shots_dir or tag in captured:
            return
        captured.append(tag)
        game.draw(view.logical)
        capture(view.logical, os.path.join(shots_dir, tag + ".png"))

    if autotest and (allships or ship):
        game.save.d["ships"] = [sh["key"] for sh in SHIPS]
    tester = AutoTester(game, stages or range(1, NUM_STAGES + 1), shot, log, gameover_test, diff, cont, ship) if autotest else None
    rc = 0
    try:
        while running:
            if fast:
                dt = 1.0 / FPS
            else:
                dt = clock.tick(FPS) / 1000.0
            t_abs += dt
            frame += 1
            if timeout and t_abs >= timeout:
                if tester:
                    tester.fail("global timeout at state=%s stage=%d t=%.1f" % (game.state, game.stage, game.stage_t))
                break
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    running = False
                elif e.type == pygame.VIDEORESIZE or e.type == getattr(pygame, "WINDOWSIZECHANGED", -1):
                    try:
                        view.window = pygame.display.get_surface() or view.window
                    except Exception:
                        pass
                    view.layout()
                elif e.type in (getattr(pygame, "APP_WILLENTERBACKGROUND", -11), getattr(pygame, "APP_DIDENTERBACKGROUND", -12)):
                    if game.state == "playing":
                        game.do_action("pause")
                    try:
                        pygame.mixer.pause()
                    except Exception:
                        pass
                elif e.type == getattr(pygame, "APP_DIDENTERFOREGROUND", -13):
                    if game.state != "paused":
                        try:
                            pygame.mixer.unpause()
                        except Exception:
                            pass
                elif e.type in (pygame.FINGERDOWN, pygame.FINGERUP, pygame.FINGERMOTION):
                    last_finger = t_abs
                    ww, wh = view.window.get_size()
                    lx, ly = view.to_logical(e.x * ww, e.y * wh)
                    pid = ("f", getattr(e, "finger_id", 0))
                    if e.type == pygame.FINGERDOWN:
                        game.pointer_down(pid, lx, ly)
                    elif e.type == pygame.FINGERMOTION:
                        game.pointer_move(pid, lx, ly)
                    else:
                        game.pointer_up(pid, lx, ly)
                elif e.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
                    if getattr(e, "touch", False) or t_abs - last_finger < 1.0:
                        continue
                    if e.type == pygame.MOUSEMOTION and not any(e.buttons):
                        continue
                    lx, ly = view.to_logical(*e.pos)
                    if e.type == pygame.MOUSEBUTTONDOWN:
                        game.pointer_down("m", lx, ly)
                    elif e.type == pygame.MOUSEMOTION:
                        game.pointer_move("m", lx, ly)
                    else:
                        game.pointer_up("m", lx, ly)
                elif e.type == pygame.KEYDOWN:
                    if e.key == getattr(pygame, "K_AC_BACK", -2):
                        if game.back_key() == "quit":
                            running = False
                        continue
                    if game.keydown(e.key) == "quit":
                        running = False
            if tester:
                tester.tick(dt)
                if tester.done:
                    break
            keys = pygame.key.get_pressed()
            game.update(dt, keys)
            music_tick()
            if not fast or frame % 6 == 0:
                game.draw(view.logical)
                view.present(game)
                pygame.display.flip()
    except Exception:
        traceback.print_exc()
        rc = 1
    finally:
        pygame.quit()
    if tester:
        if rc == 0 and not tester.ok:
            rc = 2
        if rc == 0 and len(tester.records) < len(tester.stages):
            rc = 3
        if tester.cont:
            go = [r for r in tester.records if r.get("gameover")]
            cl = [r for r in tester.records if not r.get("gameover")]
            log("SUMMARY diff=%s cleared=%d gameovers=%d total_misses=%d" % (
                tester.diff, len(cl), len(go), sum(r.get("misses", 0) for r in tester.records)))
        log("AUTOTEST %s: cleared %d/%d stages, sim_time=%.1fs, screenshots=%d, errors=%s" % (
            "PASS" if rc == 0 else "FAIL", len(tester.records), len(tester.stages), t_abs, len(captured), tester.errors))
        log("SAVE " + json.dumps(game.save.d))
    return rc


def parse_stages(s):
    if not s:
        return None
    out = []
    for part in s.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    p = argparse.ArgumentParser(description=TITLE)
    p.add_argument("--autotest", "--demo", dest="autotest", action="store_true", help="automatic play test")
    p.add_argument("--fast", action="store_true", help="simulate without real-time waiting")
    p.add_argument("--no-god", dest="god", action="store_false", help="autotest without invincibility")
    p.add_argument("--stages", default=None, help="e.g. 1-10 or 1,3,5")
    p.add_argument("--shots", default=None, help="screenshot directory")
    p.add_argument("--timeout", type=float, default=0.0)
    p.add_argument("--no-gameover-test", dest="gameover_test", action="store_false")
    p.add_argument("--diff", default="NORMAL", choices=DIFF_NAMES)
    p.add_argument("--continue", dest="cont", action="store_true", help="keep going after a game over")
    p.add_argument("--ship", default=None, choices=[sh["key"] for sh in SHIPS])
    p.add_argument("--allships", action="store_true")
    a, _unknown = p.parse_known_args(argv)
    return run(autotest=a.autotest, fast=a.fast, god=a.god, stages=parse_stages(a.stages),
               shots_dir=a.shots, timeout=a.timeout, gameover_test=a.gameover_test, diff=a.diff, cont=a.cont, ship=a.ship, allships=a.allships)


if __name__ == "__main__":
    sys.exit(main())
