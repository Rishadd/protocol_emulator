#!/usr/bin/env python3
"""SignalTap from Python, for the hardware tests on quartus/chip_pico: arm, wait for the trigger, get the samples.

    with Capture.arm("pad[0]", "rising edge", count=1) as job:      # starts quartus_stp in the background
        ...make the chip do something...
        shots = job.result()                                        # [Shot], or CaptureError
One sample is one chip clock (25 ns at 40 MHz). A capture during which Quartus reports a JTAG data integrity error is rejected.
Close the SignalTap window of the Quartus GUI first: only one program should use the JTAG link.
"""
import csv
import itertools
import json
import os
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
PROJECT = os.path.join(ROOT, "quartus", "chip_pico")
OUT = os.path.join(PROJECT, "logs", "stap")
QUARTUS_STP = os.path.join(os.environ.get("QUARTUS_BIN", r"C:\intelFPGA_lite\20.1\quartus\bin64"), "quartus_stp")
CLOCK_NS = 25
sys.path.insert(0, PROJECT)
from make_stp import write_stp, NETS          # noqa: E402

TCL = """# written by host/stap.py
set stp [lindex $quartus(args) 0]
set prefix [lindex $quartus(args) 1]
set count [lindex $quartus(args) 2]
set wait [lindex $quartus(args) 3]
open_session -name $stp
for {set i 1} {$i <= $count} {incr i} {
    if {[catch {
        run -instance auto_signaltap_0 -signal_set chip_set -trigger t -data_log log_cli -timeout $wait
        export_data_log -instance auto_signaltap_0 -signal_set chip_set -trigger t -data_log log_cli -filename ${prefix}_$i.csv -format csv
    } err]} { puts "CAPTURE_FAILED $i: $err"; break }
}
close_session
"""
_serial = itertools.count(1)


class CaptureError(Exception):
    pass


class Shot:
    """One acquisition: .net[name] is the list of samples (0 / 1)."""

    def __init__(self, path):
        rows = list(csv.reader(open(path)))
        head = next(i for i, r in enumerate(rows) if r and r[0].strip().startswith("time unit"))
        names = [c.strip() for c in rows[head]]
        data = []
        for r in rows[head + 1:]:
            r = [c.strip() for c in r]
            if len(r) >= len(names) - 1 and r[0].isdigit() and "X" not in r:
                data.append(r)
        missing = [n for n in NETS if n not in names]
        if missing or len(data) < 1000:
            raise CaptureError(f"unusable export {path}: {len(data)} samples, missing {missing}")
        self.path = path
        self.n = len(data)
        self.net = {n: [int(r[names.index(n)]) for r in data] for n in NETS}

    def bus(self, base, width=8):
        cols = [self.net[f"{base}[{i}]"] for i in range(width)]
        return [sum(cols[i][t] << i for i in range(width)) for t in range(self.n)]

    def pad_timeline(self):
        """[(time in ns, pad byte)] at every change, the form the protocol decoders of host/*_test.py take."""
        pads, out = self.bus("pad"), []
        for t, v in enumerate(pads):
            if not out or v != out[-1][1]:
                out.append((t * CLOCK_NS, v))
        return out

    def pulses(self, pin):
        """Complete high pulses of one pin: [(first sample high, first sample low again)]."""
        s, out, start = self.net[f"pad[{pin}]"], [], None
        for t in range(1, self.n):
            if s[t] and not s[t - 1]:
                start = t
            elif s[t - 1] and not s[t] and start is not None:
                out.append((start, t))
                start = None
        return out

    def spi_frames(self):
        """Complete management frames seen on the wires: [(mosi bytes, miso bytes)] (mode 0: both read at the rising SCLK edge)."""
        cs, ck, mo, mi = (self.net[n] for n in ("mgmt_cs_n", "mgmt_sclk", "mgmt_mosi", "mgmt_miso"))
        frames, bits = [], None
        for t in range(1, self.n):
            if cs[t - 1] and not cs[t]:
                bits = []
            elif bits is not None and cs[t] and not cs[t - 1]:
                if bits and len(bits) % 8 == 0:
                    pack = lambda k: bytes(int("".join(str(b[k]) for b in bits[i:i + 8]), 2) for i in range(0, len(bits), 8))
                    frames.append((pack(0), pack(1)))
                bits = None
            elif bits is not None and ck[t] and not ck[t - 1]:
                bits.append((mo[t], mi[t]))
        return frames


def hold_monitor(seconds):
    """Ask host/link_monitor.py (if it runs) not to talk to the chip for a while, so that it cannot disturb a capture of the SPI wires."""
    try:
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(
            json.dumps({"hold": seconds}).encode(), ("127.0.0.1", int(os.environ.get("PE_TAP_PORT", "47811"))))
    except OSError:
        pass


class Capture:
    def __init__(self, net, edge, count, timeout, name):
        os.makedirs(OUT, exist_ok=True)
        tag = f"{name}_{next(_serial)}"
        self.prefix = os.path.join(OUT, tag).replace("\\", "/")
        self.count, self.timeout = count, timeout
        stp = self.prefix + ".stp"
        tcl = os.path.join(OUT, "capture.tcl").replace("\\", "/")
        write_stp(stp, net, edge)
        open(tcl, "w").write(TCL)
        for i in range(1, count + 1):
            if os.path.exists(f"{self.prefix}_{i}.csv"):
                os.remove(f"{self.prefix}_{i}.csv")
        hold_monitor(20 + count * 3)
        self.log = self.prefix + ".log"
        self.proc = subprocess.Popen([QUARTUS_STP, "-t", tcl, stp, self.prefix, str(count), str(timeout)],
                                     cwd=PROJECT, stdout=open(self.log, "w"), stderr=subprocess.STDOUT)

    @classmethod
    def arm(cls, net="pad[0]", edge="rising edge", count=1, timeout=20, name="cap"):
        return cls(net, edge, count, timeout, name)

    def done(self):
        return self.proc.poll() is not None

    def result(self):
        try:
            self.proc.wait(timeout=60 + self.count * (self.timeout + 5))
        except subprocess.TimeoutExpired:
            self.proc.kill()
            raise CaptureError("quartus_stp did not finish")
        hold_monitor(0.5)                       # the JTAG capture is over: the monitor may look at the chip again
        text = open(self.log, errors="replace").read()
        if "(12852)" in text:
            raise CaptureError(f"JTAG data integrity error reported {text.count('(12852)')} time(s): capture rejected ({self.log})")
        failed = [l for l in text.splitlines() if l.startswith("CAPTURE_FAILED") or l.startswith("Error")]
        if failed or self.proc.returncode:
            raise CaptureError(f"capture failed: {failed[:2]} ({self.log})")
        return [Shot(f"{self.prefix}_{i}.csv") for i in range(1, self.count + 1)]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        if not self.done():
            self.proc.kill()
