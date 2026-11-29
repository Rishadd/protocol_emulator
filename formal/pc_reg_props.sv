// Formal properties of src/pc_reg.v (SymbiYosys, formal/pc_reg.sby), built as in the chip (SHARED_IMEM: the PC takes `start`, the host's START
// address, at every clock edge while held): P1 next_pc is exactly the value the PC takes at the coming edge; P2 priority reset > jump > advance >
// hold; P3 in reset next_pc is `start`, and the PC register holds it one clock later. Reset may be asserted at any time and `start` is free.
// Width 4 (the same logic as the 9-bit instance).
module pc_reg_props (
    input wire       clk,
    input wire       advance,
    input wire       jump,
    input wire [3:0] jump_addr,
    input wire [3:0] start,
    input wire       rst_n_in
);
    reg init = 1'b1;
    always @(posedge clk) init <= 1'b0;
    wire rst_n = rst_n_in && !init;
    wire [3:0] pc, next_pc;
    pc_reg #(.WIDTH(4)) dut (.clk(clk), .rst_n(rst_n), .advance(advance), .jump(jump), .jump_addr(jump_addr), .start(start), .pc(pc), .next_pc(next_pc));

    reg past_valid = 1'b0;
    reg [3:0] p_next, p_start;
    reg       p_held;
    always @(posedge clk) begin past_valid <= 1'b1; p_next <= next_pc; p_start <= start; p_held <= !rst_n; end

    always @(posedge clk) if (past_valid) assert (pc == p_next);                                           // P1
    always @(posedge clk) if (past_valid && p_held) assert (pc == p_start);                                // P3 register
    always @(*) if (rst_n) begin
        if (jump)                 assert (next_pc == jump_addr);                                           // P2 jump beats advance
        else if (advance)         assert (next_pc == pc + 4'd1);                                           //    advance beats hold
        else                      assert (next_pc == pc);                                                  //    otherwise hold
    end
    always @(*) if (!rst_n) assert (next_pc == start);                                                     // P3
endmodule
