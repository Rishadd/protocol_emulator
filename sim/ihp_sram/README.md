# IHP SG13 SRAM simulation models (vendored, Apache-2.0)

Simulation-only Verilog for the SRAM macros. Kept out of `src/` on purpose: the behavioural models are not synthesisable as macros, and the ASIC flow reads each macro as a black box
(liberty / LEF / GDS), not from these files.

| File | Used for |
|---|---|
| `RM_IHPSG13_2P_512x32_c2_bm_bist.v` + `RM_IHPSG13_2P_core_behavioral_bm_bist_ideal.v` | **the chip build**: shared instruction memory (`imem_shared.v`) and logic-analyser buffer; used by `test/Makefile` and the shared-memory suites |
| `RM_IHPSG13_1P_256x32_c2_bm_bist.v` + `RM_IHPSG13_1P_core_behavioral_bm_bist.v` | the private-memory build (`src/instr_mem.v`, without `SHARED_IMEM`): unit testbenches and several protocol suites |

The 1P models come from the IHP-Open-PDK (`ihp-sg13g2/libs.ref/sg13g2_sram/verilog/`; the core model fetched 2026-10-17). It defines `SRAM_1P_behavioral_bm_bist`; write bit mask `A_BM[i]=1` writes bit i.

Compile with `-DFUNCTIONAL` (without it the wrappers use the timing-annotated path with `$setuphold`).
The models have a registered read (`A_DOUT` updates on the clock edge, holds when not enabled) and
`A_DLY` must be tied to 1'b1. The macros also have a BIST port (tied off in the RTL: `A_BIST_EN = 0`).
