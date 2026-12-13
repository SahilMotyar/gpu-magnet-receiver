# GPU → phone magnetic messaging

Send a short text from a laptop to a nearby phone using **only the magnetic field** from the
laptop's GPU. The GPU is switched between a heavy load and idle in a timed pattern; a phone
lying on the laptop records the field with the free **phyphox** app, and a web page decodes the
message back. No wires, no network between the two — just the magnetic field.

It's a home reproduction of published research (MAGNETO, MagneComm) for fun and learning. It's
slow and needs the phone touching the laptop; it is not a practical communication method.

Two files:

| file | what it does |
|---|---|
| **`send_message.py`** | runs on the laptop; drives the GPU to transmit the message |
| **`analyzer.html`** | open in any browser; upload the phyphox recording, it shows the message |

## How to use

1. **Send** (laptop, needs Microsoft Edge + the discrete GPU on):
   ```
   python send_message.py "HELLO FROM MY LAPTOP"
   ```
   Put the phone on the laptop (on the keyboard is strongest), start **phyphox → Magnetometer →
   record**, then press Enter to transmit. `--bit 1.0` (default) is the most reliable; `0.5` /
   `0.25` are faster but need a stronger signal.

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

- Laptop needs **Microsoft Edge** and the discrete GPU powered on (on an ASUS G14, that's GPU
  mode **Standard**). `send_message.py` checks the adapter — change `--require` to match your
  GPU name, or pass `--require ""` to skip the check.
- The phone must **touch / sit on the laptop**; the signal fades within a few cm.
- Throughput is roughly **0.5–2 bits per second**. Short messages work best.
- `send_message.py` is Windows-only (it talks to Edge) and needs no third-party Python packages.
