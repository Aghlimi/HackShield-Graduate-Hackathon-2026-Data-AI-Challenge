# VeriClaim vision stress test

Deliberately hard synthetic views, executed once. This exposes the limits of the deterministic red-region baseline.

| Metric | Value |
| --- | ---: |
| Accuracy | 50.0% |
| Precision | 50.0% |
| Recall | 33.3% |
| F1 | 0.40 |
| TP / TN / FP / FN | 1 / 2 / 1 / 2 |

| View | Expected | Predicted | Outcome | Red area | Paint guard |
| --- | --- | --- | --- | ---: | --- |
| white-car-localised-red-damage | damage | damage | correct | 1.02% | False |
| white-car-clear | clear | clear | correct | 0.00% | False |
| red-car-clear | clear | clear | correct | 15.55% | True |
| red-car-with-damage | damage | clear | false_negative | 15.25% | True |
| white-car-grey-dent | damage | clear | false_negative | 0.00% | False |
| white-car-red-cone | clear | damage | false_positive | 0.74% | False |

The failures are intentional examples for the report: a red car hides a dent, a grey dent has no red signal, and a red traffic cone is misread as damage.
