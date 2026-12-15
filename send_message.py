"""Send a short text from this laptop's GPU to a nearby phone through the magnetic field.

The GPU is switched between a heavy WebGPU load and idle in a timed pattern; a phone lying on
the laptop records the field with phyphox (Magnetometer), and analyzer.html decodes it.

    python send_message.py "HELLO FROM MY LAPTOP"
    python send_message.py "HI" --bit 1.0
    python send_message.py --find          # no phone needed to START; finds the best spot

Frame: preamble(8 ones) + SFD(0x7E) + length + payload + CRC-8, every bit Manchester-coded
(1 = idle-then-busy, 0 = busy-then-idle). analyzer.html uses the same format. Needs Microsoft
Edge or Google Chrome and a WebGPU-capable GPU (a discrete GPU gives a far stronger signal;
on an ASUS G14 set GPU mode Standard). Works on Windows/macOS/Linux. Self-contained, stdlib
only.
"""
import argparse
import base64
import ctypes
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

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


PAGE_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>GPU load</title></head>
<body style="font-family:sans-serif"><p id="s">starting...</p><script>
window.gpuReady=false;window.gpuError=null;window.gpuInfo=null;let busy=false,wake=null;
window.setBusy=(b)=>{busy=!!b;if(busy&&wake){wake();wake=null;}return busy;};
const ITER=4000,GROUPS=4096,DISP=4;
(async()=>{try{
 if(!navigator.gpu)throw new Error("WebGPU not available");
 const ad=await navigator.gpu.requestAdapter({powerPreference:"high-performance"});
 if(!ad)throw new Error("no WebGPU adapter");const info=ad.info||{};
 window.gpuInfo={vendor:info.vendor,architecture:info.architecture,device:info.device,description:info.description};
 const dev=await ad.requestDevice();dev.lost.then(l=>{window.gpuError="device lost: "+l.message;});
 const code=`@group(0) @binding(0) var<storage,read_write> buf:array<f32>;
 @compute @workgroup_size(256) fn main(@builtin(global_invocation_id) id:vec3<u32>){
 var x=f32(id.x%1000u)*0.001;var y=1.0;
 for(var i=0u;i<${ITER}u;i++){x=fma(x,1.0000001,0.0001);y=fract(fma(y,x,0.618034));}
 buf[id.x%65536u]=x+y;}`;
 const pipe=dev.createComputePipeline({layout:"auto",compute:{module:dev.createShaderModule({code}),entryPoint:"main"}});
 const buf=dev.createBuffer({size:65536*4,usage:GPUBufferUsage.STORAGE});
 const grp=dev.createBindGroup({layout:pipe.getBindGroupLayout(0),entries:[{binding:0,resource:{buffer:buf}}]});
 window.gpuReady=true;document.getElementById("s").textContent="ready: "+JSON.stringify(window.gpuInfo);
 while(true){ if(!busy){await new Promise(r=>{wake=r;});continue;}
  const e=dev.createCommandEncoder();const p=e.beginComputePass();p.setPipeline(pipe);p.setBindGroup(0,grp);
  for(let k=0;k<DISP;k++)p.dispatchWorkgroups(GROUPS);p.end();dev.queue.submit([e.finish()]);
  await dev.queue.onSubmittedWorkDone(); }
}catch(e){window.gpuError=String(e&&e.message||e);document.getElementById("s").textContent="ERROR: "+window.gpuError;}})();
</script></body></html>"""

BROWSER_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/microsoft-edge", "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium", "/usr/bin/chromium-browser",
]
INTEGRATED_HINTS = ["uhd graphics", "iris", "hd graphics", "radeon(tm) graphics", "vega",
                    "basic render", "llvmpipe", "swiftshader", "microsoft basic", "apple"]
FLAGS = [
    "--force_high_performance_gpu", "--enable-webgpu-developer-features",
    "--window-size=360,250", "--window-position=30,30",
    "--disable-features=CalculateNativeWinOcclusion",
    "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
    "--disable-background-timer-throttling",
]
PORT = 9339


def _minimize_windows(pid):
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def cb(hwnd, _):
            wpid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid and user32.IsWindowVisible(hwnd):
                user32.ShowWindow(hwnd, 6)
            return True
        user32.EnumWindows(proto(cb), 0)
    except Exception:
        pass


class _WS:
    def __init__(self, url, timeout=15):
        u = urlparse(url)
        self.s = socket.create_connection((u.hostname, u.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
                       .encode())
        head = b""
        while b"\r\n\r\n" not in head:
            ch = self.s.recv(1)
            if not ch:
                raise ConnectionError("DevTools closed the connection")
            head += ch
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ConnectionError("DevTools refused the WebSocket")

    def send(self, text):
        data = text.encode()
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        hdr += mask
        self.s.sendall(bytes(hdr) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        def exact(n):
            b = b""
            while len(b) < n:
                part = self.s.recv(n - len(b))
                if not part:
                    raise ConnectionError("DevTools connection closed")
                b += part
            return b
        parts = []
        while True:
            b1, b2 = exact(2)
            op, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", exact(8))[0]
            payload = exact(n)
            if op == 8:
                raise ConnectionError("DevTools closed the WebSocket")
            if op in (0, 1):
                parts.append(payload)
                if b1 & 0x80:
                    return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def find_browser(override=None):
    if override:
        return override if Path(override).exists() else None
    return next((p for p in BROWSER_PATHS if Path(p).exists()), None)


def looks_integrated(desc):
    d = (desc or "").lower()
    return any(h in d for h in INTEGRATED_HINTS)


class Gpu:
    def __init__(self, require="", browser=None):
        self.require = require
        self.browser = browser
        self.base = f"http://127.0.0.1:{PORT}"
        self.proc = self.page = self.info = self._ws = None
        self._mid = 1

    def _http(self, path):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
        c.request("GET", path)
        r = c.getresponse().read()
        c.close()
        return json.loads(r)

    def _eval(self, expr):
        ws = _WS(self.page["webSocketDebuggerUrl"])
        try:
            ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
                "expression": expr, "awaitPromise": True, "returnByValue": True}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("id") == 1:
                    return msg.get("result", {}).get("result", {}).get("value")
        finally:
            ws.close()

    def prepare(self, profile, wait=30):
        exe = find_browser(self.browser)
        if exe is None:
            raise RuntimeError("No Chromium browser found. Install Microsoft Edge or Google "
                               "Chrome, or pass --browser with the full path to its executable.")
        page_file = Path(tempfile.gettempdir()) / "gpu_mag_load.html"
        page_file.write_text(PAGE_HTML, encoding="utf-8")
        Path(profile).mkdir(exist_ok=True)
        self.proc = subprocess.Popen([exe, f"--remote-debugging-port={PORT}",
            f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
            "--disk-cache-size=1", *FLAGS, "--new-window", page_file.as_uri()])
        end = time.time() + wait
        while time.time() < end:
            try:
                for p in self._http("/json/list"):
                    if p.get("type") == "page" and p.get("url", "").endswith("gpu_mag_load.html"):
                        self.page = p
                        st = json.loads(self._eval("JSON.stringify({r:window.gpuReady,"
                                                   "e:window.gpuError,i:window.gpuInfo})"))
                        if st.get("e"):
                            raise RuntimeError("WebGPU failed: " + st["e"])
                        if st.get("r"):
                            self.info = st["i"]
                            if self.require and self.require.lower() not in json.dumps(self.info).lower():
                                raise RuntimeError("WebGPU is not using the discrete GPU; it reports "
                                                   + json.dumps(self.info) + ". Set GPU mode to Standard "
                                                   "(in Eco the discrete GPU is off).")
                            _minimize_windows(self.proc.pid)
                            return
            except (OSError, ConnectionError, ValueError):
                pass
            time.sleep(0.4)
        raise RuntimeError("The GPU page did not become ready.")

    def open_fast(self):
        self._ws = _WS(self.page["webSocketDebuggerUrl"])

    def set_busy(self, state):
        self._mid += 1
        expr = f"window.setBusy({'true' if state else 'false'})"
        try:
            self._ws.send(json.dumps({"id": self._mid, "method": "Runtime.evaluate",
                                      "params": {"expression": expr}}))
        except (OSError, ConnectionError):
            try:
                self._ws = _WS(self.page["webSocketDebuggerUrl"])
                self._ws.send(json.dumps({"id": self._mid, "method": "Runtime.evaluate",
                                          "params": {"expression": expr}}))
            except (OSError, ConnectionError):
                pass

    def close_fast(self):
        if self._ws:
            self._ws.close()
            self._ws = None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
            else:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
        self.proc = None


def power_status():
    class SPS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
    st = SPS()
    if sys.platform != "win32" or not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
        return "unknown"
    pct = "?" if st.BatteryLifePercent == 255 else f"{st.BatteryLifePercent}%"
    return f"battery {pct}, " + ("charger in" if st.ACLineStatus == 1 else "on battery")


def find(seconds, browser, require):
    profile = Path(tempfile.gettempdir()) / "gpu_mag_profile"
    gpu = Gpu(require=require, browser=browser)
    print("Opening the GPU window ...", flush=True)
    try:
        gpu.prepare(profile)
    except (RuntimeError, OSError) as e:
        print(e)
        gpu.stop()
        return 2
    print("GPU adapter:", gpu.info.get("description"), "|", power_status())
    if looks_integrated(gpu.info.get("description")):
        print("NOTE: this looks like an integrated GPU - the signal will likely be weak.")
    print(f"\nHotspot finder: the GPU toggles full load on/off at 1 Hz for {seconds:g} s.")
    print("Open phyphox (Magnetometer, show all 3 axes), then slowly slide the phone over the")
    print("laptop and watch for the biggest, cleanest square wave - that spot/axis is best.\n")
    gpu.open_fast()
    try:
        t0, state = time.time(), 0
        while time.time() - t0 < seconds:
            state = 1 - state
            gpu.set_busy(bool(state))
            print(f"\r  {seconds - (time.time() - t0):4.0f} s left  (watch phyphox)", end="", flush=True)
            time.sleep(0.5)
        gpu.set_busy(False)
    finally:
        print()
        gpu.close_fast()
        gpu.stop()
    print("Done. Send from the strongest spot/axis with send_message.py.")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Send text from the GPU to a phone via the magnetic field.")
    ap.add_argument("message", nargs="?", help="text to send (ASCII)")
    ap.add_argument("--bit", type=float, default=1.0, help="seconds per bit (0.1-1.0; 1.0 is most reliable)")
    ap.add_argument("--lead", type=float, default=5.0, help="idle seconds before and after the message")
    ap.add_argument("--find", action="store_true", help="hotspot finder: toggle load at 1 Hz so you can find the best spot")
    ap.add_argument("--find-secs", type=float, default=60.0, help="how long the hotspot finder runs")
    ap.add_argument("--browser", help="full path to Edge/Chrome if auto-detect fails")
    ap.add_argument("--require", default="", help="only use a GPU whose name contains this (e.g. 6800S); empty = any")
    ap.add_argument("--yes", action="store_true", help="transmit without the Enter prompt")
    a = ap.parse_args()
    if a.find:
        return find(a.find_secs, a.browser, a.require)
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
    print(f"Timing  : bit {a.bit:g} s -> about {dur:.0f} s of transmission (+{2*a.lead:g} s idle)")

    profile = Path(tempfile.gettempdir()) / "gpu_mag_profile"
    gpu = Gpu(require=a.require, browser=a.browser)
    print("\nOpening the GPU window ...", flush=True)
    try:
        gpu.prepare(profile)
    except (RuntimeError, OSError) as e:
        print(e)
        gpu.stop()
        return 2
    print("GPU adapter:", gpu.info.get("description"), "|", power_status())
    if looks_integrated(gpu.info.get("description")):
        print("NOTE: this looks like an integrated GPU - the signal may be weak. If you have a "
              "discrete GPU, enable it; then run with --find to locate the best spot.")

    if not a.yes:
        print("\n1) Put the phone on the laptop (on the keyboard is strongest).")
        print("2) Start phyphox (Magnetometer) and press record.")
        try:
            input("3) Press Enter to transmit (Ctrl+C to abort) ... ")
        except (KeyboardInterrupt, EOFError):
            gpu.stop()
            print("\nAborted.")
            return 1

    tx_begin = tx_end = None
    gpu.open_fast()
    try:
        gpu.set_busy(False)
        t0 = time.time() + a.lead
        tx_begin = t0
        for k, s in enumerate(sched):
            delay = (t0 + k * half) - time.time()
            if delay > 0:
                time.sleep(delay)
            gpu.set_busy(bool(s))
        end = t0 + len(sched) * half
        while time.time() < end:
            time.sleep(min(0.02, end - time.time()))
        gpu.set_busy(False)
        tx_end = time.time()
        time.sleep(a.lead)
    finally:
        gpu.close_fast()
        gpu.stop()

    actual = (tx_end - tx_begin) if (tx_begin and tx_end) else dur
    payload_bits = len(payload) * 8
    print(f"\nDone - transmitted {len(sched)} switches.")
    print(f"Time on air: {actual:.1f} s for {payload_bits} payload bits ({payload_bits / actual:.2f} bits/s).")
    print("Now in phyphox: pause, export the data, and drop the file into analyzer.html.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
