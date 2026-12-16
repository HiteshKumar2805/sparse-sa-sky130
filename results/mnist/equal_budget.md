| Model (mnist, 5 seeds) | Float | INT8 |
|---|---|---|
| Dense, 10 epochs | 97.77% +- 0.11 | 97.76% +- 0.10 |
| Dense, 10+10 epochs (equal budget) | 98.07% +- 0.08 | 98.05% +- 0.08 |
| 2:4 one-shot (no fine-tune) | 94.58% +- 0.85 | 94.56% +- 0.87 |
| 2:4, 10+10 epochs (fine-tuned) | 97.90% +- 0.06 | 97.90% +- 0.06 |

Paired INT8 gap (dense equal budget - 2:4), mean +- std over seeds: 0.15 +- 0.05 points (t = 7.4)
