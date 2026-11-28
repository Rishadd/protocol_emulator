// Random test of src/fpga/sram2p_fpga.v (fpga_ram2p) against a reference of the contract: synchronous read, output held until the next
// read, write when WEN is high; never REN and WEN together on a port; no same-word access from both ports when one of them writes.
//   iverilog -g2012 -o tb.vvp tb/tb_sram2p_fpga.v src/fpga/sram2p_fpga.v && vvp tb.vvp
`timescale 1ns/1ns
module tb_sram2p_fpga;
    reg clk = 0;
    always #10 clk = ~clk;

    reg         a_wen = 0, a_ren = 0, b_wen = 0, b_ren = 0;
    reg  [8:0]  a_addr = 0, b_addr = 0;
    reg  [31:0] a_din = 0, b_din = 0;
    wire [31:0] a_dout, b_dout;

    fpga_ram2p dut (.a_clk(clk), .a_wen(a_wen), .a_ren(a_ren), .a_addr(a_addr), .a_din(a_din), .a_dout(a_dout),
                    .b_clk(clk), .b_wen(b_wen), .b_ren(b_ren), .b_addr(b_addr), .b_din(b_din), .b_dout(b_dout));

    reg [31:0] ref_mem [0:511];
    reg [31:0] ref_a, ref_b;
    reg        a_known = 0, b_known = 0;
    integer    i, op, errors = 0, checks = 0;

    always @(posedge clk) begin
        if (a_ren) begin ref_a <= ref_mem[a_addr]; a_known <= 1; end
        if (b_ren) begin ref_b <= ref_mem[b_addr]; b_known <= 1; end
        if (a_wen) ref_mem[a_addr] <= a_din;
        if (b_wen) ref_mem[b_addr] <= b_din;
    end

    initial begin
        for (i = 0; i < 512; i = i + 1) begin           // fill every word through port A
            @(negedge clk); a_wen = 1; a_addr = i; a_din = $urandom; ref_mem[i] = a_din;
        end
        @(negedge clk); a_wen = 0;
        for (i = 0; i < 200000; i = i + 1) begin
            @(negedge clk);
            if (a_known) begin checks = checks + 1; if (a_dout !== ref_a) errors = errors + 1; end
            if (b_known) begin checks = checks + 1; if (b_dout !== ref_b) errors = errors + 1; end
            op = $urandom % 3; a_ren = (op == 1); a_wen = (op == 2);
            op = $urandom % 3; b_ren = (op == 1); b_wen = (op == 2);
            a_addr = $urandom % 16; b_addr = $urandom % 16;              // a small range, so words are rewritten and reread often
            if (i % 7 == 0) begin a_addr = $urandom; b_addr = $urandom; end
            a_din = $urandom; b_din = $urandom;
            if (a_addr == b_addr && (a_wen || b_wen)) begin b_wen = 0; b_ren = 0; end
        end
        $display("%0d checks, %0d errors: %s", checks, errors, errors ? "FAIL" : "PASS");
        $finish;
    end
endmodule
