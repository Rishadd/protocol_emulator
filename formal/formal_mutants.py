#!/usr/bin/env python3
"""Mutation check of the formal proofs: every planted bug must make its proof FAIL (a proof that still passes on a broken design
proves nothing). Runs on Linux or WSL: python3 formal/formal_mutants.py [proof name ...]
Each mutant: (proof, source file, original text, replacement, description); the original text must occur exactly once."""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "src")
WORK = os.path.expanduser("~/formal_work/mutants")
RUNNER = "run_formal_linux.sh"

MUTANTS = [
    ("pc_reg", "pc_reg.v", "jump   ? jump_addr     :", "jump   ? jump_addr + 1'b1 :", "a jump lands one word late"),
    ("pc_reg", "pc_reg.v", "advance ? pc + 1'b1    : pc;", "advance ? pc + 2'd2    : pc;", "advance steps by two"),
    ("pc_reg", "pc_reg.v", "assign next_pc = !rst_n ? start :", "assign next_pc = !rst_n ? start + 1'b1 :", "reset value is off by one"),
    ("pc_reg", "pc_reg.v", "        pc <= !rst_n ? start : next_pc;", "        pc <= !rst_n ? start : pc;", "the PC never moves"),
    ("delay_counter", "delay_counter.v", "count <= count - 1'b1;", "count <= count + 1'b1;", "the delay counts up"),
    ("delay_counter", "delay_counter.v", "assign last = (count == {{(WIDTH-1){1'b0}}, 1'b1});", "assign last = (count == {{(WIDTH-2){1'b0}}, 2'b10});", "last one cycle early"),
    ("delay_counter", "delay_counter.v", "assign busy = (count != {WIDTH{1'b0}});", "assign busy = (count > {{(WIDTH-1){1'b0}}, 1'b1});", "busy drops in the last cycle"),
    ("delay_counter", "delay_counter.v", "        else if (load)\n            count <= load_value;", "        else if (load && count == {WIDTH{1'b0}})\n            count <= load_value;", "a load while counting is ignored"),
    ("loop_counter", "loop_counter.v", "else if (dec && count != {WIDTH{1'b0}})", "else if (dec)", "the loop counter wraps below 0"),
    ("loop_counter", "loop_counter.v", "count <= count - 1'b1;", "count <= count - 2'd2;", "dec subtracts two"),
    ("loop_counter", "loop_counter.v", "        else if (load)\n            count <= load_value;", "        else if (load && !dec)\n            count <= load_value;", "a load together with dec is ignored"),
    ("pin_mgr", "pin_mgr.v", "|| (o1 && oe1[l]));", "|| oe1[l]);", "a non-owner's enable reaches a pad"),
    ("pin_mgr", "pin_mgr.v", "pad_out_r[p] = out_s && !od[p];", "pad_out_r[p] = out_s;", "an open-drain pad is driven high"),
    ("pin_mgr", "pin_mgr.v", " && !(cur == 2'd1 && run[0])", "", "a pin owned by running engine 0 can be reclaimed"),
    ("pin_mgr", "pin_mgr.v", "(w_data[1:0] != 2'd3) && ", "", "the reserved owner code 3 is accepted"),
    ("pin_mgr", "pin_mgr.v", "viol   <= (viol & ~viol_clr) | {oe1 & ~map1 & {8{run[1]}}, oe0 & ~map0 & {8{run[0]}}};",
     "viol   <= (viol | {oe1 & ~map1 & {8{run[1]}}, oe0 & ~map0 & {8{run[0]}}}) & ~viol_clr;", "a clear wins over a new violation"),
    ("pin_mgr", "pin_mgr.v", "            owner   <= 16'd0;", "            owner   <= 16'h0001;", "reset leaves pad 0 owned by engine 0"),
    ("pin_mgr", "pin_mgr.v", "oe_s  = !hold && ", "oe_s  = ", "HOLD does not release the uio pads"),
    ("pin_mgr", "pin_mgr.v", "uo_r[k-1] = (hold || !(o0 || o1))", "uo_r[k-1] = (!(o0 || o1))", "HOLD does not release the uo_out pins"),
    ("pin_mgr", "pin_mgr.v", "w_data[3:0] <= 4'd12 && !run[w_e]", "w_data[3:0] <= 4'd12", "input select changes under a running engine"),
    ("pin_mgr", "pin_mgr.v", "w_data[3:0] <= 4'd12 && ", "", "input select accepts an out-of-range pin"),
    ("pin_mgr", "pin_mgr.v", "(run == 2'b00 || w_data[2:0] == misc)", "1'b1", "MISC control bits change under a running engine"),
    ("pin_mgr", "pin_mgr.v", "l     = remap[3*p +: 3] ^ p[2:0];", "l     = remap[3*p +: 3];", "remap is not relative to the pin number"),
    ("pin_mgr", "pin_mgr.v", "assign irq      = |(irq_st & mask[8:0]);", "assign irq      = |irq_st;", "IRQ ignores the mask"),
    ("pin_mgr", "pin_mgr.v", "{la_done, |viol, irq_src};", "{la_done, 1'b0, irq_src};", "a violation does not set IRQ status bit 7"),
    ("pin_mgr", "pin_mgr.v", "isel0_r[4*n +: 4] <= n[3:0];", "isel0_r[4*n +: 4] <= 4'd0;", "reset leaves engine 0's input select wrong"),
    ("pin_mgr", "pin_mgr.v", "oe0 & ~map0 & {8{run[0]}}};", "oe0 & ~8'hFF & {8{run[0]}}};", "violations are never flagged for engine 0"),
    ("pin_mgr", "pin_mgr.v", "assign hold     = misc[0] & hold_s[1];", "assign hold     = hold_s[1];", "HOLD acts although disabled"),
    ("pin_mgr", "pin_mgr.v", "assign view_sel = misc[2] ? ui_hi[4:2] : vsel;", "assign view_sel = ui_hi[4:2];", "DBG_SEL release ignored"),
    ("fifo", "fifo.v", "wire do_wr = wr_en && !full;", "wire do_wr = wr_en;", "a write when full is accepted (overwrites a word)"),
    ("fifo", "fifo.v", "wire do_rd = rd_en && !empty;", "wire do_rd = rd_en;", "a read when empty moves the pointer"),
    ("fifo", "fifo.v", "2'b10:   count <= count + 1'b1;", "2'b10, 2'b11: count <= count + 1'b1;", "simultaneous read and write counts as a write"),
    ("fifo", "fifo.v", "rd_ptr <= (rd_ptr == LAST) ? {AW{1'b0}} : rd_ptr + 1'b1;",
     "rd_ptr <= (rd_ptr == DEPTH-2) ? {AW{1'b0}} : rd_ptr + 1'b1;", "read pointer wraps one word early"),
    ("fifo", "fifo.v", "assign full    = (count == DEPTH);", "assign full    = (count == DEPTH-1);", "full one word early"),
    ("fifo", "fifo.v", "assign rd_data = mem[rd_ptr];", "assign rd_data = mem[wr_ptr];", "output taken from the write pointer"),
    ("mgmt", "mgmt.v", "hit_pin && pin_ok) begin", "hit_pin) begin", "a pin claim is applied without the pin manager's consent"),
    ("mgmt", "mgmt.v", "wire imem_wr_ok = imem_ok;", "wire imem_wr_ok = 1'b1;", "an instruction write the shared memory refused is issued"),
    ("mgmt", "mgmt.v", "wire v1_ok    = !is_v2 && (nbytes == 4'd7) && frame_clean;", "wire v1_ok    = !is_v2 && (nbytes == 4'd7);",
     "a v1 frame with a partial byte commits"),
    ("mgmt", "mgmt.v", "wire v1_ok    = !is_v2 && (nbytes == 4'd7) && frame_clean;", "wire v1_ok    = !is_v2 && (nbytes >= 4'd6) && frame_clean;",
     "a 6-byte v1 frame commits"),
    ("mgmt", "mgmt.v", "(nbytes == 4'd12) && frame_clean && (rxcrc == rcrc);", "(nbytes == 4'd12) && frame_clean;",
     "a v2 frame commits without the right CRC"),
    ("mgmt", "mgmt.v", "(nbytes == 4'd12) && frame_clean && (rxcrc == rcrc);", "(nbytes >= 4'd11) && frame_clean && (rxcrc == rcrc);",
     "an 11-byte v2 frame commits"),
    ("mgmt", "mgmt.v", "(nbytes == 4'd12) && frame_clean && (rxcrc == rcrc);", "(nbytes == 4'd12) && (rxcrc == rcrc);",
     "a v2 frame with a partial byte commits"),
    ("mgmt", "mgmt.v", "rxcrc <= crc16(rxcrc, rx_byte);", "rxcrc <= crc16(rxcrc, 8'h00);", "the received CRC ignores the received bytes"),
    ("mgmt", "mgmt.v", "16'h1021) : (x << 1)", "16'h1020) : (x << 1)", "the CRC polynomial is wrong"),
    ("mgmt", "mgmt.v", "            if (frame_end) begin", "            if (frame_end || (byte_valid && nbytes == 4'd7)) begin",
     "commits on the 7th byte instead of at CS_N rising"),
    ("mgmt", "mgmt.v", "            if (hold) eng_run <= 2'b00;", "            ", "HOLD does not stop the engines"),
    ("mgmt", "mgmt.v", " && !(hold && data[0])", "", "RUN can be set while HOLD is active"),
    ("mgmt", "mgmt.v", "hit_start && !eng_run[eng] && data[31:9]", "hit_start && data[31:9]", "START changes under a running engine"),
    ("mgmt", "mgmt.v", "else if (go && is_write && hit_la && la_ok)", "else if (go && is_write && hit_la)", "the logic analyser is written although it refused"),
    ("mgmt", "mgmt.v", "is_read && hit_la_data && !la_busy)", "is_read && hit_la_data)", "the analyser buffer is read during a capture"),
    ("mgmt", "mgmt.v", "else if (go && is_v2 && is_read && hit_la_data", "else if (go && is_read && hit_la_data", "a v1 frame reads the analyser buffer"),
    ("mgmt", "mgmt.v", "else if (go && is_v2 && is_read && hit_imem && imem_rd_ok)", "else if (go && is_read && hit_imem && imem_rd_ok)", "a v1 frame triggers an instruction read-back"),
    ("pin_mgr", "pin_mgr.v", "if (we && a_pad) begin", "if (a_pad) begin", "a pad setting changes without a register write"),
    ("pin_mgr", "pin_mgr.v", "{la_done, |viol, irq_src};", "{1'b0, |viol, irq_src};", "capture done never sets IRQ status bit 8"),
    ("engine", "engine_top.v", "wire        core_rst_n = rst_n & run;", "wire        core_rst_n = rst_n;", "run does not hold the engine core"),
    ("engine", "engine_top.v", "    pin_block pins (\n        .clk         (clk),\n        .rst_n       (core_rst_n),",
     "    pin_block pins (\n        .clk         (clk),\n        .rst_n       (rst_n),", "the pin block is not reset when the engine is held"),
    ("engine", "pin_block.v", "            pin_oe  <= 8'h00;", "            pin_oe  <= 8'h01;", "reset leaves pin 0 enabled"),
    # shared instruction memory (imem_shared.sby: P1 fetch stays in the window, P2 host writes, P3 the lock) and the control unit (region_go.sby)
    ("imem_shared", "imem_shared.v", "({1'b0, f_addr0} < limit0));", "({1'b0, f_addr0} <= limit0));", "engine 0's window limit is off by one"),
    ("imem_shared", "imem_shared.v", "({1'b0, f_addr1} < limit1));", "({1'b0, f_addr1} <= limit1));", "engine 1's window limit is off by one"),
    ("imem_shared", "imem_shared.v", "({1'b0, f_addr0} >= {1'b0, base0})", "1'b1", "engine 0's window base is not checked"),
    ("imem_shared", "imem_shared.v", "if (rg_go0) oob0 <=", "if (1'b0) oob0 <=", "an OP_REGION does not apply to the fetch of its own clock"),
    ("imem_shared", "imem_shared.v", " && !(run[1] && in1);", ";", "a host write may land in engine 1's running window"),
    ("imem_shared", "imem_shared.v", "wire port_b = !run[0];", "wire port_b = 1'b1;", "a host write goes through running engine 0's port"),
    ("imem_shared", "imem_shared.v", "lk0 <= 1'b0;\n            end else if (rg_go0) begin", "\n            end else if (rg_go0) begin", "a hold does not clear the lock"),
    ("imem_shared", "imem_shared.v", "                base0 <= 9'd0; limit0 <= 10'd512; lk0 <= 1'b0;\n            end else if (rg_go0)", "                lk0 <= 1'b0;\n            end else if (rg_go0)",
     "a hold does not return the window to the whole memory"),
    ("imem_shared", "imem_shared.v", "limit0 <= rg_val0[18:9]; lk0 <= 1'b1;", "limit0 <= rg_val0[18:9] + 10'd1; lk0 <= 1'b1;", "OP_REGION sets a window one word too large"),
    ("imem_shared", "imem_shared.v", "limit0 <= rg_val0[18:9]; lk0 <= 1'b1;", "limit0 <= rg_val0[18:9]; lk0 <= 1'b0;", "OP_REGION does not set the lock"),
    ("region_go", "control_unit.v", "(!region_locked && ", "(", "a second OP_REGION is passed on while locked"),
    ("region_go", "control_unit.v", "({1'b0, operand[8:0]} < operand[18:9])", "({1'b0, operand[8:0]} <= operand[18:9])", "an empty window is accepted"),
    ("region_go", "control_unit.v", "(operand[18:9] <= 10'd512)", "(operand[18:9] <= 10'd513)", "a window ending above 512 is accepted"),
]


def main():
    only = set(sys.argv[1:])
    caught = total = bad = 0
    for i, (proof, fname, old, new, desc) in enumerate(MUTANTS):
        if only and proof not in only:
            continue
        total += 1
        text = open(os.path.join(SRC, fname)).read()
        if text.count(old) != 1:
            print(f"  MUTANT {i:2d} INVALID ({text.count(old)} matches): {desc}")
            bad += 1
            continue
        d = os.path.join(WORK, f"m{i}")
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(SRC, d)
        open(os.path.join(d, fname), "w").write(text.replace(old, new))
        r = subprocess.run(["bash", os.path.join(HERE, RUNNER), proof + ".sby"], capture_output=True, text=True,
                           env=dict(os.environ, SRC_DIR=d, FORMAL_WORK=os.path.join(WORK, f"w{i}")))
        hit = f"FAIL {proof}" in r.stdout
        caught += hit
        print(f"  MUTANT {i:2d} {'caught ' if hit else 'MISSED '} [{proof}] {desc}")
    print(f"  formal mutants caught: {caught}/{total}" + (f" ({bad} invalid)" if bad else ""))
    return 0 if caught == total and not bad else 1


if __name__ == "__main__":
    sys.exit(main())
