# 3. Firmware: how it works, what is left, and a quick user guide

> **Old branches:** all branches named in this document except `main` were deleted on 2026-11-29. Their names are kept here as history.

> Updated 29 November 2026. Everything below is on `main`.

## What "firmware" means here

Firmware is a list of 32-bit numbers. Each number is one instruction for an engine. Nobody types the numbers by hand: programs are
written in Python with the assembler `host/asm.py`. Each protocol has a **generator**, `host/<protocol>_prog.py`, that takes
settings (baud rate, SPI mode, clock frequency ...) and produces the words.

## The life of a program

![Load sequence](../docs/images/fig_load_sequence.svg)

*Figure 1. How the host loads and starts a program.*

1. **Generate** the words in Python.
2. **Link** the program at an address (its *origin*) in the 512-word memory. `host/shmem_host.py` checks that two programs do not
   overlap before anything is sent.
3. **Hold** the engine (CTRL = 0). Only a held engine can be loaded.
4. **Write** the words to `0x0400 + 4*w`, then **read them back** and compare.
5. Write **START** = the origin, then **RUN** = 1.
6. The program's first instruction, **`REGION`**, locks its window. The host reads the window back to check it.
7. The host and the program swap data through **TX_DATA** and **RX_DATA**. The program ends with `HALT`, or the host stops it.

![Engine states](../docs/images/fig_engine_states.svg)

*Figure 2. An engine is held, running, halted or in fault. RUN = 0 always brings it back to held.*

## The two memory builds

| Build | Where a program goes | Used by |
|---|---|---|
| **The chip** (`SHARED_IMEM`) | one shared 512-word memory, physical address `0x0400 + 4*w`; each program starts with `REGION` | the submission, the FPGA board, the shared-memory tests |
| Private memories (older) | each engine's own 256 words, at `0x1000/0x2000 + 0x400 + 4*i` | some simulation tests |

The protocol generators build programs that start at word 0. The assembler (`words_at`) or the test harness moves a program
to its address and fixes its jump targets. (An older experiment with two memory levels lives on the branch `two-tier`.)

## A real program, line by line: the UART transmitter

This is the verified 12-instruction transmitter from [../instructions.md](../instructions.md). On the shared-memory chip a
`REGION` instruction goes in front of it.

| Instruction | What it does in plain words |
|---|---|
| `CFG 0` | use pin 0 for output, send the lowest bit first |
| `DIRO 0` | start driving pin 0 |
| `SETH 0` | line high: the "idle" state of a UART |
| **loop:** `PULL` | wait until the host has put a byte in the TX FIFO, then take it |
| `SETL 8` | loop counter = 8 (eight data bits) |
| `SETLO 0` | line low: the start bit |
| `WAIT D` | hold for the rest of the bit time |
| **bit:** `OUT1 D` | put the next bit on the pin and hold it |
| `DJNZ bit` | count down; repeat until 8 bits are sent |
| `SETH 0` / `WAIT D` | line high for one bit time: the stop bit |
| `JMP loop` | go and wait for the next byte |

**Timing maths:** one bit lasts `D + 2` ticks. At 40 MHz and 115,200 baud: 40,000,000 / 115,200 ≈ 347 ticks, so `D = 345`.
The real rate is 115,274 baud, an error of only +0.06 % (the value measured on the FPGA board). For another clock, the generator simply recomputes `D`.

## The toolbox firmware uses

| Group | Instructions |
|---|---|
| Flow | `NOP`, `WAIT`, `JMP`, `HALT`, `SETL`/`DJNZ` (loops), `JPH`/`JPL` (jump on a pin), `JPO`, `JCC` (jump on a flag), `WAITR`, `REGION` |
| Bits and queues | `PULL`, `PUSH`, `PUSHI` (send a code to the host), `OUT1`, `IN1`, `CFG` |
| Pins | `SETH`, `SETLO`, `DIRO` (drive), `DIRI` (let go), `WAITH`/`WAITL` (wait for a level) |
| Registers and units | `LDI`, `ALU` (13 functions), `RGET`, `RPUT`, `CRC` (checksums), `LINE` (USB bit coding), `TSTAMP` (clock counter) |

I2C and 1-Wire never push a line high: they pull it low with `DIRO` + `SETLO` and let go with `DIRI`. Events for the host (such
as "NACK received") go out with `PUSHI`. Markers for the logic analyser are raised with `RPUT TRIG`.

## The protocol library

All of these pass their tests in simulation against an independently written "other side". On 28 November the whole chip ran on a
DE0-Nano FPGA board: UART, SPI, I2C, SMBus, Modbus, JTAG, SWD and WS2812 transmissions were judged from captures of the pins, and
receive sides and CAN data were checked by the PC with the partner inside the FPGA. 1-Wire, PS/2, 10BASE-T and USB have not run on
the board yet. No outside device has been connected. The table in [../instructions.md](../instructions.md) gives the details.

| Protocol | Size (words) | | Protocol | Size (words) |
|---|---|---|---|---|
| UART transmit / receive | 12 / 15 | | JTAG controller | 87 |
| SPI master / slave (4 modes) | 17–18 / 16–18 | | CAN 2.0A transmit / receive | 153 / 190 |
| I2C master / slave | 76 / 108 | | USB low-speed device | 249 |
| SMBus with PEC | 118 | | WS2812 LED strip | 25 |
| Modbus RTU (transmit) | 42 | | PS/2 device | 89 |
| 1-Wire master | 79 | | SWD host | 161 |

## What is left to do

**On the board:** 1-Wire, PS/2, CAN timing and 10BASE-T transmit tests; USB as a device on a real USB host; transmit and receive over
real wires; real outside devices. **Firmware:** protocol sniffers (listen-only decoders that trigger the analyser); a standalone USB
device with its descriptors on the chip (today the host supplies them); Ethernet receive (research); CAN error frames.
**Around the firmware:** engine debug (halt, single step, breakpoint, register read-back); a host library that runs on the Pico itself
(today the Pico only forwards SPI frames); the user guide. The full list is [../docs/TODO.md](../docs/TODO.md).
Dates: design freeze 13 Dec 2026, final layouts 14–27 Dec, deadline 18 Jan 2027.

## Quick user guide

**You need** a computer with Python 3.12+, Icarus Verilog 12+ and GTKWave; for hardware today, a DE0-Nano FPGA board, a
Raspberry Pi Pico and jumper wires. The real chip comes after manufacturing.

### Step 1: try everything without hardware

```bash
git checkout main
bash run_tests.sh                                      # 22 small tests of the chip's blocks
python3 host/fpga_bringup.py --sim                     # first-contact checks on a simulated chip
python3 host/la_capture.py --sim --demo --out capture.vcd
gtkwave capture.vcd                                    # look at the recorded waveform
```

The bring-up script should end with `RESULT fpga_bringup: PASS`.

### Step 2: wire the Pico to the board

This is the wiring of the bench that was tested (DE0-Nano GPIO-1 header, called JP2; use 3.3 V signals only):

| Pico pin | Wire | JP2 pin | FPGA pin | Chip signal |
|---|---|---|---|---|
| GP18 (SPI clock) | red | 28 | PIN_N16 | SCLK |
| GP19 (SPI out) | white | 22 | PIN_K16 | MOSI |
| GP17 (chip select) | orange | 26 | PIN_P16 | CS_N |
| GP16 (SPI in) | purple | 24 | PIN_L15 | MISO |
| GND | brown | 30 | – | ground |

Compile `quartus/chip_pico/chip_pico.qpf` in Quartus and program the board. Save `host/pico_bridge.py` on the Pico as `main.py`, then run
`pip install pyserial` on the computer.

### Step 3: first contact

```bash
python3 host/fpga_bringup.py --port COM7      # Linux: usually /dev/ttyACM0
python3 host/link_monitor.py                  # live view of the chip: open http://127.0.0.1:8765
```

It checks the "alive" bit, the ID `PEM1`, the scratch register, a counting program on both engines, and starts a blinking program on pad `uio[0]`
(its FPGA pin is listed in [../docs/HARDWARE_TEST_PLAN.md](../docs/HARDWARE_TEST_PLAN.md) section 1.3).

### Step 4: your first program

Run this from the `host/` folder. Engine 0 counts to 3 and sends the answer to the host.

```python
import asm as A, shmem_host as S
from serial_link import SerialLink

a = A.Asm()
a.REGION()                       # first instruction: claim my window
a.LDI(0, 0)                      # R0 = 0
a.label("l")
a.ALU("ADD", 0, imm=1)           # R0 = R0 + 1
a.ALU("CMP", 0, imm=3)           # compare R0 with 3
a.JCC("NZ", "l")                 # not equal yet: go back
a.RPUT("RXF", 0)                 # send R0 to the host
a.HALT()

with SerialLink("COM7") as link:
    chip = S.ShmemHost(link)
    chip.start(0, S.Image.from_asm("count", a, origin=0))
    chip.wait_halt(0)
    print(chip.pop_rx(0))        # prints 3
```

To use a pin, give it to the engine first, for example `chip.claim_pad(0, 0)` (pad 0 to engine 0). Each protocol's `*_test.py`
file shows how the host feeds and reads that protocol.

### If something goes wrong

| What you see | Likely cause |
|---|---|
| STATUS reads `0x00` | chip held in reset, no clock, or MISO not connected |
| error bit (STATUS bit 6) set | wrong frame length, bad address, or a write to a running engine; read ERRCNT at `0x0010` |
| engine shows "fault" | it fetched outside its window or hit an illegal instruction; check the origin and `REGION` |
| nothing on the pin | the pad was not claimed, or HOLD (`ui_in[3]`) is high |
| garbled replies | SPI clock too fast; at 40 MHz keep it at or below 2.5 MHz (the bridge uses 1 MHz) |

The full draft guide (17 chapters, 47 figures) is [../docs/USER_GUIDE.md](../docs/USER_GUIDE.md).
