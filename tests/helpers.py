"""Shared test helpers: a fake clock and a ready-made engine."""

from datetime import datetime

from spotglow import ws281x
from spotglow.engine import Engine


class FakeClock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


class FakeWall:
    """A wall clock that says a chosen hour and minute."""

    def __init__(self, hour=12, minute=0):
        self.hour, self.minute = hour, minute

    def __call__(self):
        return datetime(2026, 1, 1, self.hour, self.minute)


def make(count=10, scene=None, **kw):
    clock = kw.pop("clock", None) or FakeClock()
    sim = ws281x.SimDriver(order=kw.get("order", "GRB"))
    eng = Engine(count, sim, scene, clock=clock, **kw)
    return eng, sim, clock


def settle(eng, sim, clock, seconds=5.0):
    """Move time on, run one frame, and return the pixels as (r, g, b)."""
    clock.t += seconds
    frame, _busy = eng.tick()
    sim.write(frame)
    return sim.pixels()
