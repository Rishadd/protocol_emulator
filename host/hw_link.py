#!/usr/bin/env python3
"""The board as a stand-in for the simulator: everything chip_host.SimLink offers to the test suites, on quartus/chip_pico.

  SPI frames, whole bytes          the Pico bridge ("F" line)
  frames cut in the middle         the bridge's "X <bits> <hex>" line (the Pico clocks the bits by hand)
  set_inputs / pins / reset        the FPGA's test controls over JTAG (In-System Sources and Probes, src/fpga/de0_nano_pico_top.v)
Differences from the simulator that no software can remove: time between two calls is milliseconds, not clock cycles, and wait(n)
only guarantees AT LEAST n clocks. A check that needs inputs to change an exact number of clocks apart cannot hold on the board.
The JTAG session must be closed while SignalTap captures (HardwareCtl.close(); the control values stay in the FPGA).
"""
import os
import socket
import subprocess
import time

from serial_link import SerialLink

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", "quartus", "chip_pico"))
QUARTUS_STP = os.path.join(os.environ.get("QUARTUS_BIN", r"C:\intelFPGA_lite\20.1\quartus\bin64"), "quartus_stp")
FCLK = 40_000_000
FIELDS = ("ui", "follow", "stim_en", "stim_val", "reset", "isolate", "join", "join_down")

# quartus_stp does not act on lines arriving one by one on its standard input, so the commands go over a socket (this computer only)
SERVER = """# written by host/hw_link.py: serves the In-System Sources and Probes of the FPGA on a TCP port of this computer only
set hw [lindex [get_hardware_names] 0]
set dev [lindex [get_device_names -hardware_name $hw] 0]
start_insystem_source_probe -hardware_name $hw -device_name $dev
proc serve {ch} {
    if {[gets $ch line] < 0} {
        if {[eof $ch]} { close $ch; set ::done 1 }
        return
    }
    set cmd [lindex $line 0]
    if {$cmd eq "W"} {
        if {[catch {write_source_data -instance_index 0 -value_in_hex -value [lindex $line 1]} err]} { puts $ch "error $err" } else { puts $ch "ok" }
    } elseif {$cmd eq "R"} {
        if {[catch {set v [read_probe_data -instance_index 0 -value_in_hex]} err]} { puts $ch "error $err" } else { puts $ch $v }
    } else {
        puts $ch "bye"
        set ::done 1
    }
    flush $ch
}
proc accept {ch addr port} {
    fconfigure $ch -buffering line -translation lf
    fileevent $ch readable [list serve $ch]
}
set server [socket -server accept -myaddr 127.0.0.1 0]
# the port number goes into a file: quartus_stp's console output is buffered when redirected, a closed file is not
set f [open [lindex $quartus(args) 0] w]
puts $f [lindex [fconfigure $server -sockname] 2]
close $f
vwait done
close $server
end_insystem_source_probe
"""


class CtlError(Exception):
    pass


class HardwareCtl:
    """The test controls of the FPGA wrapper. Field meanings: src/fpga/de0_nano_pico_top.v.
    If the quartus_stp session stops answering (seen once, after a few minutes of use), it is restarted and the command repeated: every
    command sets or reads absolute values, so a repeat is harmless. `restarts` counts these; tests report it."""

    def __init__(self):
        self.value = dict.fromkeys(FIELDS, 0)
        self.restarts = 0
        self.errors = []
        self._start()

    def _start(self):
        os.makedirs(os.path.join(PROJECT, "logs"), exist_ok=True)
        tcl = os.path.join(PROJECT, "logs", "ctl_server.tcl").replace("\\", "/")
        open(tcl, "w").write(SERVER)
        self.log = os.path.join(PROJECT, "logs", "ctl_server.log")
        port_file = os.path.join(PROJECT, "logs", "ctl_server.port").replace("\\", "/")
        if os.path.exists(port_file):
            os.remove(port_file)
        self.p = subprocess.Popen([QUARTUS_STP, "-t", tcl, port_file], cwd=PROJECT, stdin=subprocess.DEVNULL, stdout=open(self.log, "w"),
                                  stderr=subprocess.STDOUT)
        self.sock = None
        give_up = time.time() + 60
        while self.sock is None:
            text = open(port_file).read().strip() if os.path.exists(port_file) else ""
            if text.isdigit():
                self.sock = socket.create_connection(("127.0.0.1", int(text)), timeout=20)
                self.io = self.sock.makefile("rw", newline="\n")
            elif self.p.poll() is not None or time.time() > give_up:
                self.p.kill()
                raise CtlError("the JTAG control server did not start: " + open(self.log, errors="replace").read()[-600:])
            else:
                time.sleep(0.2)

    def _ask(self, command):
        try:
            return self._ask_once(command)
        except (CtlError, OSError) as first:
            self.errors.append(str(first)[:200])
            self.restarts += 1
            print(f"    (JTAG control session restarted after: {str(first)[:120]})", flush=True)
            try:
                self.sock.close()
            except OSError:
                pass
            self.p.kill()
            self.p.wait(timeout=30)
            time.sleep(1.0)
            self._start()
            return self._ask_once(command)                  # a second failure is not hidden

    def _ask_once(self, command):
        self.io.write(command + "\n")
        self.io.flush()
        reply = self.io.readline().strip()
        if not reply or reply.startswith("error"):
            raise CtlError(f"JTAG control: {command!r} answered {reply!r} (log {self.log})")
        return reply

    def set(self, **fields):
        for k, v in fields.items():
            assert k in self.value, k
            self.value[k] = v
        v = self.value
        word = ((v["ui"] & 31) | (v["follow"] & 31) << 5 | (v["stim_en"] & 255) << 10 | (v["stim_val"] & 255) << 18
                | (v["reset"] & 1) << 26 | (v["isolate"] & 1) << 27 | (v["join"] & 15) << 28 | (v["join_down"] & 15) << 32)
        if self._ask(f"W {word:09X}") != "ok":
            raise CtlError("JTAG control: a write was not confirmed")

    def probe(self):
        v = int(self._ask("R"), 16)
        return dict(uo_out=v >> 24 & 255, uio_out=v >> 16 & 255, uio_oe=v >> 8 & 255, pad=v & 255)

    def reset_chip(self):
        self.set(reset=1)
        self.set(reset=0)

    def close(self, restore=False):
        """restore=True: put every control back to 0 (the state after programming) before leaving."""
        if self.p.poll() is None:
            try:
                if restore:
                    self.set(**dict.fromkeys(FIELDS, 0))
                self._ask("Q")
                self.sock.close()
                self.p.wait(timeout=30)
            except (OSError, subprocess.TimeoutExpired, CtlError):
                self.p.kill()


class HardwareLink(SerialLink):
    """chip_host.SimLink on the board. Like a fresh simulation it starts with a chip reset and with the chip's pad inputs taken from
    set_inputs() (all 0), not from the pads."""

    def __init__(self, port, like_sim=True, **ignored):
        super().__init__(port)
        self.fpga = True
        self.ctl = HardwareCtl()
        if like_sim:
            self.ctl.set(ui=0, follow=0, stim_en=0xFF, stim_val=0, isolate=1, reset=0, join=0)
            self.ctl.reset_chip()

    def transfer_bits(self, nbits, value):
        t0 = time.time()
        value &= (1 << nbits) - 1
        self.s.write(f"X {nbits} {value:x}\n".encode())
        reply = self.s.readline().decode().split()
        if len(reply) != 2 or reply[0] != "X":
            raise IOError(f"Pico bridge did not answer: {reply!r}")
        miso = int(reply[1], 16) & ((1 << nbits) - 1)
        size = (nbits + 7) // 8
        self._report(t=t0, mosi=value.to_bytes(size, "big").hex(), miso=miso.to_bytes(size, "big").hex())
        return miso

    def set_inputs(self, uio_in=0, ui_in_7_3=0):
        self.ctl.set(stim_val=uio_in & 255, ui=ui_in_7_3 & 31)

    def pins(self):
        p = self.ctl.probe()
        return dict(uo_out=p["uo_out"], uio_out=p["uio_out"], uio_oe=p["uio_oe"], pad=p["pad"], time_ns=time.time_ns())

    def wait(self, cycles):
        time.sleep(cycles / FCLK)

    def reset(self):
        self.ctl.reset_chip()

    def close(self):
        self.ctl.close(restore=True)
        super().close()
