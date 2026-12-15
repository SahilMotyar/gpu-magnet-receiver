# GPU → phone magnetic messaging

Send a short text from a laptop to a nearby phone using **only the magnetic field** from the
laptop's GPU. The GPU is switched between a heavy load and idle in a timed pattern; a phone
lying on the laptop records the field with the free **phyphox** app, and a web page decodes the
message back. No wires, no network between the two — just the magnetic field.

It's a home reproduction of published research (MAGNETO, MagneComm) for fun and learning. It's
slow and needs the phone touching the laptop; it is not a practical communication method.

Files:

| file | what it does |
|---|---|
| **`send_message.py`** | laptop sender using the **GPU** (needs Edge or Chrome + a WebGPU GPU; Win/macOS/Linux) |
| **`send_message_cpu.py`** | laptop sender using the **CPU** instead — for machines without a usable GPU |
| **`analyzer.html`** | open in any browser; upload the phyphox recording, it shows the message |

## How to use

1. **Send** (laptop):
   ```
   python send_message.py "HELLO FROM MY LAPTOP"        # GPU version
   python send_message_cpu.py "HELLO FROM MY LAPTOP"    # CPU version (no GPU/browser needed)
   ```
   Put the phone on the laptop, start **phyphox → Magnetometer → record**, then press Enter to
   transmit. The GPU window opens briefly and then **minimizes itself** so it's out of your way
   (it keeps running minimized). It prints the actual **time on air** and bits/s when done.
   `--bit 1.0` (default) is the most reliable; `0.5` / `0.25` / `0.15` / `0.1` are faster but need
   a stronger signal.

   **New machine? Find the hotspot first** — run with `--find` (no message, no recording needed to
   start): it toggles the load on/off at 1 Hz for a minute. Watch phyphox and slide the phone
   around; the spot and axis with the biggest, cleanest square wave is where to put the phone.
   ```
   python send_message.py --find
   python send_message_cpu.py --find
   ```

2. **Record**: when it finishes, **pause** phyphox and **export** the data (the `.zip`).

3. **Decode**: open **`analyzer.html`** (double-click it, or host it — see below) and drop in the
   exported `.zip` (or the `Raw Data.csv`). It finds the preamble, decodes the bits, checks the
   checksum, and shows the message. It auto-detects the bit length and the best axis, so
   recordings from the keyboard spot or the side of the laptop both work.

## Hosting the analyzer

`analyzer.html` is a single self-contained page with **no sensor, no permissions, and no network
calls** — so it works in any browser and can be hosted anywhere static (GitHub Pages, Netlify)
or just opened from disk. On GitHub Pages it will live at `…/analyzer.html`.

## How it works

The message is framed as `preamble (8 ones) + SFD (0x7E) + length + payload + CRC-8`,
with every bit Manchester-coded (logical 1 = idle-then-busy, 0 = busy-then-idle). The sender and
the analyzer use the exact same format. The analyzer removes slow drift, locks onto the preamble
by cross-correlation, recovers the bit timing, reads the bits, and verifies the CRC.

## Notes / limits

- **GPU version:** needs **Microsoft Edge or Google Chrome** (auto-detected; pass `--browser
  <path>` if it can't find one) and a **WebGPU-capable GPU**. Works on **Windows, macOS, and
  Linux**. It uses whatever GPU the browser's high-performance adapter picks and prints its name;
  a **discrete** GPU gives a far stronger signal than integrated, so enable it if you have one (on
  an ASUS G14, GPU mode **Standard**). It warns if the adapter looks integrated. Use `--require
  <name>` to force a specific GPU (e.g. `--require 6800S`).
- **CPU version (`send_message_cpu.py`):** works on any OS, no browser, no GPU. The CPU's field is
  weaker, so find the hotspot with `--find` and use `--bit 1.0`.
- Both are **self-contained** and use only the Python standard library (no `pip install`).
- **Framing overhead:** 32 fixed logical bits per message (preamble 8 + SFD 8 + length 8 + CRC-8 8),
  i.e. 64 half-bits, down from 48 logical bits before. Total on-air logical bits = 32 + 8×payload
  bytes. The analyzer's fastest usable bit length is now **0.1 s** (auto-detect tries
  1 / 0.5 / 0.25 / 0.15 / 0.1 s; the sender's hard floor is 0.05 s). Shorter bit lengths and the
  shorter preamble are faster but less robust — use a slower `--bit` if a decode is flaky.
- The phone must **touch / sit on the laptop**; the signal fades within a few cm.
- Throughput is roughly **0.5–2 bits per second**. Short messages work best.
