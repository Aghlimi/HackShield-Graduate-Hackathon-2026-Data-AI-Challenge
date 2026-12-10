#!/usr/bin/env python3
"""Render the VeriClaim architecture diagram used by the README and report."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "architecture.png"


def box(ax, x, y, w, h, title, lines=(), fc="#f7fafc", ec="#9fb3c8", title_color="#0b253a", size=8.2):
    patch = FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.04,rounding_size=0.10",
        linewidth=1.1, edgecolor=ec, facecolor=fc,
    )
    ax.add_patch(patch)
    ax.text(x + 0.10, y + h - 0.18, title, fontsize=size, fontweight="bold", color=title_color, va="top")
    for index, line in enumerate(lines):
        ax.text(x + 0.12, y + h - 0.42 - index * 0.20, line, fontsize=6.9, color="#38536b", va="top")


def arrow(ax, start, end, color="#3f7f8f", style="-|>", lw=1.1, ls="-"):
    ax.add_patch(
        FancyArrowPatch(
            start, end, arrowstyle=style, mutation_scale=9, linewidth=lw,
            color=color, linestyle=ls, shrinkA=2, shrinkB=2,
        )
    )


def main() -> None:
    fig, ax = plt.subplots(figsize=(14, 7.4))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 7.4)
    ax.axis("off")
    fig.patch.set_facecolor("white")

    ax.text(0.15, 7.15, "VeriClaim architecture", fontsize=16, fontweight="bold", color="#0b253a")
    ax.text(0.15, 6.88, "Deterministic coordinator + parallel specialists + blind, citation-validated arbitrator", fontsize=8.4, color="#526b82")

    # Inputs
    box(ax, 0.12, 4.25, 2.10, 1.05, "Claim form", ("JSON fields, dates,", "amount, attachments"), fc="#eef7f4", ec="#86c9b8")
    box(ax, 0.12, 3.00, 2.10, 1.05, "Repair estimate", ("PDF or text; amount,", "date, reference, zone"), fc="#eef3fb", ec="#95b4db")
    box(ax, 0.12, 1.75, 2.10, 1.05, "Damage images", ("SVG / raster; checked", "for localized damage"), fc="#f4effb", ec="#bba6dc")
    box(ax, 0.12, 0.50, 2.10, 1.05, "Policy contract", ("Clauses C-01..C-05;", "section-aware retrieval"), fc="#fdf5e6", ec="#d7b878")

    # Coordinator
    box(ax, 2.75, 0.45, 3.05, 4.90, "Deterministic coordinator", ("validate  ·  fan out  ·  audit  ·  persist",), fc="#f4f9fc", ec="#6e9bb5", size=9.0)
    box(ax, 2.92, 3.25, 2.70, 0.78, "Form specialist", ("auditable form evidence",), fc="white", size=7.3)
    box(ax, 2.92, 2.30, 2.70, 0.78, "Document specialist", ("pypdf / UTF-8 extraction",), fc="white", size=7.3)
    box(ax, 2.92, 1.35, 2.70, 0.78, "Vision specialist", ("red-region + metadata",), fc="white", size=7.3)
    box(ax, 2.92, 0.60, 2.70, 0.62, "Contract retriever", ("clause ranking + citations",), fc="white", size=7.3)

    # Store
    box(ax, 6.25, 1.15, 2.15, 3.05, "EvidenceStore", ("atomic evidence ids", "policy + coverage", "contract clauses", "consistency", "fraud signals", "schema-validated"), fc="#edf8f5", ec="#58a894", size=9.0)
    ax.text(7.33, 0.85, "the arbitrator's only input", ha="center", fontsize=6.8, color="#4b7c70", style="italic")

    # Auditors
    box(ax, 8.85, 3.35, 2.35, 0.80, "Consistency auditor", ("missing / contradictory /", "temporal checks"), fc="#fff8ea", ec="#d8b069", size=7.7)
    box(ax, 8.85, 2.35, 2.35, 0.80, "Fraud scorer", ("weighted noisy-OR", "no accusation"), fc="#fff1f1", ec="#d89191", size=7.7)
    box(ax, 8.85, 1.35, 2.35, 0.80, "Citation validator", ("exists + type + support", "reject / retry once"), fc="#f3f0ff", ec="#a99ad6", size=7.7)

    # Arbitrator
    box(ax, 11.55, 3.05, 2.15, 1.55, "Blind arbitrator", ("covered / not covered /", "undetermined", "automatic or human route", "no raw file access"), fc="#eaf3fb", ec="#6d9bc1", size=8.5)

    # Outputs
    box(ax, 11.55, 1.15, 2.15, 1.45, "Deliverables", ("decision letter", "citations + explanation", "trace + metrics", "FastAPI dashboard"), fc="#f3f7f4", ec="#8bb59d", size=8.5)
    box(ax, 11.55, 0.35, 2.15, 0.55, "Human reviewer", ("review queue + audit trail",), fc="#fff8ea", ec="#d8b069", size=7.1)

    # Arrows
    for y in (4.78, 3.52, 2.27, 1.02):
        arrow(ax, (2.23, y), (2.73, y))
    arrow(ax, (5.82, 3.05), (6.22, 3.05), color="#3f7f8f", lw=1.4)
    arrow(ax, (8.42, 3.55), (8.83, 3.75))
    arrow(ax, (8.42, 2.95), (8.83, 2.75))
    arrow(ax, (8.42, 2.35), (8.83, 1.75))
    arrow(ax, (7.33, 4.22), (7.33, 5.55), color="#7a93aa", ls=":")
    ax.text(7.45, 5.66, "citation checks", fontsize=6.5, color="#7a93aa")
    arrow(ax, (7.33, 5.55), (9.95, 5.55), color="#7a93aa", ls=":")
    arrow(ax, (9.95, 5.55), (9.95, 4.18), color="#7a93aa", ls=":")
    arrow(ax, (11.22, 3.82), (11.53, 3.82), color="#3f7f8f", lw=1.4)
    arrow(ax, (12.62, 3.02), (12.62, 2.63), color="#3f7f8f", lw=1.4)
    arrow(ax, (12.62, 1.12), (12.62, 0.93), color="#3f7f8f", lw=1.1)

    ax.text(0.15, 0.16, "Local CPU  ·  no paid API  ·  deterministic default path  ·  synthetic data only", fontsize=7.2, color="#607a91")
    fig.tight_layout(pad=0.25)
    fig.savefig(OUT, dpi=190, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
