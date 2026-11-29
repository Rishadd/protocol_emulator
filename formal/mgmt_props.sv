// End-to-end formal properties of the management side: src/spi_slave.v + src/mgmt.v + src/pin_mgr.v as wired in
// tt_um_protocol_emulator, built as in the chip (SHARED_IMEM and LA), with the SPI pins (SCLK, MOSI, CS_N) and every signal from the engines, the
// shared memory and the logic analyser completely unconstrained.
//   M1 a pin configuration write is applied only when the pin manager accepts it in that same clock (the contract that
//      formal/pin_mgr.sby assumes; pad_we is registered one clock after the check, so this also proves that nothing the check
//      depends on - pad, data, owner, run - can change in between, whatever the SPI pins do)
//   M2 an instruction memory write strobe (one port-independent strobe) is only issued after the shared memory accepted the address (imem_ok). That
//      no write ever lands in a running engine's window is proved on the memory side (formal/imem_shared.sby P2)
//   M3 every state change (RUN, memory write and read-back strobe, START, TX push, RX pop, pin configuration, violation clear, logic analyser write
//      and buffer read) follows a complete intact frame: v1 exactly 7 bytes, v2 exactly 12 bytes with the right CRC-16; an aborted, short, long or
//      damaged frame changes nothing
//   M4 HOLD stops both engines and RUN cannot be set while it is active
//   M5 a START register changes only while its engine is held
//   M6 the logic analyser is written only when it accepts the write; its buffer is read only when no capture runs, and, like the instruction
//      read-back, only by a v2 frame
module mgmt_props (
    input wire        clk,
    input wire        sclk, mosi, cs_n,
    input wire [1:0]  halted, fault, tx_full, rx_empty,
    input wire [8:0]  pc0, pc1,
    input wire [31:0] rx_data0, rx_data1,
    input wire [7:0]  oe0, out0, oe1, out1, uio_in,
    input wire [4:0]  ui_hi,
    input wire [5:0]  view,
    input wire        imem_ok, ir_valid,                          // from the shared memory
    input wire [31:0] ir_data, region0, region1,
    input wire        la_hit, la_ok, la_dv, la_busy, la_done,     // from the logic analyser
    input wire [31:0] la_rd, la_dout
);
    reg init = 1'b1;
    always @(posedge clk) init <= 1'b0;
    wire rst_n = !init;

    wire        byte_valid, active, frame_end, frame_clean, miso;
    wire [7:0]  rx_byte, tx_byte;
    wire [1:0]  eng_run, imem_we, rx_rd_en, tx_wr_en;
    wire [7:0]  uio_oe, uio_out, in0, in1;
    wire [8:0]  imem_waddr, start0, start1;
    wire        imem_rd, la_we, la_rdq;
    wire [31:0] imem_wdata, tx_wr_data, pin_wd, pin_rd, isel0, isel1;
    wire [5:0]  pin_wa, pin_ra;
    wire [6:0]  uo_hi;
    wire [2:0]  view_sel, misc, vsel;
    wire        pin_hit, pin_ok, pin_we, err, hold, trig_en, irq;
    wire [3:0]  f_nbytes;
    wire        f_is_v2;
    wire [15:0] f_rxcrc, f_low16;
    wire [15:0] owner, oowner, viol, mask;
    wire [23:0] remap, oremap;
    wire [7:0]  od;
    wire [8:0]  irq_st;

    spi_slave u_spi (.clk(clk), .rst_n(rst_n), .sclk(sclk), .mosi(mosi), .cs_n(cs_n), .miso(miso),
                     .byte_valid(byte_valid), .rx_byte(rx_byte), .tx_byte(tx_byte),
                     .active(active), .frame_end(frame_end), .frame_clean(frame_clean));
    mgmt u_mgmt (.clk(clk), .rst_n(rst_n), .byte_valid(byte_valid), .rx_byte(rx_byte), .tx_byte(tx_byte),
                 .active(active), .frame_end(frame_end), .frame_clean(frame_clean), .eng_run(eng_run),
                 .imem_we(imem_we), .imem_waddr(imem_waddr), .imem_wdata(imem_wdata),
                 .halted(halted), .fault(fault), .pc0(pc0), .pc1(pc1), .tx_full(tx_full), .rx_empty(rx_empty),
                 .rx_data0(rx_data0), .rx_data1(rx_data1), .rx_rd_en(rx_rd_en), .tx_wr_en(tx_wr_en), .tx_wr_data(tx_wr_data),
                 .pin_wa(pin_wa), .pin_wd(pin_wd), .pin_hit(pin_hit), .pin_ok(pin_ok), .pin_we(pin_we),
                 .pin_ra(pin_ra), .pin_rd(pin_rd), .hold(hold), .err(err),
                 .imem_ok(imem_ok), .start0(start0), .start1(start1), .imem_rd(imem_rd), .ir_data(ir_data), .ir_valid(ir_valid),
                 .region0(region0), .region1(region1), .la_hit(la_hit), .la_ok(la_ok), .la_we(la_we), .la_rd(la_rd), .la_rdq(la_rdq),
                 .la_dv(la_dv), .la_dout(la_dout), .la_busy(la_busy),
                 .f_nbytes(f_nbytes), .f_is_v2(f_is_v2), .f_rxcrc(f_rxcrc), .f_low16(f_low16));
    pin_mgr u_pins (.clk(clk), .rst_n(rst_n), .run(eng_run), .w_addr(pin_wa), .w_data(pin_wd), .w_hit(pin_hit), .w_ok(pin_ok),
                    .we(pin_we), .r_addr(pin_ra), .r_data(pin_rd), .oe0(oe0), .out0(out0), .oe1(oe1), .out1(out1), .in0(in0), .in1(in1),
                    .uio_in(uio_in), .ui_hi(ui_hi), .uio_oe(uio_oe), .uio_out(uio_out), .uo_hi(uo_hi), .view(view),
                    .irq_src({err, fault, halted, ~rx_empty}), .la_done(la_done), .hold(hold), .trig_en(trig_en), .view_sel(view_sel), .irq(irq),
                    .owner(owner), .od(od), .remap(remap), .oowner(oowner), .oremap(oremap), .isel0_r(isel0), .isel1_r(isel1),
                    .viol(viol), .misc(misc), .vsel(vsel), .mask(mask), .irq_st(irq_st));

    // bytes of the current frame, counted here from the SPI slave's outputs (independent of mgmt's own counter), and a CRC-16/CCITT-FALSE of
    // bytes 0..9 written bit by bit (another formulation than the byte-wise one in mgmt.v)
    reg [3:0]  nb;
    reg [7:0]  b0, b10, b11;
    reg [15:0] pcrc;
    function [15:0] crc_bits;
        input [15:0] c;
        input [7:0]  d;
        integer      i;
        reg [15:0]   x;
        begin
            x = c;
            for (i = 7; i >= 0; i = i - 1) x = {x[14:0], 1'b0} ^ ((x[15] ^ d[i]) ? 16'h1021 : 16'h0000);
            crc_bits = x;
        end
    endfunction
    always @(posedge clk)
        if (init || frame_end) begin
            nb   <= 4'd0;
            pcrc <= 16'hFFFF;
        end else if (byte_valid) begin
            if (nb != 4'd13) nb <= nb + 4'd1;
            if (nb == 4'd0)  b0  <= rx_byte;
            if (nb == 4'd10) b10 <= rx_byte;
            if (nb == 4'd11) b11 <= rx_byte;
            if (nb < 4'd10)  pcrc <= crc_bits(pcrc, rx_byte);
        end
    // helper invariants: the controller's byte counter, frame type and CRC follow the independent ones above (they strengthen the induction)
    always @(*) if (rst_n) begin
        assert (f_nbytes == nb);
        assert (f_rxcrc == pcrc);
        if (nb != 4'd0) assert (f_is_v2 == b0[7]);
        if (nb == 4'd11) assert (f_low16[7:0] == b10);
        if (nb == 4'd12) assert (f_low16 == {b10, b11});
    end
    wire frame_ok = frame_clean && ((nb == 4'd7 && !b0[7]) ||                                   // frame v1: 7 whole bytes
                                    (nb == 4'd12 && b0[7] && pcrc == {b10, b11}));              // frame v2: 12 whole bytes and the right CRC-16

    // M1
    always @(*) if (rst_n) assert (!pin_we || pin_ok);
    // M2
    always @(*) if (rst_n) assert (!imem_we[1]);
    always @(posedge clk) if (rst_n && !$past(init)) begin
        if (imem_we[0]) assert ($past(imem_ok));
    end
    // M3 every state change follows a complete, intact frame: v1 = exactly 7 bytes, v2 = exactly 12 bytes with the right CRC-16
    always @(posedge clk) if (rst_n && !$past(init)) begin
        if (pin_we || imem_we != 2'b00 || tx_wr_en != 2'b00 || rx_rd_en != 2'b00 || (eng_run != $past(eng_run) && !$past(hold))
            || imem_rd || la_we || la_rdq || start0 != $past(start0) || start1 != $past(start1))
            assert ($past(frame_end && frame_ok));
    end
    // M5
    always @(posedge clk) if (rst_n && !$past(init)) begin
        if (start0 != $past(start0)) assert (!$past(eng_run[0]));
        if (start1 != $past(start1)) assert (!$past(eng_run[1]));
    end
    // M6
    always @(posedge clk) if (rst_n && !$past(init)) begin
        if (la_we)  assert ($past(la_ok));
        if (la_rdq) assert ($past(!la_busy && b0[7]));
        if (imem_rd) assert ($past(b0[7]));
    end
    // M4 HOLD: both engines are stopped one clock after it is seen, and RUN cannot be set in the cycle HOLD is active
    always @(posedge clk) if (rst_n && !$past(init) && $past(hold)) assert (eng_run == 2'b00);
endmodule
