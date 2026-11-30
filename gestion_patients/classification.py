"""Détermine si un document est une ordonnance, une mutuelle, ou autre chose.

Principe : un faisceau d'indices pondérés. Une photo de famille ne contient
aucun de ces mots ; une ordonnance n'a pas toujours le titre « ORDONNANCE ».
"""

from __future__ import annotations

import re

from .texte import normaliser

ORDONNANCE = "ordonnance"
MUTUELLE = "mutuelle"
AUTRE = "autre"

INDICES_ORDONNANCE = [
    (r"\bordonnance\b", 4),
    (r"\bdocteur\b|\bdr\.? [a-z]", 2),
    (r"\brpps\b", 2),
    (r"\badeli\b|\bfiness\b", 1),
    (r"infirmi|\bide\b|\bidel\b", 2),
    (r"pansement|soins? |injection|prise de sang|pilulier|glycemie|anticoagul", 1),
    (r"a domicile", 1),
    (r"renouvel|pendant \d+ (jours|mois|semaines)|jusqu'a cicatrisation", 1),
    (r"[a-z]\s*,\s*le\s*\d", 2),  # « Thiais, le 27/11/2026 »
    (r"\b(monsieur|madame|mme|mlle|mademoiselle)\b", 1),
]

INDICES_MUTUELLE = [
    (r"tiers payant", 3),
    (r"\bmutuelle\b|\bmutualiste\b|complementaire sante", 2),
    (r"validite", 2),
    (r"\bamc\b", 2),
    (r"adherent", 2),
    (r"beneficiaire", 2),
    (r"\bn[°o]? ?contrat\b|\bcontrat\b", 1),
    (r"attestation", 1),
    (r"teletransmission|sesam|\broc\b|\bcsr\b", 1),
    (r"\b(phar|pharma|med|mede|hosp|opti|dent|audi|svil|tran|cste|exte)\b", 1),
    (r"\bpec\b", 1),
]

SEUIL_CERTAIN = 5
SEUIL_DOUTE = 3


def _score(texte: str, indices) -> int:
    return sum(poids for motif, poids in indices if re.search(motif, texte))


def classer(lignes: list[str]) -> tuple[str, int, int, bool]:
    """Renvoie (type, score_ordonnance, score_mutuelle, certain)."""
    texte = normaliser(" \n ".join(lignes))
    so = _score(texte, INDICES_ORDONNANCE)
    sm = _score(texte, INDICES_MUTUELLE)
    meilleur = max(so, sm)
    if meilleur < SEUIL_DOUTE:
        return AUTRE, so, sm, True
    type_ = ORDONNANCE if so >= sm else MUTUELLE
    certain = meilleur >= SEUIL_CERTAIN and abs(so - sm) >= 3
    return type_, so, sm, certain
