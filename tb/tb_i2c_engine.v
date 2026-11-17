`timescale 1ns/1ps
`include "isa.vh"
// I2C at engine level (engine_top + the real pin_mgr, pads 6/7 claimed open-drain for engine 0),
// orchestrated by host/i2c_test.py. 20 ns = 1 system clock (50 MHz), so timing checks are in real ns.
//   +ROLE=0 engine is the master        +ROLE=2 no engine: Verilog master model (same word semantics)
//   +ROLE=1 engine is the SLAVE (host/i2c_prog.py slave()): the Verilog master model drives the bus with +HTX words, the host
//           feeds the engine's TX FIFO from +STX (+NS words: own address first, then read data); RX words are logged as "S"
// Bus: wired-AND with pull-ups; a released line rises after T_RISE ns (compile-time -P parameter).
// Slaves: s1 at 0x50 (+S1EN=0 removes it), s2 at 0x23 (only with +S2EN=1); knobs +S_TVD_NS
// +S_STRETCH_NS +S_STRETCH_MODE +S_NACK_AT apply to s1. Host: +HTX words, +N, +TXLATE_NS, +RXOFF_NS,
// +TXGAP_NS (minimum time between two host TX writes).
// Log: P <ns> <sda><scl>  W/R <ns> <hex>  MEM <slave> <256 bytes hex>  END ...
module tb_i2c_engine;
    // waveform: run vvp with +dump to write build/wave/tb_i2c_engine.vcd
    initial if ($test$plusargs("dump")) begin $dumpfile("build/wave/tb_i2c_engine.vcd"); $dumpvars(0, tb_i2c_engine); end
    parameter T_RISE = 1;
    reg         clk = 0, rst_n = 0, run = 0;
    reg         tx_wr_en = 0, rx_rd_en = 0;
    reg  [31:0] tx_wr_data = 0;
    wire [31:0] rx_rd_data;
    wire        tx_full, rx_empty, halted, fault;
    wire [7:0]  pin_out, pin_oe, pad_oe, pad_out, od;
    wire [15:0] owner, viol;
    wire [7:0]  pc;
    reg  [5:0]  cfg_pad = 0;               // pin manager register index (PAD p = p)
    reg         cfg_we = 0;
    reg  [2:0]  padcfg = 3'b101;           // engine 0, open-drain (+PUSHPULL=1: 3'b001)
    wire        cfg_ok;
    wire [7:0]  in0_unused, in1_unused;
    wire [6:0]  uo_unused;
    wire [31:0] pm_rd;

    // ---- bus
    reg  m_sda_low = 0, m_scl_low = 0;
    wire s1_sda, s1_scl, s2_sda, s2_scl;
    wire c_sda = pad_oe[6] & ~pad_out[6], c_scl = pad_oe[7] & ~pad_out[7];
    wire #(T_RISE, 1) sda = !(c_sda | s1_sda | s2_sda | m_sda_low);
    wire #(T_RISE, 1) scl = !(c_scl | s1_scl | s2_scl | m_scl_low);

    engine_top dut (
        .clk(clk), .rst_n(rst_n), .run(run),
        .imem_we(1'b0), .imem_waddr(8'd0), .imem_wdata(32'd0),
        .tx_wr_en(tx_wr_en), .tx_wr_data(tx_wr_data), .tx_full(tx_full),
        .rx_rd_en(rx_rd_en), .rx_rd_data(rx_rd_data), .rx_empty(rx_empty),
        .pin_in({scl, sda, 6'd0}), .pin_out(pin_out), .pin_oe(pin_oe),
        .halted(halted), .fault(fault), .pc(pc));
    pin_mgr pm (.clk(clk), .rst_n(rst_n), .run({1'b0, run}), .w_addr(cfg_pad), .w_data({29'd0, padcfg}),
        .w_hit(), .w_ok(cfg_ok), .we(cfg_we), .r_addr(6'd0), .r_data(pm_rd), .oe0(pin_oe), .out0(pin_out), .oe1(8'd0),
        .out1(8'd0), .in0(in0_unused), .in1(in1_unused), .uio_in(8'd0), .ui_hi(5'd0), .uio_oe(pad_oe), .uio_out(pad_out),
        .uo_hi(uo_unused), .view(6'd0), .irq_src(7'd0), .la_done(1'b0), .hold(), .trig_en(), .view_sel(), .irq(),
        .owner(owner), .od(od), .remap(), .oowner(), .oremap(), .isel0_r(), .isel1_r(), .viol(viol),
        .misc(), .vsel(), .mask(), .irq_st());
    i2c_slave_model #(7'h50) s1 (.sda(sda), .scl(scl), .sda_low(s1_sda), .scl_low(s1_scl));
    i2c_slave_model #(7'h23) s2 (.sda(sda), .scl(scl), .sda_low(s2_sda), .scl_low(s2_scl));

    reg [8*256-1:0] prog_f, htx_f, out_f, stx_f;
    reg [31:0] htx [0:8191];
    reg [31:0] stx [0:8191];
    integer ns = 0, nsw = 0, stxlate = 0, stxgap = 0;
    integer role = 0, n = 0, tmax = 10000000, txlate = 0, rxoff = 0, txgap = 0, fd, cyc = 0, nw = 0, nr = 0;
    integer drive_high = 0, idle = 0, k;
    integer m_low = 1300, m_high = 600;

    real half_ns = 10.0;      // clock half period; +HALFNS=<ns> overrides it (40 MHz regression: 12.5)
    initial if ($value$plusargs("HALFNS=%f", half_ns)) ;
    always #(half_ns) clk = ~clk;
    always @(posedge clk) cyc = cyc + 1;
    // watchdog for the master-model roles (ROLE=0 has its own wait): a broken slave that holds SCL low forever must not hang the run
    always @(posedge clk) if (role != 0 && cyc >= tmax && fd != 0) begin
        $fdisplay(fd, "END cyc=%0d nw=%0d nr=%0d fault=%0d halted=%0d pc=%0d drive_high=%0d viol=%0d timeout=1", cyc, nw, nr, fault, halted, pc, drive_high, viol);
        $fclose(fd); $finish;
    end
    always @(sda or scl) if (fd) $fdisplay(fd, "P %0d %b%b", $time, sda, scl);
    always @(negedge clk) begin
        if ((pad_oe[6] & pad_out[6]) | (pad_oe[7] & pad_out[7])) drive_high = drive_high + 1;
        tx_wr_en = 0; rx_rd_en = 0;
        if (role == 0 && run && nw < n && !tx_full && $time >= txlate) begin
            tx_wr_en = 1; tx_wr_data = htx[nw]; nw = nw + 1; txlate = $time + txgap;
            $fdisplay(fd, "W %0d %h", $time, tx_wr_data);
        end
        if (role == 1 && run && nsw < ns && !tx_full && (nsw == 0 || $time >= stxlate)) begin   // slave role: host TX words (address, then read data)
            tx_wr_en = 1; tx_wr_data = stx[nsw]; nsw = nsw + 1;
            if (nsw > 1) stxlate = $time + stxgap;                                   // gap applies to the read-data words
        end
        if (!rx_empty && $time >= rxoff) begin
            rx_rd_en = 1; nr = nr + 1;
            $fdisplay(fd, "%s %0d %h", role == 1 ? "S" : "R", $time, rx_rd_data);
        end
        idle = (dut.tx_empty && dut.cu.opcode == `OP_PULL) ? idle + 1 : 0;
    end

    // ---- Verilog master model (ROLE=2): same word semantics as the firmware, independent code
    reg  [8:0] m_rx;
    reg        m_open = 0, m_skip = 0;
    task m_scl_pulse(input b);                 // drive b during SCL low, sample during SCL high
        begin
            m_sda_low = !b; #(m_low);
            m_scl_low = 0; wait (scl === 1'b1); #(m_high);
            m_rx = {m_rx[7:0], sda};
            m_scl_low = 1; #(m_low / 4);
        end
    endtask
    task m_start;
        begin
            if (m_open) begin m_sda_low = 0; #(m_low); m_scl_low = 0; wait (scl === 1'b1); end
            wait (sda === 1'b1); #(m_high);
            m_sda_low = 1; #(m_high); m_scl_low = 1; #(m_low / 4); m_open = 1;
        end
    endtask
    task m_stop;
        begin
            m_sda_low = 1; #(m_low); m_scl_low = 0; wait (scl === 1'b1); #(m_high);
            m_sda_low = 0; #(m_low); m_open = 0;
        end
    endtask
    task m_word(input [31:0] w);
        integer i;
        begin
            if (m_skip && !w[31]) ;                                  // dropped after a NACK STOP
            else if (!m_open && !w[31]) ;                            // no START on an idle bus: dropped
            else begin
                m_skip = 0;
                if (w[31]) m_start;
                for (i = 0; i < 9; i = i + 1) m_scl_pulse(w[30 - i]);
                $fdisplay(fd, "R %0d %h", $time, {23'd0, m_rx});
                if (w[21] && m_rx[0]) begin
                    m_stop; m_skip = 1;
                    $fdisplay(fd, "R %0d %h", $time, 32'h04000003);
                end else if (w[20]) m_stop;
            end
        end
    endtask

    initial begin
        if (!$value$plusargs("ROLE=%d", role) || !$value$plusargs("N=%d", n) ||
            !$value$plusargs("OUT=%s", out_f) || !$value$plusargs("HTX=%s", htx_f)) begin
            $display("ERROR: missing plusargs"); $finish;
        end
        $readmemh(htx_f, htx);
        if ($value$plusargs("STX=%s", stx_f)) $readmemh(stx_f, stx);
        if ($value$plusargs("NS=%d", ns)) ;
        if ($value$plusargs("STXLATE_NS=%d", stxlate)) ;
        if ($value$plusargs("STXGAP_NS=%d", stxgap)) ;
        if ($value$plusargs("PROG=%s", prog_f)) dut.imem.load_hex(prog_f);
        if ($value$plusargs("TMAX=%d", tmax)) ;
        if ($value$plusargs("TXLATE_NS=%d", txlate)) ;
        if ($value$plusargs("RXOFF_NS=%d", rxoff)) ;
        if ($value$plusargs("TXGAP_NS=%d", txgap)) ;
        if ($value$plusargs("PUSHPULL=%d", k) && k) padcfg = 3'b001;
        if ($value$plusargs("M_LOW_NS=%d", m_low)) ;
        if ($value$plusargs("M_HIGH_NS=%d", m_high)) ;
        // slave knobs (s1 at 0x50 always present unless +S1EN=0; s2 at 0x23 only with +S2EN=1)
        if ($value$plusargs("S1EN=%d", k)) s1.en = k;
        s2.en = $value$plusargs("S2EN=%d", k) ? k : 0;
        if ($value$plusargs("S_TVD_NS=%d", k)) begin s1.tvd = k; s2.tvd = k; end
        if ($value$plusargs("S_STRETCH_NS=%d", k)) s1.stretch_ns = k;
        if ($value$plusargs("S_STRETCH_MODE=%d", k)) s1.stretch_mode = k;
        if ($value$plusargs("S_NACK_AT=%d", k)) s1.nack_at = k;
        fd = $fopen(out_f, "w");
        $fdisplay(fd, "P %0d %b%b", $time, sda, scl);

        repeat (3) @(posedge clk); #1 rst_n = 1;
        for (k = 6; k < 8; k = k + 1) begin                       // claim pads 6, 7: engine 0, open-drain
            @(negedge clk) begin cfg_pad = k; cfg_we = 1; end
            @(negedge clk) cfg_we = 0;
        end
        repeat (2) @(posedge clk);
        #(T_RISE);                                                // the bus nets stay unknown for T_RISE ns after time 0: start the programs on a defined bus
        if (role == 0) begin
            #1 run = 1;
            wait ((nw >= n && idle > 2000) || cyc >= tmax);
        end else begin
            if (role == 1) begin #1 run = 1; repeat (300) @(posedge clk); end   // slave firmware initialises, first TX word is its address
            for (k = 0; k < n; k = k + 1) m_word(htx[k]);
            if (m_open) m_stop;
            if (role == 1) repeat (3000) @(posedge clk);                          // let the slave report the last events
        end
        repeat (200) @(posedge clk);
        $fwrite(fd, "MEM 1 "); for (k = 0; k < 256; k = k + 1) $fwrite(fd, "%h", s1.mem[k]); $fdisplay(fd, "");
        $fwrite(fd, "MEM 2 "); for (k = 0; k < 256; k = k + 1) $fwrite(fd, "%h", s2.mem[k]); $fdisplay(fd, "");
        $fdisplay(fd, "END cyc=%0d nw=%0d nr=%0d fault=%0d halted=%0d pc=%0d drive_high=%0d viol=%0d timeout=%0d",
                  cyc, nw, nr, fault, halted, pc, drive_high, viol, cyc >= tmax);
        $fclose(fd);
        $finish;
    end
endmodule
