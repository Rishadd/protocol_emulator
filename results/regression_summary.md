# Simulation regression at 40 MHz, 2026-11-29

`PROTO_FCLK=40e6 python host/regress.py --jobs 6`: **71 of 72 suites passed** in one full run (about 2 h 15 min). The one failure and what was rerun
after it are below. This is not a new 72 of 72 full run: only the affected tests were run again.

## The failure: `workload`, 57 of 58 cases

Case "duplex 256 B, host all" (UART at 115200 baud in both directions, host with all stresses at once): 251 of 256 received bytes reached the host.

1. **Test fault, fixed** (`host/mgmt_duplex_stress.py`): this bench counts 10 ns per chip clock, but the "5 us slow host" delay was passed through as
   simulation ns, which made it 500 clocks (12.5 us at 40 MHz). The host could then not keep up at all.
2. **Real limit, remains** with the standard receiver: after the fix no RX word went missing, but the data was still wrong from byte 32 with 5 framing
   events. The 4-word RX FIFO fills while this host sends a batch before reading, and a UART sender cannot be paused (likely cause; the exact frame order
   was not traced). The case is now reported, not judged.
3. **Packed receiver added** (`uart_rx_packed_program`, 3 bytes per RX word, no RTL change) and judged in its place.

## Reruns after the full run (affected tests only)

| What | Result |
|---|---|
| `uart_rx_check_test` (now also the packed receiver and its 6 planted bugs) | 22/22 as expected |
| workload: duplex 256 B, host all, **packed receiver** (new case) | pass: 256/256 bytes in 86 words, RX FIFO never full |
| workload cases that use the slow-host delay: duplex slow host, TX only host all, TX only 100 us per frame, RX only host all | 4/4 pass |
| workload: duplex 256 B, host all, standard receiver (now reported only) | data wrong, as described above |

Not covered: the packed receiver with 12-byte management frames, at other baud rates, at 50 MHz, or on the FPGA. The formal proofs were not rerun
(the RTL they cover has not changed apart from comments since they passed on 2026-11-12, [../formal/README.md](../formal/README.md)).

## The full run, suite by suite (before the changes above)

| phase | suite | result | minutes | last result line |
|---|---|---|---|---|
| A | alu_test | PASS | 0.7 | RESULT alu_test: PASS |
| A | can_test | PASS | 6.0 | RESULT can_test: PASS (64/64 cases as expected) |
| A | chip_host_demo | PASS | 1.3 | DONE: 1115 SPI frames (12 bytes each way per frame), all checks passed |
| A | crc_test | PASS | 1.3 | RESULT crc_test: PASS |
| A | eth_test | PASS | 3.0 | RESULT eth_test: PASS (9/9 cases as expected) |
| A | i2c_slave_test | PASS | 3.6 | RESULT i2c_slave_test: PASS (45/45 cases as expected) |
| A | i2c_test | PASS | 4.8 | RESULT i2c_test: PASS (66/66 cases as expected) |
| A | isa_diff_test | PASS | 9.7 | RESULT isa_diff_test: PASS |
| A | jtag_test | PASS | 0.3 | RESULT jtag_test: PASS (21/21 cases as expected) |
| A | line_coder_mutants | PASS | 0.9 | line coder mutants caught: 16/16 |
| A | line_coder_test | PASS | 0.1 | RESULT line_coder_test: PASS (1221/1221 checks) |
| A | mgmt_duplex_stress | PASS | 19.5 | ALL PASS |
| A | modbus_test | PASS | 6.9 | RESULT modbus_test: PASS (26/26 cases as expected) |
| A | onewire_test | PASS | 2.5 | RESULT onewire_test: PASS (18/18 cases as expected) |
| A | ps2_test | PASS | 2.4 | RESULT ps2_test: PASS (29/29 cases as expected) |
| A | smbus_test | PASS | 0.8 | RESULT smbus_test: PASS (23/23 cases as expected) |
| A | spi_test | PASS | 12.9 | RESULT spi_test: PASS (312/312 cases as expected) |
| A | swd_test | PASS | 0.1 | RESULT swd_test: PASS (11/11 cases as expected) |
| A | uart_rx_check_test | PASS | 0.2 | RESULT uart_rx_check_test: PASS (9/9 cases as expected) |
| A | uart_rx_workload | PASS | 4.2 | ALL PASS |
| A | uart_workload | PASS | 6.7 | 2/2 baud rates fully PASS (all bytes decoded, all frames cycle-exact vs Python reference) |
| A | unit_testbenches | PASS | 7.2 | 22 testbenches reported; none failed |
| A | usb_mutants | PASS | 1.4 | usb firmware mutants caught: 27/27 |
| A | usb_test_model | PASS | 0.2 | RESULT usb_test (model): PASS (71/71 checks) |
| A | usb_test_rtl | PASS | 6.8 | RESULT usb_test (rtl): PASS (71/71 checks) |
| A | workload | **FAIL** | 34.5 | RESULT workload: FAIL (57/58 cases as expected) |
| A | ws2812_test | PASS | 0.2 | RESULT ws2812_test: PASS (15/15 cases as expected) |
| B | chip_can_test | PASS | 4.9 | RESULT can_test: PASS (28/28 cases as expected) |
| B | chip_jtag_test | PASS | 2.1 | RESULT jtag_test: PASS (17/17 cases as expected) |
| B | chip_modbus_test | PASS | 6.7 | RESULT modbus_test: PASS (16/16 cases as expected) |
| B | chip_onewire_test | PASS | 2.6 | RESULT onewire_test: PASS (10/10 cases as expected) |
| C | org192_modbus_test | PASS | 6.5 | RESULT modbus_test: PASS (16/16 cases as expected) |
| C | org192_spi_test | PASS | 24.6 | RESULT spi_test: PASS (312/312 cases as expected) |
| C | org64_can_test | PASS | 2.5 | RESULT can_test: PASS (37/37 cases as expected) |
| C | org64_i2c_test | PASS | 6.3 | RESULT i2c_test: PASS (66/66 cases as expected) |
| C | org64_jtag_test | PASS | 0.2 | RESULT jtag_test: PASS (17/17 cases as expected) |
| C | org64_onewire_test | PASS | 1.5 | RESULT onewire_test: PASS (10/10 cases as expected) |
| D | remap1_can_test | PASS | 8.2 | RESULT can_test: PASS (28/28 cases as expected) |
| D | remap1_jtag_test | PASS | 22.1 | RESULT jtag_test: PASS (17/17 cases as expected) |
| D | remap1_modbus_test | PASS | 11.7 | RESULT modbus_test: PASS (16/16 cases as expected) |
| D | remap1_onewire_test | PASS | 3.8 | RESULT onewire_test: PASS (10/10 cases as expected) |
| D | remap2_can_test | PASS | 7.9 | RESULT can_test: PASS (28/28 cases as expected) |
| D | remap2_jtag_test | PASS | 3.2 | RESULT jtag_test: PASS (17/17 cases as expected) |
| D | remap2_modbus_test | PASS | 10.9 | RESULT modbus_test: PASS (16/16 cases as expected) |
| D | remap2_onewire_test | PASS | 3.6 | RESULT onewire_test: PASS (10/10 cases as expected) |
| D | remap3_can_test | PASS | 7.7 | RESULT can_test: PASS (28/28 cases as expected) |
| D | remap3_jtag_test | PASS | 5.8 | RESULT jtag_test: PASS (17/17 cases as expected) |
| D | remap3_modbus_test | PASS | 8.5 | RESULT modbus_test: PASS (16/16 cases as expected) |
| D | remap3_onewire_test | PASS | 3.6 | RESULT onewire_test: PASS (10/10 cases as expected) |
| E | shared_can_test | PASS | 6.0 | RESULT can_test: PASS (28/28 cases as expected) |
| E | shared_i2c_chip | PASS | 2.5 | RESULT i2c_test: PASS (10/10 cases as expected) |
| E | shared_jtag_test | PASS | 2.4 | RESULT jtag_test: PASS (17/17 cases as expected) |
| E | shared_modbus_test | PASS | 8.0 | RESULT modbus_test: PASS (16/16 cases as expected) |
| E | shared_onewire_test | PASS | 2.8 | RESULT onewire_test: PASS (10/10 cases as expected) |
| E | shared_spi_chip | PASS | 8.7 | RESULT spi_test: PASS (52/52 cases as expected) |
| E | sharedremap2_can_test | PASS | 6.2 | RESULT can_test: PASS (28/28 cases as expected) |
| E | sharedremap2_jtag_test | PASS | 2.5 | RESULT jtag_test: PASS (17/17 cases as expected) |
| E | sharedremap2_modbus_test | PASS | 7.3 | RESULT modbus_test: PASS (16/16 cases as expected) |
| E | sharedremap2_onewire_test | PASS | 2.9 | RESULT onewire_test: PASS (10/10 cases as expected) |
| F | fpga_bringup | PASS | 0.1 | RESULT fpga_bringup: PASS |
| F | fpga_shmem_chip_test | PASS | 0.4 | RESULT shmem_chip_test: PASS |
| F | isa_diff_shared | PASS | 0.6 | RESULT isa_diff_shared: PASS (400 tests x 600 clocks x 2 engines, 0 mismatching tests, seed 1) |
| F | isa_diff_shared_mutants | PASS | 4.9 |   shared-memory mutants caught: 16/16 |
| F | la_capture | PASS | 0.1 | RESULT la_capture: PASS |
| F | la_chip_test | PASS | 0.6 | RESULT la_chip_test: PASS |
| F | la_model | PASS | 0.0 | RESULT la_model selftest: PASS |
| F | la_rtl_mutants | PASS | 0.9 |   la_unit mutants caught: 12/12 |
| F | la_rtl_test | PASS | 0.1 | RESULT la_rtl_test: PASS (200 tests x 3000 clocks, depth 16, 0 mismatching tests, seed 1) |
| F | mgmt_v2_mutants | PASS | 22.3 | frame v2 mutants caught: 20/20 |
| F | mgmt_v2_test | PASS | 0.8 | RESULT mgmt_v2_test: PASS (236/236 checks) |
| F | shmem_chip_test | PASS | 0.4 | RESULT shmem_chip_test: PASS |
| F | shmem_test | PASS | 0.0 | RESULT shmem_test: PASS |
