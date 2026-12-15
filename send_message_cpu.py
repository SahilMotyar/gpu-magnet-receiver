"""CPU version of the sender - for machines without a usable GPU.

Same message format as send_message.py, but it drives the field by loading the CPU cores for
"busy" and idling for "idle". No browser, no GPU, stdlib only, any OS. The CPU's field is
weaker, so put the phone over the CPU hotspot (middle/top of the keyboard) and use --bit 1.0.
Decode the phyphox recording with analyzer.html.

    python send_message_cpu.py "HELLO FROM MY LAPTOP"
    python send_message_cpu.py "HI" --bit 1.0
"""
import argparse
import multiprocessing as mp
import sys
import time

PREAMBLE_ONES, SFD, CRC_POLY = 8, 0x7E, 0x07


def bytes_to_bits(data):
    out = []
    for byte in data:
        for i in range(7, -1, -1):
            out.append((byte >> i) & 1)
    return out


def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ CRC_POLY) & 0xFF if (crc & 0x80) else (crc << 1) & 0xFF
    return crc & 0xFF


def manchester(bits):
    out = []
    for b in bits:
        out += [0, 1] if b else [1, 0]
    return out


def build_halfbits(payload):
    body = bytes([len(payload)]) + payload
    crc = crc8(body)
    logical = ([1] * PREAMBLE_ONES + bytes_to_bits(bytes([SFD]))
               + bytes_to_bits(body + bytes([crc])))
    return manchester(logical), crc


def _worker(flag, stop):
    x = 0.12345
    while not stop.value:
        if flag.value:
            t = time.perf_counter()
            while time.perf_counter() - t < 0.003 and flag.value and not stop.value:
                for _ in range(3000):
                    x = x * 1.0000001 + 0.0001
                    if x > 1e9:
                        x = 0.12345
        else:
            time.sleep(0.002)


def main():
    ap = argparse.ArgumentParser(description="Send text from the CPU to a phone via the magnetic field.")
    ap.add_argument("message", nargs="?", help="text to send (ASCII)")
    ap.add_argument("--bit", type=float, default=1.0, help="seconds per bit (1.0 is most reliable)")
    ap.add_argument("--lead", type=float, default=5.0, help="idle seconds before and after the message")
    ap.add_argument("--workers", type=int, default=0, help="CPU worker processes (default: all cores)")
    ap.add_argument("--find", action="store_true", help="hotspot finder: toggle load at 1 Hz so you can find the best spot")
    ap.add_argument("--find-secs", type=float, default=60.0, help="how long the hotspot finder runs")
    ap.add_argument("--yes", action="store_true", help="transmit without the Enter prompt")
    a = ap.parse_args()
    nworkers = a.workers if a.workers > 0 else (mp.cpu_count() or 4)

    if a.find:
        flag, stop = mp.Value("i", 0), mp.Value("i", 0)
        workers = [mp.Process(target=_worker, args=(flag, stop), daemon=True) for _ in range(nworkers)]
        for w in workers:
            w.start()
        print(f"Hotspot finder: {nworkers} cores toggle on/off at 1 Hz for {a.find_secs:g} s.")
        print("Open phyphox (Magnetometer, all 3 axes); slide the phone over the laptop and")
        print("watch for the biggest, cleanest square wave - that spot/axis is best.\n")
        try:
            t0, s = time.time(), 0
            while time.time() - t0 < a.find_secs:
                s = 1 - s
                flag.value = s
                print(f"\r  {a.find_secs - (time.time() - t0):4.0f} s left  (watch phyphox)", end="", flush=True)
                time.sleep(0.5)
        finally:
            print()
            stop.value = 1
            for w in workers:
                w.join(timeout=2)
        print("Done. Send from the strongest spot/axis with send_message_cpu.py.")
        return 0

    if not a.message:
        ap.error("give a message to send, or use --find to locate the hotspot")
    try:
        payload = a.message.encode("ascii")
    except UnicodeEncodeError:
        print("Message must be plain ASCII.")
        return 2
    if a.bit < 0.05:
        ap.error("--bit too small for a phone's ~100 Hz sampling")
    half = a.bit / 2.0
    sched, crc = build_halfbits(payload)
    dur = len(sched) * half
    print(f"Message : {payload!r}  ({len(payload)} bytes, CRC-8 = 0x{crc:02X})")
    print(f"Load    : {nworkers} CPU worker process(es)")
    print(f"Timing  : bit {a.bit:g} s -> about {dur:.0f} s of transmission (+{2 * a.lead:g} s idle)")

    flag = mp.Value("i", 0)
    stop = mp.Value("i", 0)
    workers = [mp.Process(target=_worker, args=(flag, stop), daemon=True) for _ in range(nworkers)]
    for w in workers:
        w.start()

    if not a.yes:
        print("\n1) Put the phone over the CPU hotspot (above the keyboard, middle/top of the laptop).")
        print("2) Start phyphox (Magnetometer) and press record.")
        try:
            input("3) Press Enter to transmit (Ctrl+C to abort) ... ")
        except (KeyboardInterrupt, EOFError):
            stop.value = 1
            print("\nAborted.")
            return 1

    tx_begin = tx_end = None
    try:
        flag.value = 0
        t0 = time.time() + a.lead
        tx_begin = t0
        for k, s in enumerate(sched):
            delay = (t0 + k * half) - time.time()
            if delay > 0:
                time.sleep(delay)
            flag.value = 1 if s else 0
        end = t0 + len(sched) * half
        while time.time() < end:
            time.sleep(min(0.02, end - time.time()))
        flag.value = 0
        tx_end = time.time()
        time.sleep(a.lead)
    finally:
        stop.value = 1
        for w in workers:
            w.join(timeout=2)

    actual = (tx_end - tx_begin) if (tx_begin and tx_end) else dur
    payload_bits = len(payload) * 8
    print(f"\nDone - transmitted {len(sched)} switches.")
    print(f"Time on air: {actual:.1f} s for {payload_bits} payload bits ({payload_bits / actual:.2f} bits/s).")
    print("Now in phyphox: pause, export the data, and drop the file into analyzer.html.")
    return 0


if __name__ == "__main__":
    mp.freeze_support()
    sys.exit(main())
