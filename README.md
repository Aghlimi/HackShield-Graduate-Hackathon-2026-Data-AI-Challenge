# VeriClaim - explainable automobile claim adjudication

**HackShield Graduate Hackathon 2026 - Track Data & AI - Team L2Asatir**

VeriClaim turns a synthetic automobile claim file into an auditable decision:
**covered**, **not covered**, or **human review**, with a separate
**fraud-review** route when contradictions are material. Every decision points
to concrete evidence IDs and contract clauses; an invalid citation is rejected
before a decision can be shown or persisted.

The default path is local, deterministic and offline: **no API key, no paid
model call, no external service**.

![VeriClaim workspace](docs/screenshots/workspace.png)

## What is implemented

- Claim ingestion and validation: policy lookup, incident date/type/amount,
  attachments, missing files, unsupported types, invalid dates, unknown policy.
- Four specialists: form, documents (PDF/text), vision (SVG/raster) and
  contract retrieval.
- A typed, schema-validated `EvidenceStore` containing atomic evidence,
  policy coverage, retrieved clauses, consistency findings and fraud signals.
- A **blind arbitrator** that receives only the `EvidenceStore`, never the raw
  files. A test proves it still decides after raw attachments are removed.
- A three-level citation gate: ID existence, citation type, non-empty
  evidential support. Invalid output is rejected, regenerated once, then
  safely abstained with `citation_invalid`.
- Explainable fraud score using weighted noisy-OR; a signal is never presented
  as proof of fraud. High risk routes to **fraud review**, not an accusation.
- A generated customer decision letter with French framing, plus a FastAPI review workspace and a
  human-review queue that records reviewer decisions.
- Reproducible evaluation: 4 official cases, 20 regression cases, 12 held-out
  cases, 6 deliberately hard vision-stress cases, unit/API tests and metrics.

## Quickstart

Prerequisites: Python 3.10+ (tested with 3.13), `libcairo2` for `cairosvg`,
and a normal C build environment. No credentials are required.

```bash
git clone <your-fork-url>
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'

# 1. Process the four official cases and the sample claim
vericlaim demo

# 2. Contract/schema validation
vericlaim validate

# 3. Full test suite (42 tests)
pytest -q

# 4. Reproduce all reported metrics and artefacts
python scripts/evaluate.py
python scripts/evaluate_vision_stress.py

# 5. Open the review workspace
vericlaim serve --port 8000
# http://127.0.0.1:8000
```

`make install`, `make test`, `make evaluate`, `make serve` and `make report`
wrap the same commands.

### Process one claim

```bash
vericlaim process CLM-SYN-001
vericlaim process CLM-SYN-003 --json
```

### Repository map

```text
vericlaim/                 implementation
  agents/                  form, documents, vision, consistency, fraud
  arbitrator.py            blind decision function (EvidenceStore only)
  citations.py             citation gate
  orchestrator.py          deterministic coordinator
  api.py / dashboard/      FastAPI + offline review UI
  evaluation.py            metrics, confusion matrices, charts, per-100k
data/synthetic-dataset/    supplied official cases
data/sample-claim/         supplied sample claim
data/eval-benchmark/       generated 20-case regression set
data/holdout-benchmark/    generated 12-case held-out set
data/vision-stress/        generated image stress set
results/                   measured artefacts and screenshots data
docs/                      architecture, screenshots and PDF report
scripts/                   reproducible benchmark/report/evaluation scripts
tests/                     42 pytest tests
```

## Official synthetic cases

Run with `vericlaim demo`; decisions are also persisted under
`results/decisions/`.

| Case | Expected behaviour | VeriClaim result | Fraud | Eligible | Citations |
| --- | --- | --- | ---: | ---: | --- |
| `CLM-SYN-001` | covered, automatic, deductible applied | covered / automatic | 0.00 | EUR 1,550 | `C-01`, `C-05` |
| `CLM-SYN-002` | human review, important evidence missing | undetermined / human review | 0.18 | - | `C-03`, `C-01` |
| `CLM-SYN-003` | fraud review, contradictions, no accusation | undetermined / fraud review | 0.93 | - | `C-01`, `C-04` |
| `CLM-SYN-004` | not covered, exclusion `C-02`, automatic | not covered / automatic | 0.12 | EUR 0 | `C-02` |

All four match the supplied labels, routes and required clause citations.
`CLM-SYN-002` has fraud risk **unknown** rather than **low**: missing critical
evidence is not evidence of low fraud risk.

## Measured results

Final run: **2026-12-10**. Raw JSON/Markdown is in `results/`; the test
output is in `results/test-results.txt` and coverage in `results/coverage.txt`.

### Acceptance, regression and held-out split

The four official cases are the acceptance set. The 20-case regression set and
12-case held-out split are separate synthetic stress sets built from the same
fictional pack. The held-out split was executed once after the rules were
frozen; it was not used to tune thresholds.

| Set | Cases | Decision accuracy | Routing accuracy | Citation validity | Required-clause recall | Fraud F1 | p95 latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Official acceptance | 4 | 100% | 100% | 100% | 100% | 1.00 | 241 ms cold start |
| Regression | 20 | 100% | 100% | 100% | 100% | 1.00 | 29 ms |
| Held-out | 12 | 100% | 100% | 100% | 100% | 1.00 | 26 ms |

These are **small synthetic benchmarks, not a claim of real-world accuracy**.
The held-out fraud matrix is 3 true positives, 0 false positives, 0 false
negatives and 9 true negatives. The human/fraud review rate is intentionally
conservative (58.3% on the held-out mix); see the limitations below.

### Per 100,000 claims (projected from the held-out mix)

This is the requested operational view. Counts are the measured rate applied
to 100,000 claims; percentages are of 100,000. It is a scenario, not a
forecast for a specific insurer portfolio.

| Outcome | Count per 100k | Share of 100k |
| --- | ---: | ---: |
| Automatic decisions | 41,667 | 41.7% |
| Human review | 33,333 | 33.3% |
| Fraud review | 25,000 | 25.0% |
| Covered | 25,000 | 25.0% |
| Not covered | 16,667 | 16.7% |
| Undetermined (abstention) | 58,333 | 58.3% |
| High fraud-risk alerts | 25,000 | 25.0% |
| Estimated compute cost | EUR 0 | - |
| Single-process compute time | 0.48 h | - |
| Manual hours saved (20 min/claim assumption) | 33,333 h | - |
| Manual cost saved (EUR 35/h assumption) | EUR 1,166,652 | - |

The time/cost saving is an explicit scenario: it assumes a 20-minute manual
triage per claim and EUR 35/hour. Compute cost is measured as EUR 0 because
the default pipeline runs locally and calls no paid service. A production
deployment still has infrastructure, integration and reviewer costs.

### Vision stress test: known failures

The default image specialist is a deterministic red-region segmentation with
a paint guard, not a trained damage model. A separate 6-image stress set is
reported honestly:

| Metric | Value |
| --- | ---: |
| Accuracy | 50% |
| Precision | 50% |
| Recall | 33.3% |
| F1 | 0.40 |
| TP / TN / FP / FN | 1 / 2 / 1 / 2 |

Examples: a white car with a localized red dent is detected; a red car hides
a dent (false negative), a grey dent has no red signal (false negative), and a
red traffic cone is misread as damage (false positive). The decision layer
still requires consistent evidence and contract coverage; a component-level
false positive is not automatically a payment. See `results/vision-stress.md`
and `docs/screenshots/vision-stress.png`.

### Tests

```text
42 passed
line coverage: 84% (vericlaim package)
```

Coverage includes the official cases, all 32 generated benchmark cases,
citation rejection/regeneration, blind arbitration, schema validation,
determinism, missing/corrupt/invalid inputs, multimodal extraction, letters,
the CLI and the FastAPI review flow. See `results/test-results.txt` and
`results/coverage.txt`.

## Architecture and workflow

![Architecture](docs/architecture.png)

1. **Ingest and validate.** The deterministic coordinator normalizes the
   claim, resolves policy and attachments, and records explicit errors such as
   `missing_or_invalid_incident_date`, `policy_not_found`,
   `unsupported_attachment_type` or `missing_attachment`.
2. **Fan out.** Form, document, vision and contract specialists run
   independently. Each writes atomic evidence with a stable ID, source
   reference, claim, confidence and attributes.
3. **Audit.** The consistency auditor finds missing critical evidence,
   contradictions (for example estimate before incident) and damage/description
   gaps. The fraud scorer applies documented weights with a noisy-OR.
4. **Arbitrate blind.** `vericlaim/arbitrator.py` reads only the
   `EvidenceStore`. It cannot open a claim file, image, PDF or contract.
5. **Validate citations.** The auditor checks that every evidence and clause ID
   exists, has the right type and carries substantive support. A bad output is
   rejected, regenerated once, then abstained with `citation_invalid`.
6. **Persist and explain.** The decision, trace, metrics, letter and citation
   checks are written as JSON; the dashboard exposes evidence, clauses, fraud
   signals, consistency, raw store, review queue and evaluation.

### Decision policy

- Clear exclusion (`C-02` mechanical failure, out-of-period policy) -> automatic
  **not covered**, EUR 0 indemnity, no fraud accusation.
- Covered + consistent + low fraud -> automatic **covered**, eligible amount =
  documented repair amount - policy deductible.
- Material contradiction or high fraud risk -> **fraud review**, never an
  automatic decline or accusation.
- Missing critical evidence, low-quality image or ambiguity -> **human review**
  with the missing item named.
- Invalid input -> human review with `invalid_input`; no automatic payment.
- Fraud score is a triage signal. The system does not decide guilt.

## Datasets and privacy

| Data | Use | Source / licence |
| --- | --- | --- |
| `data/synthetic-dataset` | 4 official cases, policies, contract clauses, expected labels | Supplied hackathon pack; all fictional |
| `data/sample-claim` | End-to-end sample: form, 3 SVG views, estimate, expected store | Supplied hackathon pack; all fictional |
| `data/eval-benchmark` | 20 regression cases | Generated from the synthetic pack by `scripts/build_benchmark.py` |
| `data/holdout-benchmark` | 12 held-out cases | Generated from the same pack, different dates/amounts; evaluated once |
| `data/vision-stress` | 6 hard image cases | Generated SVG scenes; no real vehicles or people |
| VehiDE | Recommended real-photo dataset | Not downloaded or committed here; Apache 2.0 per the starter pack. It is a documented extension, not a claim of this prototype |

No real customer data, personal data, credentials or API keys are committed.
`requirements.txt` in the working tree contains organizer email text and is
deliberately excluded from version control. The sample and all benchmark
events, identities and amounts are fictional.

## API and review workspace

`vericlaim serve --port 8000` starts FastAPI. Key endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Local mode, claim count, review queue |
| `GET` | `/api/claims` | Claim list with decision summaries |
| `GET` | `/api/claims/{id}` | Full decision bundle |
| `POST` | `/api/claims/{id}/process` | Re-run the pipeline |
| `GET` | `/api/claims/{id}/letter` | Customer decision letter (French framing) |
| `GET` | `/api/claims/{id}/download` | Decision JSON |
| `GET` | `/api/evaluation` | Official/regression/held-out/stress artefacts |
| `GET` | `/api/review-queue` | Pending human/fraud reviews |
| `POST` | `/api/reviews/{id}` | Record reviewer decision and notes |

OpenAPI is at `/docs`. The review workspace has no authentication in this
prototype; reviewer identity is recorded as supplied and should be protected
behind SSO in production.

## Limitations and future work

- The benchmark is synthetic and tiny. 100% on the regression/held-out sets
  demonstrates contract compliance and regression safety, not production
  accuracy. A real validation needs a licensed, representative sample.
- Vision is a deterministic red-region baseline with a paint guard. Real
  photographs, low-contrast/white damage, repainted panels, red cars and
  scene objects are failure modes (documented in the stress test). A licensed
  VehiDE-trained detector can be plugged into
  `vericlaim/plugins/vision_adapter.py`; no external call is made by default.
- Document extraction is regex/UTF-8/pypdf based, not OCR for arbitrary scans.
  Real scanned PDFs need an OCR adapter and confidence calibration.
- Contract retrieval is section-aware lexical ranking, not a legal reasoner.
  Clause applicability should be reviewed by a qualified handler.
- The 58.3% held-out human/fraud review rate is deliberately conservative.
  Thresholds should be calibrated on a real labelled portfolio; lowering them
  trades automation for risk.
- The per-100k manual-saving projection uses explicit assumptions and should
  not be read as a measured AXA baseline. Local compute cost is EUR 0; hosting,
  integration and reviewer time are not included.
- No authentication, rate limiting, payment execution or case-management
  integration is included. This is a prototype, not a production claims system.

Future work: licensed real-photo training/evaluation, OCR and document layout
models, calibrating fraud and routing thresholds on historical claims,
retrieval evaluation with legal experts, immutable audit storage, SSO,
and a shadow-mode pilot with human reviewers.

## Team and deliverables

**Team:** L2Asatir - branch `BRANCH_l2asatir`

| Member | Email | Role |
| --- | --- | --- |
| Aghlimi | ahmedghlimi123@gmail.com | Core pipeline, tests, API and review workspace |
| Ayoub Ouahidi | ouahidi.ayoub2002@gmail.com | Datasets, evaluation and reporting |

Both contributors are registered for Team L2Asatir. The commit history is split
by contribution area so that the implementation and the data/evaluation/report
work are both visible.

- PDF report: [`docs/VeriClaim_Report.pdf`](docs/VeriClaim_Report.pdf)
- Decision examples: `results/example-decision.json`, `results/decisions/`
- Evaluation: `results/evaluation.json`, `results/holdout-benchmark-evaluation.json`
- Vision stress: `results/vision-stress.json`
- Test output: `results/test-results.txt`; coverage: `results/coverage.txt`
- Demo summary: `results/demo-summary.md`

## Reproduce the report

```bash
python scripts/build_benchmark.py
python scripts/evaluate.py
python scripts/evaluate_vision_stress.py
python scripts/build_architecture.py
python scripts/build_report.py
```

The report is generated from measured JSON, not hand-typed numbers. All dates
are synthetic relative to the hackathon; the report records the final run date.

## Licence

Prototype code is provided for the hackathon under the repository's terms.
All synthetic data remains fictional. VehiDE, if downloaded separately, remains
subject to its own Apache 2.0 licence and is not redistributed here.
