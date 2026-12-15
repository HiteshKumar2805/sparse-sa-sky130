| Model | Test accuracy, mean +- std over 3 seeds |
|---|---|
| Float, dense | 97.75% +- 0.09 |
| Float, 2:4 one-shot (no fine-tune) | 95.10% +- 0.65 |
| Float, 2:4 fine-tuned | 97.89% +- 0.05 |
| INT8, dense | 97.75% +- 0.07 |
| INT8, 2:4 one-shot (no fine-tune) | 95.06% +- 0.70 |
| INT8, 2:4 fine-tuned (what the chip computes) | 97.90% +- 0.07 |

Network 784-128-10, MNIST 60k train / 10k test.
Array model bit-exact with plain integer matmul (first 100 test images, every seed): True
- input zeros (pixels): 80.77% +- 0.00
- hidden activation zeros (after ReLU): 45.13% +- 0.77
- non-zero weights after INT8 quantization: 39.07% +- 0.45
