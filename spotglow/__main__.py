"""Command line: python3 -m spotglow <command>

  serve            run the service (the lights and the HTTP API)
  bench            first test of new LEDs, straight to the SPI port, no service
  focus N [N ...]  ask the running service to brighten these pixels
  clear | off      ask it for the resting glow, or for darkness
  test sweep|rgb   ask it to run a test pattern
  state            print what it is doing
"""

import argparse
import json
import signal
import sys
import threading
import time
import urllib.error
import urllib.request

from . import __version__, config, ws281x
from .engine import Engine, SceneError


def _driver(strip, sim=False, show=False):
    total = strip["count"] + strip["skip"]
    if sim or strip["driver"] == "sim":
        return ws281x.SimDriver(show=show, order=strip["order"])
    size, limit = ws281x.frame_size(total), ws281x.spi_frame_limit()
    if size > limit:
        sys.exit("spotglow: %d LEDs need a %d byte SPI transfer but the kernel allows %d.\n"
                 "Add spidev.bufsiz=%d to the kernel command line, or use fewer LEDs."
                 % (total, size, limit, 1 << (size - 1).bit_length()))
    try:
        return ws281x.SpiDriver(strip["device"])
    except OSError as e:
        sys.exit("spotglow: cannot open %s: %s\n"
                 "Is SPI switched on (dtparam=spi=on in config.txt), and may this user use it?"
                 % (strip["device"], e))


def serve(args):
    cfg = config.load(args.config)
    strip, server = cfg["strip"], cfg["server"]
    host, port = args.host or server["host"], args.port or server["port"]
    driver = _driver(strip, args.sim, args.show)
    engine = Engine(strip["count"], driver, cfg["scene"], skip=strip["skip"], only=strip["only"],
                    order=strip["order"], max_milliamps=strip["max_milliamps"],
                    quiet=cfg["quiet_minutes"])
    from .server import make_server
    httpd = make_server(engine, host, port, server["cors"])
    done = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: done.set())
    if strip["startup"] != "none":
        engine.test(strip["startup"])
    engine.start()
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print("spotglow %s: %d LEDs (%d skipped) on %s, listening on http://%s:%d"
          % (__version__, strip["count"], strip["skip"],
             "the simulator" if isinstance(driver, ws281x.SimDriver) else strip["device"],
             host, port), file=sys.stderr, flush=True)
    done.wait()
    httpd.shutdown()
    engine.stop()
    driver.close()


def bench(args):
    """Red, green, blue, white, then a running dot, then dark."""
    strip = {"count": args.count, "skip": args.skip, "order": args.order,
             "driver": "sim" if args.sim else "spi", "device": args.device}
    driver = _driver(strip, args.sim, args.show)
    engine = Engine(args.count, driver, skip=args.skip, order=args.order,
                    max_milliamps=args.max_milliamps)
    engine.off()
    engine.start()
    try:
        for pattern, seconds in (("rgb", 4.3), ("sweep", args.count * 0.07 + 0.6)):
            print("%s ..." % pattern, file=sys.stderr, flush=True)
            engine.test(pattern)
            time.sleep(seconds)
    except KeyboardInterrupt:
        pass
    engine.stop()
    driver.close()
    print("done; the LEDs are dark", file=sys.stderr)


def call(args, path, body=None):
    url = args.url.rstrip("/") + path
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=5) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            sys.exit("spotglow: " + json.load(e)["error"])
        except (ValueError, KeyError):
            sys.exit("spotglow: the service answered %s" % e.code)
    except OSError as e:
        sys.exit("spotglow: cannot reach the service at %s (%s)" % (args.url, e))


def summary(state):
    print("mode %s%s%s" % (
        state["mode"],
        " on %s" % ", ".join(map(str, state["focus"])) if state["focus"] else "",
        " (held down to the %d mA limit)" % state["max_milliamps"] if state["limited"] else ""))


def main(argv=None):
    p = argparse.ArgumentParser(prog="spotglow", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("serve", help="run the service")
    s.add_argument("-c", "--config", help="settings file (default %s)" % config.DEFAULT_PATH)
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--sim", action="store_true", help="no LEDs: simulate them")
    s.add_argument("--show", action="store_true", help="with --sim: draw the chain in the terminal")

    b = sub.add_parser("bench", help="first test of new LEDs, without the service")
    b.add_argument("--count", type=int, default=30)
    b.add_argument("--skip", type=int, default=0)
    b.add_argument("--order", default="GRB")
    b.add_argument("--device", default="/dev/spidev0.0")
    b.add_argument("--max-milliamps", type=int, default=500)
    b.add_argument("--sim", action="store_true")
    b.add_argument("--show", action="store_true")

    for name in ("focus", "clear", "off", "test", "state"):
        c = sub.add_parser(name)
        c.add_argument("--url", default="http://127.0.0.1:8765")
        if name == "focus":
            c.add_argument("pixels", type=int, nargs="+")
            c.add_argument("--ttl", type=float, help="seconds until it returns to rest")
        if name == "test":
            c.add_argument("pattern", choices=("sweep", "rgb"))

    args = p.parse_args(argv)
    try:
        if args.command == "serve":
            serve(args)
        elif args.command == "bench":
            bench(args)
        elif args.command == "focus":
            body = {"pixels": args.pixels}
            if args.ttl is not None:
                body["ttl"] = args.ttl
            summary(call(args, "/api/focus", body))
        elif args.command in ("clear", "off"):
            summary(call(args, "/api/" + args.command, {}))
        elif args.command == "test":
            summary(call(args, "/api/test", {"pattern": args.pattern}))
        else:
            print(json.dumps(call(args, "/api/state"), indent=2))
    except (config.ConfigError, SceneError) as e:
        sys.exit("spotglow: %s" % e)


if __name__ == "__main__":
    main()
