// Top level: dense weight-stationary INT8 systolic array (baseline for the 2:4 design).
//
// Interface
//   weights : pulse w_we for one PE per cycle with w_row / w_col / w_word
//             w_word = {w3, w2, w1, w0}, four int8 weights, w0 in the low byte
//   inputs  : one K-vector per cycle (K = 4*R), x_data[4*DATA_W*r +: 4*DATA_W] is group r,
//             element 0 of a group in its low byte
//   outputs : one N-vector per cycle, y_data[ACC_W*j +: ACC_W] is column j
//   latency : y_valid appears R+N-1 cycles after the matching x_valid
//
// Input skew (row r delayed r cycles) and output de-skew (column j delayed
// N-1-j cycles) live here so the caller sees plain vector in / vector out.
//
// ZERO_SKIP  : byte-zero flags are generated here and travel with the data;
//              zero bytes are held, not clocked (see dense_pe).
// CLOCK_GATE : enable registers sit behind integrated clock gates; the skew
//              and de-skew registers are clocked only on valid beats.
// Defaults come from SA_ZERO_SKIP / SA_CLOCK_GATE so the ASIC flow can select
// a variant with VERILOG_DEFINES. Define SKY130_ICG to map the clock gates to
// sky130_fd_sc_hd__dlclkp cells.
`ifndef SA_ZERO_SKIP
`define SA_ZERO_SKIP 1
`endif
`ifndef SA_CLOCK_GATE
`define SA_CLOCK_GATE 1
`endif
`ifndef SA_WEIGHT_GATE
`define SA_WEIGHT_GATE 0
`endif
module dense_sa_top #(
    parameter R          = 4,     // 4x4 array: R rows (K = 4*R) ...
    parameter N          = 4,     // ... by N columns
    parameter DATA_W     = 8,     // INT8 weights and activations
    parameter ACC_W      = 32,    // 32-bit accumulators
    parameter ZERO_SKIP  = `SA_ZERO_SKIP,
    parameter CLOCK_GATE = `SA_CLOCK_GATE,
    parameter WEIGHT_GATE = `SA_WEIGHT_GATE,  // operand isolation of zero-weight multipliers
    parameter RW         = (R > 1) ? $clog2(R) : 1,
    parameter CW         = (N > 1) ? $clog2(N) : 1
) (
    input  wire                  clk,
    input  wire                  rst_n,

    input  wire                  w_we,
    input  wire [RW-1:0]         w_row,
    input  wire [CW-1:0]         w_col,
    input  wire [4*DATA_W-1:0]   w_word,

    input  wire                  x_valid,
    input  wire [R*4*DATA_W-1:0] x_data,

    output wire                  y_valid,
    output wire [N*ACC_W-1:0]    y_data
);

    localparam ZS = (ZERO_SKIP  != 0) ? 1 : 0;
    localparam CG = (CLOCK_GATE != 0) ? 1 : 0;
    localparam GW = 4*DATA_W;   // one activation group (4 values)

    // configuration check: the accumulator must hold a full K-term dot product
    // (2*DATA_W product bits + log2(K) growth bits); an undefined module stops elaboration
    generate
        if (DATA_W < 2 || ACC_W < 2*DATA_W + $clog2(4*R) || ACC_W > 64) begin : g_bad_config
            ERROR_invalid_DATA_W_or_ACC_W u_err ();
        end
    endgenerate

    // ------------------------------------------------------------------
    // input skew: row r passes through r register stages
    // ------------------------------------------------------------------
    wire [R*GW-1:0] row_a;
    wire [R*4-1:0]  row_z;
    wire [R-1:0]    row_v;

    genvar r, j, k, b;
    generate
        for (r = 0; r < R; r = r + 1) begin : g_in
            // stage 0 is the input itself, stage k the k-th register
            wire [(r+1)*GW-1:0] sa;
            wire [(r+1)*4-1:0]  sz;
            wire [r:0]          sv;
            assign sa[GW-1:0] = x_data[r*GW +: GW];
            assign sv[0]    = x_valid;
            for (b = 0; b < 4; b = b + 1) begin : g_z0
                assign sz[b] = (ZS != 0) ? (x_data[r*GW + DATA_W*b +: DATA_W] == 0) : 1'b0;
            end

            for (k = 1; k <= r; k = k + 1) begin : g_st
                reg v;
                always @(posedge clk or negedge rst_n) begin
                    if (!rst_n) v <= 1'b0;
                    else        v <= sv[k-1];
                end
                assign sv[k] = v;

                for (b = 0; b < 4; b = b + 1) begin : g_b
                    wire ld = ((CG != 0) ? sv[k-1] : 1'b1) &
                              ((ZS != 0) ? ~sz[(k-1)*4 + b] : 1'b1);
                    cg_reg #(.W(DATA_W), .ICG(CG), .RST(0)) u_b (
                        .clk(clk), .rst_n(rst_n), .en(ld),
                        .d(sa[(k-1)*GW + DATA_W*b +: DATA_W]), .q(sa[k*GW + DATA_W*b +: DATA_W]));
                end

                if (ZS != 0) begin : g_zf
                    cg_reg #(.W(4), .ICG(CG), .RST(1), .RV(4'hF)) u_z (
                        .clk(clk), .rst_n(rst_n), .en((CG != 0) ? sv[k-1] : 1'b1),
                        .d(sz[(k-1)*4 +: 4]), .q(sz[k*4 +: 4]));
                end else begin : g_nzf
                    assign sz[k*4 +: 4] = 4'h0;
                end
            end

            assign row_a[r*GW +: GW] = sa[r*GW +: GW];
            assign row_z[r*4 +: 4]   = sz[r*4 +: 4];
            assign row_v[r]          = sv[r];
        end
    endgenerate

    // ------------------------------------------------------------------
    // PE grid
    // ------------------------------------------------------------------
    // only column 0's valid is needed unless the de-skew is clock gated
    // verilator lint_off UNUSEDSIGNAL
    wire [N-1:0]       v_bot;
    // verilator lint_on UNUSEDSIGNAL
    wire [N*ACC_W-1:0] ps_bot;

    // active_flat is a measurement port used only by the testbench
    // verilator lint_off PINCONNECTEMPTY
    dense_array #(
        .R          (R),
        .N          (N),
        .DATA_W     (DATA_W),
        .ACC_W      (ACC_W),
        .ZERO_SKIP  (ZS),
        .CLOCK_GATE (CG),
        .WEIGHT_GATE(WEIGHT_GATE != 0 ? 1 : 0)
    ) u_array (
        .clk         (clk),
        .rst_n       (rst_n),
        .w_we        (w_we),
        .w_row       (w_row),
        .w_col       (w_col),
        .w_word      (w_word),
        .v_row       (row_v),
        .a_row       (row_a),
        .z_row       (row_z),
        .v_bot       (v_bot),
        .ps_bot      (ps_bot),
        .active_flat ()
    );
    // verilator lint_on PINCONNECTEMPTY

    // ------------------------------------------------------------------
    // output de-skew: column j passes through N-1-j register stages
    // column 0's valid chain is y_valid; with CLOCK_GATE every column
    // carries its own valid chain to gate its data stages
    // ------------------------------------------------------------------
    generate
        for (j = 0; j < N; j = j + 1) begin : g_out
            localparam D = N - 1 - j;
            wire [(D+1)*ACC_W-1:0] da;
            wire [D:0]             dv;
            assign da[ACC_W-1:0] = ps_bot[j*ACC_W +: ACC_W];
            assign dv[0]         = v_bot[j];

            for (k = 1; k <= D; k = k + 1) begin : g_st
                if (j == 0 || CG != 0) begin : g_v
                    reg v;
                    always @(posedge clk or negedge rst_n) begin
                        if (!rst_n) v <= 1'b0;
                        else        v <= dv[k-1];
                    end
                    assign dv[k] = v;
                end else begin : g_nv
                    assign dv[k] = 1'b1;
                end
                cg_reg #(.W(ACC_W), .ICG(CG), .RST(0)) u_d (
                    .clk(clk), .rst_n(rst_n), .en((CG != 0) ? dv[k-1] : 1'b1),
                    .d(da[(k-1)*ACC_W +: ACC_W]), .q(da[k*ACC_W +: ACC_W]));
            end

            assign y_data[j*ACC_W +: ACC_W] = da[D*ACC_W +: ACC_W];
            if (j == 0) begin : g_yv
                assign y_valid = dv[D];
            end
        end
    endgenerate

endmodule
