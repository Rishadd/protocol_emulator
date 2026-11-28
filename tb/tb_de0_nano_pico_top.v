// Checks the wiring of the bench top (src/fpga/de0_nano_pico_top.v): SPI pins, reset, unused inputs, pads. The chip itself is tested
// elsewhere. Management frames are the simple 7-byte frame v1 at SCLK = 1 MHz, chip clock 40 MHz.
//   iverilog -g2012 -DSIM_PLL -DSHARED_IMEM -DLA -I src -o tb.vvp tb/tb_de0_nano_pico_top.v src/*.v src/fpga/{de0_nano_pico_top,pll40,sram2p_fpga}.v
//   (without src/instr_mem.v and with the files listed in quartus/chip_pico/chip_pico.qsf) && vvp tb.vvp
`timescale 1ns/1ns
module tb_de0_nano_pico_top;
    reg clk = 0;
    always begin #13 clk = ~clk; #12 clk = ~clk; end           // 25 ns period (40 MHz) in whole nanoseconds

    reg  key0_n = 0, sclk = 0, mosi = 0, cs_n = 1;
    wire miso, irq;
    wire [7:0] pad, led;

    de0_nano_pico_top dut (.clk_50M(clk), .key0_n(key0_n), .mgmt_sclk(sclk), .mgmt_mosi(mosi), .mgmt_cs_n(cs_n),
                           .mgmt_miso(miso), .pad(pad), .irq(irq), .led(led));

    integer errors = 0;
    reg [55:0] rx;

    task frame(input [7:0] op, input [15:0] addr, input [31:0] data);
        reg [55:0] tx;
        integer b;
        begin
            tx = {op, addr, data};
            cs_n = 0; #500;
            for (b = 55; b >= 0; b = b - 1) begin
                mosi = tx[b]; #500;
                sclk = 1; rx[b] = miso; #500;
                sclk = 0;
            end
            #500; cs_n = 1; #2000;
        end
    endtask

    task check(input [255:0] what, input ok);
        begin
            if (!ok) errors = errors + 1;
            $display("  %s %0s   (reply %014h)", ok ? "OK  " : "FAIL", what, rx);
        end
    endtask

    initial begin
        #100 key0_n = 1; #2000;
        frame(8'h02, 16'h0000, 32'd0);
        check("STATUS bit 7 and ID PEM1", rx[55] === 1'b1 && rx[31:0] === 32'h50454D31);
        frame(8'h01, 16'h000C, 32'hA5A5C33C);
        frame(8'h02, 16'h000C, 32'd0);
        check("scratch register write/read", rx[31:0] === 32'hA5A5C33C);
        check("no pad driven after reset", pad === 8'bzzzzzzzz);
        check("HOLD and the other unused chip inputs are low", dut.ui_in[7:3] === 5'd0);
        key0_n = 0; #200 key0_n = 1; #2000;
        frame(8'h02, 16'h000C, 32'd0);
        check("KEY0 resets the chip (scratch back to 0)", rx[31:0] === 32'd0);
        $display("RESULT tb_de0_nano_pico_top: %s", errors ? "FAIL" : "PASS");
        $finish;
    end
endmodule
