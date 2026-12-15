// NPU core top level (4x4): host register bus, weight / bias registers, X and Y buffers,
// controller FSM, sparse systolic array and post-processing stage.
//
// Host bus (single-cycle write, read data valid the cycle after h_re):
//   h_addr[13:12] = 0  configuration area
//       h_addr[11:8] = 0  registers   (word = h_addr[4:2])
//           0 CTRL   W   bit0 = start (ignored while busy)
//           1 STATUS R   bit0 = busy, bit1 = done (cleared by start)
//           2 M      RW  number of X beats (1..DEPTH)
//           3 MULT   RW  requant multiplier [15:0]
//           4 CFG    RW  {acc[8], relu[7], raw[6], shift[5:0]}
//                         acc = 1: add the Y buffer's current contents (raw 32-bit sums of a
//                         previous run) to the array outputs before post-processing, so a
//                         layer with K > 16 runs as K/16 passes over the same Y buffer
//           5 CYCLES R   cycles from start to done
//       h_addr[11:8] = 1  weight words, PE (r,c) at word 4*r + c, 20 bits each
//       h_addr[11:8] = 2  bias words, lane j at word j
//   h_addr[13:12] = 1  X buffer, word 4*beat + k = x_data[32*k +: 32] of that beat   (W)
//   h_addr[13:12] = 2  Y buffer, word 4*beat + j = lane j of that output beat       (R)
//
// Run: write weights, bias, M, MULT, CFG and the X buffer, write CTRL = 1, poll STATUS
// until done, read the Y buffer.
// Layer with K = 16*T inputs: T passes with the same output columns; passes 0..T-2 use
// raw = 1 and bias = 0 (pass 0 with acc = 0, later ones with acc = 1); the last pass uses
// acc = 1 with the real bias and requantization (or raw for logits). The array and post-processing are fixed at 4 x 4.
// The buffers are flip-flop arrays for now; a real chip would use SRAM macros.
module npu_top #(
    parameter DEPTH     = 64,
    parameter ZERO_SKIP = 1,
    parameter CLOCK_GATE = 1
) (
    input  wire        clk,
    input  wire        rst_n,

    input  wire        h_we,
    input  wire        h_re,
    // verilator lint_off UNUSEDSIGNAL
    input  wire [15:0] h_addr,      // bits 15:14 and 1:0 are not decoded
    // verilator lint_on UNUSEDSIGNAL
    input  wire [31:0] h_wdata,
    output reg  [31:0] h_rdata
);

    localparam R = 4, N = 4;
    localparam AW = $clog2(DEPTH);
    localparam [2:0] S_IDLE = 3'd0, S_LOADW = 3'd1, S_STREAM = 3'd2, S_DRAIN = 3'd3, S_DONE = 3'd4;

    // ------------------------------------------------------------------
    // storage
    // ------------------------------------------------------------------
    reg [19:0]  wreg [0:R*N-1];
    reg [31:0]  breg [0:N-1];
    reg [127:0] xbuf [0:DEPTH-1];
    reg [127:0] ybuf [0:DEPTH-1];

    reg [7:0]   m_reg;
    reg [15:0]  mult_reg;
    reg         relu_reg, raw_reg, acc_reg;
    reg [5:0]   shift_reg;
    reg [31:0]  cycles;

    reg [2:0]   state;
    reg [4:0]   wcnt;
    reg [7:0]   beat;
    reg [7:0]   optr;
    reg [7:0]   aptr;    // array output beat (accumulate-mode read pointer)

    wire [1:0]  area = h_addr[13:12];
    wire [3:0]  sub  = h_addr[11:8];
    wire        busy = (state != S_IDLE) && (state != S_DONE);
    wire        start = h_we && (area == 2'd0) && (sub == 4'd0) && (h_addr[4:2] == 3'd0) &&
                        h_wdata[0] && !busy;

    // ------------------------------------------------------------------
    // datapath
    // ------------------------------------------------------------------
    wire              arr_w_we   = (state == S_LOADW);
    wire [1:0]        arr_w_row  = wcnt[3:2];
    wire [1:0]        arr_w_col  = wcnt[1:0];
    wire [19:0]       arr_w_word = wreg[wcnt[3:0]];
    wire              arr_x_v    = (state == S_STREAM);
    wire [127:0]      arr_x_d    = xbuf[beat[AW-1:0]];
    wire              arr_y_v;
    wire [N*32-1:0]   arr_y_d;

    sparse_sa_top #(.R(R), .N(N), .DATA_W(8), .ACC_W(32), .ZERO_SKIP(ZERO_SKIP), .CLOCK_GATE(CLOCK_GATE)) u_array (
        .clk(clk), .rst_n(rst_n),
        .w_we(arr_w_we), .w_row(arr_w_row), .w_col(arr_w_col), .w_word(arr_w_word),
        .x_valid(arr_x_v), .x_data(arr_x_d),
        .y_valid(arr_y_v), .y_data(arr_y_d)
    );

    wire              pp_v;
    wire [N*32-1:0]   pp_d;
    wire [N*32-1:0]   bias_flat = {breg[3], breg[2], breg[1], breg[0]};

    // accumulate mode: previous raw sums of this beat are added before post-processing.
    // ybuf[aptr] is written back only 4 cycles later (post-processing latency), and
    // every beat has its own address, so the read always sees the previous run's value.
    wire [N*32-1:0]   acc_prev = ybuf[aptr[AW-1:0]];
    wire [N*32-1:0]   pp_in;
    genvar gl;
    generate
        for (gl = 0; gl < N; gl = gl + 1) begin : g_acc
            assign pp_in[32*gl +: 32] = arr_y_d[32*gl +: 32] + (acc_reg ? acc_prev[32*gl +: 32] : 32'd0);
        end
    endgenerate

    postproc #(.N(N)) u_pp (
        .clk(clk), .rst_n(rst_n),
        .in_valid(arr_y_v), .in_data(pp_in),
        .bias(bias_flat), .mult(mult_reg), .shift(shift_reg),
        .relu_en(relu_reg), .raw(raw_reg),
        .out_valid(pp_v), .out_data(pp_d)
    );

    // ------------------------------------------------------------------
    // controller
    // ------------------------------------------------------------------
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state  <= S_IDLE;
            wcnt   <= 5'd0;
            beat   <= 8'd0;
            cycles <= 32'd0;
        end else begin
            if (busy) cycles <= cycles + 32'd1;
            case (state)
                S_IDLE, S_DONE: begin
                    if (start) begin
                        state  <= S_LOADW;
                        wcnt   <= 5'd0;
                        beat   <= 8'd0;
                        cycles <= 32'd0;
                    end
                end
                S_LOADW: begin
                    wcnt <= wcnt + 5'd1;
                    if (wcnt == R*N-1) state <= S_STREAM;
                end
                S_STREAM: begin
                    beat <= beat + 8'd1;
                    if (beat == m_reg - 8'd1) state <= S_DRAIN;
                end
                S_DRAIN: begin
                    if (pp_v && optr == m_reg - 8'd1) state <= S_DONE;
                end
                default: state <= S_IDLE;
            endcase
        end
    end

    // output buffer: results start arriving while X is still streaming, so collect
    // them in both the STREAM and DRAIN states
    wire out_take = pp_v && (state == S_STREAM || state == S_DRAIN);
    always @(posedge clk) begin
        if (out_take) ybuf[optr[AW-1:0]] <= pp_d;
    end
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) optr <= 8'd0;
        else if (start) optr <= 8'd0;
        else if (out_take) optr <= optr + 8'd1;
    end
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) aptr <= 8'd0;
        else if (start) aptr <= 8'd0;
        else if (arr_y_v) aptr <= aptr + 8'd1;
    end

    // ------------------------------------------------------------------
    // host access
    // ------------------------------------------------------------------
    integer k;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            m_reg     <= 8'd0;
            mult_reg  <= 16'd0;
            relu_reg  <= 1'b0;
            raw_reg   <= 1'b0;
            acc_reg   <= 1'b0;
            shift_reg <= 6'd0;
            for (k = 0; k < N; k = k + 1) breg[k] <= 32'd0;
        end else if (h_we) begin
            if (area == 2'd0) begin
                case (sub)
                    4'd0: begin
                        case (h_addr[4:2])
                            3'd2: m_reg    <= h_wdata[7:0];
                            3'd3: mult_reg <= h_wdata[15:0];
                            3'd4: begin
                                acc_reg   <= h_wdata[8];
                                relu_reg  <= h_wdata[7];
                                raw_reg   <= h_wdata[6];
                                shift_reg <= h_wdata[5:0];
                            end
                            default: ;
                        endcase
                    end
                    4'd2: breg[h_addr[3:2]] <= h_wdata;
                    default: ;
                endcase
            end
        end
    end

    always @(posedge clk) begin
        if (h_we) begin
            if (area == 2'd0 && sub == 4'd1) wreg[h_addr[5:2]] <= h_wdata[19:0];
            if (area == 2'd1) xbuf[h_addr[AW+3:4]][32*h_addr[3:2] +: 32] <= h_wdata;
        end
    end

    reg done_flag;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) done_flag <= 1'b0;
        else if (start) done_flag <= 1'b0;
        else if (state == S_DONE) done_flag <= 1'b1;
    end

    always @(posedge clk) begin
        if (h_re) begin
            h_rdata <= 32'd0;
            case (area)
                2'd0: begin
                    case (sub)
                        4'd0: case (h_addr[4:2])
                            3'd1: h_rdata <= {30'd0, (state == S_DONE) | done_flag, busy};
                            3'd2: h_rdata <= {24'd0, m_reg};
                            3'd3: h_rdata <= {16'd0, mult_reg};
                            3'd4: h_rdata <= {23'd0, acc_reg, relu_reg, raw_reg, shift_reg};
                            3'd5: h_rdata <= cycles;
                            default: ;
                        endcase
                        4'd1: h_rdata <= {12'd0, wreg[h_addr[5:2]]};
                        4'd2: h_rdata <= breg[h_addr[3:2]];
                        default: ;
                    endcase
                end
                2'd2: h_rdata <= ybuf[h_addr[AW+3:4]][32*h_addr[3:2] +: 32];
                default: ;
            endcase
        end
    end

endmodule
