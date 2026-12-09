`timescale 1ns / 1ns
module adder_32bit(
    input wire [31:0] A, B,
    output wire [31:0] S,
    output wire C32
);
    assign {C32, S} = {1'b0, A} + {1'b0, B};
endmodule
