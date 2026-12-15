import unittest

from spotglow import ws281x
from spotglow.engine import SceneError

from helpers import FakeWall, make, settle


def bright(p):
    return sum(p)


class RestAndFocus(unittest.TestCase):
    def test_rest_glow_uniform_and_nonzero(self):
        eng, sim, clock = make()
        px = settle(eng, sim, clock)
        self.assertEqual(len(set(px)), 1)
        self.assertGreater(bright(px[0]), 0)

    def test_focus_brightens_one_and_dims_others(self):
        eng, sim, clock = make()
        rest = settle(eng, sim, clock)[0]
        eng.focus([4])
        px = settle(eng, sim, clock)
        self.assertGreater(bright(px[3]), 5 * bright(rest))
        for i, p in enumerate(px):
            if i != 3:
                self.assertLess(bright(p), bright(rest))

    def test_focus_pixel_one_is_first(self):
        eng, sim, clock = make()
        settle(eng, sim, clock)
        eng.focus([1])
        px = settle(eng, sim, clock)
        self.assertGreater(bright(px[0]), bright(px[1]))

    def test_fade_partway_then_complete(self):
        eng, sim, clock = make(scene={"fade_ms": 1000, "focus": {"pulse": 0}})
        rest = settle(eng, sim, clock)[0]
        eng.focus([2])
        clock.t += 0.5
        frame, busy = eng.tick()
        sim.write(frame)
        half = sim.pixels()[1]
        self.assertTrue(busy)
        clock.t += 0.6
        frame, busy = eng.tick()
        sim.write(frame)
        full = sim.pixels()[1]
        self.assertFalse(busy)
        self.assertGreater(bright(half), bright(rest))
        self.assertLess(bright(half), bright(full))
        self.assertGreater(bright(full), 5 * bright(rest))

    def test_ttl_returns_to_rest(self):
        eng, sim, clock = make()
        rest = settle(eng, sim, clock)
        eng.focus([3], ttl=10)
        settle(eng, sim, clock, 5)
        self.assertEqual(eng.state()["mode"], "focus")
        px = settle(eng, sim, clock, 8)   # past the deadline
        px = settle(eng, sim, clock, 5)   # and past the fade
        self.assertEqual(eng.state()["mode"], "rest")
        self.assertEqual(px, rest)

    def test_clear_and_off(self):
        eng, sim, clock = make()
        rest = settle(eng, sim, clock)
        eng.focus([2])
        settle(eng, sim, clock)
        eng.clear()
        self.assertEqual(settle(eng, sim, clock), rest)
        eng.off()
        px = settle(eng, sim, clock)
        self.assertEqual(set(px), {(0, 0, 0)})
        self.assertEqual(eng.state()["mode"], "off")

    def test_set_scene_changes_colour(self):
        eng, sim, clock = make()
        eng.set_scene({"rest": {"color": "#ff0000", "level": 1.0}})
        px = settle(eng, sim, clock)[0]
        self.assertEqual(px, (px[0], 0, 0))
        self.assertGreater(px[0], 0)


class OutputBytes(unittest.TestCase):
    def test_grb_order(self):
        eng, sim, clock = make(count=2, scene={"rest": {"color": "#ff0000", "level": 1.0}})
        clock.t += 5
        frame, _ = eng.tick()
        data = ws281x.decode(frame)
        self.assertEqual(list(data), [0, 255, 0, 0, 255, 0])

    def test_rgb_order(self):
        eng, sim, clock = make(count=1, order="RGB",
                               scene={"rest": {"color": "#ff0000", "level": 1.0}})
        clock.t += 5
        frame, _ = eng.tick()
        self.assertEqual(list(ws281x.decode(frame)), [255, 0, 0])

    def test_skip_leading_dark_pixels(self):
        eng, sim, clock = make(count=2, skip=2,
                               scene={"rest": {"color": "#ffffff", "level": 1.0}})
        clock.t += 5
        frame, _ = eng.tick()
        data = ws281x.decode(frame)
        self.assertEqual(len(data), 3 * 4)
        self.assertEqual(data[:6], bytes(6))
        self.assertEqual(data[6:], b"\xff" * 6)

    def test_only_keeps_other_pixels_dark(self):
        eng, sim, clock = make(count=4, only=[2, 4],
                               scene={"rest": {"color": "#ffffff", "level": 1.0}})
        clock.t += 5
        frame, _ = eng.tick()
        data = ws281x.decode(frame)
        self.assertEqual(data, bytes(3) + b"\xff" * 3 + bytes(3) + b"\xff" * 3)
        self.assertEqual(eng.state()["only"], [2, 4])
        self.assertEqual(eng.state()["pixels"][0], "#000000")

    def test_only_pixels_outside_it_answer_to_focus(self):
        eng, sim, clock = make(count=4, only=[2, 4],
                               scene={"rest": {"color": "#ffffff", "level": 1.0},
                                      "focus": {"color": "#ffffff", "level": 1.0, "pulse": 0},
                                      "dim": {"level": 1.0}})
        eng.focus([1])
        clock.t += 5
        frame, _ = eng.tick()
        data = ws281x.decode(frame)
        self.assertEqual(data[0:3], b"\xff" * 3)     # 1: in focus, though it never glows
        self.assertEqual(data[3:6], b"\xff" * 3)     # 2: one of the others, dimmed (here to full)
        self.assertEqual(data[6:9], bytes(3))        # 3: not in "only" and not in focus
        self.assertEqual(data[9:12], b"\xff" * 3)    # 4
        eng.clear()
        clock.t += 5
        frame, _ = eng.tick()
        self.assertEqual(ws281x.decode(frame)[0:3], bytes(3))   # dark again at rest

    def test_only_does_not_hide_the_test_patterns(self):
        eng, sim, clock = make(count=4, only=[2, 4])
        clock.t += 5
        eng.tick()
        eng.test("rgb")
        clock.t += 0.5
        frame, _ = eng.tick()
        data = ws281x.decode(frame)
        for i in range(4):                           # every pixel shows the first colour
            self.assertGreater(max(data[3 * i:3 * i + 3]), 0)


class Limiter(unittest.TestCase):
    def test_limit_holds(self):
        eng, sim, clock = make(count=30, max_milliamps=300,
                               scene={"rest": {"color": "#ffffff", "level": 1.0}})
        clock.t += 5
        eng.tick()
        st = eng.state()
        self.assertTrue(st["limited"])
        self.assertLessEqual(st["milliamps"], 300)
        self.assertGreater(st["milliamps"], 200)

    def test_no_limit_when_under_budget(self):
        eng, sim, clock = make(count=5, max_milliamps=500)
        clock.t += 5
        eng.tick()
        self.assertFalse(eng.state()["limited"])


class QuietHours(unittest.TestCase):
    def build(self, quiet, hour, minute=0):
        wall = FakeWall(hour, minute)
        eng, sim, clock = make(quiet=quiet, wall_clock=wall)
        return eng, sim, clock, wall

    def test_inside_window_rest_is_dark(self):
        eng, sim, clock, _ = self.build((9 * 60, 17 * 60), 12)
        self.assertEqual(set(settle(eng, sim, clock)), {(0, 0, 0)})
        self.assertTrue(eng.state()["quiet"])

    def test_outside_window_rest_glows(self):
        eng, sim, clock, _ = self.build((9 * 60, 17 * 60), 20)
        self.assertGreater(bright(settle(eng, sim, clock)[0]), 0)

    def test_window_across_midnight(self):
        q = (23 * 60, 6 * 60 + 30)
        for hour, minute, dark in ((23, 30, True), (2, 0, True), (6, 29, True),
                                   (6, 30, False), (12, 0, False), (22, 59, False)):
            eng, sim, clock, _ = self.build(q, hour, minute)
            px = settle(eng, sim, clock)
            self.assertEqual(set(px) == {(0, 0, 0)}, dark, (hour, minute))

    def test_focus_still_lights_in_quiet_hours(self):
        eng, sim, clock, _ = self.build((23 * 60, 6 * 60), 2)
        settle(eng, sim, clock)
        eng.focus([5])
        px = settle(eng, sim, clock)
        self.assertGreater(bright(px[4]), 0)

    def test_entering_quiet_hours_darkens_rest(self):
        eng, sim, clock, wall = self.build((23 * 60, 6 * 60), 22)
        self.assertGreater(bright(settle(eng, sim, clock)[0]), 0)
        wall.hour = 23
        settle(eng, sim, clock, 0.1)
        self.assertEqual(set(settle(eng, sim, clock)), {(0, 0, 0)})


class Pulse(unittest.TestCase):
    def values_over_time(self, scene):
        eng, sim, clock = make(scene=scene)
        settle(eng, sim, clock)
        eng.focus([1])
        settle(eng, sim, clock, 3)
        seen = set()
        for _ in range(8):
            seen.add(settle(eng, sim, clock, 0.5)[0])
        return seen

    def test_pulse_changes_focused_pixel(self):
        self.assertGreater(len(self.values_over_time({"focus": {"pulse": 0.3}})), 1)

    def test_pulse_zero_is_steady(self):
        self.assertEqual(len(self.values_over_time({"focus": {"pulse": 0}})), 1)


class TestPatterns(unittest.TestCase):
    def test_rgb_ends_and_returns_to_scene(self):
        eng, sim, clock = make(count=3)
        rest = settle(eng, sim, clock)
        eng.test("rgb")
        clock.t += 0.5
        frame, busy = eng.tick()
        sim.write(frame)
        red = sim.pixels()[0]
        self.assertTrue(busy)
        self.assertGreater(red[0], 0)
        self.assertEqual(red[1:], (0, 0))
        self.assertEqual(eng.state()["mode"], "test")
        clock.t += 4.0
        eng.tick()                       # the pattern ends here
        self.assertEqual(eng.state()["mode"], "rest")
        self.assertEqual(settle(eng, sim, clock), rest)

    def test_sweep_ends(self):
        eng, sim, clock = make(count=5)
        settle(eng, sim, clock)
        eng.test("sweep")
        clock.t += 0.07 * 2
        eng.tick()
        self.assertEqual(eng.state()["mode"], "test")
        clock.t += 0.07 * 10
        eng.tick()
        self.assertEqual(eng.state()["mode"], "rest")

    def test_unknown_pattern(self):
        eng, _, _ = make()
        with self.assertRaises(SceneError):
            eng.test("disco")


class BadInput(unittest.TestCase):
    def setUp(self):
        self.eng, _, _ = make(count=10)

    def bad_focus(self, pixels, **kw):
        with self.assertRaises(SceneError):
            self.eng.focus(pixels, **kw)

    def test_pixel_zero(self):
        self.bad_focus([0])

    def test_pixel_too_big(self):
        self.bad_focus([11])

    def test_last_pixel_ok(self):
        self.eng.focus([10])

    def test_bool(self):
        self.bad_focus([True])

    def test_float_and_string(self):
        self.bad_focus([1.5])
        self.bad_focus(["2"])

    def test_empty(self):
        self.bad_focus([])

    def test_not_a_list(self):
        self.bad_focus(5)

    def test_bad_ttl(self):
        self.bad_focus([1], ttl=0)
        self.bad_focus([1], ttl="soon")

    def test_bad_colour(self):
        for c in ("red", "#12", "#gggggg", 5):
            with self.assertRaises(SceneError, msg=c):
                self.eng.set_scene({"rest": {"color": c}})

    def test_unknown_scene_key(self):
        for patch in ({"nonsense": 1}, {"rest": {"nonsense": 1}}, {"rest": 3}, "x"):
            with self.assertRaises(SceneError, msg=patch):
                self.eng.set_scene(patch)

    def test_level_out_of_range(self):
        for patch in ({"rest": {"level": 1.5}}, {"rest": {"level": -0.1}},
                      {"dim": {"level": True}}, {"fade_ms": -1},
                      {"focus": {"pulse_seconds": 0}}):
            with self.assertRaises(SceneError, msg=patch):
                self.eng.set_scene(patch)

    def test_bad_input_changes_nothing(self):
        before = self.eng.state()["scene"]
        with self.assertRaises(SceneError):
            self.eng.set_scene({"rest": {"level": 0.5, "color": "nope"}})
        self.assertEqual(self.eng.state()["scene"], before)


if __name__ == "__main__":
    unittest.main()
