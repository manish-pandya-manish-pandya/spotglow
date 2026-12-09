import copy
import os
import tempfile
import unittest

from spotglow import config

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "..", "deploy", "spotglow.toml")


def load_text(text):
    with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
        f.write(text)
    try:
        return config.load(f.name)
    finally:
        os.unlink(f.name)


class ConfigTests(unittest.TestCase):
    def test_defaults_pass_check(self):
        cfg = config.check(copy.deepcopy(config.DEFAULTS))
        self.assertIsNone(cfg["quiet_minutes"])

    def test_sample_file_equals_defaults(self):
        expected = config.check(copy.deepcopy(config.DEFAULTS))
        self.assertEqual(config.load(SAMPLE), expected)

    def test_overrides(self):
        cfg = load_text('[strip]\ncount = 60\norder = "rgb"\n[scene.rest]\nlevel = 0.2\n')
        self.assertEqual(cfg["strip"]["count"], 60)
        self.assertEqual(cfg["strip"]["order"], "RGB")
        self.assertEqual(cfg["scene"]["rest"]["level"], 0.2)
        self.assertEqual(cfg["scene"]["focus"]["level"], 1.0)

    def test_quiet_minutes(self):
        cfg = load_text('[quiet]\nfrom = "23:00"\nto = "06:30"\n')
        self.assertEqual(cfg["quiet_minutes"], (23 * 60, 6 * 60 + 30))

    def rejects(self, text):
        with self.assertRaises(config.ConfigError, msg=text):
            load_text(text)

    def test_only(self):
        cfg = load_text('[strip]\ncount = 30\nonly = [2, 15, 29]\n')
        self.assertEqual(cfg["strip"]["only"], [2, 15, 29])
        for bad in ("only = 2", "only = [0]", "only = [31]", 'only = ["2"]'):
            with self.assertRaises(config.ConfigError):
                load_text("[strip]\ncount = 30\n" + bad + "\n")

    def test_unknown_section(self):
        self.rejects("[stripe]\ncount = 3\n")

    def test_unknown_key(self):
        self.rejects("[strip]\ncuont = 3\n")

    def test_bad_order(self):
        self.rejects('[strip]\norder = "RGG"\n')

    def test_bad_quiet_time(self):
        self.rejects('[quiet]\nfrom = "25:00"\nto = "06:00"\n')
        self.rejects('[quiet]\nfrom = "late"\nto = "06:00"\n')

    def test_only_one_quiet_time(self):
        self.rejects('[quiet]\nfrom = "23:00"\n')
        self.rejects('[quiet]\nto = "06:00"\n')

    def test_bad_numbers_and_choices(self):
        self.rejects("[strip]\ncount = 0\n")
        self.rejects('[strip]\ncount = "ten"\n')
        self.rejects('[strip]\ndriver = "usb"\n')
        self.rejects('[strip]\nstartup = "disco"\n')
        self.rejects("[server]\nport = 70000\n")

    def test_bad_scene_value(self):
        self.rejects("[scene.rest]\nlevel = 5\n")


if __name__ == "__main__":
    unittest.main()
