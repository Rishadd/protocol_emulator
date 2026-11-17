# Hardware test plan: from simulation to silicon

Draft 2026-11-12 (to be edited by the project owner). Chip: 8x4 tiles, shared 512x32 memory, logic analyser, clock promise 40 MHz.
Dates (user's targets): RTL freeze **2026-12-13**, chip ready **2026-12-30**, challenge deadline **2027-01-18**, shuttle (March 2027, subject to the foundry).
Everything marked *(proposal)* is a suggestion, not a decision.

## 1. What exists, what does not

| Item | State |
|---|---|
| Host library `host/chip_host.py`, guided tour `chip_host_demo.py` | built, runs against the RTL in simulation |
| Hardware link: Raspberry Pi Pico as a dumb SPI master (`host/pico_bridge.py`) + PC side `host/serial_link.py` | written; **not yet run on a real board** (needs a Pico and `pyserial`) |
| First FPGA checks `host/fpga_bringup.py` (alive, ID, scratch register, counting programs, blink) | passes in simulation (`--sim`); on the DE0-Nano only the UART design has run |
| Quartus projects `quartus/*.qpf` | exist for the earlier designs (UART duplex, RX); **no project for the full shared-memory chip yet** |
| Pico MicroPython library `pe_chip` (TODO F2) | not written |
| Silicon | none until the shuttle returns (March 2027 at the earliest) |

Management link limits to respect on hardware: SCLK phases of at least 8 system clocks, so at 40 MHz the SPI clock must stay at or below **2.5 MHz** (the Pico bridge uses 1 MHz: fine). One 7-byte frame (v1) or 12-byte frame (v2, CRC-16) per access.

## 2. Stages

| Stage | Goal | Platform | Exit criterion |
|---|---|---|---|
| **H0** link | the Pico bridge works with the simulator model | PC + Pico, no chip | frames loop back through a wired MISO to MOSI test |
| **H1** FPGA alive | the full chip (both engines, shared memory, pin manager, logic analyser) runs on the DE0-Nano | DE0-Nano, SRAM macros replaced by FPGA RAM (`sim/ihp_sram` behaviour), PLL for 40 MHz *(proposal)* | `fpga_bringup.py --port` prints OK for all 5 steps; LED blink seen |
| **H2** protocols against real peers | each protocol talks to a real device or analyser | DE0-Nano + peers (section 3) | every line of the table in section 3 meets its pass criterion |
| **H3** two protocols at once | engine 0 and engine 1 run different protocols on different pins while the host streams data | DE0-Nano | both waveforms correct on the analyser, no pin violation flag |
| **H4** clock sweep | find where each protocol stops working (the FPGA does not reproduce the ASIC speed limit; this checks the firmware tables, not the silicon) | DE0-Nano PLL: 10, 20, 25, 33, 40, 50 MHz | table of which protocols work at which clock, compared with `docs/CLOCK_SPEED_EFFECTS.md` |
| **S0** silicon alive | first chips after the shuttle | Tiny Tapeout demo board + Pico | ID `PEM1` (0x50454D31) read, scratch register, blink |
| **S1** silicon protocols | repeat H2/H3 with the real chip | demo board + the same peers | same pass criteria as the FPGA run |
| **S2** silicon speed | sweep the clock upward from 10 MHz to find the real limit | demo board with an adjustable clock | the highest clock at which all protocols pass; compare with the 40 MHz promise and the 49.5 MHz slow-corner estimate |

## 3. Protocol tests on the FPGA (H2); the same list is reused on silicon (S1)

Pass criteria come from the simulation suites, so a hardware result can be compared line by line with `docs/TEST_RESULTS.md`.
Peers marked "board" are on the DE0-Nano itself according to Terasic's board description (verify on your board).

| Protocol | Peer | What to check | Pass criterion |
|---|---|---|---|
| UART TX / RX | USB-serial adapter + terminal | 9600 and 115200 baud, 1 KB both ways | no byte lost or wrong; the baud rate on the analyser within 1 % (at 40 MHz 115200 baud is 347 clocks per bit, 0.06 % error) |
| SPI master (modes 0 to 3) | board ADC (SPI) or a flash / accelerometer | read device ID and a few samples | known ID bytes; SCK frequency as programmed |
| SPI slave | the Pico as master | 256 random bytes | exact echo of the expected bytes |
| I2C master 100 / 400 kHz | board EEPROM, accelerometer | write 16 bytes, read back, repeated start, NACK on a wrong address | data matches; SCL period and rise time on the analyser within UM10204 |
| I2C 1 MHz (fast-mode plus) | a Fm+ capable device or only the analyser | timing only | low >= 500 ns, high >= 260 ns |
| I2C slave | the Pico as master | register write / read | correct data, clock stretching honoured |
| SMBus PEC | the Pico emulating a device | block write with PEC, a flipped PEC bit | accepted / rejected as in simulation |
| Modbus RTU | RS-485 adapter + a Modbus tool (or the PC) | `01 03 00 00 00 0A C5 CD` and a response | tool decodes; 3.5-character silence on the analyser |
| 1-Wire | DS18B20 | search ROM, read temperature, CRC-8 | plausible temperature, CRC valid |
| JTAG | a device with a TAP (another FPGA, a microcontroller) | read IDCODE, scan chain | IDCODE equals the datasheet value |
| SWD | a microcontroller board (e.g. Pico SWD) | read DPIDR | 0x0BC12477 |
| PS/2 | a PS/2 keyboard (device side emulated) | send a scan code, host-to-device command | host driver sees the key |
| CAN 2.0A | transceiver + CAN analyser or a second node | 1 Mbit/s and 500 kbit/s, standard IDs | frame decoded, ACK slot driven; arbitration with a second node (an `EV|2` event when lost); no error frames |
| WS2812 | a LED strip | 8 LEDs, known colours | correct colours; bit widths 400 / 800 ns on the analyser |
| USB low speed (HID keyboard) | a PC through 3.3 V D+/D- with series resistors and a 1.5 kOhm pull-up on D- | enumeration, a key press | the OS lists the device, the key is received; bit time 666.7 ns (**the firmware must program the line-coder period at 40 MHz: done in `usb_prog.py`**) |
| 10BASE-T transmit | RJ45 magnetics module + TD- inverter + laptop NIC | one frame every second, link pulse every 16 ms | NIC reports link, `tcpdump`/Wireshark shows the frame with a good FCS (TX only; no receive) |
| Logic analyser (on-chip) | the chip's own pins | capture 512 words on a trigger, read through SPI | capture equals the analyser's view of the same pins |

Instruments: a logic analyser with at least 100 MS/s and 8 channels (the 40 MHz system clock is 25 ns per clock, protocol edges need margin), an oscilloscope for rise times and the USB / Ethernet lines, a USB-serial adapter, a laptop with an Ethernet port, a Raspberry Pi Pico, the DE0-Nano, breadboard parts for the peers.

## 4. Test harness and records

- Every hardware test is a Python script in `host/` that uses `ChipHost` over `SerialLink` (same code as in simulation, only the link object differs), so a test that passes in simulation can be run unchanged. *(proposal: `host/hw_test_<protocol>.py`, one per row of section 3)*
- Each run writes a short text record under `results/hardware/<date>_<board>/` with: board, clock, commit hash, peer, pass/fail per case, and the analyser screenshot name.
- Failures are first reproduced in simulation (`PROTO_FCLK=...` regression) before the RTL or firmware is touched. RTL changes are frozen after 2026-12-13; firmware (the generators in `host/*_prog.py`) can still change.

## 5. Known limits that will show up on hardware

- The FPGA runs the same RTL but not the ASIC's cells: it checks function and firmware timing, **not** the 40 MHz timing closure (that is covered by the flow's slow-corner result, about 20.2 ns).
- The Tiny Tapeout pads drive 3.3 V; peers at 5 V (Modbus, CAN transceivers, PS/2) need level shifting or 3.3 V parts.
- 10BASE-T needs TD+ and TD- (a 74-series inverter); the pin manager cannot invert a pin. Transmit only.
- USB low speed needs the 1.5 kOhm pull-up on D- and series resistors; without them the host will not see the device.
- CAN has arbitration and remote frames but no error frames and no data-field monitoring; a busy bus with other nodes may expose that.
- The logic analyser is read out over the management link only.

## 6. Proposed order and dates *(proposal)*

| By | Work |
|---|---|
| 2026-11-20 | H0: Pico bridge tested; Quartus project for the full chip (PLL 40 MHz); H1 alive |
| 2026-11-30 | H2 for UART, SPI, I2C (board peers) |
| 2026-12-07 | H2 for 1-Wire, WS2812, Modbus, JTAG/SWD, PS/2; H3 |
| 2026-12-13 | RTL freeze: any bug found must be a firmware fix or documented |
| 2026-12-20 | H2 for CAN, USB, 10BASE-T; H4 clock sweep |
| 2026-12-30 | chip ready: results folder and a one-page hardware summary |
| 2027-01 | documentation, user guide, submission |
| after the shuttle | S0, S1, S2 |
