# VeriClaim evaluation - holdout-benchmark

Generated: 2026-12-10T14:58:30+00:00  
Cases: 12

## Headline metrics

| Metric | Value |
| --- | ---: |
| Decision accuracy | 100.0% |
| Routing accuracy | 100.0% |
| Required-clause recall | 100.0% |
| Citation validity (exists + supported) | 100.0% |
| Fraud-risk accuracy | 100.0% |
| Fraud precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| Automatic rate | 41.7% |
| Human review rate | 33.3% |
| Fraud review rate | 25.0% |
| Error-handling accuracy | 100.0% |
| Document amount extraction recall | 100.0% |
| Image analysis coverage | 100.0% |
| Mean / p95 latency | 17.2 ms / 25.8 ms |
| Throughput (single process) | 209790.2 claims/hour |
| Measured compute cost | 0.00 EUR/claim |

## Per 100,000 claims (projected from measured mix)

| Outcome | Count / 100k | Share |
| --- | ---: | ---: |
| Automatic decisions | 41,667 | 41.7% |
| Human review | 33,333 | 33.3% |
| Fraud review | 25,000 | 25.0% |
| Covered | 25,000 | 25.0% |
| Not covered | 16,667 | 16.7% |
| Undetermined (abstention) | 58,333 | 58.3% |
| High fraud-risk alerts | 25,000 | 25.0% |
| Estimated compute cost | 0.00 EUR | - |
| Single-process compute hours | 0.5 h | - |
| Manual hours saved (20 min/claim assumption) | 33333 h | - |
| Manual cost saved (35 EUR/h assumption) | 1,166,652 EUR | - |

## Confusion matrices

Decision:

| expected \ predicted | covered | not_covered | undetermined |
| --- | ---: | ---: | ---: |
| covered | 3 | 0 | 0 |
| not_covered | 0 | 2 | 0 |
| undetermined | 0 | 0 | 7 |

Fraud (positive = high risk):

| | predicted high | predicted not high |
| --- | ---: | ---: |
| actual high | 3 | 0 |
| actual not high | 0 | 9 |

## Cases

| Claim | Expected | Predicted | Route | Fraud | Citations | Latency |
| --- | --- | --- | --- | ---: | --- | ---: |
| CLM-HOLD-001 | covered | covered | automatic | 0.00 | valid / req yes | 24 ms OK |
| CLM-HOLD-002 | covered | covered | automatic | 0.00 | valid / req yes | 19 ms OK |
| CLM-HOLD-003 | covered | covered | automatic | 0.00 | valid / req yes | 20 ms OK |
| CLM-HOLD-004 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 2 ms OK |
| CLM-HOLD-005 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 22 ms OK |
| CLM-HOLD-006 | undetermined | undetermined | fraud_review | 0.65 | valid / req yes | 28 ms OK |
| CLM-HOLD-007 | undetermined | undetermined | fraud_review | 0.70 | valid / req yes | 21 ms OK |
| CLM-HOLD-008 | not_covered | not_covered | automatic | 0.12 | valid / req yes | 22 ms OK |
| CLM-HOLD-009 | not_covered | not_covered | automatic | 0.12 | valid / req yes | 2 ms OK |
| CLM-HOLD-010 | undetermined | undetermined | human_review | 0.18 | valid / req yes | 24 ms OK |
| CLM-HOLD-011 | undetermined | undetermined | fraud_review | 0.65 | valid / req yes | 22 ms OK |
| CLM-HOLD-012 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 1 ms OK |

## Notes

- All claims, documents and images are synthetic; no real customer data is used.
- The four official cases are the acceptance set; this benchmark is a separate regression/holdout split.
- Cost is measured as 0 EUR because the default pipeline is local and deterministic (no paid API).
- The per-100k manual-time projection assumes 20 minutes of manual triage per claim and 35 EUR/hour; it is an explicit scenario, not a measured insurer baseline.
- The image baseline is a deterministic red-region segmentation with a paint guard; real photographs, repainted panels and low-contrast damage remain limitations.
