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
| **`send_message.py`** | laptop sender using the **GPU** (needs Microsoft Edge + the discrete GPU) |
| **`send_message_cpu.py`** | laptop sender using the **CPU** instead — for machines without a usable GPU |
| **`analyzer.html`** | open in any browser; upload the phyphox recording, it shows the message |

## How to use

1. **Send** (laptop):
   ```
   python send_message.py "HELLO FROM MY LAPTOP"        # GPU version
   python send_message_cpu.py "HELLO FROM MY LAPTOP"    # CPU version (no GPU/Edge needed)
   ```
   Put the phone on the laptop, start **phyphox → Magnetometer → record**, then press Enter to
   transmit. The GPU window opens briefly and then **minimizes itself** so it's out of your way
   (it keeps running minimized). It prints the actual **time on air** and bits/s when done.
   `--bit 1.0` (default) is the most reliable; `0.5` / `0.25` are faster but need a stronger
   signal. Phone placement: for the GPU version, over the keyboard (above the discrete GPU);
   for the CPU version, over the CPU hotspot (middle/top of the keyboard area).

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

The message is framed as `preamble (16 ones) + SFD (0x7E) + length + payload + CRC-16/CCITT`,
with every bit Manchester-coded (logical 1 = idle-then-busy, 0 = busy-then-idle). The sender and
the analyzer use the exact same format. The analyzer removes slow drift, locks onto the preamble
by cross-correlation, recovers the bit timing, reads the bits, and verifies the CRC.

## Notes / limits

- **GPU version:** needs **Microsoft Edge** and the discrete GPU powered on (on an ASUS G14
  that's GPU mode **Standard** — in **Eco** the discrete GPU is off and it will refuse). It
  checks the adapter name; change `--require` to match your GPU, or `--require ""` to skip the
  check. Windows-only (it talks to Edge). The discrete GPU gives a much stronger signal.
- **CPU version (`send_message_cpu.py`):** works on any OS, no Edge, no GPU. The CPU's field is
  weaker, so keep the phone on the CPU hotspot and use `--bit 1.0`.
- Both are **self-contained** and use only the Python standard library (no `pip install`).
- The phone must **touch / sit on the laptop**; the signal fades within a few cm.
- Throughput is roughly **0.5–2 bits per second**. Short messages work best.
