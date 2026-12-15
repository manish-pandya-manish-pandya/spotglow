"""Settings: built-in defaults, overridden by a TOML file."""

import copy
import re
import tomllib

from .engine import SCENE_DEFAULT, SceneError, merge_scene

DEFAULT_PATH = "/etc/spotglow.toml"

DEFAULTS = {
    "strip": {
        "count": 30,             # LEDs you address (numbered from 1)
        "skip": 0,               # extra LEDs before them, kept dark
        "only": [],              # if not empty: just these LEDs glow; the others light only in focus or a test
        "order": "GRB",          # colour order of the LED chip; WS2812B is GRB
        "driver": "spi",         # "spi" for real LEDs, "sim" for none
        "device": "/dev/spidev0.0",
        "max_milliamps": 500,    # the most current the LEDs may ever draw
        "startup": "sweep",      # "sweep", "rgb" or "none"
    },
    "server": {
        "host": "127.0.0.1",
        "port": 8765,
        "cors": "*",             # which web pages may call the API; "" for none
    },
    "scene": SCENE_DEFAULT,
    "quiet": {"from": "", "to": ""},   # e.g. "23:00" and "06:30": no glow at night
}


class ConfigError(ValueError):
    pass


def _minutes(text, name):
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(text).strip())
    if not m:
        raise ConfigError("%s must be a time like 23:00, got %r" % (name, text))
    return int(m.group(1)) * 60 + int(m.group(2))


def _whole(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ConfigError("%s must be a whole number from %d to %d, got %r" % (name, low, high, value))
    return value


def load(path=None):
    """Read the settings. With no path, use /etc/spotglow.toml if it exists."""
    cfg = copy.deepcopy(DEFAULTS)
    data = {}
    if path:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    else:
        try:
            with open(DEFAULT_PATH, "rb") as f:
                data = tomllib.load(f)
        except FileNotFoundError:
            pass
    for section, values in data.items():
        if section not in cfg:
            raise ConfigError("unknown section [%s]" % section)
        if not isinstance(values, dict):
            raise ConfigError("[%s] must be a table" % section)
        if section == "scene":
            try:
                cfg["scene"] = merge_scene(cfg["scene"], values)
            except SceneError as e:
                raise ConfigError("[scene] %s" % e) from None
            continue
        for key, value in values.items():
            if key not in cfg[section]:
                raise ConfigError("unknown setting %s.%s" % (section, key))
            cfg[section][key] = value
    return check(cfg)


def check(cfg):
    strip, server, quiet = cfg["strip"], cfg["server"], cfg["quiet"]
    _whole(strip["count"], "strip.count", 1, 3000)
    _whole(strip["skip"], "strip.skip", 0, 64)
    if not isinstance(strip["only"], list):
        raise ConfigError("strip.only must be a list of LED numbers, for example [2, 15], got %r" % (strip["only"],))
    for n in strip["only"]:
        _whole(n, "strip.only entries", 1, strip["count"])
    _whole(strip["max_milliamps"], "strip.max_milliamps", 50, 60000)
    _whole(server["port"], "server.port", 1, 65535)
    strip["order"] = str(strip["order"]).upper()
    if sorted(strip["order"]) != ["B", "G", "R"]:
        raise ConfigError("strip.order must be the letters R, G and B in some order, got %r" % strip["order"])
    if strip["driver"] not in ("spi", "sim"):
        raise ConfigError('strip.driver must be "spi" or "sim"')
    if strip["startup"] not in ("sweep", "rgb", "none"):
        raise ConfigError('strip.startup must be "sweep", "rgb" or "none"')
    if bool(quiet["from"]) != bool(quiet["to"]):
        raise ConfigError("quiet needs both from and to, or neither")
    cfg["quiet_minutes"] = None
    if quiet["from"]:
        cfg["quiet_minutes"] = (_minutes(quiet["from"], "quiet.from"), _minutes(quiet["to"], "quiet.to"))
    return cfg
