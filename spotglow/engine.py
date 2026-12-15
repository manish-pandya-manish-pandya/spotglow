"""The light scene: what every pixel should show, and smooth changes between.

Three states:
  rest   every pixel glows softly (or is dark during quiet hours)
  focus  the chosen pixels are bright, the others dimmed
  off    everything dark

Pixels are numbered from 1, in the order the data runs along the chain.
Colours are held as "perceptual" values from 0 to 1 (how bright they look), so
fades look even; they are converted to LED power (gamma 2.2) on the way out.
"""

import math
import sys
import threading
import time
from datetime import datetime

from . import ws281x

GAMMA = 2.2
FPS = 50
REFRESH_SECONDS = 2.0   # resend an unchanged frame this often, so a glitched pixel heals
BLACK = (0.0, 0.0, 0.0)

SCENE_DEFAULT = {
    "fade_ms": 700,
    "rest": {"color": "#d8a94a", "level": 0.10},
    "focus": {"color": "#ffd27a", "level": 1.0, "pulse": 0.12, "pulse_seconds": 4.0},
    "dim": {"level": 0.02},
}

TESTS = ("sweep", "rgb")


class SceneError(ValueError):
    """A request or setting that makes no sense; the message says why."""


def parse_color(text):
    """'#d8a94a' or 'd8a94a' or '#fa0' -> (r, g, b), each 0..1."""
    s = str(text).strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    try:
        if len(s) != 6:
            raise ValueError
        n = int(s, 16)
    except ValueError:
        raise SceneError("colour must look like #d8a94a, got %r" % (text,)) from None
    return ((n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255)


def _number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise SceneError("%s must be a number from %s to %s" % (name, low, high))
    return float(value)


def merge_scene(base, patch):
    """Return a copy of base with the parts named in patch replaced.
    Unknown names and out-of-range values are refused."""
    if not isinstance(patch, dict):
        raise SceneError("scene must be an object")
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    for key, value in patch.items():
        if key == "fade_ms":
            out[key] = _number(value, "fade_ms", 0, 10000)
        elif key in ("rest", "focus", "dim"):
            if not isinstance(value, dict):
                raise SceneError("%s must be an object" % key)
            for name, v in value.items():
                if name not in out[key]:
                    raise SceneError("unknown setting %s.%s" % (key, name))
                if name == "color":
                    parse_color(v)
                    out[key][name] = str(v)
                elif name == "pulse_seconds":
                    out[key][name] = _number(v, "%s.%s" % (key, name), 0.5, 60)
                else:
                    out[key][name] = _number(v, "%s.%s" % (key, name), 0, 1)
        else:
            raise SceneError("unknown scene part %r" % (key,))
    return out


def _shade(color, level):
    """A colour at a power level (0..1 of full power), as perceptual values."""
    k = level ** (1 / GAMMA)
    return tuple(c * k for c in parse_color(color))


def _hex(pixel):
    return "#%02x%02x%02x" % tuple(round(255 * min(1.0, max(0.0, c))) for c in pixel)


def _sweep(color):
    """One dot runs down the chain: shows the wiring order."""
    def effect(t, n):
        pos = t / 0.07
        if pos > n + 2:
            return None
        return [tuple(c * max(0.0, 1 - abs(pos - i) / 1.5) for c in color) for i in range(n)]
    return effect


def _rgb(t, n):
    """All red, all green, all blue, all white, one second each: shows the
    colour order is right."""
    steps = ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1))
    step = int(t)
    if step >= len(steps):
        return None
    return [tuple(0.4 * c for c in steps[step])] * n


class Engine:
    def __init__(self, count, driver, scene=None, *, skip=0, only=(), order="GRB",
                 max_milliamps=500, quiet=None, clock=time.monotonic,
                 wall_clock=datetime.now):
        self.count = count
        self.skip = skip            # leading pixels kept dark (a level-shifter pixel)
        self.only = frozenset(only or ())   # if not empty: the pixels that glow; the others are
                                            # dark unless they are in focus or a test is running
        self.driver = driver
        self.scene = merge_scene(SCENE_DEFAULT, scene or {})
        self.max_milliamps = max_milliamps
        self.milliamps_per_channel = 20.0   # one colour of one LED at full power
        self.milliamps_idle = 1.0           # each LED's chip, even when dark
        self.quiet = quiet          # (start, end) in minutes after midnight, or None
        self.clock = clock
        self.wall_clock = wall_clock
        self._order = tuple("RGB".index(c) for c in order)

        self.cond = threading.Condition()
        self.mode = "rest"
        self.focused = frozenset()
        self.deadline = None
        self.focus_t0 = 0.0
        self.effect = None
        self.effect_t0 = 0.0
        self._effect_last = None
        self._quiet = self._is_quiet()
        self.cur = [BLACK] * count
        self.src = list(self.cur)
        self.dst = self._targets()
        self.t0 = clock()
        self._dirty = True
        self._stop = False
        self._thread = None
        self._shown = list(self.cur)
        self._raw = [[0, 0, 0]] * count
        self._milliamps = 0.0
        self._limited = False
        self._write_failed = False

    # ---- what to show ----

    def _is_quiet(self):
        if not self.quiet:
            return False
        start, end = self.quiet
        now = self.wall_clock()
        minute = now.hour * 60 + now.minute
        if start <= end:
            return start <= minute < end
        return minute >= start or minute < end

    def _targets(self):
        n = self.count
        if self.mode == "off":
            return [BLACK] * n
        # With "only" set, the pixels not named in it take no part in the glow:
        # they light when they are put in focus (and in the test patterns).
        glows = [not self.only or i + 1 in self.only for i in range(n)]
        if self.mode == "focus":
            dim = _shade(self.scene["rest"]["color"], self.scene["dim"]["level"])
            hot = _shade(self.scene["focus"]["color"], self.scene["focus"]["level"])
            return [hot if i + 1 in self.focused else dim if glows[i] else BLACK for i in range(n)]
        if self._quiet:
            return [BLACK] * n
        rest = _shade(self.scene["rest"]["color"], self.scene["rest"]["level"])
        return [rest if g else BLACK for g in glows]

    def _retarget(self, now):
        self.src = list(self.cur)
        self.dst = self._targets()
        self.t0 = now
        self._dirty = True
        self.cond.notify_all()

    # ---- requests ----

    def focus(self, pixels, ttl=None):
        """Brighten these pixels and dim the rest. With ttl (seconds), go back
        to rest by itself if nobody asks again in that time."""
        try:
            chosen = frozenset(pixels)
        except TypeError:
            raise SceneError("pixels must be a list of numbers") from None
        if not chosen:
            raise SceneError("name at least one pixel")
        for p in chosen:
            if isinstance(p, bool) or not isinstance(p, int) or not 1 <= p <= self.count:
                raise SceneError("pixel must be a whole number from 1 to %d, got %r" % (self.count, p))
        if ttl is not None:
            ttl = _number(ttl, "ttl", 1, 86400)
        with self.cond:
            now = self.clock()
            changed = self.mode != "focus" or chosen != self.focused
            self.mode, self.focused = "focus", chosen
            self.deadline = now + ttl if ttl else None
            if changed:
                self.focus_t0 = now
                self._retarget(now)

    def clear(self):
        """Back to the resting glow."""
        self._set_mode("rest")

    def off(self):
        """Everything dark until the next focus or clear."""
        self._set_mode("off")

    def _set_mode(self, mode):
        with self.cond:
            if self.mode != mode:
                self.mode, self.focused, self.deadline = mode, frozenset(), None
                self._retarget(self.clock())

    def set_scene(self, patch):
        """Change colours, levels or fade time. Lasts until the service restarts."""
        with self.cond:
            scene = merge_scene(self.scene, patch)
            if scene != self.scene:
                self.scene = scene
                self._retarget(self.clock())

    def test(self, pattern):
        if pattern not in TESTS:
            raise SceneError("test must be one of: %s" % ", ".join(TESTS))
        with self.cond:
            if pattern == "sweep":
                self.effect = _sweep(_shade(self.scene["focus"]["color"], 0.25))
            else:
                self.effect = _rgb
            self.effect_t0 = self.clock()
            self._dirty = True
            self.cond.notify_all()

    def state(self):
        with self.cond:
            return {
                "count": self.count,
                "skip": self.skip,
                "only": sorted(self.only),
                "mode": "test" if self.effect else self.mode,
                "focus": sorted(self.focused),
                "quiet": self._quiet,
                "pixels": [_hex(p) for p in self._shown],
                "raw": [list(p) for p in self._raw],
                "milliamps": round(self._milliamps),
                "max_milliamps": self.max_milliamps,
                "limited": self._limited,
                "scene": self.scene,
            }

    # ---- one frame ----

    def tick(self):
        """Work out the current frame. Returns (bytes for the LEDs, busy).
        busy means something is still moving and the next frame is due soon."""
        with self.cond:
            now = self.clock()
            self._dirty = False
            if self.mode == "focus" and self.deadline is not None and now >= self.deadline:
                self.mode, self.focused, self.deadline = "rest", frozenset(), None
                self._retarget(now)
            quiet = self._is_quiet()
            if quiet != self._quiet:
                self._quiet = quiet
                if self.mode == "rest":
                    self._retarget(now)
            frame, busy = self._compose(now)
            return self._render(frame), busy

    def _compose(self, now):
        fade = self.scene["fade_ms"] / 1000
        t = 1.0 if fade <= 0 else min(1.0, (now - self.t0) / fade)
        ease = t * t * (3 - 2 * t)
        self.cur = [tuple(s + (d - s) * ease for s, d in zip(sp, dp))
                    for sp, dp in zip(self.src, self.dst)]
        busy = t < 1.0

        if self.effect:
            frame = self.effect(now - self.effect_t0, self.count)
            if frame is not None:
                self._effect_last = frame
                return frame, True
            # The test is over: fade from its last frame back to the scene.
            self.effect = None
            self.cur = list(self._effect_last or self.cur)
            self._retarget(now)
            return self.cur, True

        frame = self.cur
        focus = self.scene["focus"]
        if self.mode == "focus" and focus["pulse"] > 0:
            phase = (now - self.focus_t0) / focus["pulse_seconds"]
            k = 1 - focus["pulse"] * (0.5 - 0.5 * math.cos(2 * math.pi * phase))
            frame = [tuple(c * k for c in p) if i + 1 in self.focused else p
                     for i, p in enumerate(frame)]
            busy = True
        return frame, busy

    def _render(self, frame):
        values = [[round(255 * min(1.0, max(0.0, c)) ** GAMMA) for c in p] for p in frame]
        idle = self.milliamps_idle * (self.count + self.skip)

        def estimate(vals):
            return idle + sum(sum(p) for p in vals) / 255 * self.milliamps_per_channel

        milliamps = estimate(values)
        limited = milliamps > self.max_milliamps
        if limited:
            # Never ask the supply for more than the budget: scale everything down.
            k = max(0.0, self.max_milliamps - idle) / (milliamps - idle)
            values = [[int(v * k) for v in p] for p in values]
            milliamps = estimate(values)
        self._shown, self._raw = frame, values
        self._milliamps, self._limited = milliamps, limited
        data = bytes(3 * self.skip) + bytes(p[i] for p in values for i in self._order)
        return ws281x.encode(data)

    # ---- the background loop ----

    def start(self):
        self._thread = threading.Thread(target=self._run, name="spotglow", daemon=True)
        self._thread.start()

    def _run(self):
        last, sent_at = None, 0.0
        while not self._stop:
            payload, busy = self.tick()
            now = self.clock()
            if payload != last or now - sent_at >= REFRESH_SECONDS:
                self._write(payload)
                last, sent_at = payload, now
            with self.cond:
                if not self._dirty and not self._stop:
                    self.cond.wait(1 / FPS if busy else 0.5)

    def _write(self, payload):
        try:
            self.driver.write(payload)
            self._write_failed = False
        except OSError as e:
            if not self._write_failed:      # say it once, not fifty times a second
                print("spotglow: cannot write to the LEDs: %s" % e, file=sys.stderr, flush=True)
            self._write_failed = True

    def stop(self, dark=True):
        """Stop the loop; by default leave the LEDs dark."""
        with self.cond:
            self._stop = True
            self.cond.notify_all()
        if self._thread:
            self._thread.join(timeout=2)
        if dark:
            self._write(ws281x.encode(bytes(3 * (self.count + self.skip))))
