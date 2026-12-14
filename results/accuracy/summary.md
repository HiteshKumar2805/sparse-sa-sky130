| Model | Test accuracy, mean +- std over 10 seeds |
|---|---|
| Float, dense | 97.69% +- 0.44 |
| Float, 2:4 one-shot (no fine-tune) | 89.67% +- 4.16 |
| Float, 2:4 fine-tuned | 97.53% +- 0.39 |
| INT8, dense | 97.64% +- 0.51 |
| INT8, 2:4 one-shot (no fine-tune) | 89.76% +- 4.03 |
| INT8, 2:4 fine-tuned (what the chip computes) | 97.49% +- 0.28 |
| INT8, 2:4 through the array model | 97.49% +- 0.28 |

Array model bit-exact with plain integer matmul on every seed: True
- layer-1 input zeros (pixels): 49.0% +- 0.2
- hidden activation zeros (after ReLU): 24.0% +- 4.3
- layer-1 non-zero MAC slots: 61.3% +- 3.6
- layer-2 non-zero MAC slots: 81.0% +- 3.1
- overall non-zero MAC slots: 63.9% +- 3.0
- non-zero weights after INT8 quantization: 46.7% +- 2.2
