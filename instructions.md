# Protocol Emulator — Instruction Reference and Protocol Programs

Companion to the RTL in [src/](src/) and the tests in [tb/](tb/). This is the
contract the host loader must follow when it writes programs into instruction
memory. **VERIFIED** means the self-checking simulation suites in `host/` and `tb/` passed (each protocol against a peer model written from the
specification). Hardware results are in the table below. Last updated 2026-11-29.

### What has run on hardware (DE0-Nano + Raspberry Pi Pico 2 W, whole chip at 40 MHz, 2026-11-28)

Nothing was wired to the protocol pins: no external device has been used, and electrical levels were not measured. **SignalTap** = judged from a capture of the
chip's pins. **PC-checked** = the PC checked the replies, with the partner (the other engine or a test stimulus) inside the FPGA. Records:
[results/hardware/](results/hardware/), [docs/HARDWARE_TEST_PLAN.md](docs/HARDWARE_TEST_PLAN.md) sections 1.4 and 1.5.

| Protocol | On the FPGA |
|---|---|
| UART TX | SignalTap, both engines (9600, 19200, 115200, 1,000,000 baud) |
| UART RX | PC-checked |
| SPI master, modes 0-3 | SignalTap (data sent on MOSI), both engines; MISO data PC-checked |
| SPI slave, 4 modes | PC-checked |
| I2C master | SignalTap, both engines (100 kHz, 400 kHz, 1 MHz timing as sampled) |
| I2C slave | PC-checked |
| SMBus PEC | SignalTap, both engines |
| Modbus RTU | transmit: SignalTap; receive: PC-checked |
| JTAG | SignalTap, both engines; TDO looped back from TDI and PC-checked |
| SWD host | SignalTap, both engines (partner: a small target program on the other engine) |
| WS2812 | SignalTap, both engines |
| CAN 2.0A | data PC-checked; transmit timing not yet judged on SignalTap |
| 1-Wire, PS/2, 10BASE-T transmit | not yet tested on hardware |
| USB low speed (device) | not tested (no USB host on the bench); only the line coder was tested, engine to engine |

All timing examples below are written for a **50 MHz** clock unless they say otherwise. The board runs and the submission clock is **40 MHz**: the generators
take the clock into account (`PROTO_FCLK=40e6`, or their `f_clk` argument), so regenerate the programs for the clock you use.

---

## 1. Instruction word

```
bit 31       27 26                                    0
    +----------+--------------------------------------+
    |  opcode  |         operand (27 bits, flat)      |
    +----------+--------------------------------------+
word = (opcode << 27) | operand
```

One operand, one meaning per opcode. No sub-fields except `CFG`.

| Opcode | Enc | Mnemonic | Operand | Effect | Cycles |
|---|---|---|---|---|---|
| 0 | `00000` | `NOP` | — | nothing | 1 |
| 1 | `00001` | `WAIT d` | delay | hold PC | d+1 |
| 2 | `00010` | `JMP a` | addr[7:0], bit 11 = address bit 8 | pc ← a | 1 |
| 3 | `00011` | `HALT` | — | halted=1, fault=0 | — |
| 4 | `00100` | `SETL n` | count[15:0] | loop counter ← n | 1 |
| 5 | `00101` | `DJNZ a` | addr[7:0] | loop--; jump to a if result ≠ 0 | 1 |
| 6 | `00110` | `PULL` | — | block until tx_fifo non-empty; OSR ← word | 1 (+wait) |
| 7 | `00111` | `PUSH` | — | block until rx_fifo not full; rx_fifo ← ISR; ISR ← 0 | 1 (+wait) |
| 8 | `01000` | `OUT1 d` | delay | pin[out_pin] ← OSR bit; shift OSR | d+1 |
| 9 | `01001` | `IN1 d` | delay | ISR ← pin_in[in_pin] (shift in) | d+1 |
| 10 | `01010` | `SETH p` | pin[2:0] | pin_out[p] ← 1 | 1 |
| 11 | `01011` | `SETLO p` | pin[2:0] | pin_out[p] ← 0 | 1 |
| 12 | `01100` | `DIRO p` | pin[2:0] | pin_oe[p] ← 1 (drive) | 1 |
| 13 | `01101` | `DIRI p` | pin[2:0] | pin_oe[p] ← 0 (release / input) | 1 |
| 14 | `01110` | `WAITH p` | pin[2:0] | block until pin_in[p]==1 | 1 (+wait) |
| 15 | `01111` | `WAITL p` | pin[2:0] | block until pin_in[p]==0 | 1 (+wait) |
| 16 | `10000` | `CFG v` | see below | shifter / pin routing config | 1 |
| 17 | `10001` | `JPH p,a` | `[10:8]` pin, `[7:0]` addr | jump to a if pin_in[p]==1, else advance | 1 |
| 18 | `10010` | `JPL p,a` | `[10:8]` pin, `[7:0]` addr | jump to a if pin_in[p]==0, else advance | 1 |
| 19 | `10011` | `JPO a` | addr[7:0] | jump to a if the next OSR bit is 1, else advance; OSR shifts (bit consumed) | 1 |
| 20 | `10100` | `PUSHI v` | value[26:0] | block until rx_fifo not full; rx_fifo ← zero-extended v; ISR untouched | 1 (+wait) |
| 21 | `10101` | `LDI rd,imm` | `[26:24]` rd, `[23:0]` imm24 | R[rd] ← imm24 (zero-extended); flags unchanged | 1 |
| 22 | `10110` | `ALU f,rd,rs/imm` | `[26:23]` f, `[22:20]` rd, `[19:17]` rs, `[16]` use_imm, `[15:0]` imm16 | R[rd] ← R[rd] f src; flags Z N C | 1 |
| 23 | `10111` | `JCC c,a` | `[10:8]` cond, `[7:0]` addr | jump to a if the condition holds, else advance | 1 |
| 24 | `11000` | `RGET rd,src` | `[2:0]` rd, `[6:4]` src | R[rd] ← OSR / ISR / loop counter / pins / CRC value / TX FIFO word | 1 (+stall; CRC directly after a `CRC`: 2) |
| 25 | `11001` | `RPUT dst,rs` | `[2:0]` rs, `[6:4]` dst | OSR / ISR / loop counter / RX FIFO ← R[rs] | 1 (+stall) |
| 26 | `11010` | `WAITR rs` | `[2:0]` rs | hold PC R[rs][26:0]+1 cycles (WAIT with the delay from a register) | R+1 |
| 27 | `11011` | `CRC cop,rs` | `[26:24]` cop, `[2:0]` rs | CRC unit: RST, set POLY / INIT / XOROUT / FMT, feed a BIT or a BYTE | 1 |
| 28 | `11100` | `LINE lop,rs` | `[26:24]` lop, `[2:0]` rs | line coder command ([docs/LINE_CODER.md](docs/LINE_CODER.md)) | 1 (+stall) |
| 29 | `11101` | `REGION` | `[8:0]` base, `[18:9]` limit | shared memory: the window this engine may fetch from, once per run (traps without `SHARED_IMEM`) | 1 |
| 30 | `11110` | `TSTAMP rd` | `[2:0]` rd | R[rd] ← free-running 32-bit clock counter | 1 |
| 31 | `11111` | *(reserved)* | | trap | |

`CFG` operand: `[2:0]` out_pin, `[5:3]` in_pin, `[6]` OSR MSB-first, `[7]` ISR MSB-first. Opcodes 21–27 are described in the section
"Register, ALU and CRC extension" below; opcodes 0–20 are unchanged by it (encodings, timing, behaviour). `src/isa.vh` is the authoritative opcode list.
Jumps (`JMP`, `DJNZ`, `JPH`, `JPL`, `JPO`, `JCC`) take address bit 8 from operand bit 11, so they reach all 512 words of the shared memory.

**Trap** = `halted=1, fault=1`, PC frozen, no side effects. Only reset clears it.

### Timing rules (VERIFIED in `tb_control_unit` and `tb_engine_top`)

1. Every instruction commits its effect on its **first** cycle.
2. Non-timed instructions take exactly 1 cycle.
3. `WAIT d`, `OUT1 d`, `IN1 d` occupy exactly **d+1** cycles. `d=0` is 1 cycle.
4. Blocking instructions hold the PC with **zero** side effects until the condition clears, then behave as a 1-cycle instruction.
5. Pin outputs change at the end of the commit cycle. Pin inputs seen by `IN1`/`WAITH`/`WAITL` are 2 clocks old (synchronizer).
6. Reset releases every pin (`pin_oe=0`, `pin_out=0`) and clears both FIFOs.

**Consequence for bit-banged periods:** a bit generated by `OUT1 d` followed by `DJNZ` has a period of **d+2** cycles (d+1 for OUT1, 1 for the branch). A bit generated by `SETx` + `WAIT d` also has period d+2. So for any protocol:

```
d = cycles_per_bit − (number of 1-cycle instructions in the bit loop) − 1
```

### Shifter conventions

| Mode | OSR (`PULL` then `OUT1`) | ISR (`IN1` then `PUSH`) |
|---|---|---|
| LSB-first (`CFG[6]/[7]=0`) | host writes byte in `[7:0]`; bit 0 goes out first | after 8× `IN1`, byte sits in `[31:24]` |
| MSB-first (`CFG[6]/[7]=1`) | host writes byte in `[31:24]`; bit 31 goes out first | after 8× `IN1`, byte sits in `[7:0]` |

### Register, ALU and CRC extension (opcodes 21–27) — **VERIFIED**

Per engine: 8 registers R0–R7 (32 bit, reset 0, cleared when the engine is held), flags **Z N C**, and one programmable CRC unit.
`host/asm.py` is the assembler (labels, `Asm.words()`), `host/isa_model.py` the cycle-exact model used by the differential test.

`ALU f,rd,src` — `src` = `R[rs]`, or the 16-bit immediate when bit 16 is set; `f` (13–15 trap):

| f | Name | Result | Z | N | C |
|---|---|---|---|---|---|
| 0 | MOV | src | result==0 | msb | unchanged |
| 1 | ADD | a + src | result==0 | msb | carry out |
| 2 | SUB | a − src | result==0 | msb | **1 = no borrow (a ≥ src unsigned)** |
| 3 / 4 / 5 | AND / OR / XOR | a & src, a \| src, a ^ src | result==0 | msb | unchanged |
| 6 / 7 | SHL / SHR | a << / >> src[4:0] (logical) | result==0 | msb | last bit shifted out (unchanged for a shift of 0) |
| 8 | CMP | a − src, **no write** | as SUB | as SUB | as SUB |
| 9 | TST | a & src, **no write** | result==0 | msb | unchanged |
| 10 | NOT | ~src | result==0 | msb | unchanged |
| 11 | PAR | ^src (parity) | result==0 | 0 | unchanged |
| 12 | REV8 | src[7:0] bit-reversed | result==0 | 0 | unchanged |

`JCC` conditions: 0 Z, 1 NZ, 2 C, 3 NC, 4 N, 5 NN, 6 GTU (C and not Z), 7 LEU (not C or Z). After `CMP a,b`: equal = Z, a ≥ b = C, a < b = NC.
`RGET` sources (`[6:4]`): 0 OSR, 1 ISR, 2 loop counter, 3 pins (8 bit, 2 clocks old), 4 CRC value (directly after a `CRC` instruction it
waits 1 clock, see below), 5 TX FIFO word (pops; stalls while empty), 6 line coder status and received byte, 7 FIFO fill levels (never stalls).
`RPUT` destinations: 0 OSR, 1 ISR, 2 loop counter (low 16 bits), 3 RX FIFO (stalls while full), 4 trigger line to the logic analyser. A stalled instruction holds the PC with no side effect.
`CRC` ops (`[26:24]`): 0 RST (register ← init), 1 POLY, 2 INIT, 3 XOROUT, 4 FMT (`[4:0]` width−1, `[5]` refin, `[6]` refout) ← R[rs]; 5 BIT feeds `R[rs][0]`;
6 BYTE feeds `R[rs][7:0]` (LSB first when refin, MSB first otherwise; 8 bit steps in one cycle); 7 traps. Reset configuration: CRC-32
(poly 04C11DB7, init and xorout FFFFFFFF, reflected). Any Rocksoft model of width 1–32 can be programmed; `RGET rd,CRC` returns
`(refout ? reflect(register) : register) ^ xorout` masked to the width. Checked against the published catalogue check values (`host/crc_model.py`).
**CRC timing:** every `CRC` instruction takes 1 clock, but the CRC unit executes it one clock later (commands are registered, then executed in
order, one per clock, so `CRC` instructions can follow each other back to back). The only visible effect: `RGET rd,CRC` placed directly after a
`CRC` instruction waits 1 clock (2 clocks in total) and then reads the updated value; one instruction or more in between, it takes 1 clock.
`Asm.arrivals` counts this; `Asm.crc_read_waits()` lists such places. None of the protocol firmware has one. This pipeline stage takes the
instruction fetch, decode and register read out of the path into the 8-step CRC chain.
`WAITR` makes bit times that are not a constant possible (`host/can_prog.py` pads every loop iteration to an exact `cpb` clocks with a per-exit `WAITR`).

---

## 2. UART TX — **VERIFIED** (`tb_engine_top` B6, B7, B8)

8N1, LSB-first, one pin. Pin map: `pin 0` = TX.

```
addr  mnemonic       hex (D=432, 115200)  hex (D=5206, 9600)   note
 0    CFG   0x00     80000000             80000000             out_pin=0, LSB-first
 1    DIRO  0        60000000             60000000             drive TX
 2    SETH  0        50000000             50000000             idle high
 3    PULL           30000000             30000000             <- loop entry, blocks for host byte
 4    SETL  8        20000008             20000008             8 data bits
 5    SETLO 0        58000000             58000000             start bit
 6    WAIT  D        080001B0             08001456
 7    OUT1  D        400001B0             40001456             <- data bit (loop body)
 8    DJNZ  7        28000007             28000007
 9    SETH  0        50000000             50000000             stop bit
10    WAIT  D        080001B0             08001456
11    JMP   3        10000003             10000003
```

**Baud math** (50 MHz clock): bit period = D+2 cycles. At 40 MHz, 115200 baud is 347 cycles per bit (D = 345).

| Baud | cycles/bit | D | D hex | actual baud | error |
|---|---|---|---|---|---|
| 115200 | 434 | 432 | `0x1B0` | 115207 | +0.006% |
| 57600 | 868 | 866 | `0x362` | 57604 | +0.006% |
| 38400 | 1302 | 1300 | `0x514` | 38402 | +0.005% |
| 19200 | 2604 | 2602 | `0xA2A` | 19201 | +0.005% |
| 9600 | 5208 | 5206 | `0x1456` | 9601 | +0.006% |

For a different clock: `cycles_per_bit = round(f_clk / baud)`, `D = cycles_per_bit − 2`.
Only words 6, 7, 10 change with baud.

**Verified waveform properties:** start and all 8 data bits are exactly D+2 cycles;
stop-to-next-start gap is exactly D+5 cycles when the FIFO already holds the next
byte (`SETH`+`WAIT`+`JMP`+`PULL`+`SETL`), longer otherwise. Engine parks at
address 3 with the line high when the FIFO is empty.

**Host procedure:**
1. Reset, load the 12 words, release reset.
2. Write bytes to `tx_fifo` (`tx_wr_en`, `tx_wr_data[7:0]`); 4-deep, check `tx_full`.
3. Nothing else — the engine loops forever. `pc==3` means idle/waiting for data.

**Important:** `SETL` must come *before* `SETLO` (start bit). Placing it between
`WAIT` and the first `OUT1` stretches the start bit by 1 cycle (found and fixed
before the first simulation).

---

## 2b. UART RX — **VERIFIED** (`tb_mgmt_read`, `tb_mgmt_duplex`, `host/uart_rx_check_test.py`; hardware: table above)

8N1, LSB-first, with start-bit glitch filter, stop-bit check and break event (15 words). Pin map: `pin 1` = RX (`in_pin=1`). Generated by
`host/uart_rx_prog.py` into `src/fpga/uart_rx_prog.hex`. Level waits only: no edge-detect opcode is needed.

Run `python host/uart_rx_prog.py` to print the 15 words (for example `D=432`, 115200 baud at 50 MHz); the structure is:

```
addr  mnemonic       note
 0    CFG   0x08     out_pin=0, in_pin=1, LSB-first
 1    WAITH 1        <- loop entry; wait for line idle (see below)
 2    WAITL 1        block until start bit
 3    WAIT  g        half a bit, g = round(0.5*(D+2)) - 2
 4    JPH   1 -> 1   line high again: it was a glitch, back to idle
 5    SETL  8        8 data bits
 6    WAIT  W2       to the middle of data bit 0 (W2 = W - 2 - g, W = round(1.5*(D+2)) - 4)
 7    IN1   D        <- sample data bit (loop body)
 8    DJNZ  7
 9    JPL   1 -> 12  line low in the middle of the stop bit: framing error
10    PUSH           ISR -> rx_fifo, clear ISR
11    JMP   1        next byte
12    PUSH           the byte of the framing error / break
13    PUSHI EV|1     event word 0x04000001 follows it
14    JMP   1
```

Bit period = D+2 cycles (`IN1 D` + `DJNZ`). Words 3, 6 and 7 change with baud (`g`, `W2`, `D`).
After 8 x `IN1` LSB-first the byte sits in **bits [31:24]** of the RX FIFO word (the host shifts it down). A byte whose stop bit was low is followed by the
event word `0x04000001`; a break is the byte `0x00` followed by that event. A received byte is `byte << 24` (low 24 bits zero), so bit 26 alone does not
identify an event (a byte with bit 2 set has it): test the low 24 bits. A start-bit glitch shorter than half a bit is ignored.
Tolerates about -4.5 % to +5 % of peer baud error (measured by `host/uart_rx_workload.py`).

**Reset trap:** the input synchronizer resets to 0, so just after reset an idle line looks like a start bit and corrupts the
first frame (samples land ~200 cycles off centre). The program therefore waits for the line to be **high** (word 1) before
waiting for the start bit. This is fixed in firmware only; the RTL is unchanged.

**Host procedure:** load the 15 words, run, then pop `rx_fifo` whenever it is not empty. Over the management link that is
a read of `base+0x204` after STATUS shows data ([docs/HOST_INTERFACE.md](docs/HOST_INTERFACE.md)).

**Limit of this receiver:** the UART sender cannot be paused and the RX FIFO holds 4 words, so 4 bytes. The host must start emptying it within about
4 byte times (347 us at 115200 baud); otherwise the program waits in `PUSH`, misses start bits, and bytes are lost **or come out wrong** (the stop-bit
check flags some of them, not necessarily all). At 40 MHz and 115200 baud a stressed host that sends a batch of TX bytes before reading goes past this
(`host/workload.py`, "duplex, host all"; at 50 MHz the same case passes).

### Packed receiver (`uart_rx_packed_program`, 32 words) — **VERIFIED in simulation only** (`host/uart_rx_check_test.py`, `host/workload.py`)

Use it for long streams or a slow host. Same bit timing, start-bit filter and stop-bit check; up to **3 bytes per RX word**, so the FIFO holds 12 bytes
and the host reads about a third as many data words. It is only another program: no chip change.

| RX word bits | Content |
|---|---|
| [1:0] | number of data bytes n, 1 to 3 (a word is never 0) |
| [2] | the last of these bytes had a low stop bit (framing error or break) |
| [7:3] | 0 |
| top n bytes of the word | the data, oldest byte in the lowest of them |

A word is sent when it holds 3 bytes, right after a framing error, or when no start bit follows for 10 bit times (87 us at 115200 baud; argument
`idle_bits`), so the last bytes of a transfer arrive that much later. Decode with `uart_rx_prog.unpack_rx(words)`, which returns the bytes and the
indexes of the bytes with a framing error. The queue can still fill if the host stays away long enough. The loop counter limits the flush time: at
40 MHz and 10 bit times the baud rate must be above about 3100.

```python
program = uart_rx_prog.uart_rx_program(D)           # standard
program = uart_rx_prog.uart_rx_packed_program(D)    # packed; D = clocks per bit - 2
words = [w for w, _ in program]                     # load either one the same way
data, errors = uart_rx_prog.unpack_rx(rx_words)     # packed only
```

---

## 3. SPI master and slave, modes 0-3 — **VERIFIED** (`host/spi_test.py`; hardware: table above)

All 8 programs (master/slave x 4 modes, any bit order, 1..32 bits per CS frame) come from `host/spi_prog.py`;
`python host/spi_prog.py` prints them. Pin map: `2`=SCLK, `3`=MOSI, `4`=MISO, `5`=CS (active low).
Host data: one FIFO word per CS frame; TX word `v << (32-n)` (MSB-first) or `v` (LSB-first); RX value `w & mask`
(MSB-first) or `w >> (32-n)` (LSB-first).

**Master, mode 0, 8-bit, MSB-first, H=4** (17 words; CPOL=1 swaps `SETH`/`SETLO` on pin 2, CPHA=1 is
`SETLO 5; WAIT H; lead; OUT1 H; trail; IN1 H; DJNZ`):

```
addr  mnemonic       hex          note
 0    CFG   0xE3     800000E3     out_pin=3 (MOSI), in_pin=4 (MISO), OSR+ISR MSB-first
 1    SETLO 2        58000002     SCLK idle level (set before driving: no glitch)
 2    SETH  5        50000005     CS idle high
 3    DIRO  2        60000002
 4    DIRO  3        60000003
 5    DIRO  5        60000005
 6    PULL           30000000     <- frame start; parks here (CS high) when the host has no data
 7    SETL  8        20000008     bits per frame (1..32)
 8    SETLO 5        58000005     CS active
 9    OUT1  H        40000004     MOSI <- bit
10    SETH  2        50000002     SCLK lead (sample edge)
11    IN1   H        48000004     sample MISO
12    SETLO 2        58000002     SCLK trail (shift edge)
13    DJNZ  9        28000009
14    SETH  5        50000005     CS inactive
15    PUSH           38000000
16    JMP   6        10000006
```

Exact timing in every mode (checked cycle by cycle): lead phase H+2, idle phase H+3, CS to first edge H+2 clocks,
bit period 2H+5. The master samples the synchronized MISO, i.e. the pad value 1 clock before its own sampling edge, so
the peer's clock-to-out must be < H+1 clocks (measured). H=0 (SCLK = clk/5) works with an ideal slave.

**Slave, mode 0, 8-bit, MSB-first** (18 words; CPHA=1 is 16 words; CPOL=1 swaps `JPH`/`JPL` on pin 2):

```
addr  mnemonic       hex          note
 0    CFG   0xDC     800000DC     out_pin=4 (MISO), in_pin=3 (MOSI), MSB-first
 1    WAITH 5        70000005     <- top: wait CS inactive (also hides the synchronizer's reset 0)
 2    DIRI  4        68000004     release MISO
 3    PULL           30000000     reply word: the host must have written it before CS falls
 4    SETL  8        20000008
 5    WAITL 5        78000005     CS active
 6    OUT1  0        40000000     first bit before the first edge (CPHA=0 only)
 7    DIRO  4        60000004     drive MISO
 8    JPH   5,1      88000141     <- b: CS inactive mid-frame -> abort to top (no PUSH)
 9    JPL   2,8      90000088     wait for the leading edge
10    IN1   0        48000000     sample MOSI
11    DJNZ  14       2800000E     more bits -> c
12    PUSH           38000000     frame done at the last sample
13    JMP   1        10000001
14    JPH   5,1      88000141     <- c: abort check
15    JPH   2,14     8800008E     wait for the trailing edge
16    OUT1  0        40000000     next MISO bit
17    JMP   8        10000008
```

Measured slave contract (system clocks; at 50 MHz multiply by 20 ns): SCLK half period >= 4 (CPHA=0) / 5 (CPHA=1),
CS fall to first edge >= 6 (CPHA=0) / 1 (CPHA=1), CS inactive >= 4. Response: samples MOSI 1-3 clocks after the edge,
updates MISO 3-5 clocks after the shift edge, releases MISO 3 clocks after CS rises.

## 4. I2C master and slave — **VERIFIED** (`host/i2c_test.py`, `host/i2c_slave_test.py`; hardware: table above)

Program from `host/i2c_prog.py` (`master(khz, f_clk, timeout_us=25000)`, 76 words, 100 / 400 / 1000 kHz; delays follow the UM10204
minimums with 2 clocks of margin and the period padded to the nominal speed). Every wait for the bus is bounded: after `timeout_us` the master releases SDA and SCL,
pushes `EV|4` (`0x04000004`) and drops the queued words up to the next one with S.

**Pins and electrical:** `6`=SDA, `7`=SCL. The host claims both pads for the engine **open-drain** through the pin
manager (`0x0200+4p` = `{od=1, owner}`), so `SETH` / `OUT1 1` release a line and `SETLO` / `OUT1 0` pull it low; the
engine can never drive a 1. External pull-ups. `WAITH 7` after releasing SCL absorbs clock stretching and slow rise.

**One TX word per byte** (MSB-first OSR; flags are consumed with `JPO` in shift order):

| Bits | Field | Meaning |
|---|---|---|
| `[31]` | S | START before this byte (repeated START inside a transfer) |
| `[30:22]` | slot | 9 bits driven: write `{data, 1}`, read `{0xFF, 0=ACK / 1=NACK}` (reading = sending 0xFF while sampling) |
| `[21]` | C | check ACK: on NACK send STOP, push event `0x4000003`, drop queued words until one with S |
| `[20]` | P | STOP after this byte |

**RX word per byte:** `[8:0] = {sampled byte, sampled ACK}` (event words have bit 26 set). After a STOP the master
drops words without S (no byte can be sent on an idle bus). Helper: `i2c_prog.transaction(addr, wr=[..] | rd=n,
stop=True)`; chain `stop=False` + a second transaction for a repeated START.

**Listing, 400 kHz at 50 MHz** (delays `tA=65 tH=53 tL=63 su_sta=hd_sta=su_sto=32 buf=67`):

```
 0 CFG 0xF6         OUT1/IN1 on SDA, MSB-first        24 check: JPH 6,26     live ACK level while SCL high
 1 SETH 6 ; 2 SETH 7 ; 3 DIRO 6 ; 4 DIRO 7  release    25 JMP 20
 5 WAITH 7 ; 6 WAITH 6   bus idle                      26 nack: SETLO 7 ; 27 PUSH ; 28 PUSHI 0x4000003
 7 idle: PULL ; 8 JPO 37 (start) ; 9 JMP 7 (drop)      29 stop: SETLO 6 ; 30 WAIT tL ; 31 SETH 7 ; 32 WAITH 7
10 next: PULL ; 11 JPO 37 (start)                      33 WAIT su_sto ; 34 SETH 6 ; 35 WAIT buf ; 36 JMP 7
12 slot: SETL 9                                        37 start: SETH 6 ; 38 WAIT tL ; 39 SETH 7 ; 40 WAITH 7
13 bit: SETLO 7 ; 14 OUT1 tA ; 15 SETH 7 ; 16 WAITH 7  41 WAITH 6 ; 42 WAIT su_sta ; 43 SETLO 6
17 IN1 tH ; 18 DJNZ 13                                 44 WAIT hd_sta ; 45 JMP 12
19 JPO 24 (C)  20 back: SETLO 7 ; 21 PUSH ; 22 JPO 29 (P) ; 23 JMP 10
```

Measured: SCL low `tA+2` clocks, high `tH+3` plus 1-2 clocks of synchronizer after the line is really high. Every
UM10204 minimum met at 100/400/1000 kHz incl. maximum rise time; max SCL with a zero-delay slave 6.25 MHz.

**I2C slave** (`i2c_prog.slave()`, 108 words, `host/i2c_slave_test.py`): 7-bit address, same pins and open-drain claims as the master, no timing
parameters (it follows the bus: START / STOP are detected by polling SDA while SCL is high, SCL is held low at byte boundaries for ACK and FIFO flow control).
TX FIFO word 0 = own address; then one word per byte the master reads. RX FIFO: write data `0x000–0x0FF`; events `EV|0x100|addr_byte` (address matched),
`EV|0x200|nack` (a read byte was sent), `EV|1` STOP, `EV|2` repeated START. A non-matching address is not acknowledged and the slave ignores the
bus until the next START. Verified at 100/400/1000 kHz against a master model written from UM10204, with stretch, repeated START, address mismatches
of every single address bit, and 16 firmware mutants.

**SMBus PEC** (`i2c_prog.master_pec()`, 118 words, same time limit, `host/smbus_test.py`): the master word format plus three flags in the low half of the TX word —
bit 13 CRC_RST (reset the CRC before this byte), bit 15 PEC_SEND (the 8 data bits are replaced by the CRC so far: the PEC byte of a write), bit 14 PEC_CHK
(after this received byte the CRC over everything including it must be 0, else `EV|0x10` is pushed). CRC-8, poly 0x07, init 0, no reflection, fed with
every byte of the transaction, address bytes included. Bus timing is that of the plain master; the CRC work runs while SCL is held low.

---

## 5. JTAG (IEEE 1149.1) — **VERIFIED** (`host/jtag_test.py`; hardware: table above)

The old SPI-loop draft is replaced by a register-based controller (`host/jtag_prog.py`, 87 words). Pins: `3`=TCK, `4`=TMS, `5`=TDI (push-pull), `6`=TDO (input).
Host TX words (op in `[31:28]`): `1` TMS sequence (`[27:24]` n = 1..15 clocks, `[15:0]` the TMS bits, bit 0 first), `2` SCAN (`[15:0]` bits n = 1..65535,
bit 16 = raise TMS on the last bit; followed by ceil(n/32) TDI words, bit 0 of word 0 first), `3` IDLE (`[15:0]` clocks with TMS=0). A SCAN returns ceil(n/32)
RX words with the TDO bits sampled at each rising TCK (a partial last word is right-aligned). TCK period = 2·half+2 clocks (half = 10: about 2 MHz). The
test drives a Verilog TAP written from the standard (IDCODE, 32/64-bit user registers, BYPASS) and checks the pin stream against a Python TAP model; TCK
half periods 3 and 40, scans of 1..100 bits, all pause states, four random walks, four firmware mutants.

---

## 5b. Modbus RTU — **VERIFIED** (`host/modbus_test.py`; hardware: table above)

UART 8N1 with the CRC-16/MODBUS unit and the 3.5-character silences (`host/modbus_prog.py`). `modbus_tx` (42 words): host words `[N, b0 .. bN−1]` per frame; the
engine sends the payload, the CRC low byte then high byte, then waits 4 characters (44 bit times). `modbus_rx` (engine 1 in the tests): pushes every received
byte as a plain word and, after 3.5 characters of silence, one event `EV | ok<<8 | byte_count` (ok = at least 4 bytes and the CRC over the frame incl. its CRC is 0).
Tested at 115200 and 19200 baud, ±2 % sender baud error, 16-bit-time gaps inside a frame, exact 40-bit-time frame gaps, ten firmware mutants.

## 5c. 1-Wire master — **VERIFIED** (`host/onewire_test.py`; not yet on hardware)

Standard speed on pin 2 (open-drain), CRC-8/MAXIM from the CRC unit (`host/onewire_prog.py`, 79 words). TX words `op<<28 | data`: 1 RESET (→ `EV|0x100|presence`),
2 WRITE byte, 3 READ byte (→ the byte, also fed to the CRC), 4 CRC RESET, 5 CRC CHECK (→ `EV|0x200|ok`). Slot timing is measured on the pad against the
Maxim windows by the test (reset ≥ 480 µs, write-1 low 1..15 µs, write-0 low 60..120 µs, every slot 60..120 µs) with a device model written from the timing
rules; Read ROM and Read Scratchpad with a corrupted CRC are detected on chip.

## 5d. CAN 2.0A — **VERIFIED** (`host/can_test.py`; hardware: table above)

Transmit and receive of 11-bit-identifier data frames on one open-drain pin (pin 0, dominant = 0), `host/can_prog.py` (`can_tx` 153 words, `can_rx` 190 words), any bit
time (tested at 1 Mbit/s, 500 kbit/s, 200 kbit/s). Every bit-loop iteration is padded to exactly `cpb` clocks (computed by `Asm.arrivals`). The engine does bit
stuffing and destuffing (ALU), CRC-15 (CRC unit), the ACK slot and EOF/IFS. TX words: `{rtr[16], dlc[15:12], id[10:0]}` then ceil(min(dlc,8)/4) data words (byte 0 in
`[31:24]`, none for a remote frame); the result is `EV|ack`, or `EV|2` when arbitration is lost (the engine releases the bus, drops the data words of the frame and waits
for 11 recessive bits). RX pushes `EV|rtr<<18|dlc<<12|id`, the data words and a status word `EV|1<<25|err<<4|ok` (err: 1 stuff, 2 CRC, 3 form, 4 extended
frame, which is not supported) and drives the ACK slot dominant for good frames. Not included: error frames, resynchronisation (the receiver tolerates
about ±0.3 % sender clock error), extended identifiers, monitoring of the data field, bit times under 50 clocks. The test uses a Verilog bus node and a Python bit-level encoder/decoder written from
the CAN 2.0 rules; frames with stuff bits at every section boundary and behind the CRC are searched for and sent; two engines arbitrate (8 cases); 27 firmware mutants.

## 5e. Other protocols (firmware generator and its test)

| Protocol | Generator (words) | Test |
|---|---|---|
| SWD host | `host/swd_prog.py` (161) | `host/swd_test.py` |
| PS/2 device | `host/ps2_prog.py` (89) | `host/ps2_test.py` |
| WS2812 LED strip | `host/ws2812_prog.py` (25) | `host/ws2812_test.py` |
| USB low-speed device | `host/usb_prog.py` (249), host part `host/usb_device_host.py` ([docs/USB_LS_PLAN.md](docs/USB_LS_PLAN.md)) | `host/usb_test.py` |
| 10BASE-T transmit (40 MHz, shared memory only: longer than 256 words) | `host/eth_prog.py` | `host/eth_test.py` |

The headers of the generator files give the pin map and the FIFO word formats.

---

## 6. What the host loader needs

| Capability | Used by | Exists in RTL today |
|---|---|---|
| Write the instruction memory while the engine is held | all | **yes**. Chip build (`SHARED_IMEM`): one 512×32 memory, physical word `w` at `0x0400+4w`, refused inside a running engine's window; each image starts with `REGION` and the host sets the engine's START register (`host/shmem_host.py`). Private-memory build (tests): 256 words per engine at `base+0x400+4i` |
| Start/stop an engine without resetting FIFOs or memory | all | **yes** — `run` input; SPI `base+0x000` bit 0 |
| Write `tx_fifo` (32-bit words) | all | yes (`tx_wr_en/tx_wr_data/tx_full`); SPI `base+0x200` |
| Read `rx_fifo` | SPI, I2C, JTAG, Modbus, 1-Wire, CAN | yes (`rx_rd_en/rx_rd_data/rx_empty`); SPI `base+0x204` |
| Assert/release reset | all | yes |
| Read `pc`, `halted`, `fault` | debug | yes; SPI `base+0x000` read |
| Read back instruction memory | verify after load | **yes** in the chip build, with frame v2, while at least one engine is held |
| Per-protocol pin idle levels | all | firmware, not host — every program's init block sets them |
| Claim pads (owner, push-pull / open-drain) | all | **yes** — pin manager, `0x0200+4p`; nothing is driven until claimed; refused while the owner runs |
| Distinguish data from events in the RX FIFO | SPI abort (future), I2C NACK | **yes** — `PUSHI` codes have bit 26 set; data words are narrower |

The listings above are linked for address 0 and start with their own `CFG` + `DIRx` + idle-level init. In the shared memory an image is linked at its load address and gets `REGION` as its first instruction (`host/shmem_host.py`; `host/hw_common.py` does this for the board tests).
so switching protocol is: stop the engine (`run`=0) → load new words → start it (reset also works). No shared state
survives between programs except the physical pull-ups.
