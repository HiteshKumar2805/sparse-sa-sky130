// Chip top level: SPI pins -> host bus -> NPU core.
module chip_top #(
    parameter DEPTH = 16   // beats per buffer; the testbench overrides it to 64
) (
    input  wire clk,
    input  wire rst_n,
    input  wire spi_sck,
    input  wire spi_cs_n,
    input  wire spi_mosi,
    output wire spi_miso
);
    wire        h_we, h_re;
    wire [15:0] h_addr;
    wire [31:0] h_wdata, h_rdata;

    spi_slave u_spi (.clk(clk), .rst_n(rst_n), .sck(spi_sck), .cs_n(spi_cs_n), .mosi(spi_mosi),
        .miso(spi_miso), .h_we(h_we), .h_re(h_re), .h_addr(h_addr), .h_wdata(h_wdata),
        .h_rdata(h_rdata));

    npu_top #(.DEPTH(DEPTH), .ZERO_SKIP(1)) u_npu (.clk(clk), .rst_n(rst_n),
        .h_we(h_we), .h_re(h_re), .h_addr(h_addr), .h_wdata(h_wdata), .h_rdata(h_rdata));
endmodule
