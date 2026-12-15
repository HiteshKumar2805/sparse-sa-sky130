# End-to-end inference on the NPU (2:4 sparse INT8 784-128-10 MLP, MNIST test set)

- images: 1000 in 63 batches of 16; NPU runs: 100296 (layer 1: 98784, layer 2: 1512)
- accuracy on the NPU: 98.10%  (integer reference: 98.10%)
- NPU outputs bit-exact with the reference (hidden layer and logits): True
- compute: 4299992 cycles = 4300.0 cycles/image -> 9,302 images/s at 40 MHz, 1.89 GOPS effective, array utilization 36.9%
- batch latency (16 images, both layers): 1706.3 us
- host traffic: 9013652 words; over SPI (672 clk/word): 6.6 images/s (I/O bound)
