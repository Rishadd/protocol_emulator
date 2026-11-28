// Simulation of spi_multi_top with a mode-0 master model: random frames, no gap between bytes.
//   iverilog -g2012 -o tb.vvp spi_multi_top.v tb_spi_multi.v && vvp tb.vvp
`timescale 1ns/1ns
module tb_spi_multi;
    reg clk = 0;
    always #10 clk = ~clk;                       // 50 MHz

    reg  key0_n = 0, cs_n = 1, sck = 0, mosi = 0;
    wire miso;
    wire [7:0] led;

    spi_multi_top dut (.clk_50M(clk), .key0_n(key0_n), .spi_cs_n(cs_n), .spi_sck(sck),
                       .spi_mosi(mosi), .spi_miso(miso), .led(led));

    integer errors = 0, bytes_checked = 0, half, i, n;
    reg [7:0] tx [0:39], rx [0:39], prev [0:39];
    integer prev_len = 0;

    // one frame of len bytes, plus extra single bits (for the partial-byte test)
    task frame(input integer len, input integer extra_bits);
        integer k, b;
        begin
            cs_n = 0; #(half);
            for (k = 0; k < len; k = k + 1)
                for (b = 7; b >= 0; b = b - 1) begin
                    mosi = tx[k][b]; #(half);
                    sck = 1; rx[k][b] = miso; #(half);   // the master samples on the rising edge
                    sck = 0;
                end
            for (b = 0; b < extra_bits; b = b + 1) begin
                #(half); sck = 1; #(half); sck = 0;
            end
            #(half); cs_n = 1; #200;                     // short CS_N high time
        end
    endtask

    task run_checked(input integer len);
        integer k;
        reg [7:0] want;
        begin
            for (k = 0; k < len; k = k + 1) tx[k] = $urandom;
            frame(len, 0);
            for (k = 0; k < len; k = k + 1) begin
                want = (k < prev_len && k < 32) ? prev[k] : 8'h00;
                bytes_checked = bytes_checked + 1;
                if (rx[k] !== want) begin
                    errors = errors + 1;
                    if (errors < 10) $display("FAIL len %0d byte %0d: want %02h got %02h", len, k, want, rx[k]);
                end
            end
            for (k = 0; k < len; k = k + 1) prev[k] = tx[k];
            prev_len = (len > 32) ? 32 : len;
            if (led[5:0] !== prev_len) begin errors = errors + 1; $display("FAIL: LED length %0d, want %0d", led[5:0], prev_len); end
        end
    endtask

    task expect_bad(input v);
        if (led[7] !== v) begin errors = errors + 1; $display("FAIL: bad-frame flag %b, want %b", led[7], v); end
    endtask

    initial begin
        #100 key0_n = 1; #200;
        half = 500;                              // 1 MHz
        for (i = 0; i < 100; i = i + 1) run_checked(7);
        for (i = 0; i < 100; i = i + 1) run_checked(12);
        half = 200;                              // 2.5 MHz
        for (i = 0; i < 400; i = i + 1) run_checked(1 + $urandom % 32);
        run_checked(32); run_checked(32); run_checked(1); run_checked(32);
        half = 100;                              // 5 MHz margin check
        for (i = 0; i < 200; i = i + 1) run_checked(1 + $urandom % 32);
        half = 5000;                             // 100 kHz
        for (i = 0; i < 10; i = i + 1) run_checked(12);
        expect_bad(0);
        if (miso !== 1'bz) begin errors = errors + 1; $display("FAIL: MISO driven while CS_N high"); end
        // the flag must catch a broken frame and an over-long frame
        half = 500;
        frame(2, 3); expect_bad(1);
        key0_n = 0; #100 key0_n = 1; #200; expect_bad(0); prev_len = 0;
        run_checked(34); expect_bad(1);          // bytes 33 and 34 are ignored and answered with 0x00
        run_checked(34);
        $display("%0d bytes checked, %0d errors: %s", bytes_checked, errors, errors ? "FAIL" : "PASS");
        $finish;
    end
endmodule
