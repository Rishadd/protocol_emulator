// Simulation of spi_link_top with a mode-0 master model.
//   iverilog -g2012 -o tb.vvp spi_link_top.v tb_spi_link.v && vvp tb.vvp
`timescale 1ns/1ns
module tb_spi_link;
    reg clk = 0;
    always #10 clk = ~clk;                       // 50 MHz

    reg  key0_n = 0, key1_n = 1, cs_n = 1, sck = 0, mosi = 0;
    wire miso;
    wire [7:0] led;

    spi_link_top dut (.clk_50M(clk), .key0_n(key0_n), .key1_n(key1_n), .spi_cs_n(cs_n),
                      .spi_sck(sck), .spi_mosi(mosi), .spi_miso(miso), .led(led));

    integer errors = 0, frames = 0, i, half;
    reg [7:0] got, prev;

    task frame(input [7:0] tx, output [7:0] rx);
        integer b;
        begin
            cs_n = 0; #(half);
            for (b = 7; b >= 0; b = b - 1) begin
                mosi = tx[b]; #(half);
                sck = 1; rx[b] = miso; #(half); // the master samples on the rising edge
                sck = 0;
            end
            #(half); cs_n = 1; #(2000);
        end
    endtask

    task check(input [7:0] want, input [7:0] have);
        begin
            frames = frames + 1;
            if (want !== have) begin
                errors = errors + 1;
                $display("FAIL frame %0d: want %02h got %02h", frames, want, have);
            end
        end
    endtask

    initial begin
        #100 key0_n = 1; #200;
        half = 500;                              // 1 MHz SCK
        frame(8'h00, got);                       // priming frame
        prev = 8'h00;
        for (i = 0; i < 256; i = i + 1) begin    // KEY1 released: every byte value is echoed
            frame(i[7:0], got);
            check(prev, got); check(i[7:0], led); prev = i[7:0];
        end
        key1_n = 0; #200;                        // KEY1 held: fixed byte, MOSI still received
        for (i = 0; i < 20; i = i + 1) begin
            frame(8'hA0 + i, got);
            check(8'h3C, got); check(8'hA0 + i, led); prev = 8'hA0 + i;
        end
        key1_n = 1; #200;
        frame(8'h55, got);                       // first frame after release echoes the last byte
        check(prev, got);
        half = 100;                              // 5 MHz margin check
        frame(8'h96, got); check(8'h55, got);
        frame(8'h69, got); check(8'h96, got);
        if (miso !== 1'bz) begin errors = errors + 1; $display("FAIL: MISO driven while CS_N high"); end
        $display("%0d checks, %0d errors: %s", frames, errors, errors ? "FAIL" : "PASS");
        $finish;
    end
endmodule
