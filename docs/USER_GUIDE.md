# Protocol Emulator Chip: User Manual

*A programmable chip that speaks serial protocols by running programs.*

Design: `tt_um_protocol_emulator`, IHP SG13 CMOS5L process, Tiny Tapeout 8x4-tile die. System clock 40 MHz.

---

## About this manual

This manual explains the Protocol Emulator chip from the first idea to the last register bit. It is written for people who want to **use** the chip (connect it, load programs, run protocols), **judge** it (check what it can do and how it is built), or **extend** it (write firmware for a new protocol). You do not need to have seen the design before. You do need a little general electronics knowledge: what a clock, a pin and a serial bus are.

The manual is organised in six parts, which can be read in order or used as a reference:

| Part | Chapters | What it gives you |
|---|---|---|
| I. Understanding the chip | 1, 2 | The idea, the architecture, every block and pin |
| II. Using the chip | 3, 4, 5, 6 | Connecting it, talking to it, claiming pins, loading and running programs |
| III. Programming | 7, 8 | The instruction set in full, and how to write and test a program |
| IV. Protocols | 9, 10 | A recipe for every protocol the chip speaks, and how to run two at once |
| V. Instruments | 11 | The built-in logic analyser and the debugging aids |
| VI. Reference | 12, 13, 14 | Clock and timing, troubleshooting, what has been verified |

The appendices collect the register map, the opcode table, the pin tables, the error codes, a glossary and a one-page quick reference.

### Conventions

- **Numbers.** `0x` marks hexadecimal (`0x1F`), `0b` binary. Bit ranges are written `[hi:lo]`: `[7:0]` is the eight lowest bits of a word. Bit 0 is the least significant bit.
- **Clocks.** Time inside the chip is measured in *system clocks*. At the specified 40 MHz one clock is 25 ns. Almost every number in this manual is given in clocks first and nanoseconds second, because the clock count is what you program.
- **Words.** A *word* is 32 bits. Instructions, FIFO entries and registers are words.
- **Code.** Python examples use the host library in the `host/` directory of the repository. Assembly is written in the Python assembler of the same directory. File names are given in `monospace`.
- **Pins.** `uio[3]` is bidirectional pad 3, `ui_in[5]` input pad 5, `uo_out[2]` output pad 2. A *logical pin* (`L0` to `L7`) is the pin number a program uses; the chip maps it to a physical pad (section 5.2).

### How to read the status of a statement

This manual describes the chip as designed. Every behaviour stated here is checked by simulation of the design (and, for the final netlist, by gate-level simulation) against independent models written from the protocol standards. Where a feature has additional evidence or a known limit, the text says so. Chapter 14 summarises what has been verified and how to repeat it yourself.

---

# Part I. Understanding the chip

## 1. What the chip is

This chapter explains the problem the chip solves, the idea behind it, what it can do, and what it deliberately does not do. It needs no prior knowledge of the chip, only of what a serial protocol is; the chapter explains that too.

### 1.1 The problem

Computers and devices talk to each other over *serial protocols*: UART (the classic serial port), SPI and I2C (how chips talk to sensors and memories), CAN (cars), USB, JTAG and SWD (debugging), and dozens more. Each protocol fixes how a signal on one or a few wires changes over time: which wire goes high or low, for how long, in what order.

A normal chip implements each protocol as a fixed circuit, a *peripheral*. A microcontroller therefore contains a UART block, an SPI block, an I2C block, and so on. If you need a protocol that is not on the chip, you cannot add it.

There is a second way, called *bit-banging*: a processor toggles a pin by software, waiting a precise time between changes. It can produce any protocol, but a general-purpose processor is bad at precise timing: interrupts, caches and other work make the delay between two instructions unpredictable.

### 1.2 The idea

The Protocol Emulator is a chip built for bit-banging done properly. It contains no fixed UART, SPI or I2C block. Instead it contains **two small processors, called engines**, whose instruction set is designed for exactly one job: reading pins, writing pins, and waiting an exact number of clock cycles.

Three properties make this work:

1. **Every instruction takes a known number of clocks.** An ordinary instruction takes exactly one clock. An instruction that waits takes exactly `d + 1` clocks, where you choose `d`. Nothing else can delay an engine: no interrupts, no caches, no shared bus arbitration. The time between two pin changes is therefore the sum of the instruction times between them, and you can compute it in advance.
2. **Programs are loaded, not built.** A UART is a short program, an I2C master is another. Changing protocol means loading a different program over a normal SPI connection. A protocol invented after the chip was made needs only new firmware.
3. **Dedicated helpers take over what firmware cannot do fast enough.** A CRC unit computes any checksum of 1 to 32 bits. A line coder handles the bit-level rules of USB (differential signalling, bit stuffing). An ALU and eight registers do arithmetic. A logic analyser records what the pins do. These are generic units, not protocols: they are used by firmware, and several protocols share them.

In short: a protocol is a *program*, the program runs with *cycle-exact timing*, and the chip supplies the *machinery* that makes common protocol tasks fit in that program.

![System context: a host controller drives the chip over a four-wire SPI link plus clock and reset; the chip speaks to the devices you connect, and captures can be viewed in a waveform viewer.](images/fig_system_context.svg)

### 1.3 What the chip does for you

The chip supports the following protocols. All are implemented as firmware on the engines; none is built into the hardware.

| Protocol | Roles | Notes |
|---|---|---|
| UART | transmit, receive, full duplex | any baud rate that fits the clock |
| SPI | master and slave, all four modes | 1 to 32 bits per frame, either bit order |
| I2C | master and slave | 100 kHz, 400 kHz, 1 MHz; clock stretching |
| SMBus | master with packet error checking | |
| Modbus RTU | master framing, receiver | CRC-16 and 3.5-character silences |
| 1-Wire | master | reset, presence, read and write slots, CRC-8 |
| JTAG | controller | scans of 1 to 65535 bits |
| SWD | host (debug probe side) | line reset, transactions with parity |
| CAN 2.0A | transmitter and receiver | 11-bit identifiers, bit stuffing, CRC-15, ACK |
| USB low speed | device (packet shuttle) | enumerates as a keyboard against a host |
| WS2812 | LED strip driver | |
| PS/2 | keyboard or mouse (device side) | |
| 10BASE-T Ethernet | transmit | needs the 40 MHz clock; single-ended output, see 9.14 |

Chapter 9 gives a recipe for each. Because the engines are general, the same chip can also generate protocols that are not in this list, and can speak two different protocols at once, one per engine (chapter 10).

### 1.4 Key figures

| Item | Value |
|---|---|
| Process, packaging | IHP SG13 CMOS5L through Tiny Tapeout, 8x4-tile die |
| System clock | 40 MHz specified (25 ns). Lower clocks work unchanged. |
| Engines | 2, each executing one instruction per clock |
| Instruction word | 32 bits: 5-bit opcode, 27-bit operand; 31 instructions |
| Instruction memory | 512 words (2 KiB), shared by both engines, two read ports |
| Registers per engine | R0 to R7 (32 bit), flags Z, N, C, shifters OSR and ISR (32 bit), loop counter (16 bit) |
| Longest single wait | 2^27 clocks (3.4 seconds at 40 MHz) |
| Data FIFOs | per engine one TX FIFO (host to engine) and one RX FIFO (engine to host), 4 words each |
| Protocol pins | 8 bidirectional pads (`uio[7:0]`), 5 further input pads, 7 output pads, assignable to either engine |
| Host link | SPI mode 0 on three input pads and one output pad; 7-byte frames, or 12-byte frames with CRC-16 and sequence numbers |
| Logic analyser | 16 channels, ring buffer of 256 words, change or sample recording, five trigger types |
| Logic levels | 3.3 V |

### 1.5 What the chip is not

The chip is a timing machine, not a general computer. It has no operating system, no interrupts, no data memory (program memory only, plus eight registers per engine), and no multiplier or divider. It does not run protocol stacks: for USB the chip handles the line signalling and packet framing, while the decisions about what the device *is* (descriptors, requests) are made by the host program that feeds it (9.11). For Ethernet it transmits frames but does not receive them. Where such a limit applies to a protocol, the recipe in chapter 9 states it.

---

## 2. The architecture in detail

This chapter describes every block, from the outside in. Read it once to build a picture; the later chapters use these terms.

![Block diagram of the chip: management link, shared instruction memory, two engines with their helper units, pin manager and logic analyser.](images/fig_block_diagram.svg)

### 2.1 The chip as seen from its pins

The chip is a Tiny Tapeout design, so its interface is the standard Tiny Tapeout pin set: eight dedicated inputs `ui_in[7:0]`, eight dedicated outputs `uo_out[7:0]`, eight bidirectional pads `uio[7:0]`, a clock `clk`, an active-low reset `rst_n` and an enable `ena`. This design uses them as follows:

| Pad | Direction | Function |
|---|---|---|
| `clk` | in | system clock, 40 MHz |
| `rst_n` | in | reset, active low |
| `ui_in[0]` | in | management SCLK |
| `ui_in[1]` | in | management MOSI |
| `ui_in[2]` | in | management CS_N (active low) |
| `uo_out[0]` | out | management MISO (low while CS_N is high) |
| `ui_in[3]` | in | HOLD: while high (and enabled) both engines are stopped and every pin they drive is released |
| `ui_in[4]` | in | reserved trigger input; at present an ordinary input (logic-analyser channel 9, usable by an engine) |
| `ui_in[7:5]` | in | DBG_SEL: selects which debug view appears on the debug pads |
| `uo_out[1]` | out | IRQ: interrupt output |
| `uo_out[7:2]` | out | debug view (6 bits); selectable with DBG_SEL |
| `uio[7:0]` | in/out | the eight protocol pads, normally `P0` to `P7` |

The four management pins are the only pins the host needs. The other pins have the *default functions* listed, which is useful for bring-up (the debug view lets you see that the chip is alive even if the SPI link does not answer, 5.7), and **every one of them except the four management pins can be taken over by an engine** through the pin manager (chapter 5). `uio[7:0]` are protocol pads from the start; `ui_in[7:3]` can serve as protocol inputs, and `uo_out[7:1]` as protocol outputs.

![The chip's pin groups.](images/fig_pin_groups.svg)

### 2.2 Clock and reset

All logic runs from the single clock `clk`; there are no other clocks, so there are no clock-domain crossings inside the chip. Every external input (including the management link and HOLD) is passed through a two-flip-flop synchroniser before use. One consequence, important for timing: **an input pin is seen by the engines two clocks after it changed.** A program that reacts to an input therefore has a fixed, known delay of two clocks plus the instruction time.

`rst_n` low resets everything: both engines are held, no pin is owned or driven, FIFOs are empty. After reset the chip answers on the management link (STATUS byte 0x80, chapter 4) and waits for the host.

### 2.3 The management link

The management link is how a host (a Raspberry Pi Pico, a PC with an SPI adapter, a microcontroller) controls the chip. It is an SPI slave in mode 0 (clock idles low, data sampled on the rising edge, most significant bit first). Through it the host:

- reads identity and status registers,
- writes programs into the instruction memory,
- starts and stops each engine,
- pushes data into and pops data from each engine's FIFOs,
- configures the pins (who owns which pad, remapping, open-drain),
- controls the logic analyser and reads its buffer.

The link carries one register access per *frame*. Two frame formats exist: a simple 7-byte format (v1) for bring-up, and a protected 12-byte format (v2) with a CRC-16 and sequence numbers that makes the link robust against noise on cables. Chapter 4 explains both. The chip samples the link with the system clock, so the SPI clock must be slow: each SCLK phase must last at least 8 system clocks, which at 40 MHz limits SCLK to 2.5 MHz.

Everything the host can do goes through this one link, and the engines never see it. A protocol program cannot disturb the management link, and a host mistake cannot stop an engine that is not addressed.

### 2.4 The two engines

An engine is a small processor. Each of the two engines contains:

- a **program counter** (9 bits, addressing the shared memory),
- a **control unit** that fetches and executes one instruction per clock,
- **eight registers** `R0` to `R7`, each 32 bits, and three **flags** (Z zero, N negative, C carry),
- an **ALU** (arithmetic and logic unit) with 13 operations,
- an **output shift register OSR** and an **input shift register ISR**, 32 bits each, used to send or receive bits in order,
- a **loop counter** (16 bits) for `DJNZ` loops,
- a **delay counter** (27 bits) that implements `WAIT`,
- a **CRC unit**, programmable to any CRC of width 1 to 32,
- a **line coder** for USB-style signalling,
- a **TX FIFO** and an **RX FIFO**, four 32-bit words each,
- eight **logical pins** `L0` to `L7`: the pins the engine's program reads and writes.

The two engines are identical and independent. Each runs its own program at its own pace. They share only the instruction memory and the pins (through the pin manager). A typical use is one engine per protocol: engine 0 speaks SPI while engine 1 speaks UART.

#### How an engine runs

An engine is in one of four states.

![Engine states: held, running, halted, fault.](images/fig_engine_states.svg)

- **Held.** The engine's `RUN` bit is 0. It executes nothing, drives no pin, and its registers are cleared. This is the state after reset, and the only state in which the host may load a program into it or change its pins.
- **Running.** `RUN` is 1: the engine fetches an instruction every clock and executes it.
- **Halted.** The program executed `HALT`. The engine stops quietly; the host can see that it halted.
- **Fault.** The engine met something illegal (a reserved opcode, a fetch outside its memory window, a bad `REGION`) and stopped with the fault flag set. Only the host can clear a fault, by holding the engine (`RUN = 0`).

The host moves an engine between states by writing `CTRL`, and the HOLD pin forces both engines to the held state.

### 2.5 The shared instruction memory

Both engines fetch their instructions from **one memory of 512 words of 32 bits**. It is a static RAM macro with two read ports: engine 0 reads through one port and engine 1 through the other, so both fetch every clock without waiting for each other. The host loads programs into it through the management link, one word per frame, while the engines being loaded are held.

Because the memory is shared, the host decides where each program lives: the **origin** is the memory word where a program's first instruction sits. A common layout is engine 0 at word 0 and engine 1 at word 256, but any non-overlapping placement works, and a longer program can use more than half the memory when the other engine's program is short or absent.

Each engine has a **window**: a range `[base, limit)` of memory words it is allowed to fetch from. The first instruction of every program, `REGION`, sets the window (until then the window is the whole memory), and from then on the chip checks every fetch against it. A fetch outside the window is not executed: it becomes a fault. After `REGION` has been executed the window is locked until the engine is held again. These rules stop a runaway jump in one program from executing the other program's code, and stop a program from widening its own window (6.2).

![The shared memory: two programs, each with its window and start address.](images/fig_memory_windows.svg)

### 2.6 The pin manager

The engines do not drive the pads directly. Between the engines and the pads sits the **pin manager**. It answers two questions for every pad: *who may drive it?* and *which engine pin does it carry?*

- Each output pad has an **owner**: none, engine 0 or engine 1. Only the owner's output reaches the pad. The other engine, and an engine that is held, cannot disturb it.
- Each output pad has a **remap** value that chooses which of the owner's eight logical pins appears on the pad. With remap 0, pad `uio[p]` carries logical pin `Lp`.
- Each logical *input* of each engine picks which physical input pad it reads (the **input select**).
- A pad can be **open-drain**: it then only pulls the line low or releases it, never drives it high. I2C, 1-Wire and CAN need this.

Pins can be reassigned only while their current owner is held, so a running protocol can never have its pins changed under it. The pin manager also raises a **violation flag** if a running engine tries to drive a logical pin that no pad of its own carries (a wiring mistake). Chapter 5 describes all of this and the debug views.

### 2.7 FIFOs: moving data between host and engines

Each engine has two small queues, the **FIFOs** (first in, first out). The **TX FIFO** carries data from the host to the engine; the **RX FIFO** carries data from the engine to the host. Each holds four 32-bit words.

The engine accesses its FIFOs with instructions: `PULL` takes the next word from the TX FIFO into the output shift register, `PUSH` puts the input shift register into the RX FIFO. If the TX FIFO is empty, `PULL` *waits* (the engine stalls, harmlessly, until the host supplies data); if the RX FIFO is full, `PUSH` waits. So the engine, which has strict timing, can never lose data to a slow host: it simply stops until the host catches up, at a point of the program where stopping is safe. The host sees the FIFO state in the STATUS byte of every management frame and moves data accordingly (4.4).

### 2.8 The helper units

**ALU and registers.** Programs often need small calculations: count bytes, compare a value, build a header. The ALU provides move, add, subtract, and, or, xor, shifts, compare, test, not, parity and bit-reversal on the eight registers, and sets the flags Z, N, C. Conditional jumps (`JCC`) use the flags. Arithmetic never costs more than one clock.

**CRC unit.** Most protocols protect data with a CRC checksum. The CRC unit can be programmed to any CRC from 1 to 32 bits wide (polynomial, initial value, final XOR, bit order). It processes a whole byte in one clock, so a program can compute a CRC while the bus runs. It has been checked against the published check values of the standard CRC catalogue.

**Line coder.** USB low speed needs 1.5 Mbit/s signalling with bit stuffing and NRZI encoding, too fast and fussy for a firmware loop. The line coder is a small transmitter and receiver that does exactly this: NRZI encoding and decoding, bit stuffing and unstuffing with a programmable run length, a differential output pair with SE0 end-of-packet, and an edge-tracking receiver. It is generic: its parameters are registers, not USB constants.

**Timestamp counter.** A free-running 32-bit counter of system clocks, readable by firmware with the `TSTAMP` instruction. It lets a program measure time (for example, the gap between two input edges).

**Logic analyser.** A built-in 16-channel recorder with a trigger, described in chapter 11.

### 2.9 What happens in one clock

To make the timing rules concrete, follow an engine through this fragment, which sends one bit and waits:

```
SETH  0        ; make logical pin 0 high         (1 clock)
WAIT  7        ; hold for 7 + 1 = 8 clocks        (8 clocks)
SETLO 0        ; make logical pin 0 low          (1 clock)
```

Clock 1: `SETH 0` executes; the pin goes high at the end of this clock. Clocks 2 to 9: `WAIT 7` holds the program counter for eight clocks; the pin stays high. Clock 10: `SETLO 0` executes; the pin goes low. The pin was therefore high for exactly 9 clocks (the clock in which `SETH` executed plus the eight of the wait). At 40 MHz that is 225 ns. Because there are no other delays in the chip, this is not an estimate but a guarantee, and it is the foundation of everything that follows.

![Instruction timing: one-clock instructions and timed instructions.](images/fig_instruction_timing.svg)

### In brief

- The chip is two timing-exact processors plus helper units; protocols are programs loaded over SPI.
- Both engines share a 512-word instruction memory; windows keep their programs apart.
- The pin manager decides which engine drives which pad, and keeps a running protocol's pins stable.
- FIFOs of four words per direction connect the host to each engine; a full or empty FIFO makes the engine wait, never lose data.
- The host controls everything through one SPI link; the engines never see it.


---

# Part II. Using the chip

## 3. Getting started: setting up and first steps

This chapter takes you from nothing to a program that runs on the chip. It starts with the tools and files you need, in the order you need them, and ends with the usual working sequence for a new protocol. Every step names the file or command involved, so you can follow it literally. Chapters 4 to 6 then explain the same actions in full detail.

### 3.1 The sequence in one page

If you want the overview first, this is the whole path. Each step is explained in the section named.

| Step | What you do | Section |
|---|---|---|
| 1 | Get the repository and learn its layout | 3.3 |
| 2 | Install Python, Icarus Verilog and GTKWave | 3.4 |
| 3 | Check the tools by running one test and the guided tour | 3.5 |
| 4 | Set the clock for the tools (`PROTO_FCLK`) | 3.6 |
| 5 | Wire the host (Pico or other SPI master) to the chip | 3.7, 3.8 |
| 6 | Install the host software and the Pico bridge | 3.9 |
| 7 | First contact: STATUS, ID, scratch register | 3.10 |
| 8 | First program: count, then blink | 3.11 |
| 9 | Try a protocol recipe from chapter 9, first in simulation | 3.12 |
| 10 | The working sequence for your own protocol | 3.13 |

You can do steps 1 to 4 and 9 to 10 without any hardware: the simulation of the chip behaves like the chip (3.12).

### 3.2 What you need

**Hardware (for the real chip).**

- The chip on a board that supplies 3.3 V, a 40 MHz clock on `clk` and a reset on `rst_n`. A Tiny Tapeout demo board does this. (Without the chip, use the simulation, or an FPGA board loaded with the design.)
- A **host**: a device that speaks SPI mode 0 and runs the host library. The simplest is a **Raspberry Pi Pico** acting as an SPI bridge, controlled over USB by a PC. Any other SPI master works (3.9).
- Jumper wires, and for the protocols you try a target device (a USB-serial adapter for UART, an I2C EEPROM, and so on) and an oscilloscope or logic analyser to look at the pins. The chip's own logic analyser (chapter 11) covers much of that.
- **All signal levels are 3.3 V.** Never connect a 5 V signal directly to the chip (chapter 13).

**Software (on the PC).**

- Python 3 (the project is tested with 3.12), with the package `pyserial` for the Pico bridge.
- Icarus Verilog (tested with version 13) to simulate the chip, and GTKWave to view waveforms. The simulation is optional for using the real chip but is the best way to learn and to test programs before they meet hardware.
- Optional, for people who want to repeat the verification or the chip's layout: the formal tools (SymbiYosys, Yices, Boolector) and the physical-design flow (LibreLane with the IHP PDK). Chapter 14 describes them. You do **not** need these to use the chip.

### 3.3 Getting the files

All files are in one public repository. Get it with git:

```
git clone https://github.com/Rishadd/protocol_emulator.git
cd protocol_emulator
```

(Or download it as a zip file from the same page.) Every command in this manual is run **from the repository root**, the folder that contains `info.yaml` and the directories below. The chip with the logic analyser at 40 MHz is the branch `submit/8x4-la-40mhz`; the RTL sources are the same on `main`, only the build configuration differs, and for simulation the choice is made by a flag (3.12).

The directories you will meet:

| Path | Contents | You use it to |
|---|---|---|
| `src/` | the chip's Verilog (RTL) | read how a block works; it is what gets built |
| `tb/` | Verilog testbenches | simulate blocks and the whole chip |
| `host/` | the host library (`chip_host.py`, `shmem_host.py`, `asm.py`, `la_host.py`), firmware generators (`*_prog.py`), test and demo scripts | **everything in this manual that is Python** |
| `docs/` | documents, figures | read |
| `formal/` | formal proofs (SymbiYosys) | repeat the proofs |
| `test/` | cocotb tests run on the gate-level netlist | repeat the gate-level test |
| `sim/` | behavioural models of the SRAM macros | used automatically by the simulator |
| `macro/` | the SRAM macro files used by the layout | not needed to use the chip |
| `librelane/`, `librelane_plugin_project/` | the physical-design flow scripts | repeat the layout |
| `results/` | regression results and logs | read |
| `info.yaml` | the Tiny Tapeout description of the chip | read |

The scripts you will run most often, with their purpose, are collected in Appendix E.

### 3.4 Installing the tools

**Windows.**

1. Install **Python 3** from python.org (tick "Add Python to PATH"). In a new terminal check `python --version`.
2. Install the Python package for the Pico bridge: `pip install pyserial`.
3. Install **Icarus Verilog** (its Windows installer is available from the Icarus Verilog site); the usual location is `C:\iverilog`. The installer includes **GTKWave**. Make sure `C:\iverilog\bin` is on `PATH`. If GTKWave refuses to start from `C:\iverilog\bin`, run it from `C:\iverilog\gtkwave\bin` instead (put that folder earlier on `PATH`).
4. Open a **new** terminal (PowerShell) so that the `PATH` change takes effect, and check `iverilog -V` and `vvp -V`.

**Linux (Ubuntu or similar).**

```
sudo apt-get update
sudo apt-get install -y git python3 python3-venv python3-pip iverilog gtkwave
pip install --user pyserial
```

The distribution's `iverilog` may be older than version 13 (the project is tested with 13); if a testbench does not compile, install a newer version.

**Check the tools** (any system):

```
python --version          # Python 3.x
iverilog -V               # Icarus Verilog version 12 or 13
vvp -V
gtkwave --version         # optional
```

### 3.5 Checking the environment

Two quick runs prove that the tools and the repository work together.

**1. One block testbench.** From the repository root:

```
iverilog -g2012 -I tb -o build/pc.vvp tb/tb_pc_reg.v src/pc_reg.v      # compile the testbench with the block under test
vvp -n build/pc.vvp                                                    # run it
```

(Create the folder `build` first if it does not exist.) The last lines contain `RESULT tb_pc_reg: PASS`. All block testbenches at once: `./run_tests.ps1` (Windows PowerShell) or `bash run_tests.sh` (Linux); each prints one `RESULT` line per testbench.

**2. The guided tour of the host link.** This runs the whole chip in simulation and prints every management frame with its bytes and a plain-language decoding:

```
python host/chip_host_demo.py
```

It ends with a line such as `DONE: 574 SPI frames (7 bytes each way per frame), all checks passed`. Read the output once: it shows exactly what your own scripts will do on the real link (identification, loading, running, FIFO traffic, pins). Use `--quiet` for only the results.

If `iverilog` or `vvp` is not found, the tool is not on `PATH` (3.4). On Windows, the scripts also look in `C:\iverilog\bin` automatically.

### 3.6 Setting the clock for the tools

The simulation and the firmware generators assume a system clock of **50 MHz** unless told otherwise. The chip is specified for **40 MHz**, so for everything that involves time (every protocol recipe in chapter 9), set the environment variable `PROTO_FCLK` (in hertz) **before** running a script:

```
# PowerShell (Windows)
$env:PROTO_FCLK = "40e6"
# bash (Linux, macOS, Git Bash)
export PROTO_FCLK=40e6
```

The variable lasts for the terminal session. With it set, the testbenches use a 25 ns clock and the firmware generators produce the delay values for 40 MHz. Scripts that run the **whole chip** with the shared memory also read two switches: `PROTO_CHIP=1` (simulate the full chip, host through the management link, instead of a bare engine) and `PROTO_SHARED=1` (the shared 512-word memory). The examples in this manual say when they are needed.

### 3.7 Wiring the host

Only four wires carry the management link, plus one ground wire. The bench described here is the one used on 28 November 2026: a Raspberry Pi Pico 2 W running the Pico bridge (`host/pico_bridge.py`) on one side, and the DE0-Nano FPGA board carrying the whole chip on the other.

![Raspberry Pi Pico wired to the DE0-Nano: four management wires and ground.](images/fig_pico_wiring.svg)

**The four wires and the ground, in full:**

| Pico pin (physical, GPIO) | Wire colour (bench) | DE0-Nano GPIO-1 header JP2, pin (GPIO name) | FPGA pin | Chip pad | Purpose |
|---|---|---|---|---|---|
| 24 (GP18, SPI0 SCK) | red | 28 (GPIO_123) | PIN_N16 | `ui_in[0]` | management SCLK, Pico to chip |
| 25 (GP19, SPI0 TX) | white | 22 (GPIO_117) | PIN_K16 | `ui_in[1]` | management MOSI, Pico to chip |
| 21 (GP16, SPI0 RX) | purple | 24 (GPIO_119) | PIN_L15 | `uo_out[0]` | management MISO, chip to Pico |
| 22 (GP17, chip select) | orange | 26 (GPIO_121) | PIN_P16 | `ui_in[2]` | management CS_N, Pico to chip |
| 23 (GND) | brown | 30 (GND) | - | - | common ground |

Notes on the bench:

- **Header.** JP2 is the GPIO-1 header of the DE0-Nano (one of its two 40-pin expansion headers). Pin numbers are counted from the pin-1 corner shown in the board manual (Terasic DE0-Nano user manual, Figure 3-8 and Table 3-7). Odd pins are on one row, even pins on the other. JP2 pins 12 and 30 are ground. Pin 11 is 5 V and pin 29 is 3.3 V; **neither is used**, so the two boards share only the ground wire and the signal wires. The Pico is powered from its USB cable and the DE0-Nano from its own supply.
- **Levels.** Every signal is 3.3 V logic on both boards, so no level shifter is needed. Never connect 5 V to these pins.
- **Pull-ups.** The FPGA design enables weak internal pull-ups on `mgmt_cs_n` (the CS_N pin) and on the protocol pads. The management wires need no external resistors on this bench.
- **Clock and reset do not come from the Pico.** The chip's 40 MHz clock is made inside the FPGA from its 50 MHz oscillator (through a PLL), and reset is the KEY0 push-button. The Pico does not drive `clk`, `rst_n`, HOLD or IRQ.
- **Only the management link is wired.** The protocol pads of the chip (`uio[7:0]`) are on the 2x13 header, not on JP2, and were not connected to any external device for the tests of 28 November. Their FPGA pins are in the design (`quartus/chip_pico/chip_pico.qsf`); check them against the manual before wiring a device.
- **SPI speed.** The Pico bridge runs at 1 MHz. At 40 MHz each SCLK phase is then 500 ns (20 chip clocks), well above the 8-clock minimum.
- **Keep the wires short** (a few centimetres, or twisted with a ground wire for longer runs), and keep them away from the protocol pins.
- **HOLD.** The chip's HOLD pin (`ui_in[3]`) must be low or unconnected so the engines may run. On this bench it is driven by the FPGA's internal test controls, not by a wire from the Pico.

### 3.8 Using another SPI master

`ChipHost` needs only a *link object* with one method, `transfer(bytes) -> bytes`, that sends the bytes with `CS_N` low for the whole call and returns the bytes received at the same time. Any SPI master in mode 0 (clock idle low, sample on the rising edge, most significant bit first) will do. For example, on a Linux board with an SPI device:

```python
import spidev
class HwLink:
    def __init__(self, bus=0, dev=0, hz=1_000_000):
        self.s = spidev.SpiDev(); self.s.open(bus, dev)
        self.s.mode = 0; self.s.max_speed_hz = hz
    def transfer(self, mosi):
        return bytes(self.s.xfer2(list(mosi)))
```

Use `HwLink()` in place of `SerialLink(...)` in the examples below. Keep the SPI clock at or below 2.5 MHz and `CS_N` low for exactly the whole frame (7 or 12 bytes).

### 3.9 Installing the host software and the Pico bridge

This section has two parts: the Python host library that runs on your PC, and the small bridge program that runs on the Pico. If you use another SPI master (3.8) or only the simulation (3.12), you need only part A.

**Part A. The host library (on the PC)**

The host library needs no installation: it is the directory `host/` of the repository. Run scripts from the repository root, or add the directory to the Python path in your own scripts:

```python
import sys
sys.path.insert(0, "host")
```

The modules you will use are:

| Module | Purpose |
|---|---|
| `chip_host.py` | `ChipHost`: every management-link operation (frames, registers, FIFOs, pins); `SimLink`: the simulated chip |
| `shmem_host.py` | `ShmemHost`, `Image`, `plan`: loading programs into the shared memory, windows, starting |
| `serial_link.py` | `SerialLink`: the link object for the Pico bridge |
| `asm.py` | the assembler: programs written as Python code |
| `la_host.py` | the logic analyser (chapter 11) |

**Part B. The Pico bridge**

The bridge is a dumb SPI master. For each line of text `F <hex bytes>` it receives from the PC it clocks the bytes out with `CS_N` low and answers with the bytes it read. All protocol knowledge stays in the PC's Python code. Set it up in four steps.

*Step 1. Install MicroPython on the Pico.* Hold the BOOTSEL button while plugging the Pico into the PC. A drive appears; copy the MicroPython `.uf2` file for the Pico (from the Raspberry Pi website) onto it. The Pico restarts by itself.

*Step 2. Copy the bridge program to the Pico as `main.py`.* Use Thonny (open `host/pico_bridge.py` and save it to the Pico as `main.py`), or use `mpremote` from the repository root:

```
pip install mpremote
mpremote cp host/pico_bridge.py :main.py
```

Unplug the Pico and plug it in again. It now waits for commands on its USB serial port.

*Step 3. Find the serial port.* On Windows open Device Manager and look under "Ports (COM & LPT)" for the Pico, for example `COM5`. On Linux it is usually `/dev/ttyACM0` (list the candidates with `ls /dev/ttyACM*`).

*Step 4. Check the bridge and the chip.* With the chip powered and wired as in 3.7, run the bring-up script with your port:

```
python host/fpga_bringup.py --port COM5
```

The script runs the first checks of the chip in order (alive, identity, scratch register, two counting programs, a blinking pin) and prints `OK` or `FAIL` for each. It is the quickest proof that the whole chain, PC, Pico, wires and chip, works. The same script runs against the simulated chip with `--sim` and no hardware.

### 3.10 First contact

First contact means three small checks, each proving more than the one before: the chip answers, it is the right chip, and you can write to it. Do them in this order, every time you wire up a new setup. The code uses the Pico bridge; to try it on the simulated chip instead, replace the first three lines as shown in 3.12.

**Connect.**

```python
import sys
sys.path.insert(0, "host")
from shmem_host import ShmemHost
from serial_link import SerialLink

link = SerialLink("COM5")              # use "/dev/ttyACM0" on Linux
chip = ShmemHost(link, trace=True)     # trace=True prints every frame sent and received
```

**Check 1: the chip answers (STATUS).** Every management frame returns a STATUS byte first, so any access is also a health check.

```python
print(chip.status())
```

Expected output:

```
STATUS(0x80 alive=1 err=0 run=(0, 0) tx_full=(0, 0) rx_avail=(0, 0))
```

A healthy chip after reset returns `0x80`: bit 7 (*alive*) is always 1 and everything else is 0. If instead you get `0x00`, the chip is in reset, MISO is stuck low or `CS_N` does not reach the chip; the library reports this as an error immediately. If you get `0xFF`, MISO is stuck high or floating.

**Check 2: it is the right chip (ID, VERSION, CAPABILITY).**

```python
print(hex(chip.read(0x0000)))          # ID
print(hex(chip.read(0x0004)))          # VERSION
print(hex(chip.read(0x0008)))          # CAPABILITY
```

Expected output:

```
0x50454d31
0x201
0x40020002
```

`0x50454D31` is the ASCII text `PEM1`. Reading it proves a real read through the whole path: your frame was understood, the address decoded, the data returned. VERSION `0x00000201` means frame versions up to 2 and instruction-set revision 1. CAPABILITY `0x40020002` means 2 engines, `0x0200` = 512 instruction words and a FIFO depth of 4.

**Check 3: you can write to it (scratch register).** Address `0x000C` is a 32-bit register with no function except to be written and read back. Use two patterns that are the complement of each other, so that every bit of the data path is tested at both levels:

```python
for pattern in (0xA5A5A5A5, 0x5A5A5A5A):
    chip.write(0x000C, pattern)
    print(hex(chip.read(0x000C)))
```

Expected output:

```
0xa5a5a5a5
0x5a5a5a5a
```

**If a check fails**, chapter 13 (section 13.2) lists the symptoms and their causes. The most common ones are a wrong SPI mode, a missing ground wire and an SPI clock that is too fast for the chip's own clock (above 2.5 MHz at 40 MHz).

### 3.11 First program: count, then blink

A program is built with the assembler, wrapped as an *image* (a program together with the memory address it will live at), and started. The first program makes engine 0 count to three, report the result, and halt. This exercises the whole path: load, run, FIFO, halt.

```python
import asm as A
from shmem_host import Image, plan

def count_prog(n):
    a = A.Asm()
    a.REGION()                     # first instruction of every program: sets the memory window
    a.LDI(0, 0)                    # R0 = 0
    a.label("loop")
    a.ALU("ADD", 0, imm=1)         # R0 = R0 + 1
    a.ALU("CMP", 0, imm=n)         # compare R0 with n (sets the flags)
    a.JCC("NZ", "loop")            # repeat until R0 == n
    a.RPUT("RXF", 0)               # push R0 to the RX FIFO, for the host
    a.HALT()
    return a

img = Image.from_asm("count3", count_prog(3), origin=0)
plan([img])                        # checks the layout before touching the chip
chip.start(0, img)                 # hold engine 0, load, set START, release
state = chip.wait_halt(0)          # poll until halted
print(state)                       # {'run': 1, 'halted': 1, 'fault': 0, 'pc': 6}
print(chip.pop_rx(0))              # prints 3
```

What happens, step by step:

- `REGION` should be the first instruction of every program. It tells the chip which part of the shared memory this engine is allowed to execute from (here: exactly the image's own words) and the chip then checks every instruction fetch against this window. Until a program executes `REGION`, the window is the whole memory.
- `Image.from_asm(..., origin=0)` links the program so that its first word sits at memory word 0. Jump targets inside the program are made absolute for that origin.
- `plan` checks, in Python and before any word is written, that images fit the memory and do not overlap.
- `chip.start(0, img)` performs the whole loading procedure (6.1): hold the engine, write the words, read them back and compare, write the START register, set RUN, and finally read the engine's window back and compare it with the expected one.
- `wait_halt` polls the engine's `CTRL` register until it reports halted (or faulted).
- `pop_rx(0)` reads one word from engine 0's RX FIFO: the 3 that the program pushed.

The second program blinks a pin. A pin must first be given to the engine (the pin manager, chapter 5):

```python
def blink_prog(half_clocks):
    a = A.Asm()
    a.REGION()
    a.DIRO(0)                      # drive logical pin 0
    a.label("l")
    a.SETH(0)                      # high
    a.WAIT(half_clocks)            # for half_clocks + 1 clocks
    a.SETLO(0)                     # low
    a.WAIT(half_clocks)
    a.JMP("l")
    return a

chip.stop(0)
chip.claim_pad(0, 0)               # pad uio[0] now belongs to engine 0
chip.start(0, Image.from_asm("blink", blink_prog(4_999_999), origin=0))
```

Each level lasts `half_clocks + 2` clocks (the `WAIT` plus the one-clock `SETH`/`SETLO`), so with `4_999_999` the period is about 0.25 s at 40 MHz and an LED on `uio[0]` blinks at 4 Hz. Put a logic analyser or scope on `uio[0]` and reduce `half_clocks` to see fast square waves: with `half_clocks = 3` the pin toggles every 5 clocks (125 ns). To stop the engine and release the pin: `chip.stop(0)`.

### 3.12 Working in simulation instead of hardware

Every example in this manual runs on the simulated chip as well. The design's Verilog is simulated by Icarus Verilog, and `SimLink` provides the same link interface as the real hardware, so the code above runs unchanged except for the link:

```python
import sys; sys.path.insert(0, "host")
from chip_host import SimLink
from shmem_host import ShmemHost

with SimLink(shared=True, la=True) as link:   # shared memory; la=True adds the logic analyser
    chip = ShmemHost(link)
    ...                                       # the same code as in 3.10 and 3.11
```

`SimLink` compiles the testbench on first use (a few seconds) and then runs it. Set the clock first (3.6). It also offers what only a simulation can do: `set_inputs(...)` to drive input pads, `pins()` to read what the chip drives, `wait(clocks)` to advance time. The simulation is much slower than real time, so a program that waits seconds (the 4 Hz blinker) needs a shorter `half_clocks` to be seen in simulation: use `blink_prog(100)` and `link.wait(...)`.

For protocols, the repository's test scripts run the firmware against peer models and print the result; running one is the best first look at a recipe of chapter 9:

```
python host/spi_test.py                    # SPI master and slave
python host/i2c_test.py                    # I2C master (100 / 400 / 1000 kHz)
python host/usb_test.py rtl                # USB enumeration on the chip's RTL
python host/eth_test.py                    # 10BASE-T transmit
```

Each ends with a line `RESULT <name>: PASS (...)`.

### 3.13 The working sequence for a new protocol

Once the chip answers, the same ten steps take you from an idea to a running protocol, whether it is one of the recipes in chapter 9 or your own. They fall into four phases. The first phase needs no hardware, which is why it comes first: timing mistakes are cheap to fix in simulation and expensive on a bench.

| Phase | Steps | Where you work |
|---|---|---|
| A. Prepare | 1 to 3 | on the PC, in simulation |
| B. Connect | 4 and 5 | on the bench |
| C. Run | 6 to 9 | on the bench, from Python |
| D. Finish | 10 | on the bench |

Each step below says what to do, the command or code, and what you should see. The running example is the UART transmitter of section 8.2, sending text to a terminal program.

**Phase A. Prepare (simulation only)**

*Step 1. Write the pin plan* (section 5.8). Decide which logical pin is which signal, which pad carries it, and which pads are open-drain. For the example: UART transmit is logical pin `L0`, on pad `uio[0]`, push-pull.

*Step 2. Get the firmware.* For a protocol of chapter 9, run its generator to look at the program, with the clock set (3.6):

```
python host/spi_prog.py
python host/i2c_prog.py --khz 400
```

For your own protocol, write the program with the assembler (chapter 8), starting from the closest recipe. For the example, the program is `uart_tx(345)` of section 8.2: 115200 baud at 40 MHz means 347 clocks per bit, so `d = 345`.

*Step 3. Run it in simulation and read the waveform* (section 8.3). Either run the protocol's own test script (`python host/spi_test.py`, whose last line reads `RESULT ... PASS`), or run your program with `proto_lib.run` and decode the pad. For the example:

```python
import os, sys
os.environ["PROTO_FCLK"] = "40e6"; os.environ["PROTO_CHIP"] = "1"; os.environ["PROTO_SHARED"] = "1"
sys.path.insert(0, "host")
import proto_lib as pl

words = uart_tx(345).words_at(0)
log = pl.run("my_uart", progs={0: words}, htx={0: [0x48, 0x69]}, dur_ns=400_000)
print(pl.uart_decode(pl.timeline(log["P"], 0), 347 * 25))    # the two bytes decoded from the pad
```

You should see two entries of the form `(time_ns, byte, stop_ok, edges_ok)`:

```
[(22796, 72, True, True), (109621, 105, True, True)]
```

The bytes are printed in decimal: 72 is `0x48` ("H") and 105 is `0x69` ("i"). `stop_ok` means the stop bit was high, and `edges_ok` means every edge of the frame lies on the bit grid. If a byte is wrong or either flag is `False`, the timing or the framing is wrong: fix the program now.

**Phase B. Connect**

*Step 4. Connect the hardware.* Connect the host to the chip (3.7), then the target device. For the example, connect a USB-serial adapter's receive pin to `uio[0]` and its ground to the chip's ground, and open a terminal program at 115200 baud, 8 data bits, no parity, 1 stop bit. Add pull-up resistors for every open-drain line and level shifters wherever a signal is not 3.3 V.

*Step 5. Check the link* (section 3.10): STATUS `0x80`, the ID, and the scratch register. Do not go further until all three are right.

**Phase C. Run**

*Step 6. Claim the pads.* One `claim_pad` call per output pad (with `od=True` for open-drain), and `select_input` for any input that is not on the default pad (chapter 5). For the example:

```python
chip.claim_pad(0, 0)            # uio[0] belongs to engine 0 and carries its logical pin 0
```

*Step 7. Load and start.* Build the image, check the layout with `plan`, and start the engine:

```python
img = Image.from_asm("uart_tx", uart_tx(345), origin=0)
plan([img])
chip.start(0, img)
```

`chip.start` loads the words, reads them back, writes `START`, releases the engine and checks its window. It raises an error if anything differs, which is your first sign that something is wrong.

*Step 8. Watch the pins.* Look at the pad with an external logic analyser, or with the chip's own (chapter 11):

```
python host/la_capture.py --port COM5 --trig rise --chan 0 --post-words 40 --out capture.vcd --gtkwave
```

You should see the waveform you planned in step 3. Measure the bit width in clocks; for the example it is 347 clocks (13.9 µs).

*Step 9. Exchange data.* Send and receive through the FIFOs (`send_words`, `recv_words`, `pop_rx`). For the example:

```python
chip.send_words(0, [ord(c) for c in "Hello\r\n"])
```

The terminal shows `Hello`. If something is odd, check `STATUS`, `CTRL`, `VIOL` and `IRQ` (section 13.4).

**Phase D. Finish**

*Step 10. Stop cleanly.* `chip.stop(0)` stops the engine and releases all its pins at once. You can then load another image, or change the pin plan, because pins change only while their owner is held.

If a step fails, chapter 13 says where to look. To repeat the verification of the design itself (not needed to use the chip), see chapter 14 and Appendix E.

### In brief

- Get the repository, install Python, Icarus Verilog and GTKWave, set `PROTO_FCLK=40e6`, and run one test and the guided tour to check the environment.
- Four wires (`SCLK`, `MOSI`, `MISO`, `CS_N`) plus ground connect the host; keep SCLK at or below 2.5 MHz.
- A healthy chip answers STATUS `0x80`, ID `0x50454D31`, and echoes the scratch register; `fpga_bringup.py` checks all of that and more.
- A program is an *image* at an *origin*; `chip.start` loads, verifies and runs it; the first instruction of every program is `REGION`; a pin must be claimed for an engine before it can drive it.
- Always try a protocol in simulation first; the sequence for a new protocol is in 3.13.

---

## 4. The management link

The management link is the only way a host talks to the chip. This chapter defines it completely: the two frame formats, the STATUS byte, flow control for data, the error rules, and the register map. `ChipHost` implements everything here; read this chapter when you build your own host or need to understand a trace.

### 4.1 Frames

The link is an SPI slave: mode 0, most significant bit first, full duplex (the host's bytes go in on `MOSI` while the chip's bytes come out on `MISO`). One *frame* is one register access. A frame starts when `CS_N` falls and ends when it rises. The chip acts on a frame only at the rising edge of `CS_N`, and only if the frame was complete and, in the protected format, correct. A frame that is aborted, too short or too long therefore changes nothing: a glitch, or a host that crashes in the middle of a frame, cannot half-write a register.

Two formats exist, distinguished by bit 7 of the first byte:

![The two management frame formats.](images/fig_frame_formats.svg)

| | v1 (simple) | v2 (protected) |
|---|---|---|
| Length | 7 bytes | 12 bytes |
| First byte | `0x01` WRITE or `0x02` READ | `0x80` NOP, `0x81` WRITE, `0x82` READ |
| Fields | big endian | little endian |
| Integrity | none | CRC-16 on both directions |
| Sequence numbers | none | yes, commands accepted in order, exactly once |
| Result of a READ | in the same frame | in the next frame (pipelined) |
| Use | bring-up, short clean wires, simple tools | cables, noisy environments, streaming data |

Both formats work on the same chip at the same time; you can mix them. Use v1 while you bring up a board (it is easy to type by hand), and v2 for everything else.

### 4.2 Frame format v1

```
 byte        0     1   2          3   4   5   6
 MOSI        op    address        write data
                   (high, low)    (high byte first)
 MISO        STATUS  0x00 0x00    read data (high byte first)
```

`op` is `0x01` for WRITE (the data goes to the address, MISO bytes 3 to 6 are zero) or `0x02` for READ (MISO bytes 3 to 6 carry the register's value; the data bytes on MOSI are ignored). Any other `op`, or a frame that is not exactly 7 bytes, changes nothing and raises the sticky error flag (4.6).

Example: the first read after reset, `READ` of the engine-0 control register `0x1000`:

```
MOSI 02 10 00 00 00 00 00      op = READ, address = 0x1000
MISO 80 00 00 00 00 00 00      STATUS = 0x80 (alive), data = 0
```

### 4.3 The STATUS byte

The first byte the chip returns in *every* frame is STATUS. It is sampled when `CS_N` falls, so it describes the chip *before* this frame has any effect. Every frame therefore also polls the chip for free.

![The STATUS byte.](images/fig_status_byte.svg)

| Bit | Name | Meaning |
|---|---|---|
| 7 | alive | always 1 |
| 6 | err | sticky: an earlier access was rejected; cleared by reset or by writing 1 to IRQ bit 6 |
| 5, 4 | RUN e1, e0 | engine 1 / engine 0 is running (not held) |
| 3, 2 | tx_full e1, e0 | that engine's TX FIFO is full |
| 1, 0 | rx data e1, e0 | that engine's RX FIFO holds at least one word |

### 4.4 Moving data: flow control

The FIFOs have four words and no handshake wires: the STATUS byte is the handshake.

- **Push a word to an engine** by writing it to the engine's `TX_DATA` register. In v1 the word is queued only if STATUS (in the same frame) showed `tx_full = 0`; otherwise it is silently dropped and the host must send it again. In v2 the chip decides at the moment it executes the command and reports result code `BUSY` if the FIFO was full.
- **Pop a word from an engine** by reading its `RX_DATA` register. In v1 the word is returned and removed only if STATUS showed *rx data* = 1; otherwise the read returns 0 and removes nothing. In v2 an empty FIFO gives result code `BUSY`.

The decision is made against the status at the start of the frame, so there is no race with the engine filling or draining a FIFO during a frame. A word is never lost or duplicated; the worst case is one wasted frame. `ChipHost` hides this in `push_tx`, `send_words`, `pop_rx` and `recv_words`.

### 4.5 Frame format v2: protection and exactly-once delivery

The protected format exists for hosts that talk to the chip across cables and connectors, where a bit can flip. It adds three guarantees: a damaged frame never executes, a lost frame can never be overtaken by a later one, and a retried frame never executes twice.

![Byte layout of a v2 frame: the request from the host and the reply from the chip, one box per field.](images/fig_frame_v2_bytes.svg)

A v2 frame is always exactly 12 bytes in each direction. The host's bytes (what the chip receives on `MOSI`) are the **request**; the chip's bytes (on `MISO`, at the same moment) are the **reply**. Multi-byte fields are *little endian* (the low byte comes first), except the CRC, which is sent high byte first.

The tables give the meaning of each field in the figure.

**The request (host to chip):**

| Byte | Field | Meaning |
|---|---|---|
| 0 | `op` | `0x80` NOP, `0x81` WRITE, `0x82` READ |
| 1 | `seq` | sequence number of this command (4.5, "Exactly once, in order") |
| 2 to 3 | `address` | register address, low byte first |
| 4 to 7 | `payload` | the value to write (ignored for READ and NOP), low byte first |
| 8 to 9 | reserved | must be zero, otherwise the frame is refused |
| 10 to 11 | `CRC-16` | over bytes 0 to 9, high byte first |

**The reply (chip to host):**

| Byte | Field | Meaning |
|---|---|---|
| 0 | `STATUS` | the STATUS byte of 4.3 |
| 1 | last accepted `seq` | the sequence number of the last command the chip accepted |
| 2 | result `seq` | the sequence number of the command this result belongs to |
| 3 | result code | 0 OK, 1 BUSY, 2 bad address, 3 bad value, 4 not allowed, 6 bad op |
| 4 to 5 | result address | the register address the result belongs to, low byte first |
| 6 to 9 | result data | the value read (or 0), low byte first |
| 10 to 11 | `CRC-16` | over bytes 0 to 9, high byte first |

**A worked example.** Reading the ID register takes two frames, because the result of a command arrives in the *next* frame (explained below). These are the real bytes from the chip, in hexadecimal.

Frame 1, the READ of the ID register (address `0x0000`), command number 1:

```
MOSI  82 01 00 00 00 00 00 00 00 00 30 A4
      |  |  |---| |-----------| |---| |---|
      |  |  addr  payload       rsvd  CRC-16 = 0x30A4
      |  seq = 1
      op = 0x82 (READ)

MISO  80 00 00 00 00 00 00 00 00 00 05 0D
      |  |  |  |  |---| |-----------| |---|
      |  |  |  |  addr  result data   CRC-16 = 0x050D
      |  |  |  result code 0
      |  |  result seq 0 (no result yet)
      |  last accepted seq 0 (before this frame)
      STATUS 0x80 (alive)
```

The reply to frame 1 carries nothing yet: the chip has only just received the command. Frame 2, a NOP (sequence number 2) that fetches the result:

```
MOSI  80 02 00 00 00 00 00 00 00 00 C3 6A      op = 0x80 (NOP), seq = 2

MISO  80 01 01 00 00 00 31 4D 45 50 04 90
      |  |  |  |  |---| |-----------| |---|
      |  |  |  |  addr  result data   CRC-16 = 0x0490
      |  |  |  result code 0 (OK)
      |  |  result seq 1: this is the answer to command 1
      |  last accepted seq 1
      STATUS 0x80
```

The result data bytes `31 4D 45 50` are the value `0x50454D31` ("PEM1") written low byte first. The library builds and checks all of this for you (`read2`, `write2`); the example is for people writing their own host.


The CRC is CRC-16/CCITT-FALSE: polynomial `0x1021`, initial value `0xFFFF`, no bit reflection, no final XOR. The chip also protects what it sends, so the host can detect a corrupted reply.

**Pipelined results.** The result of a command arrives in the *next* frame. To read a register, send the READ; then send any frame (a NOP will do) and the value comes back. The chip never answers a request that has not yet been checked, so a response can never depend on a corrupted request. A stream of FIFO transfers costs one frame per word: each frame issues the next command and returns the previous result (`pipeline2`).

**Result codes** (MISO byte 3):

| Code | Name | Meaning |
|---|---|---|
| 0 | OK | done |
| 1 | BUSY | TX FIFO full or RX FIFO empty: nothing was done; send it again later |
| 2 | bad address | unmapped or misaligned address |
| 3 | bad value | a field is out of range or the reserved bytes are not zero |
| 4 | not allowed | for example an instruction write to a running engine, a pin claim for a running owner, `RUN = 1` while HOLD is active, a write to a read-only register |
| 6 | bad op | unknown operation |

**A damaged frame never executes.** The chip accepts a frame only if it is exactly 12 whole bytes and its CRC is right. Otherwise nothing happens: the sticky error flag goes up and a counter in `ERRCNT` (CRC errors, length errors, sequence errors, each saturating at 255) counts it. The host notices that the sequence number in the reply is not the one it sent, and sends the frame again.

**Exactly once, in order.** Every command carries a sequence number. A new WRITE or READ is accepted only if its number is the last accepted command's number plus 1 (any number is accepted as the first command after reset). A gap means a frame was lost: the chip refuses the command and counts it, so a later command can never overtake the missing one. This matters for FIFO streams, where swapped words would be silent corruption.

A frame with the *same* sequence number and the *same* CRC as the last accepted command is a **retry**. It is not executed again, and the chip shows the same older result again. A host that did not see a reply (because the reply was corrupted on the way back) simply sends the identical frame again and recovers the result. A frame with the same sequence number but different content is refused. NOP frames take no part in the numbering (any number other than the last command's will do).

The host algorithm (implemented in `ChipHost.cmd2`): build the frame once; send it; fetch the result with NOPs until the result's sequence number matches; if the chip never took the command, send the identical frame again. `resync2()` learns the chip's numbering after an abandoned command or when another host has talked to the chip.

### 4.6 Errors

A rejected access leaves the chip unchanged and sets the sticky `err` bit, visible in the STATUS of the next frame. Rejected accesses are: an unknown operation; a wrong length; an unmapped or misaligned address; reserved bits set in a data word; an instruction write to a running engine; a pin reconfiguration for a pin whose owner is running; `RUN = 1` while HOLD is active; owner code 3. The following are *not* errors but flow control: an empty `CS_N` pulse, a TX push into a full FIFO, an RX pop from an empty FIFO.

The sticky flag is cleared by reset, or by writing 1 to IRQ bit 6 (`irq_clear` in the library). In Python, `chip.write(addr, data, check=True)` spends one extra frame to read STATUS, raises `HostError` if the flag was set, and clears it again.

### 4.7 The register map

All addresses are 16 bits and word aligned. `e` is the engine number; engine 0's window starts at `0x1000`, engine 1's at `0x2000`.

![The address map.](images/fig_address_map.svg)

**Identity and link registers**

| Address | Name | Access | Content |
|---|---|---|---|
| `0x0000` | ID | R | `0x50454D31` ("PEM1") |
| `0x0004` | VERSION | R | `[15:8]` frame versions supported (2), `[7:0]` instruction-set revision (1) |
| `0x0008` | CAPABILITY | R | `[7:0]` engines (2), `[23:8]` instruction words (`0x0200` = 512), `[31:28]` FIFO depth (4) |
| `0x000C` | SCRATCH | R/W | 32 bits, no function: for link tests |
| `0x0010` | ERRCNT | R | `[7:0]` CRC errors, `[15:8]` length errors, `[23:16]` sequence errors; saturating; any write clears all three |

**Engine registers** (base `0x1000` for engine 0, `0x2000` for engine 1)

| Address | Name | Write | Read |
|---|---|---|---|
| base + `0x000` | CTRL | bit 0 = RUN: 1 starts the engine, 0 holds it; other bits must be 0 | `[0]` RUN, `[1]` halted, `[2]` fault, `[15:8]` pc[7:0], `[16]` pc[8] |
| base + `0x008` | REGION | - (read only) | the window the engine holds: `[8:0]` base, `[25:16]` limit |
| base + `0x00C` | START | the program counter's reset value (9 bits); only while the engine is held | same |
| base + `0x200` | TX_DATA | pushes a word into the TX FIFO (any state, so data can be preloaded) | 0 |
| base + `0x204` | RX_DATA | - | the head of the RX FIFO; reading pops it |

**Instruction memory.** Physical word `w` (`w = 0` to `511`) is at address `0x0400 + 4 w` for either engine. A word is accepted only while at least one engine is held (the write uses that engine's memory port) and only if no running engine's window contains word `w`. With both engines running there is no free port, and a write is refused.

**Pin manager** (window `0x0200` to `0x02FF`) and **logic analyser** (`0x0300` to `0x03FF`) registers are described in chapters 5 and 11; Appendix A lists every register.

### 4.8 Speed

At 40 MHz, the SPI clock may be at most 2.5 MHz (each phase at least 8 system clocks), `CS_N` must be set up at least 4 clocks (100 ns) before the first SCLK edge and held 4 clocks after the last. A v1 frame is 56 bits, about 22 µs at 2.5 MHz; a v2 frame is 96 bits, about 38 µs. With pipelining the chip moves one 32-bit FIFO word per v2 frame, roughly 100 kbyte/s of payload at the maximum SPI clock; this is the limit for protocols whose data must come from the host in real time (chapter 9 notes where it matters: it never limits the *timing* of a protocol, only the *throughput* of a continuous stream).

### In brief

- One frame = one register access; the chip acts only on complete, correct frames.
- STATUS (first byte of every reply) shows alive, error, running engines and FIFO state.
- v2 frames add CRC-16, sequence numbers and pipelined results: a damaged frame never executes, a retry never repeats.
- Memory words are at `0x0400 + 4 w`; engine registers at `0x1000` and `0x2000`.

---

## 5. Pins

The pin manager is the part of the chip that connects the engines' *logical* pins to the chip's *physical* pads. This chapter explains how to give pads to engines, how to rearrange them, how to configure open-drain pads, and how the pin manager protects you from mistakes.

![Pin ownership and remapping.](images/fig_pin_ownership.svg)

### 5.1 Logical and physical pins

A program talks to **logical pins** `L0` to `L7`: `SETH 3` raises logical pin 3, `WAITH 5` waits for logical pin 5 to be high. Each engine has its own eight. A program never names a physical pad. This is what makes a program portable: the same UART program works on whichever pads you decide.

There are three kinds of physical pad, with different capabilities:

| Pads | Count | As outputs | As inputs |
|---|---|---|---|
| `uio[7:0]` | 8 | tri-state (enable), push-pull or open-drain | yes |
| `uo_out[7:1]` | 7 | always driven when owned (no enable, no open-drain) | no |
| `ui_in[7:3]` | 5 | no | yes |

(`ui_in[2:0]` and `uo_out[0]` are the management link and are not available.) Both engines can use all pads; each pad has exactly one owner at a time.

### 5.2 Output pads: ownership and remapping

Each output-capable pad has a configuration register:

| Address | Pad | Fields |
|---|---|---|
| `0x0200 + 4 p`, `p = 0..7` | `uio[p]` | `[1:0]` owner, `[2]` open-drain, `[5:3]` remap |
| `0x0240 + 4 k`, `k = 1..7` | `uo_out[k]` | `[1:0]` owner, `[5:3]` remap |

The **owner** field is 0 (no engine: the pad keeps its default function), 1 (engine 0) or 2 (engine 1); 3 is refused. Only the owner's output reaches the pad. The other engine, and any held engine, cannot affect it.

The **remap** field chooses which of the owner's logical pins the pad carries: pad number `p` carries logical pin `p XOR remap`. With remap 0 the mapping is the identity: `uio[p]` is `Lp`. With remap 1, `uio[0]` carries `L1` and `uio[1]` carries `L0`. The XOR form means a single value rearranges pins in groups, and all-zero registers mean "identity", the safe default.

Example. A UART transmitter uses logical pin 0 for TX. To put it on pad `uio[5]` instead of `uio[0]`, set the pad's remap to `5 XOR 0 = 5`:

```python
chip.claim_pad(5, 0, logical=0)      # uio[5] belongs to engine 0 and carries logical pin 0
```

(`claim_pad(p, eng, od=False, logical=None)` computes the remap for you.)

### 5.3 Input pads: input select

Inputs work the other way round. Each engine has, for each of its eight logical inputs, an **input select** register that says which physical input that logical pin reads:

| Address | Meaning | Field |
|---|---|---|
| `0x0280 + 0x20 e + 4 i` | engine `e`, logical input `i` | `[3:0]` physical input: 0 to 7 = `uio[0]` to `uio[7]`, 8 to 12 = `ui_in[3]` to `ui_in[7]` |

After reset logical input `i` reads `uio[i]`. To make engine 1 read its logical input 1 from `ui_in[5]`:

```python
chip.select_input(1, 1, 10)          # engine 1, logical pin 1  <-  physical input 10 = ui_in[5]
```

A pad can be both an output and an input of the same engine (a bidirectional bus such as I2C's SDA); the input then reads the value the pad actually shows, which is how a program sees another device pulling the line low.

Inputs always pass through two flip-flops, so an engine sees a pad change two clocks after the pad changed (2.2). An input select can be changed only while its engine is held.

### 5.4 Open-drain pads

A **push-pull** output drives the pad high or low. An **open-drain** output can only pull the pad low or *release* it: a release leaves the pad floating, and an external pull-up resistor makes it high. Open-drain is required wherever several devices share one wire and any of them may pull it low: I2C (SDA and SCL), 1-Wire, PS/2, CAN.

![Push-pull and open-drain outputs.](images/fig_open_drain.svg)

Setting bit 2 of a `uio` pad's configuration register makes it open-drain. In open-drain mode the logical level 1 means *release* and 0 means *pull low*, so `SETH` releases the line and `SETLO` pulls it down, and the pad is never driven high by the chip. Only `uio` pads can be open-drain; `uo_out` pads cannot.

```python
chip.claim_pad(6, 0, od=True)        # uio[6] open-drain for engine 0 (I2C SDA)
chip.claim_pad(7, 0, od=True)        # uio[7] open-drain (I2C SCL)
```

An external pull-up (typically 2.2 kΩ to 10 kΩ to 3.3 V for I2C) is required on every open-drain line.

### 5.5 Rules that protect you

- **A pin is changed only while its current owner is held.** A running protocol's pins cannot be reconfigured underneath it. The write is refused (result code 4, error flag set).
- **A held engine drives nothing.** Stopping an engine (`RUN = 0`) releases all its pins at once.
- **Only the owner reaches a pad.** This is proved formally for the pin manager (chapter 14).
- **HOLD pin.** While `ui_in[3]` is high (and the HOLD function is enabled in `MISC`), both engines are stopped, every pad they drive is released in the same clock, and `RUN = 1` writes are refused. The pin is active high so that an unconnected, pulled-down input lets the chip run. HOLD is an emergency stop for a lab setup: pulling it high takes the chip off the bus immediately.
- **Violation flags.** If a running engine enables a logical pin that none of its own pads carries (a forgotten `claim_pad`, for instance), a bit in the `VIOL` register (`0x0220`: `[7:0]` engine 0, `[15:8]` engine 1, one bit per logical pin) is set. `chip.violations()` reads it and `chip.clear_violations()` clears it (write-one-to-clear). A non-empty `VIOL` after a run means the program drove something that went nowhere.

### 5.6 Control register MISC and the interrupt output

`MISC` (`0x02C0`) holds the global switches:

| Bits | Name | Meaning |
|---|---|---|
| 0 | hold_en | HOLD pin active (reset 1) |
| 1 | trig_en | reserved (reset 1); has no effect in this design |
| 2 | dbg_en | the DBG_SEL pins select the debug view (reset 1) |
| 6:4 | view | debug view used when dbg_en = 0 |
| 31:16 | IRQ mask | which IRQ status bits drive the interrupt output |

The three enable bits can change only while both engines are held. Clearing `hold_en` stops `ui_in[3]` from acting as HOLD, and clearing `dbg_en` stops `ui_in[7:5]` from selecting the debug view, so that engines can use those pads as protocol inputs through the input select.

The **interrupt** (`IRQ`, `uo_out[1]` by default) is high while any status bit that is enabled in the mask is set. Status is in `IRQ` (`0x02C4`), sticky, write-one-to-clear:

| Bit | Meaning |
|---|---|
| 0 / 1 | RX FIFO of engine 0 / 1 has data |
| 2 / 3 | engine 0 / 1 halted |
| 4 / 5 | engine 0 / 1 faulted |
| 6 | management error (writing 1 also clears the sticky `err` flag) |
| 7 | pin violation |
| 8 | logic analyser capture complete |

A host that cannot poll can wire `uo_out[1]` to an interrupt input and enable the events it cares about.

### 5.7 Debug views

`uo_out[7:2]` (six pads) show one of several *debug views*, chosen with the DBG_SEL pins `ui_in[7:5]` (or `MISC[6:4]` when `dbg_en` is 0). They exist so you can diagnose a chip that does not answer on the management link: probe six pads with LEDs or a logic analyser and see what the chip believes.

| View | `uo_out[2]` to `uo_out[7]` (bit 0 first) |
|---|---|
| 0 | heartbeat (about 1.2 Hz at 40 MHz), management error, RUN e0, RUN e1, halted-or-fault e0, halted-or-fault e1 |
| 1 | bits 3:0 of the last SPI byte received, toggles on every byte, toggles on every frame end |
| 2 | bits 7:4 of the last SPI byte received, frame-clean flag, CS_N seen by the chip (active high) |
| 3 | loopback: `ui_in[7:3]` (5 bits), `uio[0]` |
| 5 | `uio[5:0]` |
| 6 | logic analyser: armed, triggered or done, done, buffer full, wrapped, engines' trigger line |
| 4, 7 | reserved |

The heartbeat in view 0 is the first thing to check on a new board: a blinking `uo_out[2]` proves the clock and reset work.

### 5.8 Planning pins

Before writing firmware, decide which engine runs which protocol and which pads each uses. A pin plan is a short table. For example, SPI master on engine 0 and UART on engine 1:

| Logical pin | Engine 0 (SPI master) | Pad | Engine 1 (UART) | Pad |
|---|---|---|---|---|
| L0 | | | TX | `uio[0]` |
| L1 | | | RX | `uio[1]` |
| L2 | SCLK | `uio[2]` | | |
| L3 | MOSI | `uio[3]` | | |
| L4 | MISO (input) | `uio[4]` | | |
| L5 | CS | `uio[5]` | | |

Because the default mapping is the identity, you often need no remapping at all: just claim the pads (`claim_pad(p, eng)`). Remap and input select are for the cases where a board's wiring puts a function on an inconvenient pad, or where both engines want the same logical pin number. Section 10 shows a complete two-protocol example.

### In brief

- Programs use logical pins; the pin manager maps them to pads with an owner, a remap and an open-drain flag.
- Inputs are chosen per engine and logical pin by the input select; they are seen two clocks late.
- Pins change only while their owner is held; HOLD releases everything at once.
- `VIOL`, the IRQ status, and the debug views tell you what went wrong.

---

## 6. Running programs

This chapter covers the life of a program on the chip: where it lives in memory, how it is loaded, started, observed and stopped, and what the chip does when something goes wrong.

### 6.1 The loading procedure

An engine can be loaded only while it is held. The full procedure, which `ShmemHost.start` performs for you, is:

![Loading and starting a program.](images/fig_load_sequence.svg)

1. **Hold the engine.** Write `CTRL = 0`. The engine's registers are cleared, its pins released and its window cleared.
2. **Write the words.** One management frame per word, to `0x0400 + 4 w`. The chip accepts a word only if no *running* engine's window contains it, so loading engine 1 while engine 0 runs is allowed as long as the images do not overlap.
3. **Read the words back** (v2 frames only) and compare. This catches a damaged write.
4. **Write `START`** (`base + 0x00C`): the address where the program starts. After this the engine's program counter will take this value when it is released.
5. **Release the engine.** Write `CTRL = 1`. The engine begins fetching at `START`. Its first instruction, `REGION`, sets its window.
6. **Read `REGION`** (`base + 0x008`) and check that it equals the window the image was linked for. A mismatch means the image was loaded or linked for another origin.

Data can be queued into the TX FIFO before step 5, so a protocol can have its first bytes ready.

### 6.2 Windows

A window `[base, limit)` is the range of memory words an engine may fetch from. The window is set by the program itself with the first instruction `REGION base, limit`; the assembler emits it for you, using the image's origin and length.

After release, and until the program executes `REGION`, the window is the whole memory ([0, 512)). From the moment `REGION` has executed, the chip enforces the window in hardware on *every* fetch. A fetch outside the window is not executed; it makes the engine fault (the word fetched is replaced by an illegal instruction). There are two consequences:

- **A runaway program is contained.** A wrong jump, or a program that runs off its end into the other engine's code, faults the engine instead of executing foreign code.
- **A program cannot widen its window.** After the first `REGION` since the engine was released, the window is *locked*: a second `REGION` faults. The lock clears only when the host holds the engine again. Without this a bug could grant a program access to the other engine's memory.

![Memory windows of two programs.](images/fig_memory_windows.svg)

Planning the layout is the host's job. A typical layout is engine 0 at origin 0 and engine 1 at origin 256. A program longer than 256 words can use more of the memory if the other engine's image is short; for example, the 10BASE-T transmitter (9.14) occupies 396 words, so engine 1 must then use words 396 to 511, or be unused. `plan(images, concurrent=[(a, b)])` checks all overlaps and fits before anything is written.

### 6.3 Starting, stopping, holding

| Action | Effect | How |
|---|---|---|
| Start | engine runs from `START` | `chip.run(eng, True)` or `chip.start(eng, img)` |
| Stop (hold) | engine stops at once, registers cleared, pins released, window cleared | `chip.stop(eng)` |
| HOLD pin | both engines held, pins released | raise `ui_in[3]` |
| Reset | everything to power-up state | `rst_n` low |

Stopping an engine is always safe and immediate. It is the way to recover from any fault, to change pins, and to load a new image.

### 6.4 Observing a running engine

Read the engine's `CTRL` register for the program counter, the halted flag and the fault flag (`chip.ctrl(eng)` returns them as a dictionary). Read `STATUS` (every frame) for RUN, FIFO state. The `IRQ` register and the interrupt pin signal halts, faults and FIFO data. To follow what a program does with time resolution, use the logic analyser (chapter 11), whose channels 13 and 14 record when each engine runs.

A program whose program counter does not move is *waiting*: at a `PULL` with an empty TX FIFO, a `PUSH` with a full RX FIFO, `WAITH`/`WAITL` for a pin level, or a long `WAIT`. This is normal for protocol firmware that idles between transactions; the program counter then sits at the waiting instruction.

### 6.5 Exchanging data with a program

The only channel between a running program and the host is the pair of FIFOs. What a word means is defined by the firmware; every recipe in chapter 9 states its word formats. The generic pattern is:

```python
chip.send_words(0, [0x48, 0x65, 0x6C, 0x6C, 0x6F])   # host -> engine 0, resent while the FIFO is full
reply = chip.recv_words(0, 5)                        # engine 0 -> host, polled until 5 words arrive
```

`send_words` and `recv_words` loop on STATUS as described in 4.4. Because an engine stalls at `PULL` or `PUSH` rather than losing data, the host can be slow: the chip's protocol timing stays exact. What a slow host can *not* do is keep a protocol streaming at a rate higher than the management link carries words (4.8).

### 6.6 Faults

An engine stops with the fault flag set when it:

- executes the reserved opcode 31 (opcodes 0 to 30 are the instruction set of chapter 7),
- fetches an instruction outside its window,
- executes `REGION` with an invalid window (base not below limit, limit above 512), or a second `REGION` while locked,
- uses a reserved sub-operation (ALU function 13 to 15, a reserved `CRC` or `LINE` operation, and so on).

A faulted engine executes nothing further and its program counter is frozen at the faulting instruction, which makes the cause easy to find: read `CTRL`, note the program counter, look at that instruction. Its pins stay as they were until you hold the engine. The `IRQ` fault bits and the debug view show a fault without any management traffic. Recover by holding the engine and loading again.

### In brief

- Load only while held; `chip.start` does hold, write, verify, START, run and check the window.
- Every program starts with `REGION`; the chip enforces the window on every fetch and locks it.
- Stopping an engine is always safe and releases its pins.
- Data moves through the FIFOs; a stalled engine never loses data.


---

# Part III. Programming

## 7. The instruction set

This chapter defines every instruction. It is organised by what an instruction is *for*, not by opcode number (Appendix B has the table by number). Read sections 7.1 and 7.2 first: they contain the timing rules from which every protocol program is built.

### 7.1 The programming model

A program sees the following state. All of it belongs to one engine; the other engine has its own copy.

| Item | Size | Use |
|---|---|---|
| Program counter (PC) | 9 bits | address of the next instruction in the shared memory |
| Registers `R0` to `R7` | 32 bits each | general-purpose values; cleared when the engine is held |
| Flags `Z`, `N`, `C` | 1 bit each | set by ALU operations; tested by `JCC` |
| Output shift register OSR | 32 bits | holds data being sent; `OUT1` shifts it one bit at a time |
| Input shift register ISR | 32 bits | collects data being received; `IN1` shifts into it |
| Loop counter | 16 bits | counts `DJNZ` loops |
| Logical pins `L0` to `L7` | 1 bit each as output, plus output-enable | what the program reads and drives |
| TX FIFO, RX FIFO | 4 words each | exchange with the host |
| CRC unit | 1 to 32 bits | checksums |
| Line coder | queue of 2 bytes | NRZI and bit-stuffing line coding |

**The instruction word** is 32 bits: the opcode in bits `[31:27]` and a 27-bit operand in `[26:0]`. Each opcode defines its own use of the operand. There are 31 instructions (opcodes 0 to 30); opcode 31 is reserved and faults. You normally write programs with the assembler and never encode words by hand, but the encoding is exact and documented in Appendix B.

The instructions fall into five groups:

| Group | Instructions |
|---|---|
| Time and control flow | `NOP` `WAIT` `WAITR` `JMP` `JPH` `JPL` `JPO` `JCC` `SETL` `DJNZ` `HALT` `REGION` |
| Pins | `SETH` `SETLO` `DIRO` `DIRI` `WAITH` `WAITL` `OUT1` `IN1` `CFG` |
| Data movement | `PULL` `PUSH` `PUSHI` `RGET` `RPUT` `LDI` |
| Arithmetic | `ALU` (13 functions) |
| Helper units | `CRC` `LINE` `TSTAMP` |

### 7.2 Timing rules

An engine has no caches, interrupts or arbitration, so the time an instruction takes is fixed by the instruction alone. This section states the rules exactly; every protocol program in this manual is built from them. A *clock* here means one period of the system clock (25 ns at 40 MHz).

**At a glance**

| Kind of instruction | Instructions | Clocks |
|---|---|---|
| Ordinary | `NOP`, `JMP`, `JPH`, `JPL`, `JPO`, `JCC`, `SETL`, `DJNZ`, `SETH`, `SETLO`, `DIRO`, `DIRI`, `CFG`, `LDI`, `ALU`, `RGET`, `RPUT`, `CRC`, `LINE`, `TSTAMP`, `REGION` | 1 |
| Timed | `WAIT d`, `OUT1 d`, `IN1 d` | `d + 1` |
| Timed from a register | `WAITR rs` | `R[rs] + 1` |
| Blocking | `PULL`, `PUSH`, `PUSHI`, `WAITH`, `WAITL`, and `RGET TXF` or `RPUT RXF` when the FIFO is empty or full | 1 plus the time spent waiting |

Two details: a jump takes one clock whether or not it jumps, and an `RGET rd, CRC` placed directly after a `CRC` instruction takes two clocks (7.7).

**The rules**

1. **An instruction takes effect in the clock in which it executes.** A pin change, a register write or a flag update happens in the first clock of the instruction, not at its end.
2. **An ordinary instruction takes exactly one clock.** The next instruction executes in the next clock.
3. **`WAIT d`, `OUT1 d` and `IN1 d` take exactly `d + 1` clocks.** The effect (the pin change of `OUT1`, the sample of `IN1`) happens in the first of those clocks; the other `d` clocks are a pure delay. With `d = 0` the instruction takes one clock.
4. **A blocking instruction waits without side effects.** It holds the program counter until its condition is true and then takes its one clock. Its duration is therefore variable, which is what you want where a protocol is supposed to wait (for a byte from the host, for a start bit).
5. **A pin output is on the pad from the end of the clock in which the instruction executed.** The next instruction's clock is the first one in which the pad shows the new level.
6. **A pin input is two clocks old.** The input synchroniser (2.2) delays every input by two clocks, so an instruction that executes in clock `T` (`IN1`, `WAITH`, `JPH`, and so on) sees the pad as it was in clock `T - 2`. A signal that changes in clock `t` can be seen from clock `t + 2` on.
7. **Reset releases every pin and empties both FIFOs.**

**Counting clocks: an example**

Take this fragment, with `d = 3`:

```
SETH  0          ; pin high
WAIT  3          ; hold for 3 + 1 = 4 clocks
SETLO 0          ; pin low
```

| Clock | Executing | Pad level in this clock |
|---|---|---|
| 1 | `SETH 0` | low (the change appears at the end of the clock) |
| 2 | `WAIT 3` (first of 4) | high |
| 3 | `WAIT 3` | high |
| 4 | `WAIT 3` | high |
| 5 | `WAIT 3` (last) | high |
| 6 | `SETLO 0` | high (the change appears at the end of the clock) |
| 7 | next instruction | low |

The pad is high for clocks 2 to 6: **five clocks, which is `d + 2`**. The extra 1 is the clock of `SETH` itself: a `SETH`/`WAIT d` pair holds a level for `d + 2` clocks, counted from one pin instruction to the next.

**From timing to bit loops**

Protocols repeat one pattern per bit, so the quantity you design is the length of the loop that produces one bit. Two shapes cover most cases:

| Loop | Length in clocks |
|---|---|
| `OUT1 d` followed by `DJNZ` back to it | `(d + 1) + 1 = d + 2` |
| a level set by a one-clock instruction followed by `WAIT d` (`SETH` or `SETLO`, then `WAIT d`) | `1 + (d + 1) = d + 2` |

Both give the same rule. If the loop contains `n` one-clock instructions besides its one timed instruction, the length is `d + 1 + n`, so for a wanted length of `clocks_per_bit`:

```
d = clocks_per_bit - n - 1          (n = one-clock instructions in the loop)
```

Example: a UART at 115200 baud and 40 MHz needs 347 clocks per bit (`40e6 / 115200 = 347.2`, rounded). The data-bit loop is `OUT1 d` plus `DJNZ`: `n = 1`, so `d = 347 - 1 - 1 = 345`. The start bit is `SETLO` plus `WAIT d`: also `n = 1`, so also `d = 345`. Chapter 8 builds the whole transmitter from this.

![The timing of several instructions.](images/fig_instruction_timing.svg)

### 7.3 Time and control flow

**`NOP`** does nothing for one clock. It is used to pad a bit loop to an exact length.

**`WAIT d`** holds the program counter for `d + 1` clocks; `d` is 27 bits, so one `WAIT` can wait up to 2^27 clocks (3.4 s at 40 MHz). Longer waits are loops of `WAIT`.

**`WAITR rs`** is `WAIT` with the delay taken from register `rs` (27 bits used); it lets a program compute a delay, for example a bit time that is not a constant, or a delay padded to an exact total. It takes `R[rs] + 1` clocks.

**`JMP a`** continues at address `a`. In the shared memory a target is a 9-bit address; the assembler writes bit 8 of the target into the operand's bit 11 for you.

**`JPH p, a`** and **`JPL p, a`** jump to `a` if logical pin `p` is high (`JPH`) or low (`JPL`), otherwise continue with the next instruction. They test the pin as seen by the program (two clocks old). They take one clock whether or not they jump, which is what makes them usable in a timed loop.

**`JPO a`** jumps to `a` if the *next OSR bit is 1* (and shifts that bit out of the OSR, consuming it); otherwise continues. It lets a program branch on the data being sent: a bit-banged protocol that handles `0` and `1` differently (WS2812, 1-Wire) uses one `JPO` per bit.

**`JCC c, a`** jumps to `a` if the condition `c` holds on the flags `Z`, `N`, `C`:

| Condition | Meaning | Condition | Meaning |
|---|---|---|---|
| `Z` | zero (equal after `CMP`) | `NN` | not negative |
| `NZ` | not zero | `GTU` | `C` and not `Z`: unsigned greater (after `CMP`) |
| `C` | carry (after `CMP a,b`: `a >= b` unsigned) | `LEU` | not `C`, or `Z`: unsigned less or equal |
| `NC` | no carry (after `CMP a,b`: `a < b`) | `N` | negative (bit 31 set) |

**`SETL n`** loads the loop counter with `n` (16 bits). **`DJNZ a`** decrements the counter and jumps to `a` if the result is not zero; together they build counted loops. A loop of `n` iterations is `SETL n` followed, at the end of the body, by `DJNZ body`. The counter saturates at zero and never wraps.

**`HALT`** stops the engine quietly (halted flag set, no fault).

**`REGION base, limit`** sets the engine's memory window (6.2). It must be the first instruction of the program and may execute once per run. The assembler computes the operands from the image's origin and length (`REGION()` in Python).

### 7.4 Pins

All pin instructions name a *logical* pin `p` (0 to 7). The pin manager maps it to a pad (chapter 5).

**`SETH p`** sets the output level of logical pin `p` to 1 (in open-drain mode: releases the line). **`SETLO p`** sets it to 0 (in open-drain mode: pulls the line low). They do not change whether the pin is *driven*: for that:

**`DIRO p`** (direction out) enables the output driver of pin `p`; **`DIRI p`** (direction in) disables it, releasing the pad to float or to an external pull-up. A normal push-pull output is set up with `SETH` or `SETLO` first and `DIRO` after, so that the pad takes its intended level the moment it is driven (otherwise it would briefly output the wrong level).

**`WAITH p`** and **`WAITL p`** block until pin `p` is high or low, respectively (as seen by the program, two clocks old). They are the way to wait for an event on a bus: a start bit, a clock edge, an acknowledge. They have no timeout of their own: a program that waits for a device that never answers waits for ever, until the host holds the engine. A protocol that needs a timeout polls with `JPH`/`JPL` in a counted loop instead; the I2C and SMBus masters do exactly that (section 9.4).

**`CFG v`** configures the shifters and the pin used by `OUT1`/`IN1`:

| Bits | Field |
|---|---|
| `[2:0]` | `out_pin`: the logical pin `OUT1` drives |
| `[5:3]` | `in_pin`: the logical pin `IN1` samples |
| `[6]` | OSR bit order: 0 = least significant bit first, 1 = most significant bit first |
| `[7]` | ISR bit order: 0 = LSB first, 1 = MSB first |

**`OUT1 d`** takes the next bit from the OSR (according to the bit order), drives it on the `out_pin`, shifts the OSR, and then holds for `d` more clocks (`d + 1` in total). **`IN1 d`** samples `in_pin` into the ISR (shifting it in) and then holds for `d` more clocks. Together with `PULL` and `PUSH`, these two instructions are the engine of every serial protocol: `OUT1` sends the bits of a word one by one with an exact period; `IN1` collects them.

The shifter conventions, which decide where the data sits in the 32-bit word, are:

| Mode | OSR (`PULL`, then `OUT1`) | ISR (`IN1`, then `PUSH`) |
|---|---|---|
| LSB first (`CFG` bit = 0) | the host writes the byte in `[7:0]`; bit 0 goes out first | after eight `IN1` the byte sits in `[31:24]` |
| MSB first (`CFG` bit = 1) | the host writes the byte in `[31:24]`; bit 31 goes out first | after eight `IN1` the byte sits in `[7:0]` |

An RX word from a UART receiver therefore has the received byte in bits `[31:24]`, and the host shifts it down (9.2).

### 7.5 Data movement

**`PULL`** blocks until the TX FIFO is not empty, then moves its next word into the OSR. **`PUSH`** blocks until the RX FIFO is not full, then writes the ISR into it and clears the ISR. **`PUSHI v`** blocks until the RX FIFO is not full, then writes the constant `v` (27 bits, zero-extended) into it; the ISR is untouched. `PUSHI` is how a program reports an *event* (an acknowledge, an error) to the host as a tagged word. By convention in this manual's firmware, event words carry bit 26 (`EV`, value `0x04000000`) so that the host can tell them from data words.

**`LDI rd, imm`** loads the 24-bit immediate into register `rd`, zero-extended; flags are unchanged. To build a larger constant, use `LDI` then `ALU SHL` and `ALU OR`.

**`RGET rd, src`** reads a source into register `rd`:

| `src` | Source | Notes |
|---|---|---|
| 0 `OSR` | the output shift register | |
| 1 `ISR` | the input shift register | |
| 2 `LC` | the loop counter | |
| 3 `PIN` | the eight logical inputs as a byte | two clocks old |
| 4 `CRC` | the CRC value | see 7.7 |
| 5 `TXF` | a word popped from the TX FIFO | **stalls while the FIFO is empty** |
| 6 `LINE` | the line-coder status word | reading consumes a received byte (7.8) |
| 7 `FIFO` | FIFO fill levels: `[2:0]` words in the TX FIFO, `[5:3]` words in the RX FIFO | never stalls; lets a program test whether the host has queued data without blocking |

**`RPUT dst, rs`** writes register `rs` to a destination:

| `dst` | Destination |
|---|---|
| 0 `OSR` | the output shift register |
| 1 `ISR` | the input shift register |
| 2 `LC` | the loop counter (low 16 bits) |
| 3 `RXF` | the RX FIFO (**stalls while it is full**) |
| 4 `TRIG` | the engine's trigger line: set to `R[rs][0]`, visible to the logic analyser (11.4) |

`RGET TXF` and `RPUT RXF` exchange whole words with the host without going through the shifters, which is how a program reads a command word or returns a status word.

### 7.6 The ALU

`ALU f, rd, src` computes `R[rd] = R[rd] f src`, where `src` is register `rs` or a 16-bit immediate (the assembler's `imm=`). It sets the flags `Z` (result is zero), `N` (bit 31 of the result), and `C` (carry, defined per function). It takes one clock.

| f | Name | Result | `C` |
|---|---|---|---|
| 0 | `MOV` | `src` | unchanged |
| 1 | `ADD` | `a + src` | carry out of bit 31 |
| 2 | `SUB` | `a - src` | **1 = no borrow** (`a >= src` unsigned) |
| 3, 4, 5 | `AND`, `OR`, `XOR` | bitwise | unchanged |
| 6, 7 | `SHL`, `SHR` | logical shift of `a` by `src[4:0]` | last bit shifted out (unchanged for a shift of 0) |
| 8 | `CMP` | `a - src`, **not written back** | as `SUB` |
| 9 | `TST` | `a & src`, **not written back** | unchanged |
| 10 | `NOT` | `~src` | unchanged |
| 11 | `PAR` | parity (XOR of all bits) of `src` | unchanged |
| 12 | `REV8` | the low 8 bits of `src` in reverse bit order | unchanged |

Functions 13 to 15 fault. `CMP` and `TST` set the flags without changing a register, which is how conditions are tested:

```
ALU  CMP, R0, imm=10      ; compare R0 with 10
JCC  NC, below            ; jump if R0 < 10 (unsigned)
```

### 7.7 The CRC unit

The CRC unit computes any CRC (in the Rocksoft parameter model) of 1 to 32 bits. It holds a shift register and four parameters, all set by `CRC` operations on a register `rs`:

| `cop` | Name | Effect |
|---|---|---|
| 0 | `RST` | load the CRC register with the initial value |
| 1 | `POLY` | set the polynomial (without the top bit) from `R[rs]` |
| 2 | `INIT` | set the initial value |
| 3 | `XOR` | set the final XOR value |
| 4 | `FMT` | `[4:0]` width minus 1, `[5]` reflect input, `[6]` reflect output |
| 5 | `BIT` | feed one bit, `R[rs][0]` |
| 6 | `BYTE` | feed one byte `R[rs][7:0]` (eight bit-steps in a single clock; LSB first when input reflection is on, otherwise MSB first) |

`RGET rd, CRC` returns the result: the register, reflected if output reflection is on, XORed with the final value and masked to the width. After reset the unit is configured as CRC-32 (polynomial `0x04C11DB7`, initial and final values `0xFFFFFFFF`, reflected), the Ethernet CRC. Every standard CRC (CRC-16/MODBUS, CRC-16/CCITT, CRC-16/USB, CRC-15/CAN, CRC-8, and so on) is a different parameter set; the firmware generators contain ready-made sets.

*Timing.* Every `CRC` instruction takes one clock, and several can follow each other back to back; the unit executes each command one clock later. The only visible effect is that an `RGET rd, CRC` placed *directly* after a `CRC` instruction waits one extra clock (two in total) so that it sees the result. The assembler's static analysis (`Asm.arrivals`, `Asm.crc_read_waits`) accounts for this.

A frame check often needs no extra code: feed all received bytes including the CRC bytes, and the result is zero when the frame is intact (a property of CRCs; the 1-Wire and Modbus firmware use it).

### 7.8 The line coder

The line coder is a transmitter and receiver for the signalling of USB low speed, built from generic parts. It drives two logical pins as a differential pair (D+ and D-) and listens to the same pair. Programs use `LINE lop, rs`, where `R[rs]` is the argument:

| `lop` | Name | Argument | Effect |
|---|---|---|---|
| 0 | `CFG` | `[2:0]` D+ pin, `[5:3]` D- pin, `[6]` NRZI, `[7]` stuffing, `[10:8]` stuff run length, `[11]` full speed | configure (reset: D+ = `L0`, D- = `L1`, NRZI on, stuffing on, run 6, low speed) |
| 1 | `PERIOD` | `[15:0]` bit period in clocks times 256 | set the bit time (8 fractional bits). Reset value `0x2155` = 33.33 clocks; at 40 MHz USB low speed needs `0x1AAB` = 26.67 clocks. Minimum 3 clocks per bit. |
| 2 | `TXB` | `[7:0]` byte | queue a byte for transmission, LSB first; stalls while the two-entry queue is full |
| 3 | `TXE` | none | queue an end of packet: both lines low (SE0) for two bit times, then J for one bit time, then release the lines |
| 4 | `RXCTL` | `[0]` receiver on, `[1]` clear the receive flags | |
| 5 | `RESET` | none | transmitter and receiver to idle, queue emptied, receiver off (configuration kept) |

*Transmit.* The first `TXB` after idle starts a packet. Bits go out least significant bit first at the programmed period; a fractional accumulator spreads the fractional part so that the *average* period is exact (any single bit is a whole number of clocks, 26 or 27 at 40 MHz for low speed). With NRZI a 0 toggles the line and a 1 keeps it; with stuffing a 0 is inserted after `run` consecutive 1s, and a final run of 1s gets its stuff bit before the end-of-packet. If the queue runs empty in mid-packet the coder waits at the byte boundary and records an *underrun*: the firmware must queue the next byte within eight bit times.

*Receive.* `RXCTL` with bit 0 arms the receiver, which ignores the line while the coder transmits. It starts on the first K state after idle, locks on the SYNC pattern, decodes NRZI, removes stuff bits, assembles bytes, and ends the packet on SE0. The sampling point is re-centred on every line transition, so a sender within ±1.5 % of the programmed period, with edge jitter, is tolerated.

`RGET rd, LINE` returns the status word and *consumes* a received byte:

| Bits | Name | Meaning |
|---|---|---|
| `[7:0]` | byte | the last received byte |
| 8 | valid | a byte is waiting (the `RGET` consumes it) |
| 9 | eop | end of packet seen (sticky) |
| 10 | sync | a SYNC was seen (sticky) |
| 11 | stuff_err | a stuffing violation (sticky) |
| 12 | overrun | a byte was lost (sticky) |
| 13 | tx_busy | queue not empty or a packet is on the line |
| 14 | full | the next `TXB` or `TXE` would stall |
| `[16:15]` | D+, D- | the raw pin levels, so firmware can time bus resets |
| `[19:17]` | partial | bits of an incomplete last byte at the end of packet |
| 20 | underrun | the transmit queue ran empty mid-packet |
| 21 | rx_active | a packet is being received |
| 22 | rx_en | receiver enabled |

A `LINE` command takes effect one clock after its instruction, like the CRC unit, and an `RGET rd, LINE` directly after it waits that clock.

### 7.9 Time stamps and the trigger line

**`TSTAMP rd`** copies the free-running 32-bit clock counter into register `rd`. The counter counts system clocks from reset. Subtracting two readings gives an interval in clocks, so a program can measure the time between two events (for example the spacing of two edges on an input). It takes one clock.

**`RPUT TRIG, rs`** sets the engine's *trigger line* to bit 0 of the register. The line is channel 15 of the logic analyser (11.2) and can start a capture (11.4). A program can therefore mark an event of its own choosing, such as "the start of byte 7", in a recording of the pins.

### In brief

- Every instruction commits in its first clock; ordinary instructions take one clock, `WAIT`/`OUT1`/`IN1` take `d + 1`.
- Inputs are seen two clocks late; outputs change at the end of the commit clock.
- A bit loop of `OUT1 d` and `DJNZ` has period `d + 2`; all protocol timing follows from this.
- The ALU, CRC unit, line coder and time stamp counter take one clock per operation.

---

## 8. Writing a program

This chapter shows how to turn a protocol description into a program: the method, a fully worked example, how to test it, and the mistakes to avoid.

### 8.1 The method

1. **Write the protocol as a timing diagram.** For each signal: which level when, for how long. Mark which edges are generated by the chip and which are waited for.
2. **Convert times to clocks.** `clocks = time x f_clk`. At 40 MHz: 1 µs is 40 clocks, 1 ms is 40 000.
3. **Choose the pins and their directions** (push-pull or open-drain, input or output).
4. **Write the loop that produces one bit or one byte**, and count its clocks. Choose the delay operands (`d`) so the count equals the target.
5. **Add the host interface**: how data arrives in the TX FIFO and leaves through the RX FIFO.
6. **Test against a model** (8.3) and then against a real device.

### 8.2 Worked example: a UART transmitter

A UART sends a byte as a *start bit* (low), eight *data bits* (least significant first), and a *stop bit* (high). The line idles high. At 115200 baud one bit lasts 8.68 µs. At 40 MHz that is `40e6 / 115200 = 347.22` clocks; the chip works in whole clocks, so we use **347 clocks per bit**, a baud rate of 115 274: 0.064 % fast, far inside the few per cent a UART tolerates.

![A UART frame.](images/fig_uart_frame.svg)

Design the bit loop. Each data bit is produced by `OUT1 d` and a loop-back `DJNZ`, a period of `d + 2` clocks. We need 347, so `d = 345`. The start and stop bits are the same length: each is `SETLO` or `SETH` (one clock) followed by `WAIT d`, which takes `d + 1` clocks, together `d + 2 = 347`.

The program, written with the assembler (engine 0, TX on logical pin 0, `d = 345`):

```python
import asm as A

def uart_tx(d):
    a = A.Asm()
    a.REGION()                      # the window of this program (first instruction, always)
    a.CFG(out_pin=0, osr_msb=0)     # OUT1 drives L0, least significant bit first
    a.SETH(0)                       # idle high ...
    a.DIRO(0)                       # ... and only then drive the pad, so it never glitches low
    a.label("idle")
    a.PULL()                        # wait here for a byte from the host (blocks)
    a.SETL(8)                       # eight data bits
    a.SETLO(0)                      # start bit: line low
    a.WAIT(d)                       # ... for d + 2 = 347 clocks in total
    a.label("bit")
    a.OUT1(d)                       # data bit: output the next OSR bit, hold d + 1 clocks
    a.DJNZ("bit")                   # one more clock: 347 per bit
    a.SETH(0)                       # stop bit: line high
    a.WAIT(d)                       # ... for 347 clocks
    a.JMP("idle")                   # wait for the next byte
    return a
```

Linked at origin 0 it assembles to 13 words:

```
addr  word         instruction
 0    0xE8001A00   REGION  [0, 13)
 1    0x80000000   CFG     out_pin 0, LSB first
 2    0x50000000   SETH    0
 3    0x60000000   DIRO    0
 4    0x30000000   PULL                         <- idle: wait for a byte
 5    0x20000008   SETL    8
 6    0x58000000   SETLO   0                    start bit ...
 7    0x08000159   WAIT    345                  ... 1 + 346 = 347 clocks
 8    0x40000159   OUT1    345                  <- data bit (loop body), 346 clocks
 9    0x28000008   DJNZ    8                    + 1 clock = 347 per bit
10    0x50000000   SETH    0                    stop bit ...
11    0x08000159   WAIT    345                  ... 347 clocks
12    0x10000004   JMP     4
```

*Walking through it.* `REGION` sets the window to the program's own 13 words. Words 1 to 3 set up the pin once. At word 4 the engine stops at `PULL` until the host writes a byte to the TX FIFO: while the line is idle the engine just waits there. The byte arrives in the low eight bits of the OSR (LSB-first mode). `SETL 8` prepares eight iterations. The start bit is `SETLO` plus `WAIT 345`: 1 + 346 = 347 clocks. The loop `OUT1 345` / `DJNZ 8` then sends eight bits, each 346 + 1 = 347 clocks. After the last bit the stop bit is `SETH` plus `WAIT 345`: 347 clocks. `JMP 4` returns to `PULL`.

When the next byte is already in the FIFO, `JMP`, `PULL` and `SETL` (three clocks) separate the stop bit from the next start bit, so the line is high for 347 + 3 = 350 clocks between frames. The UART standard fixes only a minimum idle time, so this is harmless.

Run on the chip simulation at 40 MHz, this program sends "Hello" and a decoder written from the UART rules (independent of the firmware) reads back `H e l l o` with every edge on the 25 ns clock grid.

*Choosing another baud rate* changes only words 6, 7 and 10. The table gives the values for 40 MHz:

| Baud | clocks per bit | `d` | `d` (hex) | actual baud | error |
|---|---|---|---|---|---|
| 9600 | 4167 | 4165 | `0x1045` | 9599.2 | -0.008 % |
| 19200 | 2083 | 2081 | `0x0821` | 19203.1 | +0.016 % |
| 38400 | 1042 | 1040 | `0x0410` | 38387.7 | -0.032 % |
| 57600 | 694 | 692 | `0x02B4` | 57636.9 | +0.064 % |
| 115200 | 347 | 345 | `0x0159` | 115273.8 | +0.064 % |

For any clock: `clocks_per_bit = round(f_clk / baud)`, `d = clocks_per_bit - 2`. The repository's generator `host/uart_workload.py` (`uart_tx_program(d)`) produces the same program for any `d`.

**Using it.** Load it as an image, give engine 0 the pad, and feed bytes:

```python
chip.claim_pad(0, 0)                         # uio[0] = TX
chip.start(0, Image.from_asm("uart_tx", uart_tx(345), origin=0))
chip.send_words(0, [0x48, 0x65, 0x6C, 0x6C, 0x6F])    # "Hello"; each word's low byte is sent
```

### 8.3 Testing a program

Test in three steps, from cheapest to most realistic.

**1. Count clocks statically.** `Asm.arrivals(label)` walks the program from a label and returns, for each instruction, the set of clock counts at which it can be reached. For straight-line and branching code this proves a bit loop has the intended length without running anything.

**2. Run the engine on the model.** `host/isa_model.py` is a cycle-exact model of an engine; the RTL is compared with it clock for clock by a differential test on random programs. Run a program on the model and read back the pin waveform with exact times:

```python
import proto_lib as pl
log = pl.run("uart_tx_test", progs={0: words}, htx={0: [0x55]}, dur_ns=200_000)
edges = pl.timeline(log["P"], pin=0)         # [(time_ns, level)] changes of one pin
print(pl.uart_decode(edges, bit_ns=347 * 25))
```

`proto_lib.run` runs the testbench (one engine or the full chip, selected by environment variables `PROTO_CHIP=1`, `PROTO_SHARED=1`) and returns the pad waveform and the FIFO traffic. `uart_decode` and the other decoders in `proto_lib` are written from the protocol rules and know nothing about the firmware, so a pass is meaningful.

**3. Test against a peer.** For a real protocol, connect a device that checks you: a UART terminal, an I2C EEPROM, a USB host. The simulation suites include peer models written from each standard (a keyboard for PS/2, a Verilog I2C slave, a USB host model); use them first, because they report *which timing rule* you broke.

### 8.4 Common mistakes

- **Forgetting `REGION`.** The program still runs, but unprotected: until `REGION` executes, the window is the whole memory, so a wrong jump can run into the other program's code instead of faulting. `chip.start` also notices: it reads the `REGION` register back and raises an error because the window is not the one the image was linked for. Start every program with `a.REGION()`; the assembler fills in the operands from the image's origin and length.
- **Forgetting to claim the pad.** The program runs, but nothing appears on the pad, and the `VIOL` register shows the logical pin. Claim the pad first (5.2).
- **`SETL` in the wrong place.** In the UART example, `SETL 8` must come *before* the start bit's `SETLO`: placed between the start bit's `WAIT` and the first `OUT1` it would add a clock to the start bit.
- **Off by one in `d`.** `WAIT d` takes `d + 1` clocks. Count the one-clock instructions in the loop too.
- **Reading an input right after a pin change.** An input is two clocks old; wait at least two clocks before sampling a line that you just released.
- **Not releasing an open-drain line.** For I2C, `SETH` *releases* the line: if the pad is not open-drain (5.4), `SETH` drives it high and fights the pull-up and the other device.
- **A receiver that starts at reset.** Right after reset the input synchroniser holds 0, so an idle-high line looks like a start bit for two clocks. A receiver should first wait for the line to be high (`WAITH`) before waiting for the start bit (`WAITL`).
- **Looking for the data in the wrong place.** After eight `IN1` the received byte is in bits `[31:24]` of the RX word in LSB-first mode and in `[7:0]` in MSB-first mode (7.4).

### In brief

- Convert times to clocks, then choose `d` so each loop has the right length: `d = clocks_per_bit - (one-clock instructions in the loop) - 1`.
- A UART transmitter is twelve instructions; only three words change with the baud rate.
- Test by counting clocks statically, by running the cycle-exact model, and against a peer.
- Most bugs are an off-by-one in `d`, a missing `REGION`, or an unclaimed pad.


---

# Part IV. Protocols

## 9. Protocol recipes

Every recipe in this chapter follows the same pattern, so that you can find what you need quickly:

1. **What it is** and how the chip implements it.
2. **Pins and pad setup**: which logical pins the firmware uses, whether they are open-drain, and the `claim_pad` calls.
3. **The firmware**: which generator produces it and with which parameters.
4. **Host data format**: what each word in the TX and RX FIFOs means.
5. **Timing at 40 MHz**: the numbers that follow from the firmware.
6. **Limits and checks**: what the firmware does not do, and what evidence exists.

All firmware generators are in the `host/` directory. Each can be run directly (`python host/spi_prog.py`) to print its program, and takes the clock from the environment variable `PROTO_FCLK` (default 50 MHz; use `PROTO_FCLK=40e6` for the specified clock). Programs are loaded as described in chapter 6; the examples show only what is specific to the protocol. Words from the chip that report an *event* rather than data have bit 26 set (`EV = 0x04000000`); data words never do.

Unless stated otherwise, the claim "verified" means: the firmware ran on the chip's RTL in simulation, with the host talking only through the management link, against a peer or decoder written from the protocol's standard, and every planted bug in the firmware was caught by the tests (a *mutation* check, chapter 14).

### 9.1 Choosing pins for the recipes

The firmware generators fix which *logical* pins they use; the pin plan decides which pads those are. With the default (identity) mapping, logical pin `n` is `uio[n]`, so the table below is also the table of pads when you simply claim them.

| Protocol | Logical pins used |
|---|---|
| UART transmit | `L0` TX |
| UART receive | `L1` RX |
| SPI | `L2` SCLK, `L3` MOSI, `L4` MISO, `L5` CS |
| I2C, SMBus | `L6` SDA, `L7` SCL (both open-drain) |
| 1-Wire | `L2` DQ (open-drain) |
| JTAG | `L3` TCK, `L4` TMS, `L5` TDI, `L6` TDO (input) |
| SWD | `L0` SWCLK, `L1` SWDIO |
| CAN | `L0` bus (open-drain) |
| USB low speed | `L0` D+, `L1` D- |
| WS2812 | `L0` |
| PS/2 | `L0` CLK, `L1` DATA (both open-drain) |
| Modbus RTU | `L0` TX, `L1` RX |
| 10BASE-T | `L0` TD+ |

Because the two engines have separate logical pins, two protocols that use the same logical numbers can run together if their pads are remapped (chapter 10).

### 9.2 UART

**In plain words.** A UART is the oldest and simplest way for two devices to talk: it is how the "serial port" of a computer works. There is no shared clock, just one wire for each direction. The two sides simply agree beforehand on a speed, called the *baud rate*, which is how many bits per second travel on the wire. Think of two people who talk by switching a torch on and off at an agreed pace. When nothing is happening the torch is on (the line rests *high*). To send one letter the sender first switches the torch off for exactly one beat, which means "listen, a letter is coming" (the *start bit*). Then it sends eight on/off beats that spell the letter, and finally switches the torch on again for one beat (the *stop bit*). The receiver notices the torch going off, waits half a beat to be in the middle of each pulse, and reads the eight beats one by one at the agreed pace.

**A simple use case.** You want the chip to print "Hello" on your computer screen. You connect the chip's transmit pin to a cheap USB-serial adapter and plug the adapter into the PC. In a terminal program set to 115200 baud, every letter the chip sends appears on the screen. 115200 baud means 115 200 bits per second; since each letter needs ten bits (start, eight data, stop), the chip can send about 11 520 letters per second. The same idea works in the other direction: the chip can also *receive* letters, for example from a GPS module, which sends its position as text over a UART.

![The chip sends text to a PC through a USB-serial adapter.](images/fig_p_uart_use.svg)

![The letter H on a UART line: start bit, eight data bits (least significant first), stop bit.](images/fig_p_uart_byte.svg)

**What it is.** The classic asynchronous serial port: one wire per direction, no clock; the receiver finds each byte by its start bit and samples in the middle of each bit. 8 data bits, no parity, one stop bit (8N1), least significant bit first.

**Pins.** Transmit uses `L0` (push-pull output), receive `L1` (input). `chip.claim_pad(0, eng)` for TX; RX needs no claim (an input).

**Firmware.** The transmitter was built step by step in section 8.2. The receiver (`host/uart_rx_prog.py`, 15 words, `write_hex`) waits for the line to be idle, waits for the start bit (`WAITL`), waits half a bit time and checks that the line is still low (otherwise the edge was a glitch and the receiver goes back to waiting), waits on to the middle of data bit 0, then samples eight bits one bit time apart with `IN1`. One bit time later, in the middle of the stop bit, it checks the line: if it is high the byte is pushed to the RX FIFO; if it is low (a framing error or a *break*) the byte is pushed and the event word `EV | 1` (`0x04000001`) follows it. A break appears as the byte `0x00` followed by that event. Both programs are parameterised by `d = clocks_per_bit - 2`.

**Host data.** Transmit: write one word per byte to `TX_DATA`; the low 8 bits are sent. Receive: each word read from `RX_DATA` has the byte in bits `[31:24]` (LSB-first shifting; shift right by 24). Full duplex uses the two engines or one engine with the two programs merged.

**Timing at 40 MHz.** One bit is `d + 2` clocks. 115200 baud is 347 clocks (0.064 % fast); 9600 baud is 4167 clocks (0.008 % slow). The receiver tolerates a peer baud error of about -4.5 % to +5 %, because it re-centres on every start bit and the sampling point drifts by a fraction of a bit over ten bits. There are table values for common bauds in 8.2.

**Limits and checks.** The receiver rejects start-bit glitches shorter than half a bit, flags a missing stop bit and reports a break (`EV | 1` after the byte, see above). It does not check parity (8N1 only), and it cannot pause its peer. Verified: all bytes of a 1 KB stream, with random gaps, jitter of ±20 ns and baud-rate errors, decoded cycle-exactly against a reference model, in transmit, receive and duplex operation, at 9600 and 115200 baud; and `host/uart_rx_check_test.py` (normal frames, a framing error, a break, a 0.3-bit glitch, two glitches, four planted bugs caught).

### 9.3 SPI

**In plain words.** SPI is the usual way a chip talks to a nearby sensor, memory or display. It uses four wires, and its secret is that there is a *clock wire*: one side (the *master*, here our chip) taps a steady beat on it, like a metronome, and on every beat one bit moves in each direction at the same time. One wire (MOSI) carries the master's bits to the other chip, another wire (MISO) carries the other chip's bits back. A fourth wire, *chip select*, works like pointing at one person in a classroom: when the master pulls it low, that one chip listens and answers; all the others ignore the traffic. Because the master sets the beat, nobody needs to guess the speed, and SPI can run very fast.

**A simple use case.** A temperature sensor keeps its reading in an internal register. To read it, the chip pulls chip select low, then sends one byte on MOSI that means "give me the temperature". While the next byte's worth of beats go by, the sensor sends its two bytes of answer back on MISO. The chip pulls chip select high again and the exchange is over. Memory chips, SD cards, displays and many analogue-to-digital converters work in the same way. There is only one thing the two sides must agree on besides the wiring: the *mode*, which says whether the clock rests low or high and on which edge of the beat the data is read (there are four combinations, shown below). The sensor's data sheet says which mode to use.

![The chip (master) reads a sensor over four SPI wires.](images/fig_p_spi_use.svg)

![One SPI byte in mode 0: the master sends 0xA5 while the slave answers 0x3C.](images/fig_p_spi_wave.svg)

![The four SPI modes differ in where the clock rests and which edge is used to read the data.](images/fig_p_spi_modes.svg)

**What it is.** A synchronous bus with four wires: a clock `SCLK` from the master, data `MOSI` (master to slave) and `MISO` (slave to master), and a chip select `CS` (active low). There are four *modes* (clock polarity CPOL and phase CPHA) that say on which clock edge each side changes and samples data. The chip can be the master or the slave, in any mode, with 1 to 32 bits per frame and either bit order.

**Pins.** `L2` SCLK, `L3` MOSI, `L4` MISO, `L5` CS. As master the engine drives SCLK, MOSI and CS and reads MISO; as slave it reads SCLK, MOSI and CS and drives MISO. All push-pull (the slave releases MISO when not selected).

**Firmware.** `host/spi_prog.py`: `master(mode, bits, lsb, h)` and `slave(mode, bits, lsb)` return the word lists. `mode = 2 * CPOL + CPHA`; `bits` is 1 to 32; `lsb` selects the bit order; `h` is the master's half-period parameter. (`python host/spi_prog.py` prints every variant.) The master is 17 words; the slave is 18 words (16 for CPHA = 1).

**Host data.** One FIFO word per frame (CS low to high). Transmit word: for MSB-first `value << (32 - bits)`, for LSB-first `value`. Received word: for MSB-first `word & mask`, for LSB-first `word >> (32 - bits)`. The master starts a frame when it finds a word in its TX FIFO; if the FIFO is empty it parks with CS high. The slave must have its reply word in the TX FIFO *before* CS falls (SPI has no way for a slave to wait), so queue it in advance.

**Timing at 40 MHz.** Master: the SCLK period is `2h + 5` clocks, so `h = 4` gives 13 clocks (3.08 MHz) and `h = 0` the fastest, 5 clocks (8 MHz; works with an ideal slave). The lead phase is `h + 2` clocks, the idle phase `h + 3`, and CS falls `h + 2` clocks before the first edge. The master samples MISO as the synchroniser delivers it, one clock before its own sampling edge, so the slave's clock-to-output delay must be shorter than `h + 1` clocks. Slave: SCLK half period of at least 4 clocks (CPHA = 0), i.e. SCLK up to 5 MHz, or 5 clocks (CPHA = 1), 4 MHz; CS must fall at least 6 clocks (CPHA = 0) or 1 clock (CPHA = 1) before the first edge and stay high at least 4 clocks between frames. The slave updates MISO 3 to 5 clocks after the shift edge.

**Limits and checks.** The slave and the UART receiver cannot pause their peer; the sustained rate is bounded by the management link's word rate (4.8), not by the protocol timing. Verified: 312 cases including all four modes, both bit orders, 1 to 32 bits per frame, minimum timings, jitter, on the engine and on the full chip, with 64 planted bugs caught.

### 9.4 I2C

**In plain words.** I2C ("eye-squared-see") lets one chip talk to many others using only *two* wires, which is why it is everywhere on circuit boards. One wire is the clock (SCL), the other carries the data (SDA), and both are shared by every device. It works like houses on a street: the master shouts an *address* ("number 0x48!"), everybody hears it, but only the device with that address answers. After every byte the receiver says "got it" by pulling the data wire low for one beat (the *acknowledge*, or ACK). If nobody answers, the master knows nothing lives at that address. Every conversation begins with a *start* signal and ends with a *stop* signal, which are special moves of the two wires that cannot happen in ordinary data.

Because several devices share the same wires, nobody is allowed to push a wire *high*; devices may only pull it *low* or let go, and small *pull-up resistors* bring it high again. This is called *open-drain*, and it is why two devices can never fight over the wire.

**A simple use case.** A small memory chip (an EEPROM) stores your settings. To save a value the chip sends: start, the memory's address and "write", the position in the memory where the value goes, the value itself, stop. The memory acknowledges each byte. To read it later the chip sends the position, then repeats the start with "read" and the memory sends the value back. The same two wires could also read a temperature sensor at another address in between. The chip supports the three common speeds: 100 kHz (standard), 400 kHz (fast) and 1 MHz (fast-mode plus).

![One chip talks to a memory and a sensor over two shared wires; the pull-up resistors hold both wires high.](images/fig_p_i2c_use.svg)

![One I2C write transaction: start, address 0x50 with a write bit, acknowledge, the data byte 0xA5, acknowledge, stop.](images/fig_p_i2c_wave.svg)

**What it is.** A two-wire bus with a data line `SDA` and a clock line `SCL`, both open-drain with external pull-ups. A master starts a transfer (START), sends a 7-bit address and a read/write bit, and then bytes, each followed by an acknowledge bit from the receiver; a STOP ends the transfer. A slave may hold `SCL` low to slow the master (*clock stretching*). The chip implements the master and the slave.

**Pins and pad setup.** `L6` SDA and `L7` SCL, both **open-drain**:

```python
chip.claim_pad(6, eng, od=True)
chip.claim_pad(7, eng, od=True)
```

You need external pull-ups of 2.2 kΩ to 10 kΩ to 3.3 V on both lines. In open-drain mode `SETH` releases a line and `SETLO` pulls it low; the engine can never drive a 1. After releasing `SCL` the firmware waits (`WAITH`) until the line really is high, which absorbs clock stretching and slow rise times.

**Firmware.** `host/i2c_prog.py`. `master(khz, f_clk, timeout_us=25000)` is 76 words for 100, 400 or 1000 kHz; the delays follow the I2C-bus specification (UM10204) minimums with two clocks of margin, and each period is padded to the nominal speed. `slave()` is 108 words. `master_pec(khz, f_clk)` (118 words) adds SMBus packet error checking (9.5). Every wait for the bus is bounded by `timeout_us` (default 25 ms, the SMBus limit): the idle check at the start, the wait for SCL to rise after a release (clock stretching) and the wait at START and STOP. When the limit passes, the master lets go of SDA and SCL, pushes the event `EV | 4` (`0x04000004`) and drops the queued words up to the next one that starts with S. The wait is a counted loop of three clocks per round (`JPH`, `SUB`, `JCC`), so the limit is accurate to a few clocks and a slave that stretches within the limit is not affected.

**Master host data.** One TX word per byte, shifted out most significant bit first, so the flags sit in the top bits:

| Bits | Field | Meaning |
|---|---|---|
| `[31]` | S | send a START (or repeated START) before this byte |
| `[30:22]` | slot | the 9 bits driven: to write, `{data, 1}` (the 1 releases the acknowledge slot); to read, `{0xFF, 0}` for ACK or `{0xFF, 1}` for NACK |
| `[21]` | C | check the acknowledge: on a NACK, send STOP, push the event `0x04000003` and discard queued words until one with S |
| `[20]` | P | send STOP after this byte |

One RX word per byte: `[8:0] = {sampled byte, sampled ack}`. After a STOP the master discards TX words without S (no byte can be sent on an idle bus). The helper `transaction(addr, wr=[...])` or `transaction(addr, rd=n)` builds the words for a whole transfer; chain two with `stop=False` on the first to get a repeated START:

```python
import i2c_prog as ip
words = ip.transaction(0x50, wr=[0x00, 0x10])               # write address 0x0010 to an EEPROM
words += ip.transaction(0x50, rd=4)                          # then read four bytes (STOP at the end)
chip.send_words(0, words)
data = [w >> 1 & 0xFF for w in chip.recv_words(0, len(words))]   # each RX word: [8:0] = {byte, ack}
```

**Slave host data.** TX FIFO word 0 is the slave's own 7-bit address; then one word per byte the master reads. RX words: written data `0x000` to `0x0FF`; events `EV | 0x100 | address_byte` (the address matched), `EV | 0x200 | nack` (a read byte was sent), `EV | 1` (STOP), `EV | 2` (repeated START). A non-matching address is not acknowledged, and the slave ignores the bus until the next START. The slave follows the bus: it needs no timing parameter, finds START and STOP by watching `SDA` while `SCL` is high, and holds `SCL` low at byte boundaries (to wait for the host).

**Timing at 40 MHz.** The firmware is generated for the clock, so each speed meets every minimum of UM10204: at 400 kHz, `SCL` low at least 1300 ns, high at least 600 ns, set-up and hold times at least 600 ns, bus-free time at least 1300 ns; at 1 MHz (Fm+) 500 ns and 260 ns. The master is verified up to the maximum rise times of the specification (1000 ns at 100 kHz, 300 ns at 400 kHz, 120 ns at 1 MHz).

**Limits and checks.** Verified: 60 cases for the master and 45 for the slave, at all three speeds, against bus models written from UM10204, with clock stretching, repeated START, NACK handling, every single-bit wrong address and 32 planted bugs caught. The master supports 7-bit addressing only.

### 9.5 SMBus

**In plain words.** SMBus is a cousin of I2C that was designed for the "housekeeping" parts of a computer: reading the battery of a laptop, the temperature of a processor, the speed of a fan. It uses the same two wires, but has stricter rules so that devices from different makers always understand each other. Its most useful extra is an optional *checksum byte* at the end of a conversation, called the PEC (packet error check). It is like the "total" that bookkeepers write under a column of numbers: if one digit was copied wrongly, the total will not match, and you know to throw the column away.

**A simple use case.** A laptop asks its battery "how full are you?". The laptop sends the battery's address, a command that means "charge level", and the battery answers with the number. Together with its answer the battery sends the checksum. The laptop calculates the checksum of what it received and compares: only if they match does it trust the number. That matters, because a corrupted number could make the laptop shut down although the battery is full, or keep running until the battery is empty.

![An SMBus transaction: the last byte before the stop is a checksum of everything sent before it.](images/fig_p_smbus_pec.svg)

SMBus is I2C with stricter timing and an optional *packet error check* (PEC): a CRC-8 byte at the end of each transaction. `i2c_prog.master_pec()` (118 words) is the I2C master with three flags added to the low half of the TX word: bit 13 `CRC_RST` (reset the CRC before this byte), bit 15 `PEC_SEND` (the eight data bits are replaced by the CRC so far: this is the PEC byte of a write), bit 14 `PEC_CHK` (after this received byte the CRC over everything including it must be zero, otherwise the event `EV | 0x10` is pushed). The CRC is CRC-8 with polynomial `0x07`, initial value 0, no reflection, fed with every byte of the transaction including the address bytes; the CRC unit works while `SCL` is held low, so the bus timing is that of the plain master. Pins, speeds and word format are as in 9.4. Verified: 23 cases including a flipped PEC bit, 7 planted bugs caught.

### 9.6 Modbus RTU

**In plain words.** Modbus is the "common language" of factories, buildings and power installations. A controller (the *master*) asks, one device (a *slave*) answers. Imagine a manager with a walkie-talkie calling a room of workers: "Worker two, what is your counter reading?" Everyone hears the question, but only worker two answers, and nobody speaks until the manager has finished. The questions and answers are short, fixed messages made of a handful of bytes. The version used here, *RTU*, sends them as plain binary bytes over a serial line (a UART), usually on a two-wire cable called RS-485 that can be up to about a kilometre long and connect dozens of devices. A message ends when the line has been quiet for a moment (3.5 character times), and each message ends with a two-byte checksum (a CRC) so that a garbled message is simply ignored.

**A simple use case.** A building has an electricity meter on every floor. A controller wants to know how much energy floor 2 has used. It sends a request: "device 2, function 3 (read registers), start at register 0, read 10 of them, checksum". Meter 2 recognises its own number, checks the checksum, and replies with its ten values and its own checksum. The other meters stay silent. The chip can take either role: it builds and sends requests (and computes the checksum with its CRC unit) or listens, checks the checksum of what arrives, and tells the host whether each message was intact.

![A controller reads the meters of a building over one shared RS-485 cable.](images/fig_p_modbus_use.svg)

![A Modbus request frame, byte by byte.](images/fig_p_modbus_frame.svg)

**What it is.** A request/response protocol over a serial line (often RS-485). A frame is the address, a function code and data, followed by a CRC-16 (low byte first); frames are separated by a silence of at least 3.5 character times. The line is 8N1 UART; a character is 11 bit times in Modbus' counting, so the silence is 38.5 bit times.

**Pins.** `L0` TX (engine 0), `L1` RX (engine 1) by default; the receive pin is a parameter. For RS-485 an external transceiver converts the levels, and its direction pin is a further output you drive from firmware or from the host.

**Firmware.** `host/modbus_prog.py`: `modbus_tx(cpb)` and `modbus_rx(cpb)`, with `cpb` the clocks per bit (347 at 115200 baud and 40 MHz; `modbus_prog.CPB` gives the value for the current clock, `CPB19200` for 19200 baud).

**Host data.** Transmit: per frame the words `[N, b0, ..., bN-1]` (the low 8 bits of each word are payload bytes). The engine sends the N bytes, then the CRC low and high bytes, then waits 3.5 characters before taking the next frame. Receive: every received byte arrives as a plain word (0 to 255); after 3.5 characters of silence the engine pushes one event word `EV | ok << 8 | count`, where `ok` is 1 when at least four bytes arrived and the CRC over all of them, CRC included, is zero.

**Limits and checks.** The CRC comes from the CRC unit (CRC-16/MODBUS: polynomial `0x8005`, initial `0xFFFF`, reflected input and output). Verified against the textbook frame `01 03 00 00 00 0A C5 CD`, baud errors of ±2 %, bad CRC and short frames, with 10 planted bugs caught.

### 9.7 1-Wire

**In plain words.** 1-Wire does what its name says: all the talking happens on a *single* data wire (plus ground). That is possible because the message is carried by *how long* the wire is held low. Imagine a one-lane road where one person (the master) may start every conversation and the road is normally clear. A *short* beep means "1", a *long* beep means "0". To ask a question, the master sends a series of beeps; to get an answer, it makes one short beep to start and the device either keeps the road blocked (an answer of 0) or lets it go (an answer of 1) at a precisely timed moment. Every 1-Wire device carries a unique 64-bit serial number from the factory, so many devices can share the same wire: the master can address one by its number, or ask "who is out there?".

**A simple use case.** You want to measure the temperature in several places (a freezer, a room, a pipe) with a single long cable. You attach three digital temperature sensors (for example the popular DS18B20) to the same wire, with one pull-up resistor. The chip sends a reset beep, and every sensor answers "present". The chip then calls out sensor 1's serial number, tells it to measure, and later reads the result: 9 bytes, the last of which is a checksum that the chip verifies with its CRC unit. Then it does the same for sensor 2 and 3. The sensors can even draw their power from the data wire, so two wires are enough.

![Three sensors share a single data wire with one pull-up resistor.](images/fig_p_onewire_use.svg)

![How the length of the low pulse carries the message: reset, write 1, write 0 and read.](images/fig_p_onewire_slots.svg)

**What it is.** A single-wire bus (plus ground) with one master and several devices, all open-drain with one pull-up. Everything is done with pulses of defined length: a *reset* pulse and the devices' *presence* answer, then *slots* of about 60 µs for each bit. A 1 is a short low pulse, a 0 is a long low pulse, and in a read slot the device holds the line low for a 0 and releases it for a 1.

**Pins.** `L2` DQ, open-drain: `chip.claim_pad(2, eng, od=True)`. An external pull-up of about 4.7 kΩ to 3.3 V is required.

**Firmware.** `host/onewire_prog.py`, `onewire_master()`; its timing table is in microseconds and is converted to clocks for the chip's clock.

**Host data.** One TX word per command, the command in bits `[31:28]`, data in `[7:0]`:

| Command | Meaning | Reply (RX word) |
|---|---|---|
| 1 RESET | reset pulse, then sample presence | `EV | 0x100 | presence` (1 = a device answered) |
| 2 WRITE | eight write slots, least significant bit first | none |
| 3 READ | eight read slots | the byte (0 to 255); the byte is also fed to the CRC unit |
| 4 CRC RESET | CRC register to its initial value | none |
| 5 CRC CHECK | | `EV | 0x200 | ok`, where `ok` = 1 when the CRC over everything fed since the last reset is zero |

**Timing.** Reset low 500 µs, presence sampled 70 µs after release; a slot is 70 µs; a write 1 pulls low for 6 µs, a write 0 for 60 µs; a read pulls low for 6 µs and samples 13 µs after the falling edge. The CRC is CRC-8/MAXIM (polynomial `0x31`, reflected): a ROM code or scratchpad *including* its CRC byte gives zero when intact.

**Limits and checks.** Standard speed only (no overdrive). Verified: 18 cases measured against the timing windows of the Maxim application notes, with a device model, a corrupted CRC and a missing device; 8 planted bugs caught.

### 9.8 JTAG

**In plain words.** JTAG is a "test port" built into most big chips (processors, FPGAs, memory controllers). It was invented so that factories could test circuit boards without touching them: every chip has a few extra pins that give access to a small control machine inside the chip. The pins form a *chain*, like a bucket brigade: the tester pushes bits into the first chip, the bits pass through each chip in turn, and come out of the last one back to the tester. Two more wires, a clock (TCK) and a steering wire (TMS), are shared by all chips; TMS tells each chip's internal machine what to do next (shift data, capture a value, apply it, and so on) one step per clock beat.

**A simple use case.** A board has two chips and you want to be sure the right ones were soldered on. The chip walks both JTAG machines to the "shift data" state, clocks out 32 bits per device on the return wire, and reads each device's *identity code*, a number fixed by the manufacturer and the part type. If the numbers match the data sheets, the parts are right. The very same mechanism, with different registers, lets a tester check solder joints, load a program into a chip, or start a debugger.

![The chip drives a chain of two devices: clock and steering wires are shared, the data bits travel through both.](images/fig_p_jtag_chain.svg)

![The path through the JTAG state machine used to read an identity code.](images/fig_p_jtag_tap.svg)

**What it is.** The standard test and debug bus (IEEE 1149.1) with four signals: test clock `TCK`, test mode select `TMS`, data in `TDI` and data out `TDO`. A state machine in the target (the *TAP*), driven by `TMS`, selects whether `TDI` shifts into an instruction register or a data register.

**Pins.** `L3` TCK, `L4` TMS, `L5` TDI (push-pull outputs), `L6` TDO (input).

**Firmware.** `host/jtag_prog.py`, `jtag_master(half)`; `half` is the clocks per half TCK period; the TCK period is `2 half + 2` clocks. At 40 MHz `half = 10` gives a TCK of about 1.8 MHz. The target changes `TDO` on the falling edge and the engine samples it just as TCK rises.

**Host data.** TX words, the operation in bits `[31:28]`:

| Op | Meaning | Fields |
|---|---|---|
| 1 | clock a TMS sequence | `[27:24]` n (1 to 15 clocks), `[15:0]` the TMS bits, bit 0 first; TDI = 0 |
| 2 | scan | `[15:0]` n (1 to 65535 bits), bit 16 = last (TMS = 1 on the final bit); followed by `ceil(n / 32)` words of TDI data, bit 0 of word 0 first |
| 3 | idle clocks | `[15:0]` n clocks with TMS = 0 |

A scan returns `ceil(n / 32)` RX words with the TDO bits (the first bit shifted out in bit 0 of word 0; a partial last word is right-aligned). A typical use is reading the identification register: reset the TAP (five TMS ones), go to Shift-DR, scan 32 bits, and read the IDCODE.

**Limits and checks.** Verified: 21 cases against a Verilog TAP written from IEEE 1149.1, with scans of 1 to 100 bits, pause states, TCK half periods of 3 and 40, and random walks against a Python TAP model; 4 planted bugs caught.

### 9.9 SWD

**In plain words.** SWD (serial wire debug) is a *slimmer* debug connection that ARM invented for its microcontrollers: instead of JTAG's four wires it needs two, a clock and one bidirectional data wire. In everyday life a debug probe is like the diagnostic socket of a car: you plug in a tool and can read the engine's status, stop it, look at its memory and even change its software. Here the chip is the *probe*. It always provides the clock, and the two sides take turns on the data wire: first the probe asks, then, after a short pause (the *turnaround*), the microcontroller answers. Every answer starts with a three-bit status ("OK", "wait a moment", or "fault") so that the probe knows whether to go on.

**A simple use case.** You have a new microcontroller on your desk and want to know whether it is alive. The chip sends a *line reset* (a long run of ones that wakes up the debug port), then asks for the *identification register*. The microcontroller replies with an OK and a 32-bit number that says which family it belongs to. That is the first step of every debugging or programming session: after it the probe can halt the processor, read and write its memory, and load a new program.

![The chip acts as a debug probe for a microcontroller over two wires.](images/fig_p_swd_use.svg)

![One SWD read transaction: request, turnaround, acknowledge, 32 bits of data and a parity bit.](images/fig_p_swd_packet.svg)

**What it is.** ARM's two-wire debug interface: a clock `SWCLK` from the probe and a bidirectional `SWDIO`. The chip acts as the *probe* (host) side. A transaction is a request byte (start, AP/DP, read/write, address, parity, stop, park), a turnaround, a 3-bit acknowledge from the target, and for data transfers 32 data bits with a parity bit.

**Pins.** `L0` SWCLK (output), `L1` SWDIO (push-pull, released during the target's phases).

**Firmware.** `host/swd_prog.py`. The clock half period is 25 clocks, so SWCLK is 800 kHz at 40 MHz.

**Host data.** TX words with the command in bits `[31:28]`:

| Command | Meaning |
|---|---|
| `0x1` | line reset: 56 clocks with SWDIO high; if bit 0 is set, then the JTAG-to-SWD switch sequence `0xE79E` follows, a second line reset and 8 idle clocks |
| `0x2` | transaction: `[7:0]` the eight request bits in transmission order, bit 8 = read; a write is followed by a word with the 32 data bits |
| `0x3` | idle: `[15:0]` clocks with SWDIO low |

Each transaction returns a first RX word with the acknowledge in `[2:0]` (`0b001` OK, `0b010` WAIT, `0b100` FAULT), bit 3 = the read data parity was wrong, bit 4 = a data phase was done; a read with ACK OK is followed by a second word with the 32 data bits. `request_byte(apndp, rnw, addr)` builds the request byte. Reading the debug port's identification register (DPIDR) of a Cortex-M target returns `0x0BC12477` or similar, depending on the part.

**Limits and checks.** Verified: 11 cases against a target model written from the ARM Debug Interface specification (parity, WAIT and FAULT acknowledges, line reset).

### 9.10 CAN

**In plain words.** CAN is the network inside cars, lifts and factory machines. Many control units are connected to the *same two wires* and each unit simply broadcasts its news: "engine speed is 3000". There is no address of a receiver; instead each message has a *topic number* (an identifier), and every other unit picks the messages whose topics it cares about, like people in a room who only listen when their subject is mentioned. If two units start talking at the same moment, the one with the more important (lower) topic number carries on and the other stops and tries again; this is called *arbitration* and it means the bus never jams. (This chip does not do arbitration: it is meant for a single talker or a quiet bus, as noted below.) Two ideas keep the bus reliable. First, a *dominant* bit (0) always wins over a *recessive* bit (1) on the wire. Second, every message ends with a checksum, and *every* unit that received the message correctly pulls the bus dominant for one bit to say "I got it" (the acknowledge).

**A simple use case.** In a small machine, the engine controller sends its speed every 10 milliseconds. The chip listens on the bus (through a CAN transceiver, a small chip that converts to the two-wire levels), picks up every frame, checks its checksum and acknowledges it, and hands the identifier and the up to eight data bytes to the host. In the other direction the chip can *transmit* a frame, for example a command to switch something on. To prevent long runs of equal bits (which would give the receivers no edge to synchronise with) the sender inserts an extra opposite bit after every five equal bits, a trick called *bit stuffing*; receivers remove them again.

![Several control units of a car share one two-wire bus with terminating resistors at both ends.](images/fig_p_can_use.svg)

![Bit stuffing: after five equal bits the sender inserts an opposite bit.](images/fig_p_can_stuff.svg)

![A CAN data frame: its fields in order.](images/fig_can_frame.svg)

**What it is.** The controller area network used in vehicles and industry: a two-wire differential bus with one logical wire. A dominant bit (0) overrides a recessive bit (1) on the bus. A frame is: start of frame, an 11-bit identifier, control bits (one of them, RTR, marks a *remote frame*: a request without data), 0 to 8 data bytes, a 15-bit CRC, an acknowledge slot in which every receiver that got the frame correctly pulls the bus dominant, and an end of frame. The bit stream is *stuffed*: after five equal bits an opposite bit is inserted so receivers can stay synchronised.

**Pins.** `L0`, open-drain: `chip.claim_pad(0, eng, od=True)`. The firmware drives `L0` and also *reads* logical pin 0 back to see the bus (it must, to notice that another node pulled the bus dominant in the ACK slot). With an external 3.3 V CAN transceiver, connect the pad that carries `L0` to the transceiver's TXD input, connect the transceiver's RXD output to a second input pad, and point engine input 0 at that pad with `chip.select_input(eng, 0, phys)`. The pad that carries `L0` needs a pull-up to 3.3 V.

**Firmware.** `host/can_prog.py`: `can_tx(cpb)` and `can_rx(cpb)`, where `cpb` is the clocks per bit (50 clocks is 800 kbit/s at 40 MHz; 100 is 400 kbit/s; 250 is 160 kbit/s). Bit stuffing and bit timing use the ALU, the CRC-15 uses the CRC unit, and the sample points use `WAITR`; every loop iteration is padded to exactly `cpb` clocks (the padding is computed with `Asm.arrivals`).

**Host data.** Transmit: word 0 = `{rtr[16], dlc[15:12], id[10:0]}`, then `ceil(min(dlc, 8) / 4)` data words with byte 0 in bits `[31:24]` (no data words for a remote frame, `rtr = 1`; `can_prog.host_words(id, data, dlc, rtr)` builds them). The engine waits for three recessive bit times (intermission), sends the frame, releases the bus for the CRC delimiter, samples the ACK slot, and returns one word `EV | ack` (ack = 1 if a receiver acknowledged). If the engine **loses arbitration** it returns `EV | 2` instead (see below). Receive: for each frame the engine pushes a header `EV | rtr << 18 | dlc << 12 | id`, then the data words (byte 0 in `[31:24]`, a partial last word left-aligned; none for a remote frame), then a status word `EV | 1 << 25 | err << 4 | ok` with `err` = 0 none, 1 stuff error, 2 CRC error, 3 form error, 4 unsupported frame (extended identifier). The engine drives the ACK slot dominant when CRC and delimiters are good.

**Timing and limits.** The receiver synchronises once, on the start of frame, and does not resynchronise, so it tolerates a clock difference of about ±0.3 % between sender and receiver, well inside a crystal-clock bus but not a ceramic resonator. **Arbitration.** When several nodes start together, the one with the lowest identifier must win without anyone losing a bit. While sending the identifier and the RTR bit, the transmitter reads the pad back about 0.6 to 0.7 bit times after every bit it sent *recessive*; if the bus shows *dominant*, another node is sending a lower identifier (or a data frame against this remote frame). The engine then lets go of the bus at once, drops the data words of that frame from its TX FIFO, pushes `EV | 2` (arbitration lost: send the frame again if you still want it), waits for 11 recessive bit times (the end of the winner's frame) and goes on with the next frame in its queue. This needs bit times of **50 clocks or more**. There are **no error frames, no extended identifiers, no resynchronisation of the receiver, and no monitoring of the data field** (a bit error after the arbitration field is not detected); a receiver sends no error flag after a stuff or CRC error, it only does not acknowledge. Verified: 64 cases at bit times of 50, 100 and 250 clocks, with stuffing at every field boundary and behind the CRC, the ACK slot, bad CRC, stuff and form errors, remote frames sent and received, extended frames refused cleanly, eight arbitration cases between two engines (first and last identifier bit, remote against data frame, stuff bit in the arbitration field, dropped data words), and 27 planted bugs caught. Bit times shorter than 50 clocks (above 800 kbit/s at 40 MHz) are not supported; the loop does not fit.

### 9.11 USB low speed

**In plain words.** USB is the connector you know from keyboards, mice and memory sticks. The slow version, *low speed* (1.5 Mbit/s), is what simple devices like keyboards use. Two things make USB different from the other protocols in this chapter. First, the *PC is always in charge*: a device never speaks unless it is spoken to, like a polite guest who only answers questions. Second, a device must introduce itself. When you plug in a keyboard the PC runs a short routine called *enumeration*: it asks "who are you?", the device answers with a *descriptor* (a small record saying "I am a keyboard, made by ..., I have one input"), the PC gives it an address and switches it on. After that the PC asks the keyboard over and over, many times per second, "any key pressed?", and the keyboard answers "no" or sends the key.

**A simple use case.** You want the chip to appear to a PC as a keyboard, for example to build a box of buttons that "types" letters. The chip's firmware handles the *bus* part, which needs very precise timing (bits are 667 nanoseconds long): it recognises the PC's questions and sends answers. A program on your host decides *what the device is* (the descriptors) and which key is pressed, and feeds the chip the packets to send. Splitting the job this way puts the timing-critical work in the chip and the flexible part, the "personality" of the device, in ordinary software.

![The conversation between a PC and the chip acting as a keyboard.](images/fig_p_usb_conv.svg)

![A USB low-speed packet: sync pattern, packet identifier, data, checksum and end of packet.](images/fig_usb_packet.svg)

![How data bits become the line signal: bit stuffing and NRZI encoding.](images/fig_usb_stages.svg)

**What it is.** USB at 1.5 Mbit/s as used by keyboards and mice. The bus has two data wires `D+` and `D-` and is driven differentially; data is NRZI-encoded with bit stuffing; packets begin with a SYNC pattern and a packet ID, and end with an end-of-packet condition (both lines low for two bit times). A *device* answers a *host* that polls it; to the host, the device describes itself with *descriptors* during *enumeration* (assigning an address, reading descriptors, selecting a configuration).

**What the chip does.** The chip is a *packet shuttle*. The firmware, built on the line coder, handles the *bus*: it receives and decodes SYNC, packet IDs with their check bits, tokens (address filter, endpoints 0 and 1) and SETUP data with CRC-16; it answers an IN token with the pending packet (or NAK), acknowledges SETUP and OUT data, repeats a packet on every IN until the host acknowledges it, and resets the address on a bus reset. The decisions about *what the device is* (the descriptors, the answers to requests, the key reports) are made by the host-side program `host/usb_device_host.py`, which reads the engine's SETUP events and queues the answer packets. This split puts the strict 1.5 Mbit/s timing on the chip and the rich device behaviour in software that can change.

**Pins.** `L0` D+ and `L1` D-, push-pull outputs, driven as a differential pair by the line coder. The USB 2.0 specification asks a low-speed device for a 1.5 kΩ pull-up from D- to 3.3 V (this is how the host recognises the speed) and series resistors of roughly 22 to 33 Ω in the data lines. This is guidance from the specification; the connection to a real host is part of the hardware bring-up (chapter 14), not yet exercised.

**Clock.** The line coder's bit period resets to the value for 50 MHz. At 40 MHz the firmware writes `LINE PERIOD` with `0x1AAB` = 26.67 clocks at the start of the program (done automatically by `usb_prog.py` when `PROTO_FCLK` is not 50 MHz), so the bits are 666.7 ns long.

**Host data.** The engine returns events in its RX FIFO: `0x01000000` followed by three words for a SETUP packet (the request type and request, value and index, length and CRC-16), `0x05xxxxxx` followed by three words for an OUT data packet (the header word holds the data PID in `[23:16]`, the endpoint in `[11:8]` and the byte count including the two CRC bytes in `[7:0]`; the three words are the last 12 bytes of the packet), a header word `0x03xxxxxx` when a pending packet was acknowledged, and `0x04000000` for a bus reset. The host pushes items of four words: a header (`[7:0]` the number of bytes of the packet, 1 to 11, including the packet ID and CRC; `[15:8]` the endpoint; `[23:16]` the kind; `[31:24]` = `0x03`) followed by three words with the bytes, four to a word, the first byte in the low byte of the first word. Kind 0 is a packet to send; kind 1 sets the device address.

**Using it.** The software model of a keyboard is the class `DeviceSoftware(port, HID_KEYBOARD)` in `host/usb_device_host.py`: call `dev.service()` regularly and `dev.key(0x04)` to type an "a". The test `host/usb_test.py` runs a complete enumeration (reset, device and configuration descriptors, SET_ADDRESS, SET_CONFIGURATION, HID requests) and key reports against a host model written from the USB 2.0 text, on the engine model and on the chip's RTL.

**Limits and checks.** The firmware checks the CRC-5 of every token (a token with a wrong CRC is ignored) and the CRC-16 of every data packet, passes OUT data to the host (`0x05xxxxxx`, see above; the packet is NAKed when the RX FIFO has no room for it, so no data is lost) and holds one IN packet at a time. The host-side `DeviceSoftware` keeps a queue of packets and pushes the next one when the previous one has been acknowledged, so a long answer (for example a descriptor of more than eight bytes) is delivered in several packets without the host program having to count. A SETUP drops the pending packet. Data longer than 10 bytes after the PID is not delivered in full (only the last 10 bytes are). Response timing is 2 to 7.5 bit times after the host's end of packet, as the specification requires. Verified: 54 checks on the RTL (55 on the engine model), including enumeration at host bit rates of ±1.5 %, retransmission, NAK when nothing is pending or when there is no room, no answer to a wrong address, a damaged packet or a token with a wrong CRC-5, STALL for an unsupported request, OUT data delivered with its endpoint and data toggle, and bus reset; 27 planted bugs caught.

### 9.12 WS2812 LED strips

**In plain words.** WS2812 LEDs (sold as "NeoPixels") are tiny colour LEDs with a small control chip built in. You can chain hundreds of them and control each colour individually using a *single* data wire. The trick is that the strip passes the data along like people passing notes: every LED takes the first 24 bits that reach it (that is its colour: 8 bits each of green, red and blue), and passes all the following bits to the next LED. When the line then stays quiet for about 50 microseconds, all LEDs show their colour at once. There is no clock wire, so the information is hidden in the *width of each pulse*: a pulse that stays high for about 0.4 microseconds means a 0, one that stays high for about 0.8 microseconds means a 1.

**A simple use case.** You want a strip of 60 LEDs to light up in a rainbow. The host puts 60 colour words (24 bits each) into the chip's FIFO, followed by a "latch" word. The chip sends them out one after the other with exactly the right pulse widths. This is hard for an ordinary processor because the timing must be accurate to a fraction of a microsecond; it is easy for this chip, because every instruction takes a known number of clocks (at 40 MHz the pulse for a 0 is exactly 16 clocks high and 34 low, for a 1 it is 32 high and 18 low).

![A strip of LEDs on one data wire: each LED keeps the first 24 bits and passes the rest on.](images/fig_p_ws2812_chain.svg)

![How a 0 and a 1 are encoded as pulse widths, and how a colour is built from 24 bits.](images/fig_p_ws2812_bits.svg)

**What it is.** Addressable RGB LEDs on a single data wire. Each LED takes 24 bits (green, red, blue, most significant bit first) and passes the rest on; the bit value is encoded in the *pulse width* within a 1.25 µs bit cell: a 0 is a short high pulse (about 0.4 µs) followed by a long low, a 1 is a long high pulse (about 0.8 µs) followed by a short low. A low period of more than 50 µs latches the data into the LEDs.

**Pins.** `L0`, push-pull. The data input of the strip is usually 5 V logic: use a level shifter or a strip that accepts 3.3 V.

**Firmware.** `host/ws2812_prog.py`, `ws2812()`; the pulse widths are converted from nanoseconds to clocks for the clock in use. At 40 MHz the bit cell is 50 clocks (1.25 µs): a 0 is high for 16 clocks (400 ns) and low for 34 (850 ns); a 1 is high for 32 clocks (800 ns) and low for 18 (450 ns).

**Host data.** One TX word per LED: bits `[31:8]` are the 24 colour bits in the order the strip wants (`G7..G0 R7..R0 B7..B0`), bits `[7:0]` are zero (`led_word(g, r, b)` builds it). A word with bit 0 set (`LATCH_WORD = 1`) holds the line low for 60 µs to latch the data.

**Limits and checks.** The gap between two LEDs' words adds about 0.1 µs to the last low time, within the strip's tolerance. Verified: 15 cases including 24-bit walking patterns, 60-LED strips and random frames, with each bit width checked against the datasheet windows; planted bugs in bit order, pulse width and latch are caught.

### 9.13 PS/2

**In plain words.** PS/2 is the round-plug connector of older PC keyboards and mice, and it is still found in industrial equipment because it is so simple. It has two wires: a clock and a data wire. The unusual feature is that the *keyboard makes the clock*, tapping its own beat while it sends, and the PC reads one data bit at every falling edge of that clock. Each key code is sent as a little frame of 11 bits: a start bit, eight data bits, one *parity* bit and a stop bit. The parity bit is a safety check: the sender makes the number of ones in the data plus parity odd, so the PC can notice if a single bit was damaged. The PC has the last word: if it wants the keyboard to stop talking (or wants to send it a command, such as "switch on the lights") it holds the clock wire low, and the keyboard waits.

**A simple use case.** You want the chip to behave like a keyboard for an old PC or a control panel, for example to send a fixed text when a button is pressed. When a key is pressed a real keyboard sends a *scan code*; for the letter "A" that is the byte 1C, and when the key is released it sends F0 followed by 1C. The chip's firmware takes care of the electrical frame, with its 40 microsecond clock phases, the parity bit and the "wait if the PC holds the clock" rule. Your host program decides which codes to send.

![The chip plays the role of a keyboard connected to a PC.](images/fig_p_ps2_use.svg)

![One PS/2 byte, the key code 1C, in an 11-bit frame.](images/fig_p_ps2_frame.svg)

**What it is.** The keyboard and mouse interface of the PC: a clock `CLK` and a data line `DATA`, both open-drain. The *device* (keyboard) generates the clock; the *host* can inhibit the device by holding the clock low and can send a command by pulling data low. A frame is 11 bits: start (0), eight data bits LSB first, odd parity, stop (1).

**What the chip does.** It implements the *device* side (`host/ps2_prog.py`, `ps2_device()`): the link layer. The device's behaviour (scan codes, answers to host commands) is software on the host.

**Pins.** `L0` CLK and `L1` DATA, both open-drain: `claim_pad(0, eng, od=True)`, `claim_pad(1, eng, od=True)`.

**Behaviour and host data.** Device to host: push a byte (the low 8 bits of a TX word); the firmware waits until the bus is idle, then sends the 11-bit frame with 40 µs clock low and 40 µs clock high (12.5 kHz), data changing 20 µs before the clock falls. If the host pulls the clock low during the frame (inhibit), the device stops, releases the data line and sends the whole byte again when the bus is idle; there are 500 µs between bytes. Host to device: the host holds the clock low for at least 100 µs, pulls data low and releases the clock; the engine then clocks the 11 bits in, samples data in the middle of each clock-low phase, pulls data low in a 12th clock (acknowledge) and pushes one RX word: `[7:0]` the byte, `[8]` parity error, `[9]` framing error.

**Limits and checks.** Timing windows follow the IBM PS/2 interface description (clock low and high 30 to 50 µs, data setup 5 to 25 µs). Verified: 29 cases with a keyboard model on the host side, including inhibit and retry, with 8 planted bugs caught.

### 9.14 10BASE-T Ethernet (transmit)

**In plain words.** Ethernet is the network cable of every office. The original version, *10BASE-T*, sends 10 million bits per second over two twisted pairs of wire, one pair for each direction. It has two ideas that are worth knowing. First, the signal carries its *own clock*: every bit is sent as a change of voltage *in the middle of the bit* (a change from low to high means 1, from high to low means 0). A receiver can therefore tell when each bit starts just by watching the signal, with no extra clock wire. Second, data travels in *frames*: a fixed pattern at the start that lets the receiver lock on, the address of the receiver and of the sender, the data (at least 46 bytes), and a 32-bit checksum at the end. A network card silently drops any frame whose checksum is wrong. Every 16 milliseconds an idle station sends a 100-nanosecond "link pulse", which is how the card on the other side knows that a cable is connected and turns its link light on.

**A simple use case.** The chip should report a sensor value to a laptop. You connect the chip's output pin, through a small inverter chip and a "magnetics" module with an RJ45 socket, to the laptop's network port. The chip sends a frame addressed to everybody ("broadcast") with the value in the data field. The laptop shows the link light, and a network analyser program such as Wireshark displays the frame. This chip only *transmits*: it cannot receive frames, so it cannot answer pings; it works like a one-way radio. It needs the 40 MHz clock, because then every half bit is exactly two clocks long (50 nanoseconds).

![The chip sends Ethernet frames to a laptop through an inverter and a network transformer.](images/fig_p_eth_use.svg)

![How bits are sent (a change in the middle of each bit) and what a frame contains.](images/fig_p_eth_manchester.svg)

**What it is.** The original twisted-pair Ethernet at 10 Mbit/s. Data is *Manchester coded*: every bit has a transition in the middle of its 100 ns cell, a 1 as a rising transition and a 0 as a falling transition (IEEE 802.3 convention). A frame is a preamble (seven bytes `0x55`), a start-frame delimiter (`0xD5`), destination and source addresses, a type or length, a payload (at least 46 bytes), and a 32-bit frame check sequence (CRC-32), each byte least significant bit first. Between frames the line idles, and every 16 ms (8 to 24 ms) a station sends a 100 ns *normal link pulse* to show it is present.

**What the chip does.** The chip *transmits*: it sends a complete, pre-built frame and the link pulses. It does not receive. Transmission needs the **40 MHz clock**, at which a Manchester half bit (50 ns) is exactly two clocks. (At 50 MHz it would be 2.5 clocks, an uneven pattern with 10 ns of jitter.) No hardware was added for this: the transmitter is pure firmware.

**How.** The key observation: `OUT1 0` shifts one bit to the pin and takes one clock, so `OUT1 0` followed by any other one-clock instruction is exactly one symbol (half bit) of two clocks, and that other instruction can do housekeeping in the same two clocks. The OSR is loaded with 24 symbols at a time and shifted out LSB first:

```
OUT1 0 ; SETL 21          symbol 0 of a block: the loop counter is set in its second clock
OUT1 0 ; DJNZ loop        symbols 1 .. 21 (the two-instruction loop is one symbol per round)
OUT1 0 ; LDI r1, next     symbol 22: the next block's 24 symbols into a register
OUT1 0 ; RPUT OSR, r1     symbol 23: the OSR now holds the next block, and the next OUT1 follows at once
```

Each block is eight instructions, and a frame of 72 bytes on the wire (preamble, delimiter and a 64-byte frame) is 48 blocks, 1152 symbols, 57.6 µs. With the setup the program is 396 words, so it needs most of the shared memory (the other engine can use words 396 to 511 at most). After the frame the line returns to idle low, stays idle for at least the inter-frame gap (the firmware uses 12 µs, the minimum is 9.6 µs), sends one 100 ns link pulse (four clocks), waits out the link-pulse period, and repeats.

**Pins.** `L0` is `TD+`, push-pull. A real Ethernet port needs *two* wires (`TD+` and `TD-`, the inverse), an isolation transformer (a "magnetics" module with an RJ45 jack) and series resistors. The chip's single pin cannot be inverted by the pin manager, so `TD-` has to come from an external inverter (for example a 74HC04 gate). This is a low-cost transmitter that works with many network cards in practice; it does not claim to be a compliant 10BASE-T transmitter.

**Host.** `host/eth_prog.py`: `eth_tx(frame, gap_ns=12000, nlp_ns=16000000)` builds the program for a frame; `host/eth10.py` has the frame builder (`build_frame(dst, src, ethertype, payload)`, which pads to 46 bytes and appends the FCS) and the reference Manchester encoder and decoder. Load the program at origin 0 on engine 0 and it transmits by itself; no FIFO traffic is needed.

**Limits and checks.** The frame is fixed in the program; to change the payload, generate and load a new image. A frame generator inside the chip (a Manchester mode of the line coder) would remove this limit but needs a hardware change that this design does not contain. The test `host/eth_test.py` runs the firmware on the full chip at 40 MHz and checks, on the pad waveform, that the symbols decode to exactly the frame that was sent, the FCS is right, every edge lies on the 50 ns grid within 1 ps, at least 9.6 µs of idle follows each frame, and the link pulse is 100 ns wide at the requested period; eight planted bugs (bad FCS, short preamble, wrong bit order, wrong polarity, an odd symbol, a short gap, a wide pulse, a fast pulse) are all caught.

### In brief

- Every protocol is a firmware generator plus a host data format; the chip's hardware is the same for all.
- Open-drain protocols (I2C, SMBus, 1-Wire, PS/2, CAN) need `claim_pad(..., od=True)` and external pull-ups.
- Event words carry bit 26 (`0x04000000`). Most data words are small numbers and never have that bit, but the UART receiver returns each byte in bits `[31:24]`, so a byte with bit 2 set looks like an event by bit 26 alone: tell them apart by the low 24 bits (zero for a received byte, non-zero for the event `0x04000001`).
- The per-protocol timing follows from the clock: the generators take it from `PROTO_FCLK`.

---

## 10. Running two protocols at once

The two engines run independently, so the chip can speak two protocols at the same time. This chapter shows how to plan and run such a combination, using everything from chapters 5 and 6. The example is small enough to read in one go: engine 0 transmits UART bytes while engine 1 receives UART bytes on another pin.

### 10.1 The plan

Four things must be decided, in this order.

**1. Pads.** Each protocol uses some logical pins; the pin manager decides which pads they are. The two protocols must not need the same pad. When both engines want the same logical pin number, remap one of them (5.2). Write the plan down:

| Pad | Owner | Logical pin | Used for |
|---|---|---|---|
| `uio[0]` | engine 0 | `L0` | UART transmit (output) |
| `uio[1]` | engine 1 | `L1` (input) | UART receive (input, no claim needed) |

**2. Memory.** Choose non-overlapping origins. The transmitter is 13 words and the receiver 10; engine 0 at origin 0 and engine 1 at origin 256 is the simplest layout. `plan([img0, img1], concurrent=[(img0, img1)])` checks it before the chip is touched.

**3. Order of loading.** An engine can be loaded while the other runs, as long as the images do not overlap: a word is accepted only if no *running* engine's window contains it, and the host write uses the memory port of an engine that is held.

**4. Data.** Each engine has its own FIFOs and the host serves both. Both protocols' words travel over the same management link, so its word rate (4.8) is shared between them.

### 10.2 The example

The transmitter `uart_tx` is the one of section 8.2. The receiver waits until the line is idle (high), waits for the start bit, moves to the middle of the first data bit, samples eight bits one bit time apart, and pushes the received byte:

```python
import asm as A

def uart_rx(d, w):                      # d = clocks per bit - 2, w = 1.5 bits - 4
    a = A.Asm()
    a.REGION()
    a.CFG(in_pin=1, isr_msb=0)          # IN1 samples L1, least significant bit first
    a.label("top")
    a.WAITH(1)                          # first wait for the line to be idle (high) ...
    a.WAITL(1)                          # ... then for the start bit
    a.SETL(8)                           # eight data bits
    a.WAIT(w)                           # to the middle of data bit 0
    a.label("bit")
    a.IN1(d)                            # sample a bit, hold d + 1 clocks
    a.DJNZ("bit")                       # (d + 2 clocks per bit)
    a.PUSH()                            # the byte is in bits [31:24] of the ISR
    a.JMP("top")
    return a
```

At 40 MHz and 115200 baud, `d = 345` and `w = round(1.5 * 347) - 4 = 517`. Running both together:

```python
tx_img = Image.from_asm("tx", uart_tx(345),        origin=0)     # engine 0
rx_img = Image.from_asm("rx", uart_rx(345, 517),   origin=256)   # engine 1
plan([tx_img, rx_img], concurrent=[(tx_img, rx_img)])

chip.claim_pad(0, 0)                    # uio[0] -> engine 0 (the UART transmit pin)
chip.start(0, tx_img)
chip.start(1, rx_img)

chip.send_words(0, [0x48, 0x69])        # transmit "Hi" on uio[0]
words = chip.recv_words(1, 2)           # bytes received on uio[1]
received = [w >> 24 for w in words]
```

On the chip simulation at 40 MHz this ran as written: the decoder reads `H i` on `uio[0]` with correct framing, and a stimulus of `A B` on `uio[1]` arrives as the RX words `0x41000000` and `0x42000000` (each byte in bits `[31:24]`) while the transmitter is running.

### 10.3 What the chip guarantees

The two engines do not interfere with each other: each has its own registers, FIFOs, loop counter and pins. They share only the memory (partitioned by windows) and the management link. A fault in one engine does not stop the other; either can be stopped without affecting the other; both can be stopped at once with the HOLD pin. Because pins change only while their owner is held (5.5), starting or reloading one protocol never disturbs the pads of the other.

The simulation suites exercise combinations on the full chip: a UART transmitter and receiver running together under random host behaviour (aborted frames, noise, a slow host), and an SPI master with an I2C master at 100, 400 and 1000 kHz while the management link is busy; in all of them each protocol's waveform stays exact while the host works.

### In brief

- Plan pads, memory, loading order and data flow before writing code.
- Engines are independent; they share only the memory (windows) and the management link.
- `plan(..., concurrent=...)` checks the memory layout before the chip is touched.


---

# Part V. Instruments

## 11. The logic analyser

The chip contains a logic analyser: a recorder that watches 16 signals every clock and keeps a history of what they did, around an event you choose. It answers the question every protocol developer asks: *what did the pins actually do?* It works without any external equipment and reads out through the management link, as a waveform file you can open in a viewer.

![The logic analyser workflow, from configuration to the waveform on screen.](images/fig_la_workflow.svg)

### 11.1 What it records

Every system clock the analyser samples 16 *channels*. It stores them in a **ring buffer** of 256 words. A ring buffer overwrites its oldest content when it is full, so it always holds the most recent history; a **trigger** decides *when* to stop, so that the buffer contains the time before the trigger (the cause) and after it (the effect).

A capture goes through four states:

![Logic analyser states.](images/fig_la_states.svg)

| State | Meaning |
|---|---|
| Idle | not recording |
| Armed | recording into the ring, waiting for the trigger |
| Triggered | the trigger fired; recording the *post-trigger* part |
| Done | the buffer is frozen and ready to read |

You *arm* the analyser; it records; when the trigger fires it records a little more (the post-trigger amount you set) and stops.

### 11.2 Channels

![The sixteen analyser channels.](images/fig_la_channels.svg)

| Channel | Signal |
|---|---|
| 0 to 7 | `uio[0]` to `uio[7]` |
| 8 to 12 | `ui_in[3]` to `ui_in[7]` |
| 13 | engine 0 is running |
| 14 | engine 1 is running |
| 15 | the engines' trigger line (set by `RPUT TRIG`, 7.9; the OR of both engines) |

The channels pass through the same two-flip-flop synchroniser as an engine's inputs, so what the analyser shows is exactly what an engine's `IN1` or `WAITH` would see, with the same two-clock delay. Channels 13 and 14 let you see when a program started and stopped relative to the pins; channel 15 is a marker your firmware can set to flag an event of its own.

### 11.3 Two ways to record

**Change mode** (the default) stores one word per *change*: when any channel changes, a word is written holding the new channel values and the number of clocks since the previous word. A quiet line costs nothing, so 256 words can cover a very long time when little happens, or a few microseconds of a busy bus. If nothing changes for 65 535 clocks the analyser writes an *overflow word* (the same values, with the delta field `0xFFFF`) so that long quiet periods are not lost.

![Word formats of the two modes.](images/fig_la_words.svg)

| Mode | Word format |
|---|---|
| Change | `[31:16]` the 16 channel values after the change, `[15:0]` clocks since the previous word (`0xFFFF` = overflow word) |
| Sample | four samples of eight channels per word: `[7:0]` sample 0, `[15:8]` sample 1, `[23:16]` sample 2, `[31:24]` sample 3, the oldest sample in the lowest byte |

**Sample mode** records at a fixed rate: every `DIV` clocks it takes one sample of eight channels (channels 0 to 7, or 8 to 15, chosen by a bit in `CONFIG`), four samples to a word. Use it when you want a uniform time axis, or when something changes on *every* clock (a fast clock line), where change mode would fill the buffer in 256 clocks. The time span is `256 words x 4 samples x DIV` clocks: with `DIV = 1`, 1024 clocks (25.6 µs at 40 MHz).

### 11.4 Triggers

The trigger decides which moment the recording is centred on. Five types:

| Type | Fires when |
|---|---|
| Manual | you write the trigger bit (or never: the buffer then just keeps the latest history) |
| Pattern | `(channels & mask) == (value & mask)`: a combination of levels, for example "SDA low and SCL high" (an I2C START) |
| Rising edge | the chosen channel goes from 0 to 1 |
| Falling edge | the chosen channel goes from 1 to 0 |
| Software | channel 15 (the engines' trigger line) rises: a program's own `RPUT TRIG` |

After the trigger the analyser records *post-trigger* data and then stops. You limit that with two numbers: `post_words` (stop after that many more words) and `post_clk` (stop after that many clocks). It stops at whichever comes first; a value of 0 means "no limit of that kind"; both zero stops in the trigger clock itself. The position of the trigger in the buffer is reported, so the viewer can show it.

The ring is written continuously from the moment you arm, so the buffer always holds history *before* the trigger. With a post-trigger amount of 40 words in a 256-word ring, the buffer holds up to 216 words of history and 40 words of consequence.

![The ring buffer and the position of the trigger.](images/fig_la_ring.svg)

### 11.5 Registers

The analyser has its own register window at `0x0300` (word index `a = address[7:2]`). It needs frame v2 for the buffer readout.

| Address | Name | Access | Fields |
|---|---|---|---|
| `0x0300` | CTRL | W | `[0]` arm (restart the capture), `[1]` manual trigger |
| | | R | `[1:0]` state (0 idle, 1 armed, 2 triggered, 3 done), `[2]` full, `[3]` wrapped, `[15:8]` write pointer, `[23:16]` trigger position (the index of the first post-trigger word) |
| `0x0304` | CONFIG | R/W | `[0]` sample mode, `[1]` sample channels 15:8 (else 7:0), `[4:2]` trigger type (0 manual, 1 pattern, 2 rise, 3 fall, 4 software), `[8:5]` trigger channel |
| `0x0308` | PATTERN | R/W | `[31:16]` value, `[15:0]` mask |
| `0x030C` | DIV | R/W | sample period in clocks (sample mode) |
| `0x0310` | POST | R/W | `[31:16]` `post_clk`, `[15:0]` `post_words` |
| `0x0314` | TRIGCNT | R | clocks since the previous word at the trigger clock (the exact time of the trigger within the last interval) |
| `0x0318` | PTR | R/W | read pointer of `DATA` |
| `0x031C` | DATA | R | the buffer word at `PTR`, then `PTR` advances by one (frame v2; reads `BUSY` while a capture is running) |
| `0x0320` | TS | R | the 32-bit clock counter |

`CONFIG`, `PATTERN`, `DIV` and `POST` cannot be written while a capture is running (armed or triggered). The IRQ status bit 8 and the debug view 6 (5.7) show when a capture is complete.

### 11.6 Capturing from Python

`host/la_host.py` wraps the registers:

```python
from la_host import LogicAnalyserHost

la = LogicAnalyserHost(chip)                                    # chip: a ChipHost / ShmemHost using frame v2
la.configure(trig="rise", chan=0, post_words=40)                # trigger on a rising edge of uio[0]
la.arm()
# ... start the protocol, cause the event ...
la.wait_done()                                                  # polls until the state is "done"
changes, length = la.waveform()                                 # [(clock, 16-bit channel value)] and the capture length
```

`configure` takes `mode` (`"change"` or `"sample"`), `div`, `sel` (which half of the channels in sample mode), `trig` (`"manual"`, `"pattern"`, `"rise"`, `"fall"`, `"sw"`), `mask`, `value`, `chan`, `post_words` and `post_clk`. `read_buffer()` returns the raw words oldest first (a wrapped ring is unrolled starting at the write pointer), costing one management frame per word.

### 11.7 Viewing the capture

The script `host/la_capture.py` does the whole sequence and writes a **VCD file** (value change dump), a standard waveform format that every waveform viewer opens, for example GTKWave:

```
python host/la_capture.py --port COM5 --trig rise --chan 0 --post-words 40 --out capture.vcd --gtkwave
python host/la_capture.py --sim --demo --out capture.vcd        # a self-contained demo in simulation
```

The signals are named `uio_0` to `uio_7`, `ui_in_3` to `ui_in_7`, `run0`, `run1` and `trigger`. One time unit in the VCD is one system clock (25 ns at 40 MHz). Open the file in the viewer, select the signals you want and zoom in. Because the time axis is exact clocks, you can measure a protocol directly: the distance between two edges in clocks is the number your firmware chose.

![A capture in the viewer.](images/fig_la_capture_example.png)

### 11.8 Marking events from firmware

A capture is most useful when it is centred on something your program decides is interesting. Two instructions help:

- `RPUT TRIG, rs` sets the trigger line from bit 0 of a register. Setting it to 1 at the start of byte 7 and clearing it afterwards puts a marker on channel 15, and with the *software* trigger type the capture is centred on that moment.
- `TSTAMP rd` reads the 32-bit clock counter. A program that measures the time between two events subtracts two readings; the host can compare them with the analyser's `TS` register.

```python
a.LDI(0, 1)
a.RPUT("TRIG", 0)          # the marker goes high ...
# ... the interesting part of the protocol ...
a.LDI(0, 0)
a.RPUT("TRIG", 0)          # ... and low again
```

### 11.9 Limits

- Sixteen channels, a ring of 256 words. Change mode stores *changes*, so a dense waveform (a 10 MHz clock for a few microseconds) fills the buffer in 256 changes; use sample mode for that.
- The analyser sees pins after the synchroniser, so edges are time-stamped two clocks late relative to the pad. Every channel has the same delay, so *relative* timing is exact.
- The readout needs frame v2 and costs one management frame per word, so reading all 256 words takes about 10 ms at the maximum SPI clock.
- The post-trigger amount is limited by the ring: a post-trigger of 256 words leaves no history.

### In brief

- The analyser records 16 channels into a 256-word ring and stops a chosen time after a trigger.
- Change mode stores one word per change, sample mode stores four samples per word at a fixed rate.
- Triggers: manual, pattern, rising or falling edge, or software from the firmware's `RPUT TRIG`.
- `la_capture.py` writes a VCD file for GTKWave; time in the file is in system clocks.

---

# Part VI. Reference

## 12. Clock and timing

Because an engine counts clocks and nothing else, the clock frequency is the one number that turns firmware into real time. This chapter states the clock the chip is specified for, shows how every time in the manual follows from it, and says what to change if you run at another clock.

### 12.1 The specified clock

The chip is specified for a **40 MHz** system clock (25 ns period). This is the clock the design is timed for: the physical design flow checks every path at the slowest corner (low supply voltage and high temperature) and the longest path is about 20 ns, so 40 MHz is met with margin. Any *lower* clock works unchanged, because the chip contains no analogue circuits and no clock-dependent timing other than the clock itself; only the meaning of a clock count in seconds changes. A *higher* clock is not specified.

The most important consequence of 40 MHz is that it is an even multiple of several protocol rates, which makes the arithmetic exact:

| Quantity | Clocks at 40 MHz |
|---|---|
| clock period | 25 ns |
| 1 µs | 40 clocks |
| I2C 1 MHz period | 40 clocks |
| CAN 1 Mbit/s bit | 40 clocks |
| WS2812 bit cell (1.25 µs) | 50 clocks |
| 10BASE-T half bit (50 ns) | 2 clocks (exact) |
| USB low speed bit (666.7 ns) | 26.67 clocks (line coder period `0x1AAB`) |
| UART 115200 baud bit | 347.2 clocks (347 used: 0.064 % fast) |

### 12.2 Time is counted in clocks

Everything in the chip that takes time is a number of clocks. `WAIT d` waits `d + 1` clocks, a bit loop is `d + 2` clocks, the line coder's period is a number of clocks with eight fractional bits. A clock count means the same on every clock rate; it is the *time* that scales. So:

- a firmware image is correct for exactly one clock rate (for the rate it was generated for);
- to use another clock, regenerate the firmware: the generators in `host/` take the clock from the environment variable `PROTO_FCLK` (in Hz) or a parameter;
- the *structure* of every program is unchanged; only a few delay operands differ.

![How the clock rate scales times.](images/fig_clock_scaling.svg)

### 12.3 What to adjust at another clock

| Where | What to do |
|---|---|
| Firmware generators | regenerate with the new clock (`PROTO_FCLK=...`): the UART, SPI, I2C, CAN, 1-Wire, WS2812, PS/2, Modbus and USB generators take it into account |
| Line coder bit period | write `LINE PERIOD = round(256 x f_clk / bit_rate)`; the receiver tolerates ±1.5 % |
| Management SPI clock | at most `f_clk / 16` (each phase at least 8 system clocks): 2.5 MHz at 40 MHz |
| Time-based numbers in your own code | convert nanoseconds to clocks with `clocks = ns x f_clk / 10^9` |

### 12.4 Rates and limits per protocol (at 40 MHz)

| Protocol | Rate or timing | Limit |
|---|---|---|
| UART | any baud: bit = `round(40e6 / baud)` clocks | receiver tolerates about -4.5 % to +5 % baud error |
| SPI master | SCLK = 40 MHz / (2h + 5): 3.08 MHz at `h = 4`, up to 8 MHz at `h = 0` with an ideal slave | slave's clock-to-output must be below `h + 1` clocks |
| SPI slave | SCLK up to 5 MHz (CPHA = 0) or 4 MHz (CPHA = 1) | CS fall to first edge at least 6 clocks (CPHA = 0) |
| I2C | 100 kHz, 400 kHz, 1 MHz | all UM10204 minimums met; master only 7-bit addressing |
| CAN | bit time in clocks (verified 50, 100, 250 clocks: 800, 400, 160 kbit/s) | arbitration and remote frames yes; no error frames, no extended identifiers; bits under 50 clocks do not fit |
| USB low speed | 1.5 Mbit/s | one IN packet pending in the firmware (the host software queues more) |
| 1-Wire | standard speed | no overdrive |
| WS2812 | 800 kbit/s | |
| JTAG | TCK = 40 MHz / (2 half + 2): 1.8 MHz at `half = 10` | |
| SWD | 800 kHz | |
| PS/2 | 12.5 kHz | device side only |
| 10BASE-T | 10 Mbit/s transmit | no receive; needs exactly 40 MHz |

### 12.5 The management link versus the clock

The management link is sampled by the system clock, so it limits itself: SCLK at most `f_clk / 16` (2.5 MHz at 40 MHz), and the data rate of FIFO traffic is one 32-bit word per frame. The protocol *timing* is never affected by the link, because an engine stalls rather than depending on the host; the link only limits the *throughput* of a stream that has to be fed continuously. At 40 MHz a v2 frame takes about 38 µs, so a stream of words from the host is limited to about 26 000 words per second per direction: more than enough for UART at 115200 baud (11 520 bytes per second), but a limit for a continuous 1 Mbit/s CAN or SPI stream, which has to be preloaded in bursts of four words or run from instructions rather than data. Even for UART the margin is finite: a full-duplex 115200 baud stream needs the host to serve both FIFOs once per byte time (3470 clocks, 87 µs, at 40 MHz), and every retried frame on a noisy link costs another 38 µs. In the project's stress test, in which the host deliberately aborts and corrupts a large share of its frames, a duplex 115200 baud stream at 40 MHz loses a few percent of the received bytes (the loss is detected). Keep the link clean (short, grounded wires, frame v2) and, for duplex traffic on a noisy link, choose a lower baud rate: every halving of the baud rate doubles the host's time per byte.

---

## 13. Troubleshooting

A systematic approach saves time: work from the outside in, so that each step rules out a layer (power and clock, then the management link, then the program, then the pins, then the protocol). This chapter gives the order of checks and, for each symptom, the likely causes. Section 5.7 (debug views) and chapter 11 (the logic analyser) provide the instruments.

### 13.1 First checks

1. **Power and clock.** 3.3 V present, 40 MHz on `clk`, `rst_n` high after reset. Probe `uo_out[2]` with the debug view 0 selected (`ui_in[7:5]` = 0): the *heartbeat* blinks at about 1.2 Hz when clock and reset work. A static line means no clock, or the chip held in reset.
2. **Management link.** Read STATUS (any frame returns it). `0x80` is healthy.
3. **Registers.** Read the ID (`0x50454D31`) and write and read back the scratch register.
4. **The program.** Read `CTRL` for halted, fault and the program counter.
5. **The pins.** Look at the physical pads with a logic analyser or oscilloscope; check `VIOL` and the pin configuration registers.

![Troubleshooting the link.](images/fig_troubleshoot_link.svg)

### 13.2 No response on the management link

| Symptom | Likely cause | What to do |
|---|---|---|
| STATUS reads `0x00` | chip in reset, or MISO stuck low, or `CS_N` not reaching the chip | check `rst_n` (high), the `CS_N` wire, the heartbeat; probe MISO |
| STATUS reads `0xFF` | MISO floating or stuck high | check the MISO wire and ground |
| STATUS correct but ID wrong | the frame is not understood (wrong op, byte order), or SPI mode wrong | confirm mode 0 (clock idles low, sampled on the rising edge), MSB first, 7-byte frame, big-endian fields (v1) |
| ID correct, writes ignored | a rejected access (the `err` bit in the next STATUS) | check the address and value; read the result code in v2 |
| Works at low SPI speed, fails at high | SCLK too fast for the chip's sampling | stay at or below 2.5 MHz; shorten and ground the wires |
| Intermittent garbage | noise on the link | use v2 frames (CRC, retry); twist ground with the clock wire; slow down |
| v2: `ERRCNT` rising | CRC, length or sequence errors | the library retries; check the wires; `resync2()` after another host used the chip |

Use the debug views (5.7) when the link is dead: view 1 and 2 show the last byte the chip received over SPI, which tells you whether the bytes arrive at all.

### 13.3 Wrong or garbled data

- **A register reads a different value than you wrote.** Several registers have reserved bits that must be written as zero (a write with a reserved bit set is rejected); others, like `ERRCNT`, clear on write.
- **FIFO words repeated or missing.** In v1 a push is dropped silently when the FIFO is full, and a pop returns 0 when empty: use `send_words` and `recv_words`, which check. In v2 the result code says `BUSY`.
- **Bytes shifted in an RX word.** The byte of a receive word is in `[31:24]` for LSB-first shifting; shift down.

### 13.4 The program does not start, stops or faults

| Symptom | Likely cause |
|---|---|
| `RUN` bit stays 0 | `HOLD` pin high (`ui_in[3]`), or the write was refused (read the error flag) |
| Engine halts at once | the program contains `HALT` early; or a data word was executed as an instruction after the program ended |
| Fault, program counter at the first word | `REGION` invalid (base not below limit, limit above 512) |
| Fault, program counter somewhere in the program | a jump left the window, or a reserved opcode: compare the word at that address with the assembler listing |
| `chip.start` reports a window mismatch | the image was linked for a different origin than it was loaded at |
| Engine runs but nothing happens at the pad | the pad was not claimed for the engine, or the engine's `DIRO` was not executed; check `VIOL` |
| Engine waits for ever at the start | `PULL` with an empty TX FIFO: the host has not sent data; or `WAITL`/`WAITH` for a signal that never comes (the I2C master gives up after 25 ms and pushes `EV \| 4`) |

### 13.5 Protocol problems

1. **Capture it.** Use the logic analyser (chapter 11) with a trigger on the first edge, and measure the real pulse widths in clocks.
2. **Compare with the plan.** The widths must equal the numbers you computed: `d + 1` for a wait, `d + 2` for a bit loop. An error of one clock is almost always a miscounted instruction in the loop.
3. **Open-drain lines that never go high.** The pull-up is missing or too weak, or the pad is not configured open-drain, or a device holds the line.
4. **Everything works in simulation, nothing on the board.** Check the voltage levels, the pull-ups, the wiring and the polarity of every signal; check that the clock on the board is 40 MHz, not the 50 MHz the firmware tables were once generated for.
5. **Timing off by a constant factor.** The firmware was generated for another clock: regenerate it for the board's clock.

### 13.6 Reproducing a problem in simulation

Every program can be run on the chip's simulation, which is cycle-exact: `proto_lib.run` returns the pad waveform with exact times, and the decoders in `proto_lib` read UART frames and other formats from it. If the simulation and the board disagree, the fault is outside the chip (wiring, levels, loads, the peer device); if they agree, the fault is in the program.

### 13.7 When asking for help

Give: the commit or version of the host library, the clock frequency, the firmware generator and its parameters, the pin plan, the `STATUS` byte and the `CTRL` register of each engine, the `VIOL` and `IRQ` registers, and a logic-analyser capture of the pins around the problem.


---

## 14. How the chip was verified

This chapter says what has been checked, with what evidence, and how you can repeat the checks. It also states plainly what has *not* been checked, because a user needs to know where the evidence ends.

### 14.1 The layers of verification

A single test can only show that a design agrees with the test author's idea. The verification is therefore built in layers that check each other:

![The layers of verification.](images/fig_verification_layers.svg)

1. **Block testbenches.** Each block of the RTL (program counter, delay and loop counters, shifters, FIFO, ALU, CRC unit, line coder, pin block, control unit, memory interface, management link, logic analyser) has a self-checking testbench with directed and random cases. Run with `run_tests.ps1` or `run_tests.sh`.
2. **A cycle-exact model with differential testing.** `host/isa_model.py` is an independent model of an engine, written from the instruction-set definition. `host/isa_diff_test.py` generates random programs and compares the RTL and the model *every clock*; a single wrong bit on a pin or in a register in any clock is a failure. A second version does the same for the shared-memory chip with both engines.
3. **Protocol suites against independent peers.** For each protocol the firmware runs on the chip's RTL against a peer or decoder written from the protocol's standard (UM10204 for I2C, IEEE 1149.1 for JTAG, USB 2.0, ISO 11898 for CAN, the Maxim notes for 1-Wire, IEEE 802.3 for Ethernet, and so on). These models share no code with the firmware, so agreement is meaningful. The suites run both on a bare engine and on the *full chip* with the host talking only through the management link.
4. **Planted-bug (mutation) tests.** A test that always passes proves nothing. Every suite is also run against deliberately broken copies of the design or the firmware, and must *fail* on each. A planted bug that is not caught is a hole in the test. The caught counts are in the table below.
5. **Formal proofs.** For properties where "no test found a counterexample" is not enough (a pad is never driven by a non-owner; no frame changes state unless complete and correct), unbounded proofs with SymbiYosys cover all inputs and all times (14.3).
6. **Lint and synthesis checks.** The RTL passes a strict lint (Verilator, no warnings) and synthesises without unmapped cells or latches.
7. **Physical design checks.** The layout is checked for design-rule violations, layout-versus-schematic agreement, antenna violations and the Tiny Tapeout precheck; timing is analysed at three corners; the gate-level netlist runs the cocotb test (14.5).
8. **Hardware.** UART transmit and receive have run on an FPGA development board (DE0-Nano). Silicon does not exist yet; the plan for FPGA and silicon bring-up of every protocol is in `docs/HARDWARE_TEST_PLAN.md`.

### 14.2 Simulation results

The complete simulation regression (`host/regress.py`, 71 suites in six phases: block testbenches, every protocol suite on a bare engine, the same suites on the full chip through the management link, relocated firmware images, remapped pins, and the shared-memory chip with the logic analyser) was run with the specified 40 MHz clock (`PROTO_FCLK=40e6`: 25 ns testbench clock, firmware tables generated for 40 MHz). The result: **70 of 71 suites pass completely**. The remaining suite, `workload`, passes 54 of its 55 cases. The one exception is the stress case "duplex 256 B, host all": a full-duplex UART at 115200 baud while the host aborts and corrupts management frames at random. At 40 MHz the management link, even at its fastest clock ratio, cannot always keep the receive FIFO drained under that abuse, and 10 of 256 received bytes are lost (the loss is detected, not silent). The same case passes at 50 MHz, where a byte takes 25 % more clocks. Section 12.5 states the consequence for the host: serve a fast duplex UART with a clean link, or use a lower baud rate.

Counts of passing cases in the protocol suites at 40 MHz: SPI 312 of 312, I2C master 60 of 60, I2C slave 45 of 45, SMBus 23 of 23, Modbus 26 of 26, 1-Wire 18 of 18, JTAG 21 of 21, SWD 11 of 11, USB 45 of 45 (on the RTL), WS2812 15 of 15, PS/2 29 of 29, line coder 1221 of 1221 checks, 10BASE-T transmit 9 of 9.

The planted bugs caught, by suite:

| Suite | Planted bugs caught |
|---|---|
| ALU | 30 of 30 |
| Line coder | 16 of 16 |
| Management frame v2 | 20 of 20 |
| Logic analyser unit | 12 of 12 |
| Shared memory (differential test) | 16 of 16 |
| USB firmware | 18 of 18 |
| SPI | 64 of 64 |
| I2C master and slave | 32 of 32 |
| SMBus | 7 of 7 |
| Modbus | 10 of 10 |
| 1-Wire | 8 of 8 |
| JTAG | 4 of 4 |
| CAN | 27 of 27 |
| PS/2 | 8 of 8 |
| 10BASE-T transmit | 8 of 8 |
| Formal proofs and the chip-top wiring check | 70 of 70, and 5 of 5 |

### 14.3 Formal proofs

Nine unbounded proofs (SymbiYosys, `abc pdr` engine) pass on the current RTL, built with the chip's settings (shared memory and logic analyser). Each is also run against planted bugs.

| Proof | Statement |
|---|---|
| `pin_mgr` | only the owning engine reaches a pad, through its remap; an open-drain pad is never driven high; owner code 3 never appears; reset leaves nothing owned; pin settings change only on a register write |
| `fifo` | the FIFO is equivalent to an ideal queue of depth 4: no word lost, duplicated or reordered; `full`, `empty` and the output are always right |
| `mgmt` | a pin configuration is applied only with the pin manager's consent; a memory write is issued only when the shared memory accepts the address; every state change (RUN, memory write, START, FIFO push or pop, any pin-manager or logic-analyser write) follows a complete, intact frame; HOLD stops both engines and RUN cannot be set while it is active |
| `engine` | a held or reset engine drives no pin, in the same clock in which its run bit falls |
| `imem_shared` | a running engine only executes words fetched from inside its window; no host write reaches memory through a running engine's port or inside a running window; the window and its lock behave as specified |
| `region_go` | `REGION` takes effect only when the engine is unlocked and the window is valid |
| `delay_counter` | a load of `d` makes `busy` high for exactly `d` clocks, `last` in the final one |
| `loop_counter` | `DJNZ` counts down by one, holds, and saturates at 0 |
| `pc_reg` | `next_pc` is exactly the value the program counter takes at the next edge; priority reset, jump, advance, hold |

The proofs `pin_mgr`, `mgmt` and `engine`, together with a check that the chip connects these blocks as the proofs assume (`formal/top_wiring.py`), give this statement for the protocol pads in the RTL: **a pad is driven only for a running engine that owns it, with settings that arrive in complete, intact management frames, and an open-drain pad is never driven high**, for any SPI input and any program. It says nothing about external wiring or voltages. The logic analyser, the ALU, the CRC unit and the line coder are not formally proved. The exact statement and its limits are in `formal/README.md`.

### 14.4 Lint and synthesis

The RTL has no lint warnings under Verilator's strict settings. Synthesis (Yosys) maps to about 24 000 standard cells (plus the SRAM macros) with no latches and no unmapped cells.

### 14.5 Physical design and gate level

The design is built with the Tiny Tapeout flow (LibreLane, IHP SG13 CMOS5L). For the final configuration the flow reports no routing design-rule violations, no layout-versus-schematic mismatches, no antenna violations, hold timing met at every corner, and setup timing that closes at about 20 ns at the slowest corner (low supply, high temperature): a margin over the 25 ns period of 40 MHz. The Tiny Tapeout precheck passes and the gate-level netlist passes the cocotb test, in the project's GitHub workflow.

### 14.6 Repeating the checks

```
./run_tests.ps1                                  # block testbenches (Linux: bash run_tests.sh)
python host/regress.py --jobs 8                  # the whole regression, 1 to 3 hours; add PROTO_FCLK=40e6 for 40 MHz
python host/regress.py --only spi_test,i2c_test  # chosen suites
bash formal/run_formal_linux.sh                  # the formal proofs (needs sby, yices, boolector)
python3 formal/formal_mutants.py                 # planted bugs against the proofs
python host/rtl_mutate.py --n 150                # automatic planted bugs in the RTL against the testbenches
```

`host/regress.py` writes one log per suite and a table `summary.md`. A suite passes when its process exits with 0, prints no `FAIL`, `MISSED` or `COMPILE FAIL`, and its last result line says `PASS`. Run suites that share build folders one at a time or let `regress.py` order them; two copies of the same suite running at once overwrite each other's files.

### 14.7 Known limits

Collected from the recipes, for one place to look:

- **No silicon, little hardware.** Everything above is simulation, formal analysis and layout analysis. Only UART has run on an FPGA board. Behaviour of real pads, real peers and real connectors is not yet measured.
- **Management link.** SCLK at most `f_clk / 16`; the host's word rate (about 26 000 words per second per direction at 40 MHz) limits continuously streamed data, never protocol timing. A fast full-duplex UART under heavy link errors can exceed it (12.5).
- **UART.** No parity (8N1 only); glitches of less than half a bit are rejected, a low stop bit or a break is reported with `EV | 1`.
- **CAN.** Arbitration (transmit) and remote frames work; no error frames, no extended identifiers, no monitoring of the data field; receiver synchronises once per frame (±0.3 % clock tolerance); bit times shorter than 50 clocks do not fit.
- **USB low speed.** One IN packet pending in the firmware (the host queues more); only the last 10 bytes of an OUT packet are delivered; 256 words of firmware: no room for further features.
- **10BASE-T.** Transmit only; the frame is fixed per program; `TD-` is external.
- **Timeouts.** The I2C and SMBus masters give up after 25 ms (event `EV | 4`). The other programs (SPI slave, UART receive, 1-Wire, ...) still wait for ever for a signal that never comes (the host can hold the engine).
- **Management frame v1** has no CRC or sequence number; use v2 on anything but a short, clean wire.

---

# Appendices

## Appendix A. Register map

All addresses are 16 bits, word aligned. Frame v1 fields are big endian, v2 little endian.

**Identity and link** (read-only unless stated)

| Address | Name | Content |
|---|---|---|
| `0x0000` | ID | `0x50454D31` ("PEM1") |
| `0x0004` | VERSION | `[15:8]` frame versions supported (2), `[7:0]` instruction-set revision (1) |
| `0x0008` | CAPABILITY | `[7:0]` engines (2), `[23:8]` instruction words (512), `[31:28]` FIFO depth (4) |
| `0x000C` | SCRATCH | read/write, 32 bits |
| `0x0010` | ERRCNT | `[7:0]` CRC errors, `[15:8]` length errors, `[23:16]` sequence errors (saturating; any write clears) |

**Engine registers.** Base `0x1000` (engine 0) or `0x2000` (engine 1).

| Address | Name | Write | Read |
|---|---|---|---|
| base + `0x000` | CTRL | `[0]` RUN (other bits 0) | `[0]` RUN, `[1]` halted, `[2]` fault, `[15:8]` pc[7:0], `[16]` pc[8] |
| base + `0x008` | REGION | none | `[8:0]` window base, `[25:16]` window limit |
| base + `0x00C` | START | program counter reset value (while held) | same |
| base + `0x200` | TX_DATA | push a word into the TX FIFO | 0 |
| base + `0x204` | RX_DATA | none | head of the RX FIFO (pops) |

**Instruction memory.** Word `w` (0 to 511) at `0x0400 + 4 w`. Writes only while an engine is held and only for words outside every running engine's window.

**Pin manager** (`0x0200` to `0x02FF`)

| Address | Name | Fields |
|---|---|---|
| `0x0200 + 4 p`, `p = 0..7` | PAD (`uio[p]`) | `[1:0]` owner (0 none, 1 engine 0, 2 engine 1), `[2]` open-drain, `[5:3]` remap |
| `0x0220` | VIOL | `[7:0]` engine 0, `[15:8]` engine 1; write 1 to clear |
| `0x0240 + 4 k`, `k = 1..7` | OPAD (`uo_out[k]`) | `[1:0]` owner, `[5:3]` remap |
| `0x0280 + 0x20 e + 4 i` | ISEL (engine `e`, logical input `i`) | `[3:0]` physical input: 0 to 7 `uio[0..7]`, 8 to 12 `ui_in[3..7]` |
| `0x02C0` | MISC | `[0]` hold_en, `[1]` reserved, `[2]` dbg_en (all reset to 1), `[6:4]` debug view, `[31:16]` IRQ mask |
| `0x02C4` | IRQ | status, write 1 to clear: 0/1 RX data e0/e1, 2/3 halted, 4/5 fault, 6 management error, 7 pin violation, 8 analyser capture done |
| `0x02C8` | INPUTS | `[7:0]` `uio` inputs, `[12:8]` `ui_in[7:3]`, `[13]` HOLD active |

**Logic analyser** (`0x0300` to `0x03FF`): see section 11.5.

## Appendix B. Opcode table

The instruction word is `{opcode[31:27], operand[26:0]}`. Opcode 31 is reserved and faults. "Clocks" is the execution time: 1 unless stated; *block* means it waits for its condition.

| Op | Mnemonic | Operand | Effect | Clocks |
|---|---|---|---|---|
| 0 | `NOP` | none | nothing | 1 |
| 1 | `WAIT d` | `[26:0]` d | hold | d + 1 |
| 2 | `JMP a` | `[7:0]` a, `[11]` a8 | jump | 1 |
| 3 | `HALT` | none | stop, halted flag | none |
| 4 | `SETL n` | `[15:0]` n | loop counter = n | 1 |
| 5 | `DJNZ a` | `[7:0]` a, `[11]` a8 | decrement; jump if not zero | 1 |
| 6 | `PULL` | none | OSR = TX FIFO word | 1 + block |
| 7 | `PUSH` | none | RX FIFO = ISR; ISR = 0 | 1 + block |
| 8 | `OUT1 d` | `[26:0]` d | pin = OSR bit, shift | d + 1 |
| 9 | `IN1 d` | `[26:0]` d | ISR shifts in the pin | d + 1 |
| 10 | `SETH p` | `[2:0]` p | pin p output = 1 | 1 |
| 11 | `SETLO p` | `[2:0]` p | pin p output = 0 | 1 |
| 12 | `DIRO p` | `[2:0]` p | drive pin p | 1 |
| 13 | `DIRI p` | `[2:0]` p | release pin p | 1 |
| 14 | `WAITH p` | `[2:0]` p | wait until pin p is high | 1 + block |
| 15 | `WAITL p` | `[2:0]` p | wait until pin p is low | 1 + block |
| 16 | `CFG v` | `[2:0]` out_pin, `[5:3]` in_pin, `[6]` OSR MSB first, `[7]` ISR MSB first | configure shifters | 1 |
| 17 | `JPH p, a` | `[10:8]` p, `[7:0]` a, `[11]` a8 | jump if pin p high | 1 |
| 18 | `JPL p, a` | `[10:8]` p, `[7:0]` a, `[11]` a8 | jump if pin p low | 1 |
| 19 | `JPO a` | `[7:0]` a, `[11]` a8 | jump if next OSR bit is 1 (shifts) | 1 |
| 20 | `PUSHI v` | `[26:0]` v | RX FIFO = v | 1 + block |
| 21 | `LDI rd, imm` | `[26:24]` rd, `[23:0]` imm | R[rd] = imm | 1 |
| 22 | `ALU f, rd, src` | `[26:23]` f, `[22:20]` rd, `[19:17]` rs, `[16]` use_imm, `[15:0]` imm | R[rd] = R[rd] f src | 1 |
| 23 | `JCC c, a` | `[10:8]` c, `[7:0]` a, `[11]` a8 | conditional jump | 1 |
| 24 | `RGET rd, src` | `[2:0]` rd, `[6:4]` src | R[rd] = source | 1 (+ stall) |
| 25 | `RPUT dst, rs` | `[2:0]` rs, `[6:4]` dst | destination = R[rs] | 1 (+ stall) |
| 26 | `WAITR rs` | `[2:0]` rs | hold | R[rs] + 1 |
| 27 | `CRC cop, rs` | `[26:24]` cop, `[2:0]` rs | CRC unit operation | 1 |
| 28 | `LINE lop, rs` | `[26:24]` lop, `[2:0]` rs | line coder operation | 1 |
| 29 | `REGION` | `[8:0]` base, `[18:9]` limit | set the memory window (once per run) | 1 |
| 30 | `TSTAMP rd` | `[2:0]` rd | R[rd] = clock counter | 1 |

Sub-operations: ALU functions 0 to 12 (7.6); `JCC` conditions 0 to 7 (7.3); `RGET` sources 0 to 7 and `RPUT` destinations 0 to 4 (7.5); `CRC` operations 0 to 6 (7.7); `LINE` operations 0 to 5 (7.8). Reserved sub-operations fault.

## Appendix C. Pin tables

**Chip pins**

| Pad | Direction | Default function | Can an engine use it? |
|---|---|---|---|
| `clk` | in | system clock | no |
| `rst_n` | in | reset | no |
| `ui_in[0]` | in | management SCLK | no |
| `ui_in[1]` | in | management MOSI | no |
| `ui_in[2]` | in | management CS_N | no |
| `ui_in[3]` | in | HOLD | yes, input (clear `hold_en`) |
| `ui_in[4]` | in | reserved | yes, input |
| `ui_in[7:5]` | in | DBG_SEL | yes, inputs (clear `dbg_en`) |
| `uo_out[0]` | out | management MISO | no |
| `uo_out[1]` | out | IRQ | yes, output |
| `uo_out[7:2]` | out | debug view | yes, outputs |
| `uio[7:0]` | in/out | none (`P0` to `P7`) | yes, input, push-pull or open-drain output |

**Physical input numbers** (for the input select): 0 to 7 = `uio[0]` to `uio[7]`; 8 to 12 = `ui_in[3]` to `ui_in[7]`.

**Firmware pin conventions** (logical pins; Chapter 9): UART `L0` TX, `L1` RX; SPI `L2` SCLK, `L3` MOSI, `L4` MISO, `L5` CS; I2C `L6` SDA, `L7` SCL; 1-Wire `L2`; JTAG `L3` TCK, `L4` TMS, `L5` TDI, `L6` TDO; SWD `L0`, `L1`; CAN `L0`; USB `L0`, `L1`; WS2812 `L0`; PS/2 `L0`, `L1`; 10BASE-T `L0`.

## Appendix D. Result codes, events and error flags

**Management result codes (frame v2):** 0 OK, 1 BUSY, 2 bad address, 3 bad value, 4 not allowed, 6 bad op.

**STATUS byte:** `[7]` alive, `[6]` err, `[5:4]` RUN e1 e0, `[3:2]` tx_full e1 e0, `[1:0]` rx data e1 e0.

**Event words** (bit 26 set, `EV = 0x04000000`): I2C NACK `EV | 3`, I2C master time limit `EV | 4`, UART framing error / break `EV | 1`, USB OUT data `0x05xxxxxx`, I2C slave events `EV | 0x100 | addr`, `EV | 0x200 | nack`, `EV | 1` STOP, `EV | 2` repeated START, SMBus PEC error `EV | 0x10`, 1-Wire `EV | 0x100 | presence` and `EV | 0x200 | ok`, CAN `EV | ack` (transmit), `EV | 2` (transmit: arbitration lost), `EV | rtr << 18 | dlc << 12 | id` and `EV | 1 << 25 | err << 4 | ok` (receive), Modbus `EV | ok << 8 | count`.

**CAN receive error codes:** 0 none, 1 stuff, 2 CRC, 3 form, 4 unsupported frame (extended identifier).

**SWD acknowledge:** `0b001` OK, `0b010` WAIT, `0b100` FAULT.

**IRQ status bits:** see `0x02C4` in Appendix A.

## Appendix E. Script index

Run all commands from the repository root. Set `PROTO_FCLK=40e6` first (3.6).

| Script | What it does | Typical use |
|---|---|---|
| `run_tests.ps1`, `run_tests.sh` | compile and run every block testbench | check the tools; after a change to `src/` |
| `host/chip_host_demo.py` | guided tour of the management link in simulation | learn the link |
| `host/fpga_bringup.py --sim` or `--port P` | first checks of a chip: alive, ID, scratch, programs, blink | first contact with hardware |
| `host/chip_host.py` | library: `ChipHost`, `SimLink` | imported by your scripts |
| `host/shmem_host.py` | library: `Image`, `plan`, `ShmemHost` | loading programs |
| `host/serial_link.py`, `host/pico_bridge.py` | link to the Pico bridge; the program on the Pico | real-hardware link |
| `host/asm.py` | assembler | writing programs |
| `host/proto_lib.py` | run a program on the simulated chip and decode the pins | testing programs (8.3) |
| `host/la_capture.py`, `host/la_host.py` | capture with the on-chip analyser; write VCD | chapter 11 |
| `host/spi_prog.py`, `i2c_prog.py`, `uart_workload.py`, `uart_rx_prog.py`, `modbus_prog.py`, `onewire_prog.py`, `jtag_prog.py`, `swd_prog.py`, `can_prog.py`, `usb_prog.py`, `ws2812_prog.py`, `ps2_prog.py`, `eth_prog.py` | firmware generators; run one to print its program | chapter 9 |
| `host/spi_test.py`, `i2c_test.py`, `i2c_slave_test.py`, `smbus_test.py`, `modbus_test.py`, `onewire_test.py`, `jtag_test.py`, `swd_test.py`, `can_test.py`, `usb_test.py`, `ws2812_test.py`, `ps2_test.py`, `eth_test.py`, `line_coder_test.py` | per-protocol test suites against peer models | repeat a verification |
| `host/isa_diff_test.py`, `host/isa_model.py` | cycle-exact model and differential test | chapter 14 |
| `host/regress.py` | the whole regression | chapter 14 |
| `host/rtl_mutate.py` | automatic planted bugs in the RTL | chapter 14 |
| `host/usb_device_host.py`, `host/usb_host.py` | the software of the USB device; a USB host model | 9.11 |
| `host/eth10.py` | 10BASE-T reference (frame, FCS, Manchester) | 9.14 |
| `formal/run_formal_linux.sh`, `formal/formal_mutants.py` | formal proofs and their planted bugs | 14.3 |

## Appendix F. Glossary

| Term | Meaning |
|---|---|
| **ALU** | arithmetic and logic unit: the part of an engine that calculates |
| **Bit-banging** | producing a protocol by setting pins from a program |
| **CRC** | cyclic redundancy check: a checksum that detects transmission errors |
| **Dominant / recessive** | the two bus states of CAN: dominant (0) overrides recessive (1) |
| **Engine** | one of the two small processors in the chip |
| **FIFO** | first-in, first-out queue; here 4 words, between host and engine |
| **Frame (management)** | one register access over the SPI link: 7 bytes (v1) or 12 (v2) |
| **HOLD** | the pin that stops both engines and releases their pins |
| **Image** | a program together with the memory address (origin) it is linked for |
| **ISR / OSR** | input / output shift register of an engine |
| **Logical pin** | the pin number (`L0` to `L7`) a program uses; mapped to a pad by the pin manager |
| **Management link** | the SPI connection through which the host controls the chip |
| **Manchester coding** | a code with a transition in the middle of every bit (Ethernet) |
| **NRZI** | non-return-to-zero inverted: a 0 toggles the line, a 1 keeps it (USB) |
| **Open-drain** | an output that can only pull low or release; needs a pull-up |
| **Origin** | the memory word where a program's first instruction sits |
| **Pad** | a physical connection of the chip |
| **Pin manager** | the block that connects logical pins to pads |
| **Push-pull** | an output that drives both high and low |
| **Region / window** | the range of memory words an engine may execute |
| **Stuffing (bit)** | inserting an extra bit after a run of equal bits so receivers stay in step |
| **SPI** | serial peripheral interface: a four-wire synchronous bus |
| **Synchroniser** | two flip-flops that make an external signal safe to use; delays it by two clocks |
| **TAP** | test access port: the state machine of a JTAG device |
| **VCD** | value change dump: a standard waveform file format |

## Appendix G. Quick reference

**Timing:** instruction = 1 clock; `WAIT d`, `OUT1 d`, `IN1 d` = `d + 1`; bit loop `OUT1 d` + `DJNZ` = `d + 2`; `d = clocks_per_bit - (one-clock instructions in the loop) - 1`; inputs are 2 clocks old. At 40 MHz: 1 clock = 25 ns, 1 µs = 40 clocks.

**Link:** SPI mode 0, MSB first; SCLK at most 2.5 MHz at 40 MHz. v1 frame 7 bytes (`01`/`02`, address, data); v2 frame 12 bytes (`80`/`81`/`82`, seq, address, data, CRC-16). STATUS first: `0x80` = alive.

**Bring-up:** STATUS `0x80`; ID `0x50454D31`; scratch `0xA5A5A5A5` round trip.

**Load and run:** hold (`CTRL = 0`), write words at `0x0400 + 4 w`, `START`, `CTRL = 1`; or `chip.start(eng, image)`. First instruction `REGION`.

**Pins:** `claim_pad(p, eng, od=False, logical=None)`; `select_input(eng, logical, phys)`; open-drain for I2C, 1-Wire, PS/2, CAN. `VIOL` shows driven pins that go nowhere. HOLD (`ui_in[3]`) releases everything.

**Data:** TX word to `base + 0x200`, RX word from `base + 0x204`; 4 words deep; `send_words`, `recv_words`. Events carry bit 26.

**Debug:** view 0 on `uo_out[2..7]`: heartbeat, error, RUN e0, RUN e1, halted/fault e0, e1. `IRQ` on `uo_out[1]`.

**Environment:** `PROTO_FCLK=40e6`, `PROTO_CHIP=1`, `PROTO_SHARED=1`.
