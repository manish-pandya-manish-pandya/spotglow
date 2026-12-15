# spotglow

spotglow runs on a Raspberry Pi and drives a chain of WS2812B LEDs from the SPI port. At rest, all the LEDs glow softly. When you ask for one (or several), those LEDs go bright and the rest dim. Changes fade. It has an HTTP JSON API, a test web page, a current limiter, quiet hours and a command line. It uses only the Python standard library.

**Status:** early. The test suite passes, and the service runs on a Raspberry Pi 4 under Ubuntu 26.04: it opens the SPI port, sends frames, and is driven by a web page on the same Pi. It has been tried there with real LEDs: a chain of 30 WS2812B plus a spare first LED fed through one diode, joined to the Pi by a USB-C cable, both as described under "Wiring". Every control on the test page worked, including all 30 LED buttons. The 74AHCT125 buffer and longer chains have not been tried. The wiring and timing notes started from the WS2812B datasheet and the documentation of the rpi_ws281x project.

## What you need

- A Raspberry Pi with the 40-pin header (developed for a Pi 4).
- Python 3.11 or newer. No other packages.
- WS2812B LEDs, as a strip or as single pixels.
- A 5 V supply for the LEDs.

## Wiring

- Data: GPIO10 (SPI0 MOSI, header pin 19) to the data-in of the first LED, through a 330 ohm resistor. Put the resistor close to the first LED.
- Ground: connect the Pi's ground (for example header pin 6) to the LED supply ground.
- Power: the LEDs take 5 V from their own supply, not from the Pi's header. (For a small, dim set there is an exception: see "A USB-C cable as the link" below.)
- Put a 1000 uF capacitor across 5 V and ground at the LEDs.

The SPI clock and chip-select pins are not used.

### The 3.3 V problem

The Pi's pins give 3.3 V. A WS2812B running on 5 V wants at least 3.5 V (0.7 times the supply) to see a high. So it often works and sometimes flickers. There are two fixes.

**(a) A 74AHCT125 buffer.** Power it from 5 V.

- Pin 14 to 5 V.
- Pin 7 to ground.
- Pin 1 to ground (this enables the first gate).
- Pin 2 from GPIO10.
- Pin 3 to the 330 ohm resistor, then to the first LED.
- Tie the unused inputs (pins 4, 5, 9, 10, 12 and 13) to ground.

Do not use a BSS138-style bidirectional level converter board. It is too slow for this signal.

**(b) One diode on the first LED.** Feed the 5 V pad of the first LED through one silicon diode (1N4001 or 1N4148, not a Schottky). That LED then runs at about 4.3 V and accepts 3.3 V data. (The 30-LED test used an RL206G, a 2 A rectifier, and it worked.) Keep it next to the Pi as a spare that stays dark, and set `skip = 1` so spotglow sends it black and numbers your real LEDs from 1.

### Diagram: the diode method

![Wiring from the Pi to LED 0, LED 1, LED 2 and onwards](docs/wiring-diode.svg)

- **LED 0** is the extra LED next to the Pi. Its 5 V pad is fed through the diode, its data-in comes from GPIO10 through the resistor, and it stays dark (`skip = 1`). Keep the wire from the Pi to it short.
- **LED 1 onwards** are your real LEDs. Each takes 5 V and ground straight from the supply, and its data-in comes from the data-out of the LED before it. Every further LED is wired exactly like LED 1 and LED 2.
- The Pi's ground, the supply's ground and every LED's ground are joined.
- The arrows printed on a strip show the data direction. Keep them pointing away from the Pi all along the chain.

With a 74AHCT125 instead, leave out LED 0 and the diode: the buffer goes between GPIO10 and the resistor, LED 1 is the first LED, and `skip` stays 0.

### A USB-C cable as the link

When the LEDs sit a little way from the Pi, an ordinary USB-C to USB-C cable can carry 5 V, ground and the data between two sockets you wire yourself. This is not USB: the sockets only borrow the cable.

![A USB-C socket at the Pi and another at the LEDs, joined by a USB-C cable](docs/wiring-usb-c.svg)

| Signal | Socket pins | Note |
|---|---|---|
| 5 V | VBUS (A4, A9, B4, B9) | every USB-C cable carries 3 A here |
| Ground | GND (A1, A12, B1, B12) | |
| LED data | D+ (A6 and B6, joined) | joined, so the plug works either way up |
| Data return | D- (A7 and B7, joined), tied to ground at both ends | D+ and D- are a twisted pair, which keeps the data clean |
| CC1, CC2 | not connected | see the cautions |

- **Sockets.** Use a breakout that brings out D+ and D- (16-pin or 24-pin parts, or a board with V, D-, D+ and G pads). The common 6-pin "power only" sockets have no data pins. On a board you have not used before, check with a meter that the D+ pad reaches the plug's data pin with the cable both ways up.
- **Lift the data before the cable.** Put LED 0 and its diode, or the 74AHCT125, at the Pi end, followed by about 100 ohm. The cable then carries a 5 V signal. The Pi's own 3.3 V is too weak to send down a cable to an LED at the far end.
- **Length.** Up to about 2 m (6 ft) works with the diode method. For longer runs use the 74AHCT125.
- **Power from the Pi's header.** The diagram takes 5 V from header pin 2 (pin 4 is the same rail). That suits a few dozen LEDs at low brightness: keep `max_milliamps` at 500 or less, and make sure the Pi's own supply has that much to spare. For more light, feed the 5 V rail at the LEDs from its own supply instead, and still join the grounds.
- **Capacitor.** Use about 220 uF at the LEDs, not 1000 uF. A large capacitor plugged into a running Pi pulls its 5 V rail down for a moment and can restart it. Better still, plug the cable in before you power the Pi.

Cautions, because the sockets look like USB and are not:

- Put a resettable fuse of about 1 A in the 5 V wire at the Pi. The socket is live whenever the Pi is on, and a cable makes a short circuit easy.
- Leave CC1 and CC2 unconnected. A USB-C charger only switches its 5 V on when it sees a resistor on CC, so the LED end stays dead if someone plugs it into a charger. It also means cables with a marker chip do not load the data wire. Both were tried: 30 LEDs ran through an Apple USB-C charge cable, and a USB-C PD charger plugged into the LED end's socket put no voltage on the LEDs.
- Label both sockets. A phone or laptop plugged into the Pi's socket would get 5 V pulses on its D+ pin, which can damage it.

### Soldering to the underside of the Pi

When the top of the header is taken (by a display's power leads or a HAT, say), the wires can be soldered to the header's joints on the underside of the board. The drawing shows a Raspberry Pi 4 B; the 40-pin header is laid out the same way on other models.

![The underside of a Raspberry Pi 4 B, with the solder points for 5 V, ground and GPIO10 marked](docs/wiring-pi4-underside.svg)

Turn the board over with the header edge away from you. The SD card slot is then on the right, and the pins count from that end.

| Wire | Pin | Pad |
|---|---|---|
| 5 V | 4 (or 2) | outer row, 2nd from the SD card end (pin 2 is the 1st) |
| Ground | 6 | outer row, 3rd from the SD card end |
| Data, GPIO10 | 19 | inner row, 10th from the SD card end |

- Pin 20, directly beside pin 19, is also ground. Use it if you want a ground wire next to the data wire.
- Pins 2 and 4 are the board's 5 V input rail, fed by the USB-C socket. The Pi makes no 5 V of its own; its regulators only step 5 V down. Whatever the LEDs draw here comes from the Pi's supply, so this suits a small, dim set only (see "Power").
- Check with a meter first. With the Pi off, pin 20 to pin 6 reads 0 ohms. With it on, pin 4 to pin 6 reads about 5 V and pin 1 to pin 6 reads 3.3 V.
- A solder bridge from 5 V to a neighbouring pad damages the Pi. Pin 4 sits between pin 2 (5 V) and pin 6 (ground), across from pin 3 (a GPIO). Pins 1 and 17 are 3.3 V.

## Power

A WS2812B draws about 60 mA at full white. 30 LEDs can ask for 1.8 A. Size your supply for the number of LEDs you have.

`max_milliamps` is a safety budget. If a frame would need more, spotglow scales the whole frame down instead. Its estimate assumes 20 mA per colour per LED, plus 1 mA per LED when idle. It is an estimate, not a measurement.

## Switch on SPI

Add these lines to `/boot/firmware/config.txt`:

    dtparam=spi=on

On a Pi 4, also add these so the SPI clock does not change when the Pi idles:

    core_freq=500
    core_freq_min=500

On a Pi 3, use `core_freq=250` instead. Then reboot.

The kernel limits one SPI transfer to 4096 bytes. Each LED takes 9 bytes, plus 91 bytes of framing, so that is about 445 LEDs. For more, add `spidev.bufsiz=65536` (or another size) to the kernel command line. spotglow checks the limit at start and tells you if you are over.

## First test

With the LEDs wired and SPI on, run this from the project folder:

    sudo python3 -m spotglow bench --count 60

Use your own LED count. You should see all LEDs red, then green, then blue, then white (one second each), then a single dot running down the chain, then dark. If the colours come out swapped, add `--order` (for example `--order RGB`) and later set `order` in the settings file. If you use a spare first LED, add `--skip 1`.

## Install as a service

From the project folder:

    sudo deploy/install.sh

This installs:

- the program in `/opt/spotglow`;
- the settings file `/etc/spotglow.toml` (an existing one is never overwritten);
- a udev rule and an `spi` group, so the SPI port does not need root (the rule hands `/dev/spidev*` to that group; on Ubuntu they otherwise belong to `dialout`);
- a systemd unit, `spotglow.service`, which runs as an unprivileged throwaway user (`DynamicUser`) whose only extra right is the `spi` group.

The service is enabled and started. The test page is at http://127.0.0.1:8765/. Edit `/etc/spotglow.toml` and run `sudo systemctl restart spotglow` to apply changes.

## Using it

Pixels are numbered from 1, in the order the data runs along the chain. If you set `skip`, the skipped LEDs are not counted.

Every request body is JSON. The Content-Type does not matter.

| Method and path | Body | What it does |
| --- | --- | --- |
| GET `/api/state` | none | Shows what the lights are doing: mode, focused pixels, current in mA, the scene, and `commands` (how many POSTs it has carried out since it started). |
| POST `/api/focus` | `{"pixels": [3]}` or `{"pixel": 3}`; optional `"ttl"` (seconds, 1 to 86400) and `"scene"` | Brightens these pixels and dims the rest. With `ttl`, it returns to rest by itself. |
| POST `/api/clear` | `{}` (may be empty; `"scene"` allowed) | Back to the resting glow. |
| POST `/api/off` | `{}` (may be empty; `"scene"` allowed) | Everything dark until the next focus or clear. |
| POST `/api/scene` | a scene object | Changes colours, levels or fade time. Lasts until the service restarts. |
| POST `/api/test` | `{"pattern": "sweep"}` or `{"pattern": "rgb"}` | Runs a test pattern, then fades back. |
| GET `/` | none | The test page. |

Every POST answers with the new state. A bad request gets status 400 and `{"error": "..."}`. An unknown path gets 404.

A `scene` object has this shape (see Settings for the meaning):

    {"fade_ms": 700,
     "rest":  {"color": "#d8a94a", "level": 0.10},
     "focus": {"color": "#ffd27a", "level": 1.0, "pulse": 0.12, "pulse_seconds": 4.0},
     "dim":   {"level": 0.02}}

You may send only the parts you want to change.

Examples:

    curl http://127.0.0.1:8765/api/state
    curl -d '{"pixels": [3, 4], "ttl": 30}' http://127.0.0.1:8765/api/focus
    curl -d '{"pixels": [5], "scene": {"focus": {"color": "#ff0000"}}}' http://127.0.0.1:8765/api/focus
    curl -X POST http://127.0.0.1:8765/api/clear
    curl -d '{"pattern": "rgb"}' http://127.0.0.1:8765/api/test

`ttl` is in seconds. When it runs out, the lights go back to the resting glow. If you send the same focus again, the timer restarts.

From a web page, post a plain string body. That avoids a CORS preflight request:

    fetch("http://raspberrypi.local:8765/api/focus", {
      method: "POST",
      body: JSON.stringify({ pixels: [3], ttl: 60 }),
    })
      .then((r) => r.json())
      .then((state) => console.log(state.mode));

The server sends `Access-Control-Allow-Origin: *` by default, so a page opened from `file://` can call it. Change `cors` in the settings to limit this.

## Settings

These are all the settings in `deploy/spotglow.toml`. Every one is optional. Unknown sections and keys are an error.

| Setting | Default | Meaning |
| --- | --- | --- |
| `[strip] count` | `30` | LEDs you address, numbered from 1. |
| `[strip] skip` | `0` | Extra LEDs before them, kept dark (0 to 64). |
| `[strip] only` | `[]` | If not empty, for example `[2, 15, 29]`: just these LEDs take part in the resting glow and in the dimming around a focused LED. The others are dark, but still light when they are put in focus themselves and in the test patterns, so every LED can be checked from the test page. Handy when some places in the chain are empty. |
| `[strip] order` | `"GRB"` | Colour order of the chip. WS2812B is GRB. |
| `[strip] driver` | `"spi"` | `"spi"` for real LEDs, `"sim"` for none. |
| `[strip] device` | `"/dev/spidev0.0"` | The SPI device. |
| `[strip] max_milliamps` | `500` | Current budget. The frame is scaled down rather than exceed it. |
| `[strip] startup` | `"sweep"` | Test pattern at service start: `"sweep"`, `"rgb"` or `"none"`. |
| `[server] host` | `"127.0.0.1"` | Address to listen on. `"0.0.0.0"` allows other machines. |
| `[server] port` | `8765` | TCP port. |
| `[server] cors` | `"*"` | Which web pages may call the API. `""` for none. |
| `[scene] fade_ms` | `700` | How long a change takes, in milliseconds. |
| `[scene.rest] color` | `"#d8a94a"` | Resting glow colour. |
| `[scene.rest] level` | `0.10` | Resting power, 0 to 1 of full power. |
| `[scene.focus] color` | `"#ffd27a"` | Colour of chosen LEDs. |
| `[scene.focus] level` | `1.0` | Power of chosen LEDs, 0 to 1. |
| `[scene.focus] pulse` | `0.12` | How deep the chosen LEDs "breathe", 0 to 1. `0` is steady. |
| `[scene.focus] pulse_seconds` | `4.0` | Length of one breath (0.5 to 60). |
| `[scene.dim] level` | `0.02` | Power of the other LEDs while one is in focus. They use the rest colour. |
| `[quiet] from` | `""` | Start of quiet hours, such as `"23:00"`. |
| `[quiet] to` | `""` | End of quiet hours, such as `"06:30"`. Set both or neither. |

During quiet hours the resting glow is off. Focus still lights. A window may cross midnight. The times are the Pi's local time.

## Command line

Run as `python3 -m spotglow <command>` (or `spotglow <command>` if you installed the package with pip).

| Command | What it does |
| --- | --- |
| `serve [-c FILE] [--host H] [--port P] [--sim] [--show]` | Runs the service. The default settings file is `/etc/spotglow.toml` if it exists. |
| `bench [--count N] [--skip N] [--order GRB] [--device PATH] [--max-milliamps N] [--sim] [--show]` | First test of new LEDs, straight to the SPI port, without the service. |
| `focus N [N ...] [--ttl SECONDS] [--url URL]` | Asks the running service to brighten these pixels. |
| `clear` | Asks the running service for the resting glow. |
| `off` | Asks the running service for darkness. |
| `test sweep` or `test rgb` | Asks the running service to run a test pattern. |
| `state` | Prints what the service is doing, as JSON. |

The commands that talk to the service use `--url`, which defaults to `http://127.0.0.1:8765`.

## Trying it without LEDs

    python3 -m spotglow serve --sim --show

This draws the chain in the terminal as coloured blocks, and serves the API and test page on port 8765. In another terminal, try `python3 -m spotglow focus 3`.

To run the tests:

    python3 -m unittest discover -s tests

## Security

There is no password. Anyone who can reach the port can change the lights. Keep `host` on `127.0.0.1`, or only on a network you trust.

## Licence

MIT. See `LICENSE`.
