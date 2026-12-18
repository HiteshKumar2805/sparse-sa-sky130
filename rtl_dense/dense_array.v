// R x N grid of dense PEs (baseline, no sparsity) (no input skew; see dense_sa_top for the skew).
//
//   activations (and their byte-zero flags) flow left -> right through the a_chain registers
//   partial sums flow top  -> bottom through the ps_chain registers
//
// Row r must receive its activation group r cycles later than row 0 (the top
// level takes care of that).
module dense_array #(
    parameter R         = 4,
    parameter N         = 4,
    parameter DATA_W    = 8,
    parameter ACC_W     = 32,
    parameter ZERO_SKIP = 1,
    parameter CLOCK_GATE = 1,
    parameter WEIGHT_GATE = 0,
    parameter RW        = (R > 1) ? $clog2(R) : 1,
    parameter CW        = (N > 1) ? $clog2(N) : 1
) (
    input  wire                  clk,
    input  wire                  rst_n,

    // weight load, one PE per cycle
    input  wire                  w_we,
    input  wire [RW-1:0]         w_row,
    input  wire [CW-1:0]         w_col,
    input  wire [4*DATA_W-1:0]   w_word,

    // activation groups entering the left edge, one group of 4 DATA_W-bit values per row
    input  wire [R-1:0]          v_row,
    input  wire [R*4*DATA_W-1:0] a_row,
    input  wire [R*4-1:0]        z_row,

    // partial sums leaving the bottom edge, one per column
    output wire [N-1:0]          v_bot,
    output wire [N*ACC_W-1:0]    ps_bot,

    // measurement only
    output wire [R*N*4-1:0]      active_flat
);

    // the rightmost a_out of every row has no consumer, by design
    // verilator lint_off UNUSEDSIGNAL
    wire [R*(N+1)*4*DATA_W-1:0] a_chain;
    wire [R*(N+1)*4-1:0]        z_chain;
    // verilator lint_on UNUSEDSIGNAL
    wire [R*(N+1)-1:0]          v_chain;
    wire [(R+1)*N*ACC_W-1:0]    ps_chain;

    localparam GW = 4*DATA_W;   // one activation group

    genvar r, j;
    generate
        for (r = 0; r < R; r = r + 1) begin : g_row
            assign a_chain[(r*(N+1))*GW +: GW] = a_row[r*GW +: GW];
            assign v_chain[r*(N+1)]            = v_row[r];
            assign z_chain[(r*(N+1))*4 +: 4]  = z_row[r*4 +: 4];

            for (j = 0; j < N; j = j + 1) begin : g_col
                wire load = w_we && (w_row == r) && (w_col == j);

                dense_pe #(
                    .DATA_W    (DATA_W),
                    .ACC_W     (ACC_W),
                    .ZERO_SKIP (ZERO_SKIP),
                    .CLOCK_GATE(CLOCK_GATE),
                    .WEIGHT_GATE(WEIGHT_GATE)
                ) u_pe (
                    .clk         (clk),
                    .rst_n       (rst_n),
                    .w_load      (load),
                    .w_word      (w_word),
                    .a_valid_in  (v_chain[r*(N+1)+j]),
                    .a_in        (a_chain[(r*(N+1)+j)*GW +: GW]),
                    .a_zero_in   (z_chain[(r*(N+1)+j)*4 +: 4]),
                    .a_valid_out (v_chain[r*(N+1)+j+1]),
                    .a_out       (a_chain[(r*(N+1)+j+1)*GW +: GW]),
                    .a_zero_out  (z_chain[(r*(N+1)+j+1)*4 +: 4]),
                    .psum_in     (ps_chain[(r*N+j)*ACC_W +: ACC_W]),
                    .psum_out    (ps_chain[((r+1)*N+j)*ACC_W +: ACC_W]),
                    .active      (active_flat[(r*N+j)*4 +: 4])
                );
            end
        end

        for (j = 0; j < N; j = j + 1) begin : g_edge
            assign ps_chain[j*ACC_W +: ACC_W]  = {ACC_W{1'b0}};
            assign v_bot[j]                    = v_chain[(R-1)*(N+1)+j+1];
            assign ps_bot[j*ACC_W +: ACC_W]    = ps_chain[(R*N+j)*ACC_W +: ACC_W];
        end
    endgenerate

endmodule
