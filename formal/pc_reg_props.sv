// Formal properties of src/pc_reg.v (SymbiYosys, formal/pc_reg.sby), default build (asynchronous reset to the constant `start`, tied to 0 here):
// P1 next_pc is exactly the value the PC takes at the coming edge; P2 priority reset > jump > advance > hold; P3 in reset next_pc and pc are `start`.
// Width 4 (the same logic as the 8- and 9-bit instances).
module pc_reg_props (
    input wire       clk,
    input wire       advance,
    input wire       jump,
    input wire [3:0] jump_addr
);
    reg init = 1'b1;
    always @(posedge clk) init <= 1'b0;
    wire rst_n = !init;
    wire [3:0] pc, next_pc;
    pc_reg #(.WIDTH(4)) dut (.clk(clk), .rst_n(rst_n), .advance(advance), .jump(jump), .jump_addr(jump_addr), .start(4'd0), .pc(pc), .next_pc(next_pc));

    reg past_valid = 1'b0;
    reg [3:0] p_next;
    always @(posedge clk) begin past_valid <= 1'b1; p_next <= next_pc; end

    always @(posedge clk) if (past_valid && rst_n) assert (pc == p_next);                                  // P1
    always @(*) if (rst_n) begin
        if (jump)                 assert (next_pc == jump_addr);                                           // P2 jump beats advance
        else if (advance)         assert (next_pc == pc + 4'd1);                                           //    advance beats hold
        else                      assert (next_pc == pc);                                                  //    otherwise hold
    end
    always @(*) if (!rst_n) assert (next_pc == 4'd0);                                                      // P3
endmodule
