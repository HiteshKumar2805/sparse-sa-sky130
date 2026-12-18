// Post-processing stage: bias add, integer requantization, ReLU / saturate,
// or a raw bypass for the final-layer accumulators.
//
// One beat = N lanes (one INT32 accumulator per lane) per cycle, taken straight
// from the systolic array's de-skewed outputs. Four pipeline stages, so that no
// stage holds a full 32 x 16 multiplier:
//
//   S1  a  = acc + bias                           (32-bit, wraps)
//   S2  pl = a * mult[7:0],  ph = a * mult[15:8]  (two 32 x 8 products)
//   S3  ps = pl + (ph << 8) + round               (49-bit; with `define PP_RND_PIPE, round =
//                                                  1 << (shift-1) is decoded in S2 and registered,
//                                                  off the S3 adder path. Off in the signed-off chip.)
//   S4  q  = saturate(ps >>> shift)               (arithmetic shift, then clamp)
//
// Requantized mode (raw = 0), same arithmetic as model/accuracy_experiment.py:
//   v = ((acc + bias) * mult + (1 << (shift-1))) >> shift     (no rounding term if shift = 0)
//   relu_en = 1 : clamp v to 0..127      relu_en = 0 : clamp v to -128..127
//   the INT8 result is sign-extended into the 32-bit lane word
// Raw mode (raw = 1): the lane word is acc + bias, unmodified (mult/shift/relu_en ignored).
//
// bias, mult, shift, relu_en and raw are sampled together with every input beat and travel
// down the pipeline with it, so they may change from one beat to the next.
// Valid shift range is 0..47 (49-bit datapath). acc + bias must fit in int32.
//
// Latency: out_valid is high 4 cycles after the in_valid that produced it.
module postproc #(
    parameter N     = 4,
    parameter ACC_W = 32,
    parameter SH_W  = 6
) (
    input  wire                  clk,
    input  wire                  rst_n,

    input  wire                  in_valid,
    input  wire [N*ACC_W-1:0]    in_data,

    input  wire [N*ACC_W-1:0]    bias,
    input  wire [15:0]           mult,
    input  wire [SH_W-1:0]       shift,
    input  wire                  relu_en,
    input  wire                  raw,

    output reg                   out_valid,
    output wire [N*ACC_W-1:0]    out_data
);

    localparam PL_W = ACC_W + 9;     // 32-bit value times an 8-bit unsigned factor
    localparam PW   = ACC_W + 17;    // 32-bit value times a 16-bit unsigned factor, plus rounding

    // ------------------------------------------------------------------
    // valid and per-beat configuration, delayed alongside the data
    // ------------------------------------------------------------------
    reg                v1, v2, v3;
    reg  [15:0]        m1;
    reg  [SH_W-1:0]    sh1, sh2, sh3;
    reg                raw1, raw2, raw3;
    reg                relu1, relu2, relu3;
    reg  [PW-1:0]      rnd2;                       // rounding constant for S3, decoded in S2

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            v1        <= 1'b0;
            v2        <= 1'b0;
            v3        <= 1'b0;
            out_valid <= 1'b0;
        end else begin
            v1        <= in_valid;
            v2        <= v1;
            v3        <= v2;
            out_valid <= v3;
        end
    end

    always @(posedge clk) begin
        m1    <= raw ? 16'd1 : mult;                 // raw mode: multiply by 1, shift by 0
        sh1   <= raw ? {SH_W{1'b0}} : shift;
        raw1  <= raw;
        relu1 <= relu_en;
        sh2   <= sh1;
        rnd2  <= (sh1 == {SH_W{1'b0}}) ? {PW{1'b0}} : ({{(PW-1){1'b0}}, 1'b1} << (sh1 - 1'b1));
        raw2  <= raw1;
        relu2 <= relu1;
        sh3   <= sh2;
        raw3  <= raw2;
        relu3 <= relu2;
    end

    // ------------------------------------------------------------------
    // lanes
    // ------------------------------------------------------------------
    genvar l;
    generate
        for (l = 0; l < N; l = l + 1) begin : g_lane
            wire signed [ACC_W-1:0] x  = in_data[l*ACC_W +: ACC_W];
            wire signed [ACC_W-1:0] bi = bias[l*ACC_W +: ACC_W];

            reg  signed [ACC_W-1:0] a1;      // S1
            reg  signed [PL_W-1:0]  pl, ph;  // S2
            reg  signed [PW-1:0]    ps;      // S3
            reg         [ACC_W-1:0] o;       // S4

            // S2: two 32 x 8 products, factors zero-extended so they stay positive
            wire signed [PL_W-1:0] a1_x   = {{(PL_W-ACC_W){a1[ACC_W-1]}}, a1};
            wire signed [PL_W-1:0] mlo_x  = {{(PL_W-8){1'b0}}, m1[7:0]};
            wire signed [PL_W-1:0] mhi_x  = {{(PL_W-8){1'b0}}, m1[15:8]};
            wire signed [PL_W-1:0] mul_lo = a1_x * mlo_x;
            wire signed [PL_W-1:0] mul_hi = a1_x * mhi_x;

            // S3: combine and add the rounding constant 1 << (shift-1)
            wire signed [PW-1:0] pl_x = {{(PW-PL_W){pl[PL_W-1]}}, pl};
            wire signed [PW-1:0] ph_x = {{(PW-PL_W){ph[PL_W-1]}}, ph};
`ifdef PP_RND_PIPE
            wire signed [PW-1:0] rnd  = rnd2;
`else
            wire signed [PW-1:0] rnd  = (sh2 == {SH_W{1'b0}}) ? {PW{1'b0}}
                                      : ({{(PW-1){1'b0}}, 1'b1} << (sh2 - 1'b1));
`endif
            wire signed [PW-1:0] ps_next = pl_x + (ph_x << 8) + rnd;

            // S4: arithmetic shift, then saturate
            wire signed [PW-1:0] shifted = ps >>> sh3;
            wire pos_ovf = ~shifted[PW-1] & (|shifted[PW-2:7]);        // above 127
            wire neg_ovf =  shifted[PW-1] & ~(&shifted[PW-2:7]);       // below -128
            wire [7:0] q_relu = shifted[PW-1] ? 8'h00 : (pos_ovf ? 8'h7f : shifted[7:0]);
            wire [7:0] q_sgn  = pos_ovf ? 8'h7f : (neg_ovf ? 8'h80 : shifted[7:0]);
            wire [7:0] q8     = relu3 ? q_relu : q_sgn;
            wire [ACC_W-1:0] o_next = raw3 ? shifted[ACC_W-1:0]
                                           : {{(ACC_W-8){q8[7]}}, q8};

            always @(posedge clk) begin
                a1 <= x + bi;
                pl <= mul_lo;
                ph <= mul_hi;
                ps <= ps_next;
                o  <= o_next;
            end

            assign out_data[l*ACC_W +: ACC_W] = o;
        end
    endgenerate

endmodule
