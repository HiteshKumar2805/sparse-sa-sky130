// 2:4 structured-sparse, weight-stationary processing element.
//
// Holds the two surviving weights of one group of four and their positions.
// For every incoming group of four INT8 activations it selects the two that
// line up with the stored weights, multiplies, and adds to the partial sum
// arriving from the PE above.
//
// ZERO_SKIP=1 (zero-skip clock gating)
//   Every activation byte travels with a zero flag (a_zero_*). A zero byte is
//   not written into the activation pipeline register: that byte lane gets no
//   clock edge (CLOCK_GATE=1) and keeps its previous non-zero value, so the
//   multiplier fed from it does not toggle either. The product of a flagged
//   operand is forced to zero after the multiplier.
// CLOCK_GATE=1
//   Registers with an enable sit behind an integrated clock gate instead of a
//   recirculating mux: weights (clocked only while loading), activation bytes,
//   zero flags and the partial sum (clocked only on valid beats).
//
// ZERO_SKIP=0, CLOCK_GATE=0 is the plain baseline. All four combinations are
// functionally identical at the ports.
module sparse_pe #(
    parameter ACC_W      = 32,
    parameter ZERO_SKIP  = 1,
    parameter CLOCK_GATE = 1
) (
    input  wire                     clk,
    input  wire                     rst_n,

    // weight load: {idx1[1:0], idx0[1:0], val1[7:0], val0[7:0]}
    input  wire                     w_load,
    input  wire [19:0]              w_word,

    // activations: four int8 values, element 0 in [7:0]; a_zero[b] = byte b is 0
    input  wire                     a_valid_in,
    input  wire [31:0]              a_in,
    input  wire [3:0]               a_zero_in,
    output reg                      a_valid_out,
    output wire [31:0]              a_out,
    output wire [3:0]               a_zero_out,

    // partial sums flow downwards
    input  wire signed [ACC_W-1:0]  psum_in,
    output wire signed [ACC_W-1:0]  psum_out,

    // measurement only: which of the two products is non-zero this cycle
    output wire [1:0]               active
);

    localparam ZS = (ZERO_SKIP  != 0) ? 1 : 0;
    localparam CG = (CLOCK_GATE != 0) ? 1 : 0;

    // ------------------------------------------------------------------
    // stationary weights (reset: i0 = 0, i1 = 1, values 0)
    // ------------------------------------------------------------------
    wire [19:0] wq;
    cg_reg #(.W(20), .ICG(CG), .RST(1), .RV(20'h40000)) u_w (
        .clk(clk), .rst_n(rst_n), .en(w_load), .d(w_word), .q(wq));

    wire signed [7:0] w0 = wq[7:0];
    wire signed [7:0] w1 = wq[15:8];
    wire        [1:0] i0 = wq[17:16];
    wire        [1:0] i1 = wq[19:18];

    // ------------------------------------------------------------------
    // activation pipeline register, one gated byte lane at a time
    // ------------------------------------------------------------------
    genvar b;
    generate
        for (b = 0; b < 4; b = b + 1) begin : g_lane
            wire ld = a_valid_in & ((ZS != 0) ? ~a_zero_in[b] : 1'b1);
            cg_reg #(.W(8), .ICG(CG), .RST(1)) u_a (
                .clk(clk), .rst_n(rst_n), .en(ld), .d(a_in[8*b +: 8]), .q(a_out[8*b +: 8]));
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

    // ------------------------------------------------------------------
    // select, multiply, accumulate
    // ------------------------------------------------------------------
    function signed [7:0] pick;
        input [31:0] v;
        input [1:0]  i;
        begin
            case (i)
                2'd0:    pick = v[7:0];
                2'd1:    pick = v[15:8];
                2'd2:    pick = v[23:16];
                default: pick = v[31:24];
            endcase
        end
    endfunction

    // with ZERO_SKIP the byte of a flagged lane is stale (held), not zero
    wire signed [7:0] s0 = pick(a_in, i0);
    wire signed [7:0] s1 = pick(a_in, i1);
    wire z0 = (ZS != 0) ? a_zero_in[i0] : (s0 == 8'sd0);
    wire z1 = (ZS != 0) ? a_zero_in[i1] : (s1 == 8'sd0);

    assign active = {a_valid_in & ~z1 & (w1 != 8'sd0),
                     a_valid_in & ~z0 & (w0 != 8'sd0)};

    wire signed [15:0] m0 = s0 * w0;
    wire signed [15:0] m1 = s1 * w1;
    wire signed [15:0] p0 = ((ZS != 0) && z0) ? 16'sd0 : m0;
    wire signed [15:0] p1 = ((ZS != 0) && z1) ? 16'sd0 : m1;

    // explicit sign extension of the products to the accumulator width
    wire signed [ACC_W-1:0] p0x = {{(ACC_W-16){p0[15]}}, p0};
    wire signed [ACC_W-1:0] p1x = {{(ACC_W-16){p1[15]}}, p1};
    wire signed [ACC_W-1:0] psum_next = psum_in + p0x + p1x;

    wire [ACC_W-1:0] psum_q;
    cg_reg #(.W(ACC_W), .ICG(CG), .RST(1)) u_ps (
        .clk(clk), .rst_n(rst_n), .en(a_valid_in), .d(psum_next), .q(psum_q));
    assign psum_out = psum_q;

endmodule
