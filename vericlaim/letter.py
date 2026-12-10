"""Deterministic, non-accusatory settlement/review letter generator."""

from __future__ import annotations

from datetime import date

from .models import DecisionOutput, DecisionType, EvidenceStore, Route
from .utils import money


def _clause_snippets(store: EvidenceStore, ids: list[str]) -> list[str]:
    clauses = store.clause_map()
    snippets = []
    for cid in ids:
        clause = clauses.get(cid)
        if clause:
            snippets.append(f"{cid} - {clause.title}: {clause.text[:260].strip()}")
    return snippets


def generate_letter(decision: DecisionOutput, store: EvidenceStore) -> str:
    lines: list[str] = [
        "VERICLAIM MUTUAL (prototype fictif) - COURRIER DE DECISION",
        f"Date: {date.today().isoformat()}",
        f"Dossier: {decision.claim_id}",
        "",
        "Madame, Monsieur,",
        "",
    ]

    if decision.decision == DecisionType.COVERED:
        lines += [
            "Nous avons examine votre declaration de sinistre automobile et les pieces jointes.",
            f"Votre dossier est couvert. Le montant d'indemnisation propose est de "
            f"{money(decision.eligible_amount_eur)} apres application de la franchise prevue au contrat.",
            "",
            "La proposition d'indemnisation est etablie sur la base des elements suivants:",
        ]
    elif decision.decision == DecisionType.NOT_COVERED:
        lines += [
            "Nous avons examine votre declaration de sinistre automobile et les pieces jointes.",
            "Apres application des clauses de votre contrat, la garantie sollicitee n'est pas acquise.",
            "",
            "Motif de la decision:",
        ]
    elif decision.route == Route.FRAUD_REVIEW:
        lines += [
            "Nous avons examine votre declaration de sinistre automobile et les pieces jointes.",
            "Votre dossier est transmis a une equipe d'analyse complementaire. Cette etape ne constitue "
            "ni une accusation ni un refus de garantie.",
            "",
            "Les elements suivants necessitent une verification:",
        ]
    else:
        lines += [
            "Nous avons examine votre declaration de sinistre automobile et les pieces jointes.",
            "Votre dossier est transmis a un gestionnaire pour verification humaine. Cette etape ne constitue "
            "ni un refus de garantie ni une accusation.",
            "",
            "Elements a completer ou a confirmer:",
        ]

    lines.append(f"- {decision.explanation}")
    for issue in store.consistency.issues[:6]:
        lines.append(f"- {issue}")

    if decision.clause_citations:
        lines += ["", "Clauses appliquees:"]
        for snippet in _clause_snippets(store, decision.clause_citations):
            lines.append(f"- {snippet}")

    if decision.evidence_citations:
        lines += ["", "Pieces et preuves citees:"]
        evidence_map = store.evidence_map()
        for cid in decision.evidence_citations:
            evidence = evidence_map.get(cid)
            if evidence:
                lines.append(f"- [{cid}] {evidence.claim}")

    lines += [
        "",
        "Vous pouvez demander la revision de cette decision en citant le numero de dossier ci-dessus.",
        "",
        "Nous vous prions d'agreer, Madame, Monsieur, l'expression de nos salutations distinguees.",
        "",
        "Le service VeriClaim",
        "",
        "---",
        "Prototype de recherche. Aucune decision d'assurance reelle n'est produite. "
        "Toutes les donnees de demonstration sont synthetiques.",
    ]
    return "\n".join(lines)
