"""Section-aware contract parsing, BM25 retrieval and coverage reasoning."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Iterable

from .errors import ContractError
from .models import Clause, ContractView, CoverageAssessment, CoverageStatus, NormalizedClaim, Policy
from .utils import sha256_file

HEADING_RE = re.compile(
    r"^#{1,4}\s*(?:Clause|Article|CLAUDE|CLAUSE)?\s*([A-Za-z]{1,8}[-_][A-Za-z0-9]{1,12}|\d{1,3}(?:\.\d+)*)\s*[-–—:]\s*(.+?)\s*$"
)
GENERIC_HEADING_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$")

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "be", "been",
    "when", "with", "without", "by", "as", "at", "from", "that", "this", "it", "its", "not",
    "no", "does", "do", "has", "have", "must", "may", "can", "will", "shall", "le", "la",
    "les", "un", "une", "des", "du", "de", "et", "ou", "en", "au", "aux", "est", "sont",
    "pour", "dans", "sur", "par", "avec", "sans", "ce", "cette", "ces", "il", "elle", "ne",
    "pas", "que", "qui", "dont", "au", "aux", "dune", "dun",
}

SYNONYMS = {
    "collision": ["collision", "impact", "crash", "accident", "choc"],
    "damage": ["damage", "damages", "dommage", "dommages", "repair", "reparation"],
    "deductible": ["deductible", "franchise", "excess"],
    "excluded": ["excluded", "exclusion", "not", "without", "mechanical", "failure"],
    "evidence": ["evidence", "missing", "document", "description", "proof", "justificatif"],
    "fraud": ["fraud", "fraude", "contradiction", "inconsistent", "material", "review"],
    "covered": ["covered", "coverage", "garantie", "garanti", "indemnisation", "insured"],
    "effective": ["effective", "valid", "date", "period", "expiry", "policy"],
}


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9]+", lowered)
    expanded: list[str] = []
    for token in tokens:
        if token in STOPWORDS:
            continue
        expanded.append(token)
        for canonical, variants in SYNONYMS.items():
            if token in variants and canonical not in expanded:
                expanded.append(canonical)
        if len(token) > 4 and token.endswith("s"):
            expanded.append(token[:-1])
        if len(token) > 5 and token.endswith("ing"):
            expanded.append(token[:-3])
        if len(token) > 5 and token.endswith("ed"):
            expanded.append(token[:-2])
    return expanded


class ContractIndex:
    """A tiny, deterministic BM25 index over contract sections.

    The index is intentionally dependency-free so the prototype remains
    reproducible in an offline evaluation environment.
    """

    def __init__(self, source_path: str | Path, clauses: list[Clause], source_text: str) -> None:
        if not clauses:
            raise ContractError("Contract contains no parseable clauses")
        self.source_path = Path(source_path)
        self.clauses = clauses
        self.source_text = source_text
        self.contract_sha256 = sha256_file(self.source_path) if self.source_path.exists() else "inline"
        self._tokens = {clause.clause_id: tokenize(f"{clause.title} {clause.text}") for clause in clauses}
        self._tf = {cid: Counter(tokens) for cid, tokens in self._tokens.items()}
        self._df: Counter[str] = Counter()
        for tokens in self._tokens.values():
            self._df.update(set(tokens))
        self._n = len(clauses)
        self._avgdl = sum(len(tokens) for tokens in self._tokens.values()) / max(self._n, 1)

    @classmethod
    def from_path(cls, path: str | Path) -> "ContractIndex":
        contract_path = Path(path)
        if not contract_path.exists():
            raise ContractError(f"Contract not found: {contract_path}")
        text = contract_path.read_text(encoding="utf-8", errors="replace")
        clauses = parse_clauses(text)
        return cls(contract_path, clauses, text)

    def idf(self, term: str) -> float:
        df = self._df.get(term, 0)
        return math.log(1 + (self._n - df + 0.5) / (df + 0.5))

    def score(self, clause_id: str, query_tokens: list[str], k1: float = 1.5, b: float = 0.75) -> float:
        counts = self._tf[clause_id]
        length = len(self._tokens[clause_id]) or 1
        score = 0.0
        for term in query_tokens:
            tf = counts.get(term, 0)
            if not tf:
                continue
            denominator = tf + k1 * (1 - b + b * length / max(self._avgdl, 1e-6))
            score += self.idf(term) * (tf * (k1 + 1)) / denominator
        return score

    def search(self, query: str, top_k: int = 3, min_score: float = 0.0) -> list[tuple[Clause, float]]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        ranked = [(clause, self.score(clause.clause_id, query_tokens)) for clause in self.clauses]
        ranked = [item for item in ranked if item[1] > min_score]
        ranked.sort(key=lambda item: (-item[1], item[0].order))
        return ranked[:top_k]

    def get(self, clause_id: str) -> Clause | None:
        for clause in self.clauses:
            if clause.clause_id == clause_id:
                return clause
        return None

    def first_id(self) -> str:
        return self.clauses[0].clause_id

    def relevant_clause_ids(self, claim: NormalizedClaim, assessment: CoverageAssessment) -> list[str]:
        coverage_query = (
            f"collision damage covered insurance policy effective dates "
            f"{claim.incident_type} {claim.description}"
        )
        deductible_query = "deductible subtracted eligible repair amount franchise"
        evidence_query = "evidence requirement missing description damage human review"
        fraud_query = "fraud review material contradictions declared date damage repair estimate history"
        exclusion_query = f"mechanical failure without insured collision excluded not covered {claim.description}"

        ids: list[str] = []
        reason = assessment.reason_code
        if reason in {"mechanical_failure_excluded", "coverage_not_purchased"}:
            ids += [c.clause_id for c, _ in self.search(exclusion_query, top_k=1)]
        elif reason == "policy_period":
            ids += [c.clause_id for c, _ in self.search(coverage_query, top_k=1)]
        elif reason in {"missing_evidence", "ambiguous_evidence"}:
            ids += [c.clause_id for c, _ in self.search(evidence_query, top_k=1)]
            ids += [c.clause_id for c, _ in self.search(coverage_query, top_k=1)]
        elif reason == "fraud_review":
            ids += [c.clause_id for c, _ in self.search(coverage_query, top_k=1)]
            ids += [c.clause_id for c, _ in self.search(fraud_query, top_k=1)]
        else:
            ids += [c.clause_id for c, _ in self.search(coverage_query, top_k=1)]

        if assessment.status is CoverageStatus.COVERED:
            ids += [c.clause_id for c, _ in self.search(deductible_query, top_k=1)]
        return list(dict.fromkeys(ids)) or [self.first_id()]

    def view(self, relevant_clause_ids: list[str] | None = None) -> ContractView:
        return ContractView(
            source_ref=self.source_path.name,
            contract_sha256=self.contract_sha256,
            clauses=self.clauses,
            relevant_clause_ids=list(dict.fromkeys(relevant_clause_ids or [])),
            retrieval_method="bm25-section-aware",
        )


def parse_clauses(text: str) -> list[Clause]:
    lines = text.splitlines()
    clauses: list[Clause] = []
    current_id: str | None = None
    current_title = ""
    current_lines: list[str] = []
    order = 0

    def flush() -> None:
        nonlocal current_id, current_title, current_lines, order
        if current_id and current_lines:
            order += 1
            clauses.append(
                Clause(
                    clause_id=current_id,
                    title=current_title,
                    text="\n".join(current_lines).strip(),
                    order=order,
                )
            )
        current_id = None
        current_title = ""
        current_lines = []

    for line in lines:
        match = HEADING_RE.match(line)
        if match:
            flush()
            current_id = match.group(1).upper().replace("_", "-")
            current_title = match.group(2).strip()
            current_lines = [line.lstrip("# ").strip()]
            continue
        generic = GENERIC_HEADING_RE.match(line)
        if generic:
            flush()
            current_id = f"C-{len(clauses) + 1:02d}"
            current_title = generic.group(1).strip()
            current_lines = [line.lstrip("# ").strip()]
            continue
        if current_id:
            current_lines.append(line)
    flush()

    if not clauses and text.strip():
        clauses.append(Clause(clause_id="C-01", title="Insurance contract", text=text.strip(), order=1))
    return clauses


def assess_coverage(claim: NormalizedClaim, index: ContractIndex) -> CoverageAssessment:
    policy: Policy | None = claim.policy
    if policy is None:
        return CoverageAssessment(
            status=CoverageStatus.UNKNOWN,
            reason_code="policy_missing",
            rationale="The policy could not be loaded, so coverage cannot be established.",
            clause_ids=[index.first_id()],
            confidence=0.2,
        )

    effective = policy.effective_on(claim.incident_date) if claim.incident_date else None
    if effective is False:
        return CoverageAssessment(
            status=CoverageStatus.NOT_COVERED,
            reason_code="policy_period",
            rationale=(
                f"The incident date {claim.incident_date} is outside the policy period "
                f"{policy.effective_from} to {policy.effective_to}."
            ),
            excluded=True,
            exclusion_reason="incident_outside_policy_period",
            clause_ids=[c.clause_id for c, _ in index.search(
                "collision damage covered when incident occurs between policy effective dates", top_k=1
            )],
            effective_date_ok=False,
            confidence=0.98,
        )

    incident_type = claim.incident_type.lower().replace("-", "_")
    if incident_type in {"mechanical_failure", "mechanical", "engine_failure", "breakdown"}:
        clause_ids = [c.clause_id for c, _ in index.search(
            "mechanical failure without insured collision excluded", top_k=1
        )]
        return CoverageAssessment(
            status=CoverageStatus.NOT_COVERED,
            reason_code="mechanical_failure_excluded",
            rationale=(
                "The declared event is a mechanical failure without an insured collision. "
                "The contract excludes mechanical failure from collision damage coverage."
            ),
            excluded=True,
            exclusion_reason="mechanical_failure_without_collision",
            clause_ids=clause_ids,
            effective_date_ok=effective,
            confidence=0.97,
        )

    required = {
        "collision": "collision_damage",
        "theft": "theft",
        "glass": "glass",
        "fire": "fire",
        "flood": "flood",
        "vandalism": "collision_damage",
        "third_party": "third_party_liability",
    }.get(incident_type)

    if required is None:
        return CoverageAssessment(
            status=CoverageStatus.UNKNOWN,
            reason_code="unknown_incident_type",
            rationale=f"Incident type '{claim.incident_type}' is not mapped to a coverage in the policy.",
            clause_ids=[c.clause_id for c, _ in index.search("coverage insured event", top_k=1)],
            effective_date_ok=effective,
            confidence=0.4,
        )

    if required not in policy.coverage:
        clause_ids = [c.clause_id for c, _ in index.search(
            f"{incident_type} damage excluded not covered {required}", top_k=1
        )]
        return CoverageAssessment(
            status=CoverageStatus.NOT_COVERED,
            reason_code="coverage_not_purchased",
            rationale=(
                f"The policy does not include the required coverage '{required}'. "
                f"Purchased coverages: {', '.join(policy.coverage) or 'none'}."
            ),
            matched_coverage=required,
            excluded=True,
            exclusion_reason="required_coverage_not_purchased",
            clause_ids=clause_ids,
            effective_date_ok=effective,
            confidence=0.96,
        )

    clause_ids = [c.clause_id for c, _ in index.search(
        f"collision damage covered {required} {claim.description}", top_k=1
    )]
    period_note = (
        "The incident falls inside the policy period."
        if effective is True
        else "The policy period is incomplete in the file; coverage is assessed from the purchased guarantees."
    )
    return CoverageAssessment(
        status=CoverageStatus.COVERED,
        reason_code="covered",
        rationale=f"The policy includes '{required}'. {period_note}",
        matched_coverage=required,
        excluded=False,
        clause_ids=clause_ids,
        effective_date_ok=effective,
        confidence=0.93 if effective is True else 0.78,
    )
