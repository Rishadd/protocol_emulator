#!/usr/bin/env python3
"""PC side of the Pico bridge (host/pico_bridge.py): a link object for ChipHost on real hardware.

    from chip_host import ChipHost
    from serial_link import SerialLink
    chip = ChipHost(SerialLink("/dev/ttyACM0"), trace=True)     # pyserial: pip install pyserial
    print(chip.status())

Live view: every transfer is also sent as a UDP message to this computer (127.0.0.1:47811), where host/link_monitor.py shows it.
Nothing leaves the machine, nothing happens if no viewer runs, and PE_TAP=0 switches it off.
"""
import json
import os
import socket
import time

import serial

TAP_ADDR = ("127.0.0.1", int(os.environ.get("PE_TAP_PORT", "47811")))


class SerialLink:
    def __init__(self, port, timeout=2.0):
        give_up = time.time() + 3.0               # link_monitor.py may hold the port for a moment while it reads the chip's status
        while True:
            try:
                self.s = serial.Serial(port, 115200, timeout=timeout)
                break
            except serial.SerialException:
                if time.time() > give_up:
                    raise
                time.sleep(0.05)
        self.s.reset_input_buffer()
        self.tap = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if os.environ.get("PE_TAP") != "0" else None

    def _report(self, **event):
        if self.tap is not None:
            try:
                self.tap.sendto(json.dumps(event).encode(), TAP_ADDR)
            except OSError:                       # the viewer must never disturb a test
                pass

    def transfer(self, mosi):
        """One full-duplex SPI frame (any length): the bytes sent, the bytes read back."""
        t0 = time.time()
        self.s.write(b"F " + mosi.hex().encode() + b"\n")
        reply = self.s.readline().decode().split()
        if len(reply) != 2 or reply[0] != "F":
            self._report(t=t0, mosi=bytes(mosi).hex(), error=f"Pico bridge did not answer: {reply!r}")
            raise IOError(f"Pico bridge did not answer: {reply!r}")
        miso = bytes.fromhex(reply[1])
        self._report(t=t0, mosi=bytes(mosi).hex(), miso=reply[1], ms=round(1000 * (time.time() - t0), 2))
        return miso

    def close(self):
        self.s.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
