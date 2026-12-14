// Clock-gating helpers shared by the sparse and dense arrays.
//
// cg_icg : integrated clock gate (latch + AND). With SKY130_ICG defined it is
//          the sky130 ICG cell (sky130_fd_sc_hd__dlclkp), sized by load count;
//          otherwise an equivalent behavioural model for RTL simulation.
// cg_reg : W-bit register that loads d when en is high.
//          ICG=1 puts the whole register on one gated clock (no clock edges
//          at all while en is low); ICG=0 is a plain enable flop (recirculating
//          mux, clock pins toggle every cycle). RST=1 adds an asynchronous
//          active-low reset to RV.

module cg_icg #(
    parameter LOADS = 8
) (
    input  wire clk,
    input  wire en,
    output wire gclk
);
`ifdef SKY130_ICG
    generate
        if (LOADS <= 8) begin : g_x1
            sky130_fd_sc_hd__dlclkp_1 u_icg (.CLK(clk), .GATE(en), .GCLK(gclk));
        end else if (LOADS <= 20) begin : g_x2
            sky130_fd_sc_hd__dlclkp_2 u_icg (.CLK(clk), .GATE(en), .GCLK(gclk));
        end else begin : g_x4
            sky130_fd_sc_hd__dlclkp_4 u_icg (.CLK(clk), .GATE(en), .GCLK(gclk));
        end
    endgenerate
`else
    // enable is captured while clk is low, so it cannot glitch the high phase
    reg en_l;
    always @(clk or en) begin
        if (!clk) en_l = en;
    end
    assign gclk = clk & en_l;
`endif
endmodule

module cg_reg #(
    parameter         W   = 8,
    parameter         ICG = 0,
    parameter         RST = 1,
    parameter [W-1:0] RV  = {W{1'b0}}
) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         en,
    input  wire [W-1:0] d,
    output reg  [W-1:0] q
);
    generate
        if (ICG != 0) begin : g_icg
            wire gclk;
            cg_icg #(.LOADS(W)) u_icg (.clk(clk), .en(en), .gclk(gclk));
            if (RST != 0) begin : g_r
                always @(posedge gclk or negedge rst_n) begin
                    if (!rst_n) q <= RV;
                    else        q <= d;
                end
            end else begin : g_nr
                always @(posedge gclk) q <= d;
            end
        end else begin : g_en
            if (RST != 0) begin : g_r
                always @(posedge clk or negedge rst_n) begin
                    if (!rst_n)  q <= RV;
                    else if (en) q <= d;
                end
            end else begin : g_nr
                always @(posedge clk) begin
                    if (en) q <= d;
                end
            end
        end
    endgenerate
endmodule
