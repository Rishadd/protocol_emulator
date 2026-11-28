#!/usr/bin/env python3
"""Live view of the chip on the DE0-Nano, in a web browser (host/dashboard.html). Needs only the Python standard library and pyserial.

    python host/link_monitor.py            # then open http://127.0.0.1:8765

Two sources, both shown with their age:
  test traffic    host/serial_link.py sends a copy of every frame a test sends and receives (UDP, this computer only).
  viewer's look   while no test is sending, the monitor opens the bridge's port for a moment and READS status registers with the simple
                  7-byte frame, which does not touch the numbering of the protected 12-byte frames and changes nothing in the chip.
                  It never reads the FIFOs (a read would remove a word). Switch: the box on the page, or --no-probe.
Switch the look off when you run anything else that needs the COM port (mpremote) or when SignalTap watches the SPI wires by hand
(host/stap.py asks the monitor to hold still by itself).
It does NOT measure wires: the waveform on the page is drawn from bytes, pin levels are single readings. For signals use SignalTap.
"""
import argparse
import collections
import json
import os
import socket
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import chip_host as C                          # noqa: E402
import chip_state as CS                        # noqa: E402
import la_host as L                            # noqa: E402
import shmem_host as S                         # noqa: E402

TAP_PORT = int(os.environ.get("PE_TAP_PORT", "47811"))

lock = threading.Lock()
frames = collections.deque(maxlen=3000)
stats = dict(total=0, bad_crc=0, no_answer=0, err_raised=0, refused=0)
recent = collections.deque(maxlen=60000)
state = dict(err=False, last=0.0)
mirror = CS.ChipMirror()
probe = dict(enabled=True, hold_until=0.0, level="", message="waiting", port=None, count=0)
OPS = {C.OP2_NOP: "NOP", C.OP2_WRITE: "WRITE", C.OP2_READ: "READ"}


def extra_name(a):
    """Names of the registers ChipHost.describe() does not know (identity, shared memory, logic analyser)."""
    fixed = {C.ID_ADDR: "ID", C.VERSION_ADDR: "VERSION", C.CAP_ADDR: "CAPABILITY", C.SCRATCH_ADDR: "SCRATCH", C.ERRCNT_ADDR: "ERRCNT"}
    if a in fixed:
        return fixed[a]
    if S.IMEM_BASE <= a < S.IMEM_BASE + 4 * 512:                  # shared instruction memory, by physical word
        return f"MEM[{(a - S.IMEM_BASE) // 4}]"
    for e, base in enumerate(C.ENG_BASE):
        if a - base == S.REGION:
            return f"E{e}.REGION"
        if a - base == S.START:
            return f"E{e}.START"
    la = ("CTRL", "CONFIG", "PATTERN", "DIV", "POST", "TRIGCNT", "PTR", "DATA", "TS")
    if L.LA_BASE <= a < L.LA_BASE + 4 * len(la):
        return "LA." + la[(a - L.LA_BASE) // 4]
    return None


def words(op, addr, data):
    """The access in words."""
    name = extra_name(addr)
    if name is not None:
        return f"{op} {name} (0x{addr:04X})" + (f" <- 0x{data:08X}" if op == "WRITE" else "")
    return " ".join(C.describe(C.OP_WRITE if op == "WRITE" else C.OP_READ, addr, data).split())


def decode(ev):
    mosi = bytes.fromhex(ev["mosi"])
    f = dict(t=ev["t"], mosi=ev["mosi"], miso=ev.get("miso", ""), ms=ev.get("ms"), kind="raw", what=f"{len(mosi)}-byte frame",
             reply="", problem=ev.get("error", ""), status=None, nop=False)
    if "error" in ev:
        return f
    miso = bytes.fromhex(ev["miso"])
    if len(mosi) == 12 and mosi[0] in OPS and C.crc16(mosi[:10]) == int.from_bytes(mosi[10:], "big"):
        op, seq = OPS[mosi[0]], mosi[1]
        addr, data = mosi[2] | mosi[3] << 8, int.from_bytes(mosi[4:8], "little")
        f.update(kind="v2", nop=op == "NOP", what=f"#{seq:<3d} " + ("NOP (fetch result)" if op == "NOP" else words(op, addr, data)))
        r = C.Result(miso)
        if r.crc_ok:
            f["status"] = r.status.raw
            f["reply"] = f"result of #{r.seq}: {r.code_name}, address 0x{r.addr:04X}, data 0x{r.data:08X}"
            if r.code not in (0, 1) and op == "NOP":
                f["problem"] = f"command #{r.seq} was refused: {r.code_name}"
        else:
            f["problem"] = "reply has a bad CRC"
    elif len(mosi) == 7 and mosi[0] in (C.OP_WRITE, C.OP_READ):
        op = "WRITE" if mosi[0] == C.OP_WRITE else "READ"
        addr, data = mosi[1] << 8 | mosi[2], int.from_bytes(mosi[3:], "big")
        f.update(kind="v1", what="v1 " + words(op, addr, data), status=miso[0],
                 reply=f"data 0x{int.from_bytes(miso[3:], 'big'):08X}" if op == "READ" else "")
        if not miso[0] & 0x80:
            f["problem"] = "no chip answering (status bit 7 is 0)"
    else:
        f["reply"] = "not a chip frame (link test)"
    return f


def add(ev):
    """A frame of a test."""
    f = decode(ev)
    with lock:
        stats["total"] += 1
        f["n"] = stats["total"]
        stats["bad_crc"] += f["problem"] == "reply has a bad CRC"
        stats["refused"] += "was refused" in f["problem"]
        stats["no_answer"] += "error" in ev
        if f["status"] is not None:
            err = bool(f["status"] & 0x40)
            if err and not state["err"]:
                stats["err_raised"] += 1
                f["problem"] = f["problem"] or "the chip's error flag came on"
            state["err"] = err
        if "error" not in ev:
            mirror.feed(bytes.fromhex(ev["mosi"]), bytes.fromhex(ev["miso"]), ev["t"], "test")
        if f["problem"]:
            mirror.log(ev["t"], f"frame {f['n']}: {f['problem']}", "bad")
        state["last"] = time.time()
        recent.append(state["last"])
        frames.append(f)


def listen(sock):
    while True:
        packet, source = sock.recvfrom(65535)
        if source[0] != "127.0.0.1":
            continue
        try:
            ev = json.loads(packet)
            if "hold" in ev:
                probe["hold_until"] = time.time() + min(float(ev["hold"]), 600)
            else:
                add(ev)
        except (ValueError, KeyError, IndexError, TypeError, AssertionError) as e:
            print("unreadable message:", e)


# ---------------------------------------------------------------------------------------------- the viewer's own look at the chip
def probe_addresses():
    """Registers that may be read at any time without effect. No FIFO, no logic-analyser data."""
    out = [C.ID_ADDR, C.VERSION_ADDR, C.CAP_ADDR, C.SCRATCH_ADDR, C.ERRCNT_ADDR]
    for base in C.ENG_BASE:
        out += [base + S.START, base + S.REGION, base + C.CTRL]
    out += [C.pad_addr(p) for p in range(8)] + [C.VIOL, C.MISC, C.IRQ, C.INPUTS, L.CTRL]
    return out


def set_probe(level, message):
    probe["level"], probe["message"] = level, message


def read_v1(port, addr):
    mosi = bytes([C.OP_READ, addr >> 8, addr & 0xFF, 0, 0, 0, 0])
    port.write(b"F " + mosi.hex().encode() + b"\n")
    reply = port.readline().decode(errors="replace").split()
    if len(reply) != 2 or reply[0] != "F" or len(reply[1]) != 14:
        raise ValueError(f"the bridge did not answer as expected: {reply!r}")
    return mosi, bytes.fromhex(reply[1])


def look(port_name):
    """One read-only round. Returns seconds to wait before the next."""
    import serial
    try:
        port = serial.Serial(port_name, 115200, timeout=0.5)
    except serial.SerialException as e:
        busy = "denied" in str(e).lower()
        set_probe("" if busy else "bad", f"{port_name} is in use by another program: showing what its traffic tells" if busy else f"cannot open {port_name}: {e}")
        return 1.0 if busy else 5.0
    try:
        port.reset_input_buffer()
        mosi, miso = read_v1(port, C.ID_ADDR)
        if not miso[0] & 0x80 or int.from_bytes(miso[3:], "big") != CS.PEM1:
            with lock:
                if mirror.ident is not None:
                    mirror.reset("the chip stopped answering with its ID (FPGA reprogrammed with another design, or in reset)")
            set_probe("bad", f"the bridge works, but no chip answers on it (reply {miso.hex(' ')}). Is quartus/chip_pico loaded?")
            return 5.0
        got = [(a, read_v1(port, a)) for a in probe_addresses()]
        t = time.time()
        with lock:
            for a, (q, r) in got:
                mirror.feed(q, r, t, "probe")
        probe["count"] += 1
        status = got[-1][1][1][0]
        set_probe("bad" if status & 0x40 else "ok", f"chip answering; read directly {probe['count']} time(s) while no test is running"
                  + ("   -   its ERROR flag is on" if status & 0x40 else ""))
        return 0.7
    except (ValueError, serial.SerialException, OSError) as e:
        set_probe("bad", f"no answer from the bridge on {port_name} (is pico_bridge.py running? 'python -m mpremote connect {port_name} reset'). {str(e)[:100]}")
        return 5.0
    finally:
        port.close()


def find_port():
    try:
        from serial.tools import list_ports
        return next((p.device for p in list_ports.comports() if p.vid == 0x2E8A), None)
    except ImportError:
        return None


def probe_loop():
    while True:
        pause = 0.5
        now = time.time()
        if not probe["enabled"]:
            set_probe("", "direct look at the chip is off: showing only what test traffic tells")
        elif now < probe["hold_until"]:
            set_probe("", "holding still: a SignalTap capture is running")
        elif now - state["last"] < 1.0:
            set_probe("ok", "a test is running: showing its traffic")
        else:
            port = probe["port"] or find_port()
            if port is None:
                set_probe("bad", "no Raspberry Pi Pico found on USB (and pyserial is needed)")
                pause = 5.0
            else:
                pause = look(port)
        time.sleep(pause)


# ---------------------------------------------------------------------------------------------- web page
def snapshot(since, limit=400):
    now = time.time()
    with lock:
        new = [f for f in frames if f["n"] > since][-limit:]
        problems = [f for f in frames if f["problem"]][-100:]
        rate = sum(1 for t in recent if now - t <= 2.0) / 2.0
        history = [0] * 60
        for t in reversed(recent):
            k = int(now - t)
            if k >= 60:
                break
            history[59 - k] += 1
        return dict(now=now, stats=stats, rate=rate, history=history, idle=None if not state["last"] else round(now - state["last"], 1),
                    probe=dict(enabled=probe["enabled"], level=probe["level"], message=probe["message"], count=probe["count"]),
                    chip=mirror.snapshot(), frames=new, problems=problems)


class Handler(BaseHTTPRequestHandler):
    def _local(self):
        if self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost"):
            return True
        self.send_error(403)
        return False

    def _send(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._local():
            return
        url = urlparse(self.path)
        if url.path == "/data":
            try:
                since = int(parse_qs(url.query).get("since", ["0"])[0])
            except ValueError:
                since = 0
            self._send(json.dumps(snapshot(since)).encode(), "application/json")
        elif url.path == "/":
            with open(os.path.join(HERE, "dashboard.html"), "rb") as page:
                self._send(page.read(), "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        # the custom header cannot be sent by another web site without the browser asking first, which this server never allows
        if not self._local() or self.headers.get("X-PE-Monitor") != "1":
            self.send_error(403)
            return
        url = urlparse(self.path)
        if url.path == "/probe":
            probe["enabled"] = parse_qs(url.query).get("on", ["0"])[0] == "1"
        elif url.path == "/forget":
            with lock:
                mirror.reset("view cleared by the user")
        else:
            self.send_error(404)
            return
        self._send(b"{}", "application/json")

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--http-port", type=int, default=8765)
    ap.add_argument("--port", help="serial port of the Pico bridge (default: the first Raspberry Pi Pico found)")
    ap.add_argument("--no-probe", action="store_true", help="never open the COM port; show test traffic only")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    probe["port"], probe["enabled"] = a.port, not a.no_probe
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
    try:
        sock.bind(("127.0.0.1", TAP_PORT))
        server = ThreadingHTTPServer(("127.0.0.1", a.http_port), Handler)
    except OSError as e:
        sys.exit(f"cannot start (is another link_monitor already running? close it first): {e}")
    threading.Thread(target=listen, args=(sock,), daemon=True).start()
    threading.Thread(target=probe_loop, daemon=True).start()
    url = f"http://127.0.0.1:{a.http_port}"
    print(f"link monitor: open {url}   (Ctrl-C stops it)")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
