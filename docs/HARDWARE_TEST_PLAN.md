# Hardware test plan: from simulation to silicon

Draft 2026-11-12 (to be edited by the project owner); status and wiring updated 2026-11-28. Chip: 8x4 tiles, shared 512x32 memory, logic analyser, clock promise 40 MHz.
Dates (user's targets): RTL freeze **2026-12-13**, chip ready **2026-12-30**, challenge deadline **2027-01-18**, shuttle (March 2027, subject to the foundry).
Everything marked *(proposal)* is a suggestion, not a decision.

## 1. What exists, what does not

| Item | State |
|---|---|
| Host library `host/chip_host.py`, guided tour `chip_host_demo.py` | built, runs against the RTL in simulation |
| Hardware link: Raspberry Pi Pico as a dumb SPI master (`host/pico_bridge.py`) + PC side `host/serial_link.py` | **run on hardware 2026-11-28** against an echo design on the DE0-Nano, 1 MHz, no wrong reply (section 1.2) |
| First FPGA checks `host/fpga_bringup.py` (alive, ID, scratch register, counting programs, blink) | **pass on the DE0-Nano, 2026-11-28** (section 1.3); `host/hw_test_chip.py` goes further |
| Quartus projects | **`quartus/chip_pico` = the whole chip for this bench** (section 1.3); `chip_pico_slow` = the same with 1 MHz SignalTap sampling; link tests `io_loop`, `spi_link`, `spi_multi`; older UART demo projects |
| Pico MicroPython host library (a library running on the Pico itself) | not written; the PC drives the chip through the bridge |
| Silicon | none until the shuttle returns (March 2027 at the earliest) |

### 1.1 Bench setup (as wired on 2026-11-28)

DE0-Nano GPIO-1 header (JP2), Raspberry Pi Pico 2 W (MicroPython 1.29, `COM7` on the Windows machine). Pin numbers checked against Terasic's manual
(Terasic's DE0-Nano user manual, Figure 3-8 and Table 3-7; a local copy `docs/de0_nano_manual.pdf` is not in the repository). 3.3 V signals only.

| Pico | Wire | JP2 pin | FPGA pin | Signal |
|---|---|---|---|---|
| GP16 | purple | 24 (GPIO_119) | PIN_L15 | MISO (FPGA to Pico) |
| GP17 | orange | 26 (GPIO_121) | PIN_P16 | CS_N |
| GP18 | red | 28 (GPIO_123) | PIN_N16 | SCLK |
| GP19 | white | 22 (GPIO_117) | PIN_K16 | MOSI |
| GND | brown | 30 | - | ground |

### 1.2 Link tests done on this bench

All of them use their own small FPGA design, **not the chip**. Details and logs: `results/hardware/2026-11-28_de0nano/`.

| Test | Design and script | Result |
|---|---|---|
| Wiring: four square waves, each direction | `quartus/io_loop`, `host/pico_io_loop.py` | pass; SignalTap waveforms |
| One-byte SPI, 1 MHz, KEY1 selects the reply | `quartus/spi_link`, `host/pico_spi_link.py` | pass, 150 transfers; SignalTap checked with KEY1 released |
| Frames of 1 to 32 bytes at 100 kHz, 1 MHz, 2.4 MHz | `quartus/spi_multi`, `host/pico_spi_multi.py` | pass, about 297,000 frames; SignalTap matched at 1 and 2.4 MHz |
| PC to Pico bridge to FPGA, 1 MHz | `quartus/spi_multi`, `host/hw_test_bridge.py` | pass, 49,142 frames; 12-byte round trip about 1.4 ms. A non-hex line stopped the bridge: fixed and retested the same day (it answers `E <reason>`) |

**Rules for the bench.** Load the matching FPGA design before running a Pico script: `pico_io_loop.py` drives GP16, which every SPI design (and the chip)
drives as MISO: **never run it with `chip_pico` loaded**. Since 2026-11-28 the Pico's `main.py` is the bridge; any `mpremote` command stops it, and
`python -m mpremote connect COM7 reset` starts it again. FPGA programming over JTAG is lost at power-off.

### 1.3 The whole chip on the DE0-Nano (H1, 2026-11-28)

`quartus/chip_pico`, top `src/fpga/de0_nano_pico_top.v`: the chip sources unchanged, built with `SHARED_IMEM` and `LA` as submitted; PLL 50 -> 40 MHz;
management SPI on the pins of 1.1; `ui_in[7:3]` tied low (HOLD is enabled after reset and must not float); protocol pads `uio[7:0]` on the FPGA pins
B16 C14 C16 C15 D16 D15 D14 F15 (2x13 header, **positions still to be checked in the manual before wiring a peer**), IRQ on F14. KEY0 resets.
LEDs: 0 IRQ, 1 FPGA heartbeat, 2 chip heartbeat, 3 management error, 4/5 engine 0/1 running, 6/7 engine 0/1 halted or fault.

| Item | Result |
|---|---|
| Fit and timing | 10,803 logic elements (48 %), 24,576 memory bits, 40 MHz met with 5.7 ns setup slack (slow, 85 C) |
| Simulation before the board | `tb/tb_de0_nano_pico_top.v`, `tb/tb_sram2p_fpga.v` (399,995 checks), `fpga_bringup.py --sim`, `la_chip_test.py`, `shmem_test.py`, `shmem_chip_test.py` (`PE_FPGA=1`), `hw_test_chip.py --sim`: pass |
| `fpga_bringup.py --port COM7` | pass (step 5 only starts the blink program) |
| `hw_test_chip.py --port COM7`, three runs | pass; all 512 memory words both ways, memory access beside a running engine, 50 two-engine rounds per run, chip clock 40.03 to 40.06 MHz, logic-analyser level widths exact to the clock |

Needed to get there: `src/fpga/sram2p_fpga.v` rewritten so that Quartus 20.1 puts the instruction memory into block RAM (before, it built it from
registers: 50,371 logic elements on a 22,320 device). The older whole-chip project `pe_chip` (50 MHz, no analyser, GPIO_2 header; it also assigned PIN_F16, which the
fitter reserves, and left HOLD floating) was never usable and was removed on 2026-11-29.

**Open:**
- **Damaged frames, cause unknown.** In the first board runs the management error flag stopped a test while it was loading a program. The chip had counted
  2 CRC errors; in a second case the flag came on without a counted error, together with one reply with a bad CRC (possibly a 12-byte frame whose first bit
  was received as 0 and which the chip therefore took as frame v1; not shown). Not reproduced afterwards in about 136,000 frames.
- **Host library on a real wire.** `ChipHost.check_err()` reports any set error flag as "the chip rejected an access", also when a damaged frame was
  detected and resent successfully by frame v2. So one bad frame can abort `load_image`. Not changed yet. Matters for silicon too.
- Stopping an engine does not empty its RX FIFO: a test must drain it first (`hw_test_chip.py` does).

**Live dashboard:** `python host/link_monitor.py` shows in a browser what is happening in the chip: both engines (state, program counter, disassembled
program), pins, program memory map, events, registers and every frame. It is built from the frames tests send (copies from `serial_link.py` over UDP on
the same computer) and, while no test sends, from its own read-only 7-byte reads of status registers (never a FIFO; does not touch the v2 numbering;
switchable on the page or with `--no-probe`; switch it off while `mpremote` needs the port). Program memory cannot be read that way, so the memory view
shows only what crossed the link. It does not measure the wires; SignalTap does.

### 1.4 How protocol tests are judged (rules of 2026-11-28)

- **Pass or fail comes from SignalTap captures.** Chip status words, register read-back and the on-chip logic analyser are not evidence for a protocol test.
- For large tests (thousands of messages) the PC may check every reply, with SignalTap checking selected examples; such results are labelled "PC-checked".
- A capture during which Quartus reports a JTAG data integrity error (12852) is rejected. Close the SignalTap window of the Quartus GUI during scripted captures.
- Each protocol test also sends one deliberately wrong waveform, which the same check must reject.
- Present phase: **transmit only, nothing connected to the protocol pins.** Later: one engine transmits and another receives on the same FPGA, joined by
  wires between 40-pin header pins (move the pads there first; check that no two outputs can drive against each other; about 330 ohm in series).

| Stage | Content (transmit only) |
|---|---|
| 0 | SignalTap can be trusted (done, below) |
| 1 | UART, Modbus RTU, WS2812, SPI master (4 modes) (done) |
| 2 | JTAG, SWD, I2C master and SMBus (done) |
| 3 | 1-Wire, PS/2 device, CAN |
| 4 | 10BASE-T transmit |
| 5 | two engines transmitting at once (done for four pairs of stage 1 protocols and for virtual-wire pairs) |

Not testable in this phase: SPI slave and I2C slave (need a clock from a peer), all receivers, USB (needs a host). Limits: 16,384 samples at 40 MHz are
410 us (slower signals need a slower sample clock); the TX FIFO holds 4 words and the bridge delivers about one word per 1.4 ms, so a Modbus frame is kept
to 3 data bytes and a WS2812 update to 4 LEDs; the firmware generators must be run with `PROTO_FCLK=40e6`.

**Stage 0, done 2026-11-28** (`python host/hw_stage0.py --port COM7`; capture module `host/stap.py`; SignalTap setup `quartus/chip_pico/make_stp.py`:
`pad[7:0]`, `uio_oe[7:0]`, the 4 management SPI wires, sample clock `clk40`, 16,384 samples; trigger chosen per capture without a new build):
released pins read undriven and high; all 8 pins and all pulse widths, gaps and the loop period exact to the clock; a pulse one clock too long rejected
with the pin named; 10 repeated captures exact; chip replies decoded from the wires equal to the PC's record. No JTAG integrity error with the GUI
closed. Passed twice (the second time with the dashboard running). With SignalTap in the build: 11,737 logic elements (53 %), 40 MHz met (5.9 ns slack).
**Stage 1, done 2026-11-28** (`python host/hw_stage1.py --port COM7`): 19 of 19 cases as expected, in two complete runs of UART, Modbus, WS2812
and SPI (each group first alone, then all together); every case judged from its capture. Engine 0 only; pads `uio[0]` (UART, Modbus, WS2812) and
`uio[2]`, `[3]`, `[5]` (SPI SCLK, MOSI, CS). No pin but the claimed ones was driven.

| Protocol | Right cases | Measured | Wrong case, rejected |
|---|---|---|---|
| UART 8N1 | 115200 (two data sets), 1,000,000 baud | bit = 347 clocks (115,274 baud, +0.06 %) and 40 clocks | bit time 3 % long |
| Modbus RTU | 2 bytes at 115200, 3 bytes at 230400, two 1-byte frames at 460800 | bytes and CRC-16 against `crc_model.py`; pause inside a frame 0.35 us; between frames 4.42 characters | CRC bytes swapped |
| WS2812 | 4 pixels; 2 pixels, latch, 1 pixel | high 16 / 32 clocks (400 / 800 ns), low 34 / 18, latch 60.8 us; datasheet windows (`ws2812_test.decode`) | high time of a 0 too long |
| SPI master | modes 0 to 3 (8 bit), mode 0 16 bit LSB first, mode 3 32 bit, mode 0 at h=0 | data by `spi_test.decode`; 3.08 MHz (6 / 7 clock phases), 8.00 MHz at h=0 | mode 1 program judged as mode 0 |

Not covered by Stage 1: baud rates too slow for the 410 us window (9600), more than 4 queued words (longer messages, more than 4 LEDs), what SPI receives
on MISO, engine 1, electrical levels.

**Finding (Modbus):** `modbus_tx` keeps 4 character times of silence at every baud rate. The Modbus serial line specification recommends fixed times above
19200 baud (t1.5 = 750 us, t3.5 = 1.75 ms); at 460800 baud the firmware's gap is 96 us. A strict receiver may not separate such frames. Not changed.

**Stage 2, done 2026-11-28** (`host/hw_stage2.py`; JTAG, SWD, I2C master, SMBus PEC on **both engines**, the Stage 1 cases again on
both engines, and four pairs sent by both engines at once). Final full run: `RESULT hw_stage2: PASS   (136 of 136 checks as expected; 96 judged on SignalTap, 40 PC-checked)`. Engine 1 uses pads = logical XOR 4 (pin remap + input selection).
Cases "with partner" use a **virtual wire inside the FPGA** between pad k and k+4: the other engine answers (I2C slave of `i2c_prog.py`; a small SWD
target written in `hw_stage2.py`). JTAG TDO is looped from TDI through input selection (its returned words are PC-checked). I2C passed the UM10204
timing limits at 100 kHz, 400 kHz and 1 MHz as sampled (open-drain rise through the FPGA's weak pull-up: not a bus measurement). Fixed during bring-up
(test faults, not chip faults): the SWD check compared the line level during turnaround clocks (nobody samples it; the just-released line rises through the
pull-up) and did not require the host to release the line (now it does); the SWD target counted the pulled-up clock line as the first clock.

**Slow and long transmissions** (`host/hw_slow.py`, second image `quartus/chip_pico_slow`: SignalTap samples at 1 MHz, 16 ms): `RESULT hw_slow: PASS   (16 of 16 as expected)`. UART 9600 and
19200, Modbus 19200, and UART, SPI, I2C messages longer than the 4-word FIFO fed while the engine sends (about 3.5 ms per extra word with one reply
collected per word, so 6 words), 128-bit JTAG scan, and a wrong case (9600 judged as 19200) rejected on both engines. 1 us resolution: data checked, not clock-exact timing; SPI frame gaps are below 1 us.

**SignalTap spot checks of chip features** (`host/hw_spot.py`): `RESULT hw_spot: PASS   (10 of 10 as expected)`. HOLD releases driven pads 2 clocks after the HOLD input rises; uo_out[1] (IRQ)
rises 2 clocks after the instruction before HALT; a pad mirrored to uo_out[5] is equal in every sample; open drain drives only zeros; a released pad rises
through the weak pull-up in 4 clocks (100 ns, FPGA property); **the on-chip logic analyser and SignalTap saw the same changes at identical clock distances**
(both engines); the error flag and error count were read from the SPI wires.

Gaps listed under Stage 1 closed by these runs: 9600 baud, messages longer than the FIFO, engine 1. Still open: SPI MISO data on SignalTap (PC-checked in 1.5), electrical levels.

First build attempt tied the sample clock to ground without an error ("; missing " in the map report): `clk40` and `uio_oe` now carry `(* keep *)`.

Management link limits to respect on hardware: SCLK phases of at least 8 system clocks, so at 40 MHz the SPI clock must stay at or below **2.5 MHz** (the Pico bridge uses 1 MHz: fine). One 7-byte frame (v1) or 12-byte frame (v2, CRC-16) per access.

### 1.5 Every chip feature on the board (PC-checked, `host/hw_features.py`)

`264 checks passed, 0 failed` (final full run, all 14 sections in one pass): protected link and exactly-once on the shared memory; STATUS bits, every error-flag source,
error counters; engine control, windows, faults; FIFOs; CRC unit against the published catalogue; 300 random programs on both engines against
`isa_model.py`, plus WAITR, all branch conditions both ways; timestamp; pin manager, open drain, remap, uo_out, input selection; MISC and all interrupts;
HOLD, INPUTS, debug views; reset; logic analyser; line coder (one engine to the other); receivers and slaves with the partner inside the FPGA (UART,
SPI 4 modes both roles, I2C slave, Modbus, CAN). The FPGA wrapper has test controls over JTAG (ISSP, `host/hw_link.py`): chip reset, ui_in[7:3],
pad stimulus, isolate mode, virtual wires; the Pico bridge sends partial-byte frames (`X <bits> <hex>`).

Existing simulation suites on the board (`host/hw_run_suite.py`): `shmem_chip_test` PASS; `mgmt_v2_test` 228/236, the same 8 failures as in simulation of
the shared-memory chip (the suite loads programs the old per-engine way; behaviours covered by section 1 of `hw_features.py`); `la_chip_test` stops at
checks that need inputs changed an exact number of clocks apart (JTAG stimulus takes milliseconds); covered by `hw_features.py` section 12 and the spot check.

**Not tested:** USB low speed as a device (no host on this bench; only the line coder was tested), PS/2 and 1-Wire transmit (Stage 3), 10BASE-T (Stage 4),
CAN transmit timing on SignalTap (Stage 3; CAN data was PC-checked with a partner), TRIG_IN as an analyser trigger. Note: in the RTL the MISC trigger
enable is connected to nothing (`tt_um_protocol_emulator.v`, in `_unused`); ui_in[4] reaches the analyser as channel 9. One JTAG control session stopped
answering once during a long run (cause unknown); `hw_link.py` now restarts it and counts restarts (0 in the final run).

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

Pass criteria come from the simulation suites (`host/*_test.py`). This section is the plan for tests with **real external peers**; none has been done yet (sections 1.4 and 1.5 used no external device).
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

- Every hardware test is a Python script in `host/` that uses `ChipHost` over `SerialLink` (same code as in simulation, only the link object differs), so a test that passes in simulation can be run unchanged. (The tests built on 2026-11-28 are the `host/hw_*.py` scripts of sections 1.3 to 1.5.)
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

Status 2026-11-28: **H0 done** (the planned loop-back through a jumper was replaced by the echo designs of section 1.2). **H1 done** the same day except for the open points of section 1.3 (the LED blink on an external pad has not been looked at; the pad is verified through the INPUTS register and the logic analyser). Next: H2. H1 was proposed for 2026-11-20.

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
