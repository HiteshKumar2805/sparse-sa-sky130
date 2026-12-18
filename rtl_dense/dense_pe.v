// Dense weight-stationary processing element (baseline for the 2:4 design).
//
// Holds four INT8 weights, multiplies them with the four incoming INT8
// activations and adds the sum to the partial sum arriving from above.
// Four multipliers per PE, versus two in the 2:4 sparse PE.
//
// ZERO_SKIP and CLOCK_GATE work exactly as in sparse_pe (zero-flagged byte
// lanes are held and their products masked; enable registers sit behind
// integrated clock gates), so the comparison isolates the 2:4 structure.
//
// WEIGHT_GATE=1 (operand isolation for pruned weights): a multiplier whose stored
// weight is zero gets a constant-zero activation operand for the whole tile, so the
// lanes holding pruned 2:4 weights do not switch. Outputs are unchanged.
module dense_pe #(
    parameter DATA_W     = 8,     // INT8 operands
    parameter ACC_W      = 32,    // 32-bit accumulator
    parameter ZERO_SKIP  = 1,
    parameter CLOCK_GATE = 1,
    parameter WEIGHT_GATE = 0
) (
    input  wire                     clk,
    input  wire                     rst_n,

    // weight load: {w3[7:0], w2[7:0], w1[7:0], w0[7:0]}
    input  wire                     w_load,
    input  wire [4*DATA_W-1:0]      w_word,

    // activations: four int8 values, element 0 in [7:0]; a_zero[b] = byte b is 0
    input  wire                     a_valid_in,
    input  wire [4*DATA_W-1:0]      a_in,
    input  wire [3:0]               a_zero_in,
    output reg                      a_valid_out,
    output wire [4*DATA_W-1:0]      a_out,
    output wire [3:0]               a_zero_out,

    // partial sums flow downwards
    input  wire signed [ACC_W-1:0]  psum_in,
    output wire signed [ACC_W-1:0]  psum_out,

    // measurement only: which of the four products is non-zero this cycle
    output wire [3:0]               active
);

    localparam ZS = (ZERO_SKIP  != 0) ? 1 : 0;
    localparam CG = (CLOCK_GATE != 0) ? 1 : 0;

    wire [4*DATA_W-1:0] wq;
    cg_reg #(.W(4*DATA_W), .ICG(CG), .RST(1)) u_w (
        .clk(clk), .rst_n(rst_n), .en(w_load), .d(w_word), .q(wq));

    genvar b;
    generate
        for (b = 0; b < 4; b = b + 1) begin : g_lane
            wire ld = a_valid_in & ((ZS != 0) ? ~a_zero_in[b] : 1'b1);
            cg_reg #(.W(DATA_W), .ICG(CG), .RST(1)) u_a (
                .clk(clk), .rst_n(rst_n), .en(ld), .d(a_in[DATA_W*b +: DATA_W]), .q(a_out[DATA_W*b +: DATA_W]));
        end

        if (ZS != 0) begin : g_zf
            cg_reg #(.W(4), .ICG(CG), .RST(1), .RV(4'hF)) u_z (
                .clk(clk), .rst_n(rst_n), .en(a_valid_in), .d(a_zero_in), .q(a_zero_out));
        end else begin : g_nzf
            assign a_zero_out = 4'h0;
        end
    endgenerate

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) a_valid_out <= 1'b0;
        else        a_valid_out <= a_valid_in;
    end

    wire signed [ACC_W-1:0] px [0:3];
    wire        [3:0]       act;
    generate
        for (b = 0; b < 4; b = b + 1) begin : g_mul
            wire signed [DATA_W-1:0]   w = wq[DATA_W*b +: DATA_W];
            // operand isolation: static per tile, so the isolated operand never toggles
            wire                       wz = (WEIGHT_GATE != 0) && (w == 0);
            wire signed [DATA_W-1:0]   s = a_in[DATA_W*b +: DATA_W] & {DATA_W{~wz}};
            wire                       z = (ZS != 0) ? a_zero_in[b] : (s == 0);
            wire signed [2*DATA_W-1:0] m = s * w;
            wire signed [2*DATA_W-1:0] p = ((ZS != 0) && z) ? {(2*DATA_W){1'b0}} : m;
            assign px[b]  = {{(ACC_W-2*DATA_W){p[2*DATA_W-1]}}, p};
            assign act[b] = a_valid_in & ~z & (w != 0);
        end
    endgenerate
    assign active = act;

    wire signed [ACC_W-1:0] psum_next = psum_in + px[0] + px[1] + px[2] + px[3];

    wire [ACC_W-1:0] psum_q;
    cg_reg #(.W(ACC_W), .ICG(CG), .RST(1)) u_ps (
        .clk(clk), .rst_n(rst_n), .en(a_valid_in), .d(psum_next), .q(psum_q));
    assign psum_out = psum_q;

endmodule
