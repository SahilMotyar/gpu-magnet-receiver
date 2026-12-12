# GPU → phone magnetic receiver (browser)

A **single self-contained web page** that turns an Android phone into a live receiver for a
GPU-generated magnetic covert channel. It reads the phone's magnetometer in the browser,
decodes a framed message that a laptop's GPU sends by switching its workload busy/idle, and
shows the text on screen — **no app installed**, and once loaded it runs **fully offline**
(no network calls at runtime), so the phone can be in airplane mode.

This is the phone-side receiver for a home reproduction of published magnetic covert-channel
research (MAGNETO, MagneComm). It is a **lab demonstration**, not a product: it only works
with the phone touching or sitting on the laptop, it is slow (~0.5–2 bits/s), and it is
**Android Chrome only** (it relies on the Generic Sensor API, which iOS/Safari do not
expose).

## Protocol

The page decodes a simple radio-style frame:

```
[ PREAMBLE ][ SFD ][ LENGTH ][ PAYLOAD ][ CRC-16 ]
```

- **Preamble** = 16 logical `1`s (a square wave for clock/level lock)
- **SFD** = `0x7E`
- **LENGTH** = 1 byte, **PAYLOAD** = ASCII, **CRC-16/CCITT** (poly `0x1021`, init `0xFFFF`,
  over LENGTH+PAYLOAD), 2 bytes, bytes MSB-first
- **Manchester** per bit: logical `1` = idle→busy, logical `0` = busy→idle, with *busy* =
  the higher field level

The receiver detrends the signal, auto-picks the strongest of the three axes, finds the
preamble by cross-correlation, recovers the bit clock, reads the half-bits, undoes the
Manchester coding and checks the CRC. The shared decode logic lives in one block inside
`index.html` between `//__CORE_START__` and `//__CORE_END__`; the Node self-test imports
that exact block so the page and the test can't drift apart.

## Use it

1. Host `index.html` over **HTTPS** (the Generic Sensor API is blocked on plain HTTP and on
   `file://`). GitHub Pages is the easy option — see below.
2. On **Android Chrome**, enable the sensor class once:
   open `chrome://flags/#enable-generic-sensor-extra-classes`, set **Enabled**, relaunch.
3. Open the page's HTTPS URL, tap **Start listening**, allow the **motion sensors** prompt.
4. You can now switch the phone to **airplane mode** — the page keeps working offline.
5. Put the phone where the laptop's signal is strong (touching / on the laptop). Pick the
   same **bit length** the laptop is sending (or `auto-detect`). On a good checksum the page
   shows the decoded **text**, a green **CRC OK** badge, the locked bit rate, and the
   measured busy-vs-idle field swing in µT. **Record / Stop / Decode** is a manual fallback.

Browsers deliver the magnetometer at only ~50 Hz (vs ~100 Hz for a dedicated app), so the
faster bit lengths are less reliable here; **1.0 s/bit** is the dependable choice.

### Host on GitHub Pages

1. Push this folder to a new GitHub repo.
2. **Settings → Pages →** deploy from the branch, root folder.
3. Open `https://<user>.github.io/<repo>/` on the phone (it serves `index.html`).

The page makes **no network requests at runtime** — HTTPS is only needed so the browser
unlocks the sensor.

## Verify without a phone

```
node selftest.mjs
```

Extracts the decoder core from `index.html`, runs a synthetic ~50 Hz magnetometer stream
(drift + noise) for `HELLO FROM MY LAPTOP`, and checks it decodes with CRC `0x4eea` — and
that a too-weak signal is **not** falsely decoded. Ends with `SELFTEST: PASS`. (Node 18+.)

## Safety / scope

Reads only the phone's own magnetometer, on hardware you control, with your consent. No
network, no background activity, no data sent anywhere. It is a reproducible demonstration
of a known side channel, not a general-purpose communication method.
