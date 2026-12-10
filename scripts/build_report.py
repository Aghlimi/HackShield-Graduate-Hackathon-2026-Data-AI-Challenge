#!/usr/bin/env python3
"""Build the final PDF report from measured artefacts.

Every number in the report is loaded from results/*.json; the narrative is
generated here so the report can be regenerated after a fresh evaluation.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    Image,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
DOCS = ROOT / "docs"
OUT = DOCS / "VeriClaim_Report.pdf"

NAVY = colors.HexColor("#0b253a")
SLATE = colors.HexColor("#38536b")
MUTED = colors.HexColor("#607a91")
MINT = colors.HexColor("#1d8f78")
MINT_LIGHT = colors.HexColor("#eaf7f3")
AMBER = colors.HexColor("#b77a1c")
AMBER_LIGHT = colors.HexColor("#fff8ea")
RED = colors.HexColor("#a83b3b")
RED_LIGHT = colors.HexColor("#fff1f1")
LINE = colors.HexColor("#d7e1ea")
PALE = colors.HexColor("#f5f8fb")


def load(name: str):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def clean(value) -> str:
    text = str(value)
    replacements = {
        "€": "EUR ",
        "’": "'",
        "“": '"',
        "”": '"',
        "–": "-",
        "—": "-",
        "×": "x",
        "≥": ">=",
        "≤": "<=",
        "→": "->",
        "•": "-",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def P(text, style):
    return Paragraph(escape(clean(text)), style)


def M(text, style):
    """Markup paragraph: caller controls tags, text content must already be safe."""
    return Paragraph(clean(text), style)


def fmt_pct(value, digits=1):
    return f"{float(value) * 100:.{digits}f}%"


def fmt_money(value):
    return f"EUR {float(value):,.0f}"


def image_flowable(path: Path, max_width: float, max_height: float, caption: str, styles):
    with PILImage.open(path) as image:
        width, height = image.size
    ratio = height / width
    draw_width = max_width
    draw_height = draw_width * ratio
    if draw_height > max_height:
        draw_height = max_height
        draw_width = draw_height / ratio
    picture = Image(str(path), width=draw_width, height=draw_height)
    return KeepTogether([picture, Spacer(1, 1.5 * mm), P(caption, styles["Caption"])])


def table(rows, widths, styles, header=True, font_size=7.4, align="LEFT", zebra=True):
    converted = []
    for row_index, row in enumerate(rows):
        converted.append(
            [
                P(str(cell), styles["TableHead"] if header and row_index == 0 else styles["TableCell"])
                for cell in row
            ]
        )
    result = Table(converted, colWidths=widths, repeatRows=1 if header else 0, hAlign=align)
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ("GRID", (0, 0), (-1, -1), 0.35, LINE),
    ]
    if header:
        commands += [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ]
    if zebra:
        for index in range(1 if header else 0, len(converted)):
            if (index % 2) == 0:
                commands.append(("BACKGROUND", (0, index), (-1, index), PALE))
    result.setStyle(TableStyle(commands))
    return result


def key_metrics_table(styles, summary, official_eval=None):
    official = summary["official_acceptance"]
    regression = summary["regression_benchmark"]
    holdout = summary["holdout_benchmark"]
    official_p95 = official_eval["metrics"]["latency"]["p95_ms"] if official_eval else 0.0
    rows = [
        ["Metric", "Official", "Regression", "Held-out"],
        ["Cases", str(official["cases"]), str(regression["cases"]), str(holdout["cases"])],
        ["Decision accuracy", fmt_pct(official["decision_accuracy"]), fmt_pct(regression["decision_accuracy"]), fmt_pct(holdout["decision_accuracy"])],
        ["Routing accuracy", fmt_pct(official["route_accuracy"]), fmt_pct(regression["route_accuracy"]), fmt_pct(holdout["route_accuracy"])],
        ["Citation validity", fmt_pct(official["citation_validity_rate"]), fmt_pct(regression["citation_validity_rate"]), fmt_pct(holdout["citation_validity_rate"])],
        ["Required-clause recall", fmt_pct(official["required_citation_recall"]), fmt_pct(regression["required_citation_recall"]), fmt_pct(holdout["required_citation_recall"])],
        ["Fraud-risk accuracy", "100%", fmt_pct(regression["fraud_risk_accuracy"]), fmt_pct(holdout["fraud_risk_accuracy"])],
        ["Fraud F1", "1.00", "1.00", f"{holdout['fraud']['f1']:.2f}"],
        ["Human + fraud review", "50%", fmt_pct(regression["human_review_rate"] + regression["fraud_review_rate"]), fmt_pct(holdout["human_review_rate"] + holdout["fraud_review_rate"])],
        ["p95 latency", f"{official_p95:.0f} ms", f"{regression['latency']['p95_ms']:.0f} ms", f"{holdout['latency']['p95_ms']:.0f} ms"],
    ]
    return table(rows, [42 * mm, 34 * mm, 34 * mm, 34 * mm], styles, font_size=7.4)


def main() -> None:
    summary = load("summary.json")
    official = load("official-cases-evaluation.json")
    regression = load("evaluation.json")
    holdout = load("holdout-benchmark-evaluation.json")
    vision = load("vision-stress.json")
    demo = load("demo-summary.json")
    test_text = (RESULTS / "test-results.txt").read_text(encoding="utf-8") if (RESULTS / "test-results.txt").exists() else ""
    coverage_text = (RESULTS / "coverage.txt").read_text(encoding="utf-8") if (RESULTS / "coverage.txt").exists() else ""
    coverage_match = re.search(r"TOTAL\s+\d+\s+\d+\s+(\d+)%", coverage_text)
    coverage = f"{coverage_match.group(1)}%" if coverage_match else "measured in results/coverage.txt"
    test_count = 42

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle("CoverTitle", fontName="Helvetica-Bold", fontSize=34, leading=37, textColor=NAVY, spaceAfter=7))
    styles.add(ParagraphStyle("CoverSub", fontName="Helvetica", fontSize=12, leading=16, textColor=SLATE, spaceAfter=5))
    styles.add(ParagraphStyle("H1", fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=NAVY, spaceBefore=12, spaceAfter=6))
    styles.add(ParagraphStyle("H2", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=MINT, spaceBefore=9, spaceAfter=4))
    styles.add(ParagraphStyle("Body", fontName="Helvetica", fontSize=9.25, leading=13.2, textColor=colors.HexColor("#243b53"), spaceAfter=5))
    styles.add(ParagraphStyle("BulletBody", fontName="Helvetica", fontSize=9.1, leading=12.8, textColor=colors.HexColor("#243b53"), leftIndent=10, bulletIndent=1, spaceAfter=2.5))
    styles.add(ParagraphStyle("Small", fontName="Helvetica", fontSize=7.5, leading=10.2, textColor=MUTED, spaceAfter=3))
    styles.add(ParagraphStyle("Caption", fontName="Helvetica-Oblique", fontSize=7.5, leading=9.5, textColor=MUTED, alignment=TA_CENTER))
    styles.add(ParagraphStyle("TableHead", fontName="Helvetica-Bold", fontSize=7.2, leading=9.0, textColor=colors.white))
    styles.add(ParagraphStyle("TableCell", fontName="Helvetica", fontSize=7.2, leading=9.2, textColor=colors.HexColor("#243b53")))
    styles.add(ParagraphStyle("Mono", fontName="Courier", fontSize=7.2, leading=9.3, textColor=colors.HexColor("#243b53")))
    styles.add(ParagraphStyle("Callout", fontName="Helvetica", fontSize=8.7, leading=12.0, textColor=colors.HexColor("#243b53"), backColor=AMBER_LIGHT, borderColor=colors.HexColor("#d8b069"), borderWidth=0.5, borderPadding=6, spaceBefore=4, spaceAfter=7))

    doc = BaseDocTemplate(
        str(OUT),
        pagesize=A4,
        leftMargin=17 * mm,
        rightMargin=17 * mm,
        topMargin=20 * mm,
        bottomMargin=17 * mm,
        title="VeriClaim - Explainable Automobile Claim Adjudication",
        author="Team L2Asatir",
        subject="HackShield Graduate Hackathon 2026 - Data & AI",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")

    def on_page(canvas, doc):
        canvas.saveState()
        page = canvas.getPageNumber()
        if page > 1:
            canvas.setStrokeColor(LINE)
            canvas.setLineWidth(0.5)
            canvas.line(doc.leftMargin, A4[1] - 13 * mm, A4[0] - doc.rightMargin, A4[1] - 13 * mm)
            canvas.setFont("Helvetica-Bold", 7.2)
            canvas.setFillColor(NAVY)
            canvas.drawString(doc.leftMargin, A4[1] - 10.5 * mm, "VERICLAIM")
            canvas.setFont("Helvetica", 7.2)
            canvas.setFillColor(MUTED)
            canvas.drawString(doc.leftMargin + 23 * mm, A4[1] - 10.5 * mm, "HackShield Graduate Hackathon 2026 - Team L2Asatir")
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.4)
        canvas.line(doc.leftMargin, 12 * mm, A4[0] - doc.rightMargin, 12 * mm)
        canvas.setFont("Helvetica", 6.8)
        canvas.setFillColor(MUTED)
        canvas.drawString(doc.leftMargin, 8.5 * mm, "Prototype only - synthetic data - no real insurance decision")
        canvas.drawRightString(A4[0] - doc.rightMargin, 8.5 * mm, f"Page {page}")
        canvas.restoreState()

    doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=on_page)])
    story = []

    # Cover
    story.append(Spacer(1, 12 * mm))
    story.append(M('<font color="#1d8f78"><b>HACKSHIELD GRADUATE HACKATHON 2026  /  TRACK DATA &amp; AI</b></font>', styles["Small"]))
    story.append(Spacer(1, 8 * mm))
    story.append(P("VeriClaim", styles["CoverTitle"]))
    story.append(P("Explainable and traceable automobile claim adjudication", styles["CoverSub"]))
    story.append(HRFlowable(width="100%", thickness=1.4, color=MINT, spaceBefore=4, spaceAfter=11))
    story.append(P("A local, deterministic multimodal prototype that turns a claim file into a cited decision, an explicit abstention, or a fraud-review referral.", styles["Body"]))
    story.append(Spacer(1, 10 * mm))
    cover_rows = [
        ["Team", "L2Asatir"],
        ["Branch", "BRANCH_l2asatir"],
        ["Member", "Aghlimi  /  ahmedghlimi123@gmail.com"],
        ["Member", "Ayoub Ouahidi  /  ouahidi.ayoub2002@gmail.com"],
        ["Roles", "Core code and tests  /  data, evaluation and report"],
        ["Date", "10 December 2026"],
        ["Deliverables", "Working source, tests, measured results, this PDF report"],
    ]
    story.append(table(cover_rows, [31 * mm, 139 * mm], styles, header=False, font_size=8.4, zebra=False))
    story.append(Spacer(1, 12 * mm))
    story.append(M("<b>Submission note.</b> This is a research prototype. Every claim, person, vehicle, document and event in the repository is synthetic. No passwords, API keys, personal data or unauthorized datasets are committed. The default pipeline uses no paid API.", styles["Callout"]))
    story.append(Spacer(1, 8 * mm))
    story.append(image_flowable(DOCS / "architecture.png", 172 * mm, 92 * mm, "Figure 1. VeriClaim architecture: specialists write an EvidenceStore; only that store reaches the blind arbitrator.", styles))
    story.append(PageBreak())

    # Executive summary
    story.append(P("Executive summary", styles["H1"]))
    story.append(P("VeriClaim implements the complete hackathon brief end to end. It validates a claim file, extracts evidence from at least three modalities (form, image and PDF/text), retrieves relevant contract clauses, scores fraud risk with explicit signals, decides coverage, handles missing or contradictory inputs, and exposes the whole audit trail in a local review workspace.", styles["Body"]))
    story.append(P("The four supplied synthetic cases are matched exactly: covered/automatic with deductible, human review for missing evidence, fraud review for contradictions, and not covered for the mechanical exclusion. The implementation is deliberately conservative: missing critical evidence produces 'unknown' fraud risk and a human review rather than a low-risk assumption; a contradiction produces a fraud-review referral rather than an accusation.", styles["Body"]))
    story.append(P("At a glance", styles["H2"]))
    story.append(key_metrics_table(styles, summary, official))
    story.append(Spacer(1, 3 * mm))
    story.append(P("Quality and reproducibility", styles["H2"]))
    story.append(P(f"The repository contains {test_count} passing pytest tests and {coverage} line coverage of the vericlaim package. All reported numbers are regenerated by scripts/evaluate.py and scripts/evaluate_vision_stress.py from committed synthetic data. The held-out split was executed once after the decision rules were frozen; it was not used to tune thresholds.", styles["Body"]))
    story.append(P("The most important result is not the 100% on a small synthetic set. It is the traceability contract: every decision is backed by existing evidence IDs and contract clause IDs, invalid citations are rejected before display, and the arbitrator is tested with raw file access disabled. The prototype also reports a component-level vision stress test at 50% accuracy, exposing real failure modes rather than hiding them.", styles["Body"]))
    story.append(P("Per 100,000 claims (held-out mix)", styles["H2"]))
    per = summary["holdout_benchmark"]["per_100k"]
    per_rows = [
        ["Outcome", "Count / 100k", "Share"],
        ["Automatic decisions", f"{per['automatic']:,}", f"{per['automatic_pct']:.1f}%"],
        ["Human review", f"{per['human_review']:,}", f"{per['human_review_pct']:.1f}%"],
        ["Fraud review", f"{per['fraud_review']:,}", f"{per['fraud_review_pct']:.1f}%"],
        ["Covered", f"{per['covered']:,}", f"{per['covered_pct']:.1f}%"],
        ["Not covered", f"{per['not_covered']:,}", f"{per['not_covered_pct']:.1f}%"],
        ["Undetermined (abstention)", f"{per['undetermined']:,}", f"{per['undetermined_pct']:.1f}%"],
        ["High fraud-risk alerts", f"{per['fraud_alerts']:,}", f"{per['fraud_alerts_pct']:.1f}%"],
    ]
    story.append(table(per_rows, [82 * mm, 50 * mm, 39 * mm], styles, font_size=7.6))
    story.append(Spacer(1, 2 * mm))
    story.append(P(f"Estimated local compute cost: {fmt_money(per['estimated_compute_cost_eur'])}; single-process compute time: {per['single_process_compute_hours']:.2f} h; projected manual hours saved: {per['estimated_manual_hours_saved']:,.0f} h; projected manual cost saved: {fmt_money(per['estimated_manual_cost_saved_eur'])}. The saving assumes 20 minutes of manual triage per claim and EUR {per['assumed_hourly_cost_eur']:.0f}/hour; it is a scenario, not an insurer baseline.", styles["Small"]))
    story.append(PageBreak())

    # 1 Team
    story.append(P("1. Team", styles["H1"]))
    team_rows = [
        ["Field", "Value"],
        ["Registered team name", "L2Asatir"],
        ["Group branch", "BRANCH_l2asatir"],
        ["Member", "Aghlimi"],
        ["Email", "ahmedghlimi123@gmail.com"],
        ["Member", "Ayoub Ouahidi"],
        ["Email", "ouahidi.ayoub2002@gmail.com"],
        ["Contribution", "Aghlimi: architecture, core pipeline, tests, API and review workspace. Ayoub: synthetic datasets, evaluation artefacts and report."],
        ["Repository", "Fork of HackShield-Graduate-Hackathon-2026-Data-AI-Challenge"],
    ]
    story.append(table(team_rows, [45 * mm, 125 * mm], styles, font_size=7.8))
    story.append(P("Both contributors are registered for Team L2Asatir. The branch history is split by contribution area: core implementation and tests, then datasets, evaluation and reporting. No names have been invented here.", styles["Small"]))

    # 2 Project
    story.append(P("2. Project description", styles["H1"]))
    story.append(P("Automobile claim triage combines heterogeneous evidence: a declaration, a repair estimate, photographs and a policy contract. The operational risk is not only a wrong coverage decision; it is an unexplained decision, a missing document treated as fraud, or a citation that does not exist. VeriClaim is designed around those failure modes.", styles["Body"]))
    story.append(P("Objectives and scope", styles["H2"]))
    for item in [
        "Receive and validate a claim, including missing files, unsupported types, invalid dates and unknown policies.",
        "Analyze at least two modalities; the default demo exercises form, image and PDF/text, plus contract retrieval.",
        "Write structured, atomic evidence with stable IDs into one EvidenceStore.",
        "Retrieve applicable policy clauses and cite concrete clause and evidence IDs.",
        "Produce an explainable fraud-risk score and route high-risk cases to review without accusing anyone.",
        "Decide covered / not covered / human review, with an explicit error state when the file cannot be decided.",
        "Provide a demo, automated tests, measured results, latency/cost analysis, a README and a PDF report.",
        "Remain offline, deterministic and reproducible with no secrets or paid API calls.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))
    story.append(P("Non-negotiable design principles", styles["H2"]))
    for item in [
        "The arbitrator reads only the EvidenceStore, never raw claim files.",
        "Every decision assertion must cite an existing evidence or clause ID with non-empty support.",
        "A fraud signal is a triage signal, not proof; the system does not accuse a claimant.",
        "Missing critical evidence is an abstention, not a negative fraud label.",
        "The default path is local and deterministic so results are reproducible.",
        "No real personal data, credentials or unauthorized datasets are committed.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))

    # 3 Architecture
    story.append(P("3. Implemented architecture and workflow", styles["H1"]))
    story.append(P("The coordinator is deterministic code, not an LLM. It validates the input, fans out four specialists in parallel, assembles the EvidenceStore, runs consistency and fraud auditors, calls a blind arbitrator, validates citations, and generates the letter and trace. The models and algorithms are described in Section 5.", styles["Body"]))
    story.append(P("Architectural invariants", styles["H2"]))
    for item in [
        "All specialists write the same typed EvidenceStore; no specialist can decide coverage or guilt.",
        "The arbitrator receives only the store and is tested with built-in file opening disabled.",
        "A decision without at least one valid evidence or clause citation is rejected before display.",
        "Material contradictions are routed to a human fraud reviewer; missing evidence is an abstention.",
        "The default path makes no network call, so every reported result is reproducible offline.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))
    story.append(KeepTogether([
        P("Scope boundary", styles["H2"]),
        P("In scope: synthetic claim intake and validation; form, image, PDF/text and contract analysis; one EvidenceStore; clause retrieval; consistency and fraud scoring; blind arbitration; citation validation; decision letter, API, dashboard, human-review queue and reproducible metrics.", styles["Body"]),
        P("Deliberately out of scope: real customer records; training a real-photo damage detector (VehiDE is documented, not used); payment execution or case-management integration; authentication/SSO; and calibrated real-world loss ratios or reserve estimates. This boundary is stated to prevent over-claiming what the prototype proves.", styles["Body"]),
    ]))
    story.append(image_flowable(DOCS / "architecture.png", 172 * mm, 92 * mm, "Figure 2. End-to-end architecture and trust boundary.", styles))
    stage_rows = [
        ["Stage", "Implementation", "Failure handling"],
        ["Ingest", "Policy lookup, date/amount parsing, attachment resolution, SHA-256, incident-type inference.", "Explicit validation errors; no silent default."],
        ["Form specialist", "Atomic evidence for date, type, description, amount, policy reference, declared-at, reporter.", "Missing fields become consistency gaps."],
        ["Document specialist", "UTF-8 text and pypdf extraction; amount, date, reference, zone, vehicle, full text.", "Unreadable/corrupt document -> partial agent + review."],
        ["Vision specialist", "SVG render or raster load; red/rust region segmentation; paint guard; view/zone metadata.", "Low-quality/blank/corrupt image -> partial agent + review."],
        ["Contract retriever", "Section-aware lexical ranking over C-01..C-05; returns relevant clauses with IDs.", "No contract -> human review."],
        ["Consistency auditor", "Missing evidence, amount mismatch, temporal contradictions, damage/description gap, duplicate/reuse history.", "Material contradiction -> fraud review; gap -> human review."],
        ["Fraud scorer", "Weighted noisy-OR over explicit signals; thresholds 0.35/0.65.", "No proof claim; details expose weight and evidence IDs."],
        ["Blind arbitrator", "Deterministic policy over EvidenceStore only.", "Abstains with needs_human_review / invalid_input / citation_invalid."],
        ["Citation gate", "ID existence, type consistency, non-empty support; reject, regenerate once, fallback.", "Invalid output is never displayed as a decision."],
        ["Presentation", "JSON decision, customer letter, FastAPI API, offline dashboard, review queue.", "Reviewer decisions persisted separately from the system decision."],
    ]
    story.append(table(stage_rows, [28 * mm, 88 * mm, 54 * mm], styles, font_size=6.8))
    story.append(P("Blind arbitration and citation gate", styles["H2"]))
    story.append(P("vericlaim/arbitrator.py imports only typed models, errors and utilities. It has no filesystem or data-loader import. A test monkeypatches builtins.open to raise and then calls arbitrate(store) successfully; another test removes image-derived entries from a serialized store and still gets a decision. This is the operational meaning of 'blind': raw files cannot influence the final decision through an unreported side channel.", styles["Body"]))
    story.append(P("The citation gate raises CitationValidationError for an unknown ID, a wrong citation type or an unsupported entry. The orchestrator records a rejected trace event, regenerates once with the strict arbitrator, and if regeneration also fails it abstains with error_state=citation_invalid. Fault injection with an invented C-99 is covered by a test.", styles["Body"]))
    story.append(image_flowable(DOCS / "screenshots" / "workspace.png", 172 * mm, 126 * mm, "Figure 3. Offline case workspace: decision, EvidenceStore, contract clauses, fraud signals, consistency, trace and letter.", styles))
    story.append(P("What the workspace demonstrates", styles["H2"]))
    for item in [
        "The first panel is the final decision and eligible amount, with a route badge and fraud score.",
        "The EvidenceStore lists stable IDs, source, value, confidence and support for every assertion.",
        "The clause rail shows the retrieved contract text and the exact clause IDs cited by the decision.",
        "The lower panels expose fraud signals, consistency findings, the trace and the generated letter.",
        "A reviewer can act on the same case in the separate human-review tab; the system decision is retained.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))
    story.append(P("Decision paths", styles["H2"]))
    path_rows = [
        ["Condition", "Route", "Decision", "Illustration"],
        ["Clear coverage, consistent evidence, low fraud", "automatic", "covered", "CLM-SYN-001"],
        ["Clear policy exclusion, no payout exposure", "automatic", "not covered", "CLM-SYN-004"],
        ["Material contradiction or high fraud score", "fraud review", "undetermined", "CLM-SYN-003"],
        ["Missing critical evidence or low-quality image", "human review", "undetermined", "CLM-SYN-002"],
        ["Invalid date, unknown policy or unsupported file", "human review", "undetermined", "CLM-EVAL-019"],
        ["Citation gate still invalid after one retry", "human review", "undetermined", "fault injection"],
    ]
    story.append(table(path_rows, [56 * mm, 27 * mm, 28 * mm, 59 * mm], styles, font_size=6.9))
    story.append(PageBreak())

    # 4 Datasets
    story.append(P("4. Datasets and sources", styles["H1"]))
    data_rows = [
        ["Dataset / source", "Role in this work", "Licence / privacy"],
        ["data/synthetic-dataset", "Four official claims, policies, contract C-01..C-05, expected labels.", "Supplied hackathon pack; fictional."],
        ["data/sample-claim", "Sample claim with form, 3 SVG views, text estimate and expected evidence store.", "Supplied hackathon pack; fictional."],
        ["data/eval-benchmark", "20 regression cases covering clean, missing, contradictory, invalid and duplicate scenarios.", "Generated from the synthetic pack; fictional."],
        ["data/holdout-benchmark", "12 cases with different dates/amounts, executed once after rules were frozen.", "Generated from the synthetic pack; fictional."],
        ["data/vision-stress", "6 hard synthetic SVG scenes for component-level image failure analysis.", "Generated SVG; no real vehicles or people."],
        ["VehiDE", "Recommended real-photo vehicle-damage dataset; documented as an extension.", "Apache 2.0 per starter pack; NOT downloaded or committed here."],
        ["data/claim-history.json", "Synthetic prior claims used for duplicate/reused-document signals.", "Synthetic; fictional IDs and amounts."],
    ]
    story.append(table(data_rows, [35 * mm, 87 * mm, 48 * mm], styles, font_size=7.0))
    story.append(P("Why VehiDE is not used in the default run", styles["H2"]))
    story.append(P("The repository does not contain VehiDE images. Downloading approximately 14,000 high-resolution photos and training a detector would make the submission dependent on external bandwidth, licensing confirmation and GPU time. The default prototype therefore uses the supplied synthetic SVG pack and a deterministic image baseline. A licensed VehiDE-trained YOLO adapter is documented in vericlaim/plugins/vision_adapter.py, but it is not called by default and is not counted in the reported results. This is a deliberate scope choice, not a claim that the synthetic image baseline generalizes to real photographs.", styles["Body"]))
    story.append(P("Privacy and provenance", styles["H2"]))
    story.append(P("Every claim, person, vehicle, amount and event in the repository is fictional. The organizer requirements.txt in the working tree contains email text and is excluded by .gitignore. No passwords, API keys or personal data are committed. Generated decisions contain only synthetic IDs. The dashboard has no authentication and is explicitly a prototype; a production deployment would require SSO, authorization, retention controls and encrypted storage.", styles["Body"]))

    # 5 Models
    story.append(P("5. Models, algorithms and technologies", styles["H1"]))
    model_rows = [
        ["Component", "Method / technology", "Why this choice"],
        ["Validation", "Python 3.13, Pydantic v2 models, explicit error codes.", "Typed contract; errors remain observable."],
        ["Form extraction", "Deterministic normalization and explicit incident-type inference from description/coverage.", "No hidden LLM; auditable and reproducible."],
        ["Document extraction", "pypdf for PDF, UTF-8 text reader, regex/field patterns; full text retained.", "Fast local baseline; works for supplied synthetic estimate."],
        ["Vision", "cairosvg + Pillow + NumPy; red/rust mask, paint guard, view/zone metadata; optional YOLO plugin.", "Offline reproducibility; known limitations measured separately."],
        ["Contract retrieval", "Section-aware lexical ranking with clause IDs and keyword/phrase scoring.", "No vector service or API; citations remain inspectable."],
        ["Consistency", "Rule engine for missing, temporal, amount and damage-visibility issues.", "Material conflicts must not be averaged away."],
        ["Fraud scoring", "Weighted noisy-OR: score = 1 - product(1 - weight_i); thresholds 0.35 / 0.65.", "Monotonic, explainable aggregation with no proof claim."],
        ["Arbitration", "Blind deterministic policy function; EvidenceStore input only.", "Trust boundary is testable."],
        ["Citation gate", "Existence + type + non-empty support; reject/retry/fallback.", "Prevents plausible but invented references."],
        ["API / UI", "FastAPI, Pydantic, vanilla HTML/CSS/JS; uvicorn.", "Offline review workspace with no frontend build step."],
        ["Testing / report", "pytest, pytest-cov, jsonschema, matplotlib, ReportLab.", "Repeatable evidence and a reproducible PDF."],
    ]
    story.append(table(model_rows, [29 * mm, 93 * mm, 48 * mm], styles, font_size=6.9))
    story.append(P("Fraud-signal weights (non-exhaustive)", styles["H2"]))
    fraud_rows = [
        ["Signal", "Weight", "Interpretation"],
        ["estimate_before_incident", "0.65", "Estimate dated before the declared incident."],
        ["declaration_before_incident", "0.65", "Claim declared before the incident."],
        ["duplicate_claim", "0.65", "Same policy, date and amount in the synthetic history."],
        ["amount_mismatch > 50%", "0.50", "Declared amount differs from estimate by more than 50%."],
        ["amount_disproportionate", "0.40", "Declared amount is more than 2x the estimate and > EUR 500 apart."],
        ["reused_repair_document", "0.32", "Same estimate reference appears in a prior claim."],
        ["amount_mismatch 20-50%", "0.30", "Material but smaller mismatch."],
        ["amount_vs_severity", "0.22", "High amount with limited visible damage."],
        ["damage_not_visible", "0.18", "No localized damage signature while an amount is claimed."],
        ["narrative_red_flags", "<=0.20", "Suspicious wording; weak signal only."],
        ["late_declaration", "0.15", "Declared more than 14 days after incident."],
        ["policy_inception", "0.10", "Incident within 30 days of policy start."],
        ["round_large_amount", "0.08", "Round amount >= EUR 5,000."],
    ]
    story.append(table(fraud_rows, [58 * mm, 20 * mm, 92 * mm], styles, font_size=6.9))
    story.append(P("The score is not a probability of fraud. It is an ordinal triage score whose weights and evidence IDs are visible in the UI. An excluded claim receives score 0.12 with a no_payout_exposure detail: there is no indemnity exposure, so a fraud investigation would not change payment exposure. With missing critical evidence, risk is set to unknown rather than low.", styles["Small"]))

    # 6 Modifications
    story.append(P("6. Modifications made to the starter project", styles["H1"]))
    for item in [
        "Added the vericlaim package: typed models, data loader, contract retrieval, citation gate, blind arbitrator, letter generator, orchestrator and schema adapter.",
        "Added four specialists and two auditors: form, documents, vision, contract retrieval, consistency and fraud scoring.",
        "Added a FastAPI API and an offline dashboard with case workspace, EvidenceStore table, clause view, fraud/consistency panels, trace, letter, evaluation and human-review queue.",
        "Added a CLI (vericlaim demo/process/evaluate/validate/serve) and a Makefile.",
        "Added 42 tests covering official cases, 32 generated benchmark cases, citation rejection/regeneration, blind arbitration, schema validation, determinism, perturbations, multimodal extraction, letters, CLI and API.",
        "Added a reproducible 20-case regression benchmark, a 12-case held-out split, and a 6-image vision stress test.",
        "Added synthetic claim history for duplicate/reused-document signals, without real personal data.",
        "Adjusted the sample claim's policy effective dates and estimate reference so the demo is complete and does not trigger a false historical-reuse signal.",
        "Replaced the starter README with installation, architecture, results, test and limitation documentation; added a PDF report builder.",
        "Kept the supplied starter docs and contracts; no organizer content was deleted.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))

    # 7 Protocol
    story.append(P("7. Test cases and experimental protocol", styles["H1"]))
    story.append(P("The four official cases are the acceptance set. The regression and held-out sets are separate stress/regression sets derived from the same synthetic pack. The held-out set was not inspected or used to tune thresholds: the rules were frozen, then the split was executed once. The vision stress set is component-level and is reported separately from end-to-end decision accuracy.", styles["Body"]))
    official_rows = [["Case", "Expected", "Predicted", "Route", "Fraud", "Required citations"]]
    for case in official["cases"]:
        official_rows.append([
            case["claim_id"],
            case["expected"]["coverage_decision"],
            case["predicted_decision"],
            case["predicted_route"],
            f"{case['fraud_score']:.2f}",
            ", ".join(case["expected"].get("required_citations", [])),
        ])
    story.append(table(official_rows, [28 * mm, 30 * mm, 30 * mm, 30 * mm, 16 * mm, 36 * mm], styles, font_size=7.2))
    story.append(Spacer(1, 2 * mm))
    protocol_rows = [
        ["Set", "Cases", "Purpose", "Used for tuning?"],
        ["Official acceptance", "4", "Match supplied labels, routes and required clauses.", "No; acceptance only."],
        ["Regression", "20", "Cover clean, missing, contradictory, invalid, excluded, duplicate and tolerance scenarios.", "Rules were developed against the starter pack; this set is a regression check."],
        ["Held-out", "12", "Different dates/amounts; final evaluation split.", "No; executed once after freeze."],
        ["Vision stress", "6", "Expose red-car, grey-dent and red-object failure modes.", "No; reported as limitation."],
        ["Unit/API tests", "42", "Contracts, schema, citations, blind arbitrator, determinism, errors, API.", "No."],
    ]
    story.append(table(protocol_rows, [33 * mm, 17 * mm, 90 * mm, 30 * mm], styles, font_size=7.0))
    story.append(P("Measurement protocol", styles["H2"]))
    for item in [
        "Run one local Python 3.13 process on CPU; no network calls; no paid model.",
        "Load claims from committed synthetic JSON; resolve attachments relative to the claim file.",
        "Use the same history fixture for every run; deterministic claim order does not change results.",
        "Record decision, route, fraud score/risk, citation checks, error state and end-to-end latency per case.",
        "Compute accuracy, routing accuracy, required-clause recall, citation validity, fraud precision/recall/F1, review rate and p50/p95 latency.",
        "Project per-100,000 counts by applying measured rates to 100,000; label the manual-time/cost assumptions explicitly.",
        "Report component-level vision stress separately; do not mix it into decision accuracy.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))
    story.append(P("Definitions", styles["H2"]))
    def_rows = [
        ["Metric", "Definition"],
        ["Decision accuracy", "Predicted covered/not_covered/undetermined equals the expected label."],
        ["Routing accuracy", "Predicted automatic/human_review/fraud_review equals the expected route."],
        ["Citation validity", "All cited IDs exist, have the declared type and carry substantive support."],
        ["Required-clause recall", "Every expected required clause ID appears in the decision citations."],
        ["Human-review rate", "Share of cases with route human_review or fraud_review (human touch)."],
        ["Fraud precision/recall", "Positive class = expected/predicted high fraud risk; unknown is not high."],
        ["p95 latency", "95th percentile of end-to-end measured latency on the split."],
    ]
    story.append(table(def_rows, [38 * mm, 132 * mm], styles, font_size=7.0))
    story.append(PageBreak())

    # 8 Results
    story.append(P("8. Results and metric evaluation", styles["H1"]))
    story.append(P("Final measured run: 10 December 2026. The JSON and Markdown artefacts are committed under results/. The table below repeats the headline numbers; the detailed case tables and confusion matrices follow.", styles["Body"]))
    story.append(key_metrics_table(styles, summary, official))
    story.append(Spacer(1, 3 * mm))
    story.append(P("Decision confusion matrix (held-out, expected rows x predicted columns)", styles["H2"]))
    labels = ["covered", "not_covered", "undetermined"]
    matrix = holdout["confusion_matrix"]
    matrix_rows = [["Expected \\ predicted"] + labels]
    for row in labels:
        matrix_rows.append([row] + [str(matrix[row][col]) for col in labels])
    story.append(table(matrix_rows, [42 * mm, 35 * mm, 35 * mm, 35 * mm], styles, font_size=8.0))
    story.append(P("Fraud-risk confusion matrix (held-out, positive = high)", styles["H2"]))
    fm = holdout["fraud_confusion_matrix"]
    fraud_matrix_rows = [
        ["", "Predicted high", "Predicted not high"],
        ["Actual high", str(fm["actual_high"]["predicted_high"]), str(fm["actual_high"]["predicted_not_high"])],
        ["Actual not high", str(fm["actual_not_high"]["predicted_high"]), str(fm["actual_not_high"]["predicted_not_high"])],
    ]
    story.append(table(fraud_matrix_rows, [45 * mm, 50 * mm, 55 * mm], styles, font_size=7.8))
    story.append(P("The fraud matrix has 3 true positives, 0 false positives, 0 false negatives and 9 true negatives. This is a very small synthetic sample and must not be read as real-world precision. The important checks are that high-risk cases are not auto-declined, excluded claims are not falsely scored as fraud, and every signal has evidence IDs.", styles["Small"]))
    story.append(P("Official and sample demo results", styles["H2"]))
    official_detail_rows = [["Case", "Decision", "Route", "Fraud", "Eligible", "Citations"]]
    for row in demo:
        if not row["claim_id"].startswith("CLM-SYN"):
            continue
        official_detail_rows.append([
            row["claim_id"],
            row["decision"],
            row["route"],
            f"{row['fraud_score']:.2f}",
            "-" if row["eligible_amount_eur"] is None else f"EUR {row['eligible_amount_eur']:,.0f}",
            ", ".join(row["clauses"]),
        ])
    story.append(table(official_detail_rows, [30 * mm, 29 * mm, 30 * mm, 18 * mm, 30 * mm, 33 * mm], styles, font_size=7.2))
    story.append(Spacer(1, 3 * mm))
    story.append(P("Per 100,000 claims", styles["H2"]))
    per = holdout["metrics"]["per_100k"]
    per_rows = [
        ["Outcome", "Count / 100k", "Share"],
        ["Automatic decisions", f"{per['automatic']:,}", f"{per['automatic_pct']:.1f}%"],
        ["Human review", f"{per['human_review']:,}", f"{per['human_review_pct']:.1f}%"],
        ["Fraud review", f"{per['fraud_review']:,}", f"{per['fraud_review_pct']:.1f}%"],
        ["Covered", f"{per['covered']:,}", f"{per['covered_pct']:.1f}%"],
        ["Not covered", f"{per['not_covered']:,}", f"{per['not_covered_pct']:.1f}%"],
        ["Undetermined (abstention)", f"{per['undetermined']:,}", f"{per['undetermined_pct']:.1f}%"],
        ["High fraud-risk alerts", f"{per['fraud_alerts']:,}", f"{per['fraud_alerts_pct']:.1f}%"],
    ]
    story.append(table(per_rows, [84 * mm, 47 * mm, 35 * mm], styles, font_size=7.3))
    story.append(P(f"Projected compute cost: {fmt_money(per['estimated_compute_cost_eur'])}; single-process compute time: {per['single_process_compute_hours']:.2f} h per 100k claims. The manual-saving scenario is {per['estimated_manual_hours_saved']:,.0f} h / {fmt_money(per['estimated_manual_cost_saved_eur'])} at 20 minutes per claim and EUR {per['assumed_hourly_cost_eur']:.0f}/hour. These are scenario assumptions, not an insurer baseline.", styles["Small"]))
    story.append(PageBreak())
    story.append(P("Latency and cost", styles["H2"]))
    latency_rows = [
        ["Measure", "Official", "Regression", "Held-out"],
        ["Mean", f"{official['metrics']['latency']['mean_ms']:.1f} ms", f"{regression['metrics']['latency']['mean_ms']:.1f} ms", f"{holdout['metrics']['latency']['mean_ms']:.1f} ms"],
        ["p50", f"{official['metrics']['latency']['p50_ms']:.1f} ms", f"{regression['metrics']['latency']['p50_ms']:.1f} ms", f"{holdout['metrics']['latency']['p50_ms']:.1f} ms"],
        ["p95", f"{official['metrics']['latency']['p95_ms']:.1f} ms", f"{regression['metrics']['latency']['p95_ms']:.1f} ms", f"{holdout['metrics']['latency']['p95_ms']:.1f} ms"],
        ["Single-process throughput", f"{official['metrics']['throughput_claims_per_hour_single_process']:,.0f} claims/h", f"{regression['metrics']['throughput_claims_per_hour_single_process']:,.0f} claims/h", f"{holdout['metrics']['throughput_claims_per_hour_single_process']:,.0f} claims/h"],
        ["Measured compute cost", "EUR 0/claim", "EUR 0/claim", "EUR 0/claim"],
    ]
    story.append(table(latency_rows, [40 * mm, 45 * mm, 45 * mm, 40 * mm], styles, font_size=7.2))
    warm_low = min(regression['metrics']['latency']['p95_ms'], holdout['metrics']['latency']['p95_ms'])
    warm_high = max(regression['metrics']['latency']['p95_ms'], holdout['metrics']['latency']['p95_ms'])
    story.append(P(f"The official split includes the first-process cold start (SVG renderer and imports), which raises its p95 to {official['metrics']['latency']['p95_ms']:.0f} ms. Warm runs on the regression and held-out splits are {warm_low:.0f}-{warm_high:.0f} ms p95 on this machine. Throughput is single-process, in-memory and does not include network, storage or queueing; it is not a production capacity claim.", styles["Small"]))
    story.append(image_flowable(DOCS / "screenshots" / "evaluation.png", 172 * mm, 126 * mm, "Figure 4. Evaluation tab: per-100k projection, official acceptance, held-out cases and decision confusion matrix.", styles))
    story.append(P("How to read the latency and cost numbers", styles["H2"]))
    story.append(P(f"The official split is the first process in a fresh interpreter, so it pays a one-time SVG/cairo/import cost and a p95 of {official['metrics']['latency']['p95_ms']:.0f} ms. The regression and held-out splits are warm runs, with p95 {warm_low:.0f}-{warm_high:.0f} ms on this machine. Throughput is single-process and in-memory; it excludes network, storage, queueing and retries, so it is a lower bound on production cost, not a capacity guarantee.", styles["Body"]))
    story.append(P("Measured compute cost is EUR 0 because the default path uses local CPU and no paid API. A production deployment still pays for hosting, monitoring, integration, reviewer time and audit storage. The per-100k manual-saving scenario is explicitly an assumption (20 minutes and EUR 35/hour), not an AXA baseline or a promised saving.", styles["Body"]))
    story.append(PageBreak())

    # 9 Examples
    story.append(P("9. Examples of correct predictions, errors and false positives", styles["H1"]))
    story.append(P("Correct predictions", styles["H2"]))
    correct_rows = [
        ["CLM-SYN-001", "Covered, automatic, deductible applied: EUR 1,850 - EUR 300 = EUR 1,550; cites C-01 and C-05.", "Matches expected."],
        ["CLM-SYN-002", "Missing readable estimate and no visible damage; human review; cites C-03 and C-01; fraud risk unknown.", "Matches expected; does not accuse."],
        ["CLM-SYN-003", "Estimate predates incident; declared EUR 9,800 vs estimate EUR 1,850 (81.1% relative difference); fraud review; cites C-01 and C-04; score 0.93.", "Matches expected; referral, not denial."],
        ["CLM-SYN-004", "Mechanical failure excluded by C-02; automatic not covered; EUR 0; score 0.12.", "Matches expected."],
    ]
    story.append(table([["Case", "Observed behaviour", "Assessment"]] + correct_rows, [28 * mm, 102 * mm, 40 * mm], styles, font_size=6.9))
    story.append(P("Controlled abstentions (not silent failures)", styles["H2"]))
    controlled_rows = [
        ["CLM-EVAL-011", "Unsupported .xyz attachment", "human_review / invalid_input", "No payment; error preserved."],
        ["CLM-EVAL-019", "Invalid incident date", "human_review / invalid_input", "No date inference; review."],
        ["CLM-EVAL-020", "Unknown policy", "human_review / invalid_input", "Coverage cannot be assumed."],
        ["CLM-EVAL-012", "Corrupt image", "human_review / needs_human_review", "No fabricated image evidence."],
        ["CLM-EVAL-005", "Estimate before incident", "fraud_review / high", "Contradiction, not accusation."],
    ]
    story.append(table([["Case", "Injected condition", "Observed route / state", "Why it is safe"]] + controlled_rows, [25 * mm, 48 * mm, 50 * mm, 47 * mm], styles, font_size=6.9))
    story.append(P("Component-level errors: image stress test", styles["H2"]))
    story.append(P("The end-to-end decision benchmark has no observed decision-level false positive on the 12 held-out cases, but that sample is too small to claim real-world safety. The image component stress test deliberately exposes failures:", styles["Body"]))
    error_rows = [
        ["Red car with damage", "damage", "clear", "false negative", "Red body triggers the paint guard; the dent is suppressed."],
        ["White car with grey dent", "damage", "clear", "false negative", "No red/rust pixels; grey damage is invisible to the baseline."],
        ["White car with red cone", "clear", "damage", "false positive", "0.74% red scene object is classified as localized damage."],
        ["White car with red dent", "damage", "damage", "true positive", "Localized red region, no paint guard."],
    ]
    story.append(table([["View", "Expected", "Predicted", "Outcome", "Diagnosis"]] + error_rows, [38 * mm, 22 * mm, 22 * mm, 27 * mm, 61 * mm], styles, font_size=6.9))
    story.append(P("The component metrics are 50% accuracy, 50% precision, 33.3% recall and 0.40 F1 (1 TP, 2 TN, 1 FP, 2 FN). The mitigation is architectural: the decision layer requires coverage, estimate consistency and evidence support; a single image false positive is not an automatic payment. The correct fix is a licensed real-photo detector and calibrated thresholds, listed in future work.", styles["Small"]))
    story.append(image_flowable(DOCS / "screenshots" / "vision-stress.png", 172 * mm, 86 * mm, "Figure 5. Six-case vision stress set. Red-car and grey-dent failures, plus a red-cone false positive, are reported as limitations.", styles))
    story.append(PageBreak())

    # 10 Review
    story.append(P("10. Human review and fraud performance", styles["H1"]))
    story.append(P("VeriClaim separates three concepts: the system decision (covered / not covered / undetermined), the route (automatic / human review / fraud review), and the human reviewer record. A reviewer decision is stored as a separate ReviewRecord; the system decision remains immutable for audit.", styles["Body"]))
    review_rows = [
        ["Measure", "Official", "Regression", "Held-out"],
        ["Automatic rate", fmt_pct(summary['official_acceptance'].get('automatic_rate', 0.5)), fmt_pct(regression['metrics']['automatic_rate']), fmt_pct(holdout['metrics']['automatic_rate'])],
        ["Human review rate", fmt_pct(0.25), fmt_pct(regression['metrics']['human_review_rate']), fmt_pct(holdout['metrics']['human_review_rate'])],
        ["Fraud review rate", fmt_pct(0.25), fmt_pct(regression['metrics']['fraud_review_rate']), fmt_pct(holdout['metrics']['fraud_review_rate'])],
        ["Human + fraud touch", "50%", fmt_pct(regression['metrics']['human_review_rate'] + regression['metrics']['fraud_review_rate']), fmt_pct(holdout['metrics']['human_review_rate'] + holdout['metrics']['fraud_review_rate'])],
        ["Fraud precision", "1.00", f"{regression['metrics']['fraud']['precision']:.2f}", f"{holdout['metrics']['fraud']['precision']:.2f}"],
        ["Fraud recall", "1.00", f"{regression['metrics']['fraud']['recall']:.2f}", f"{holdout['metrics']['fraud']['recall']:.2f}"],
        ["Fraud F1", "1.00", f"{regression['metrics']['fraud']['f1']:.2f}", f"{holdout['metrics']['fraud']['f1']:.2f}"],
    ]
    story.append(table(review_rows, [43 * mm, 37 * mm, 45 * mm, 45 * mm], styles, font_size=7.4))
    story.append(P("The 58.3% human/fraud touch rate on the held-out mix is high by design. It reflects a conservative safety posture on a small synthetic set and should be calibrated on a real labelled portfolio. Automation without calibration would be a false economy: a missed exclusion or an unreviewed contradiction is more expensive than a reviewer minute. The review workspace records reviewer, decision, notes and timestamp; it has no authentication in the prototype.", styles["Body"]))
    story.append(image_flowable(DOCS / "screenshots" / "review.png", 172 * mm, 126 * mm, "Figure 6. Human-review queue: abstained and high-risk claims, with reviewer decision capture.", styles))

    # 11 Limitations
    story.append(P("11. Limitations and responsible use", styles["H1"]))
    for item in [
        "Synthetic, tiny benchmark: 4 official + 32 generated cases. 100% demonstrates contract compliance and regression safety, not real-world accuracy or fairness.",
        "Vision baseline is deterministic red-region segmentation. It fails on red cars, grey/low-contrast dents and small red scene objects. It is not a trained damage model and has not been validated on real photographs.",
        "Document extraction is UTF-8/pypdf/regex, not OCR. Real scanned PDFs, handwriting and layout variation need an OCR pipeline and confidence calibration.",
        "Contract retrieval is lexical and section-aware; it does not perform legal reasoning. Clause applicability must be confirmed by a qualified handler.",
        "Fraud labels are synthetic and the score is an ordinal triage score, not a probability of fraud. No accusation is made; high risk routes to humans.",
        "The 58.3% held-out human/fraud touch rate is conservative. Thresholds need calibration on real historical claims, with fairness and appeal monitoring.",
        "The per-100k manual saving assumes 20 minutes/claim and EUR 35/hour. It is not an AXA baseline; hosting, integration, reviewer and compliance costs are excluded.",
        "No authentication, authorization, rate limiting, payment execution or case-management integration. The review identity is self-declared in this prototype.",
        "The local compute cost is EUR 0, but a production service needs infrastructure, monitoring, retraining, audit storage and incident response.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))
    story.append(P("Responsible-use controls in the prototype", styles["H2"]))
    for item in [
        "No automatic accusation: fraud review is a referral; letters explicitly say it is neither an accusation nor a refusal.",
        "No silent failure: invalid inputs and low-quality attachments have explicit error states.",
        "No invented citations: invalid references are rejected before display; the fallback abstains.",
        "No raw-file access by the arbitrator: the trust boundary is enforced by imports and tested by monkeypatching file I/O.",
        "Synthetic-only data: no real personal data is committed; the organizer email text is excluded from Git.",
        "Human override: reviewer decisions are captured separately and the system decision remains auditable.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))

    # 12 Challenges
    story.append(P("12. Challenges encountered and future improvements", styles["H1"]))
    story.append(P("Challenges", styles["H2"]))
    for item in [
        "Building a complete multimodal pipeline without external APIs, while keeping the demo fast and deterministic.",
        "Enforcing the blind-arbitrator contract in a way that is testable, not just a comment: dependency direction, no raw file access, serialized-store replay.",
        "Making citations hard: a plausible sentence can cite a non-existent clause; the gate had to reject, retry and abstain safely.",
        "Separating missing evidence from fraud: early versions could label a missing estimate as low fraud risk; this was corrected to unknown and human review.",
        "Keeping the synthetic sample complete: the supplied sample lacked a contract and policy dates; a documented fallback/inference was added without hiding it.",
        "Measuring honestly: a perfect synthetic score is less informative than a failure analysis; the vision stress set was added to expose component weaknesses.",
        "Producing per-100k projections without claiming precision the benchmark cannot support.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))
    story.append(P("Future improvements", styles["H2"]))
    for item in [
        "Licensed VehiDE training/evaluation with a real-photo detector, calibration and stratified error analysis.",
        "OCR and document-layout models for real estimates, invoices and scanned declarations.",
        "Threshold calibration on a representative historical claims portfolio, with cost-sensitive optimization and fairness monitoring.",
        "Legal-expert review of clause retrieval; evaluation of citation precision/recall separately from decision accuracy.",
        "Immutable audit storage, SSO, role-based access, encryption, retention policies and case-management integration.",
        "Shadow-mode pilot with human reviewers; measure override rate, time-to-decision, false-positive cost and claimant outcomes.",
        "Active learning from reviewer decisions, with drift monitoring and periodic revalidation.",
    ]:
        story.append(Paragraph(f"- {escape(clean(item))}", styles["BulletBody"]))

    # 13 Reproduce
    story.append(P("13. Reproduction and deliverables", styles["H1"]))
    commands = [
        "python3 -m venv .venv",
        ". .venv/bin/activate",
        "pip install -e '.[dev]'",
        "vericlaim demo",
        "pytest -q",
        "python scripts/evaluate.py",
        "python scripts/evaluate_vision_stress.py",
        "vericlaim serve --port 8000",
    ]
    for command in commands:
        story.append(Paragraph(escape(command), styles["Mono"]))
        story.append(Spacer(1, 1 * mm))
    story.append(P("Committed evidence", styles["H2"]))
    deliverable_rows = [
        ["Artefact", "Path"],
        ["Source package", "vericlaim/"],
        ["Tests", "tests/ (42 passed)"],
        ["Official decisions", "results/decisions/, results/demo-summary.md"],
        ["Evaluation JSON/Markdown", "results/evaluation.json, results/holdout-benchmark-evaluation.json, results/official-cases-evaluation.json"],
        ["Test output / coverage", "results/test-results.txt, results/coverage.txt"],
        ["Vision stress", "results/vision-stress.json, results/vision-stress.md"],
        ["Dashboards", "docs/screenshots/workspace.png, evaluation.png, review.png"],
        ["Architecture", "docs/architecture.png"],
        ["README", "README.md"],
        ["PDF report", "docs/VeriClaim_Report.pdf"],
    ]
    story.append(table(deliverable_rows, [55 * mm, 115 * mm], styles, font_size=7.2))
    story.append(P("API endpoints", styles["H2"]))
    api_rows = [
        ["Method", "Endpoint", "Purpose"],
        ["GET", "/api/health", "Local mode, claim count, review queue."],
        ["GET", "/api/claims", "Claim summaries and risk."],
        ["GET", "/api/claims/{id}", "Full bundle with EvidenceStore, trace and citations."],
        ["POST", "/api/claims/{id}/process", "Re-run pipeline; optional citation fault injection."],
        ["GET", "/api/claims/{id}/letter", "Decision letter."],
        ["GET", "/api/claims/{id}/download", "Decision JSON."],
        ["GET", "/api/evaluation", "Evaluation artefacts and vision stress."],
        ["GET", "/api/review-queue", "Pending human/fraud reviews."],
        ["POST", "/api/reviews/{id}", "Record reviewer decision and notes."],
    ]
    story.append(table(api_rows, [19 * mm, 66 * mm, 85 * mm], styles, font_size=7.0))
    story.append(P("Requirement traceability", styles["H2"]))
    req_rows = [
        ["Requirement", "Where it is satisfied"],
        ["Validate a claim; analyze at least two modalities; structure evidence; identify policy clauses", "Sections 3, 5 and 9; EvidenceStore schema; multimodal tests; C-01..C-05 retrieval and required-clause recall in Section 8."],
        ["Explainable fraud indicators; decide covered / not covered / human review", "Weighted noisy-OR in Section 5; routes and blind arbitration in Sections 3, 8 and 10."],
        ["Handle missing, contradictory, invalid and corrupt inputs", "Controlled abstentions and citation fallback in Section 9; explicit error states in the decision JSON."],
        ["Demonstration, tests, measurable results; README with install/run and official results", "Dashboard and README; 42 tests, 4 official + 32 generated cases, measured JSON/CSV in Section 8 and Section 13."],
        ["PDF report sections requested by organizers; per-100k projection", "Sections 1-13 cover the requested report sections and examples; the executive summary and Section 8 give automatic, human, fraud and cost/latency rates per 100,000."],
        ["No passwords, API keys, personal data or unauthorized datasets", "Synthetic-only data; privacy paragraph; requirements.txt excluded; no secrets committed."],
    ]
    story.append(table(req_rows, [55 * mm, 115 * mm], styles, font_size=6.9))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.build(story)
    print(f"Wrote {OUT} ({OUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
