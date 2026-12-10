# VeriClaim evaluation - eval-benchmark

Generated: 2026-12-10T14:58:30+00:00  
Cases: 20

## Headline metrics

| Metric | Value |
| --- | ---: |
| Decision accuracy | 100.0% |
| Routing accuracy | 100.0% |
| Required-clause recall | 100.0% |
| Citation validity (exists + supported) | 100.0% |
| Fraud-risk accuracy | 100.0% |
| Fraud precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| Automatic rate | 35.0% |
| Human review rate | 45.0% |
| Fraud review rate | 20.0% |
| Error-handling accuracy | 100.0% |
| Document amount extraction recall | 100.0% |
| Image analysis coverage | 93.8% |
| Mean / p95 latency | 19.0 ms / 28.9 ms |
| Throughput (single process) | 189075.6 claims/hour |
| Measured compute cost | 0.00 EUR/claim |

## Per 100,000 claims (projected from measured mix)

| Outcome | Count / 100k | Share |
| --- | ---: | ---: |
| Automatic decisions | 35,000 | 35.0% |
| Human review | 45,000 | 45.0% |
| Fraud review | 20,000 | 20.0% |
| Covered | 25,000 | 25.0% |
| Not covered | 10,000 | 10.0% |
| Undetermined (abstention) | 65,000 | 65.0% |
| High fraud-risk alerts | 20,000 | 20.0% |
| Estimated compute cost | 0.00 EUR | - |
| Single-process compute hours | 0.5 h | - |
| Manual hours saved (20 min/claim assumption) | 33333 h | - |
| Manual cost saved (35 EUR/h assumption) | 1,166,648 EUR | - |

## Confusion matrices

Decision:

| expected \ predicted | covered | not_covered | undetermined |
| --- | ---: | ---: | ---: |
| covered | 5 | 0 | 0 |
| not_covered | 0 | 2 | 0 |
| undetermined | 0 | 0 | 13 |

Fraud (positive = high risk):

| | predicted high | predicted not high |
| --- | ---: | ---: |
| actual high | 4 | 0 |
| actual not high | 0 | 16 |

## Cases

| Claim | Expected | Predicted | Route | Fraud | Citations | Latency |
| --- | --- | --- | --- | ---: | --- | ---: |
| CLM-EVAL-001 | covered | covered | automatic | 0.00 | valid / req yes | 21 ms OK |
| CLM-EVAL-002 | covered | covered | automatic | 0.00 | valid / req yes | 23 ms OK |
| CLM-EVAL-003 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 22 ms OK |
| CLM-EVAL-004 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 2 ms OK |
| CLM-EVAL-005 | undetermined | undetermined | fraud_review | 0.65 | valid / req yes | 22 ms OK |
| CLM-EVAL-006 | undetermined | undetermined | fraud_review | 0.72 | valid / req yes | 23 ms OK |
| CLM-EVAL-007 | not_covered | not_covered | automatic | 0.12 | valid / req yes | 22 ms OK |
| CLM-EVAL-008 | not_covered | not_covered | automatic | 0.12 | valid / req yes | 1 ms OK |
| CLM-EVAL-009 | undetermined | undetermined | human_review | 0.18 | valid / req yes | 24 ms OK |
| CLM-EVAL-010 | undetermined | undetermined | fraud_review | 0.65 | valid / req yes | 23 ms OK |
| CLM-EVAL-011 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 1 ms OK |
| CLM-EVAL-012 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 3 ms OK |
| CLM-EVAL-013 | undetermined | undetermined | fraud_review | 0.65 | valid / req yes | 25 ms OK |
| CLM-EVAL-014 | covered | covered | automatic | 0.00 | valid / req yes | 22 ms OK |
| CLM-EVAL-015 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 28 ms OK |
| CLM-EVAL-016 | covered | covered | automatic | 0.00 | valid / req yes | 53 ms OK |
| CLM-EVAL-017 | covered | covered | automatic | 0.00 | valid / req yes | 24 ms OK |
| CLM-EVAL-018 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 1 ms OK |
| CLM-EVAL-019 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 21 ms OK |
| CLM-EVAL-020 | undetermined | undetermined | human_review | 0.00 | valid / req yes | 20 ms OK |

## Notes

- All claims, documents and images are synthetic; no real customer data is used.
- The four official cases are the acceptance set; this benchmark is a separate regression/holdout split.
- Cost is measured as 0 EUR because the default pipeline is local and deterministic (no paid API).
- The per-100k manual-time projection assumes 20 minutes of manual triage per claim and 35 EUR/hour; it is an explicit scenario, not a measured insurer baseline.
- The image baseline is a deterministic red-region segmentation with a paint guard; real photographs, repainted panels and low-contrast damage remain limitations.
