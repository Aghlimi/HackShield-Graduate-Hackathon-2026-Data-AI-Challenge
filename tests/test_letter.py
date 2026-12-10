from __future__ import annotations


def test_covered_letter_mentions_amount_and_disclaimer(bundles):
    letter = bundles["CLM-SYN-001"].letter
    assert "COURRIER DE DECISION" in letter
    assert "CLM-SYN-001" in letter
    assert "1 550.00 EUR" in letter
    assert "prototype fictif" in letter


def test_human_review_letter_is_not_a_refusal(bundles):
    letter = bundles["CLM-SYN-002"].letter
    assert "verification humaine" in letter
    assert "ni un refus de garantie ni une accusation" in letter


def test_fraud_review_letter_makes_no_accusation(bundles):
    letter = bundles["CLM-SYN-003"].letter
    assert "analyse complementaire" in letter
    assert "ni une accusation ni un refus de garantie" in letter
    assert "not proof of fraud" in letter


def test_exclusion_letter_cites_the_clause(bundles):
    letter = bundles["CLM-SYN-004"].letter
    assert "n'est pas acquise" in letter
    assert "C-02" in letter
