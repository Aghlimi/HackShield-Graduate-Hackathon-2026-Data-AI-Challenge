# VeriClaim evaluation - official-cases

Generated: 2026-12-10T14:58:28+00:00  
Cases: 4

## Headline metrics

| Metric | Value |
| --- | ---: |
| Decision accuracy | 100.0% |
| Routing accuracy | 100.0% |
| Required-clause recall | 100.0% |
| Citation validity (exists + supported) | 100.0% |
| Fraud-risk accuracy | 100.0% |
| Fraud precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| Automatic rate | 50.0% |
| Human review rate | 25.0% |
| Fraud review rate | 25.0% |
| Error-handling accuracy | 100.0% |
| Document amount extraction recall | 100.0% |
| Image analysis coverage | 100.0% |
| Mean / p95 latency | 80.8 ms / 240.9 ms |
| Throughput (single process) | 44582.0 claims/hour |
| Measured compute cost | 0.00 EUR/claim |

## Per 100,000 claims (projected from measured mix)

| Outcome | Count / 100k | Share |
| --- | ---: | ---: |
| Automatic decisions | 50,000 | 50.0% |
| Human review | 25,000 | 25.0% |
| Fraud review | 25,000 | 25.0% |
| Covered | 25,000 | 25.0% |
| Not covered | 25,000 | 25.0% |
| Undetermined (abstention) | 50,000 | 50.0% |
| High fraud-risk alerts | 25,000 | 25.0% |
| Estimated compute cost | 0.00 EUR | - |
| Single-process compute hours | 2.2 h | - |
| Manual hours saved (20 min/claim assumption) | 33331 h | - |
| Manual cost saved (35 EUR/h assumption) | 1,166,588 EUR | - |

## Confusion matrices

Decision:

| expected \ predicted | covered | not_covered | undetermined |
| --- | ---: | ---: | ---: |
| covered | 1 | 0 | 0 |
| not_covered | 0 | 1 | 0 |
| undetermined | 0 | 0 | 2 |

Fraud (positive = high risk):

| | predicted high | predicted not high |
| --- | ---: | ---: |
| actual high | 1 | 0 |
| actual not high | 0 | 3 |

## Cases

| Claim | Expected | Predicted | Route | Fraud | Citations | Latency |
| --- | --- | --- | --- | ---: | --- | ---: |
| CLM-SYN-001 | covered | covered | automatic | 0.00 | valid / req yes | 280 ms OK |
| CLM-SYN-002 | undetermined | undetermined | human_review | 0.18 | valid / req yes | 21 ms OK |
| CLM-SYN-003 | undetermined | undetermined | fraud_review | 0.93 | valid / req yes | 21 ms OK |
| CLM-SYN-004 | not_covered | not_covered | automatic | 0.12 | valid / req yes | 1 ms OK |

## Notes

- All claims, documents and images are synthetic; no real customer data is used.
- The four official cases are the acceptance set; this benchmark is a separate regression/holdout split.
- Cost is measured as 0 EUR because the default pipeline is local and deterministic (no paid API).
- The per-100k manual-time projection assumes 20 minutes of manual triage per claim and 35 EUR/hour; it is an explicit scenario, not a measured insurer baseline.
- The image baseline is a deterministic red-region segmentation with a paint guard; real photographs, repainted panels and low-contrast damage remain limitations.
