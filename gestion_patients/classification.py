"""Détermine si un document est une ordonnance, une mutuelle, ou autre chose.

Principe : un faisceau d'indices pondérés, plus des conditions de structure.
Les cours et notes d'infirmière contiennent le même vocabulaire qu'une
ordonnance (pansement, injection, IDE…) : le vocabulaire seul ne suffit donc
pas. Une ordonnance doit aussi avoir un prescripteur ET (un patient OU une
date « Ville, le … »). Une mutuelle doit avoir des marqueurs propres aux
attestations (tiers payant, AMC, période de validité, adhérent…).
"""

from __future__ import annotations

import re

from .texte import normaliser

ORDONNANCE = "ordonnance"
MUTUELLE = "mutuelle"
AUTRE = "autre"

INDICES_ORDONNANCE = [
    (r"\bordonnance\b", 4),
    (r"\bdocteur\b|\bdr\b\.? ?[a-z]", 2),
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
    (r"\bmutuelle\b|\bmutualiste\b|complementaire sante|organisme complementaire", 2),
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

# Conditions de structure
# Le mot « médecin » seul ne suffit pas : les articles et cours sur les ordonnances l'emploient.
PRESCRIPTEUR = r"\bdocteur\b|\bdr\b\.? ?[a-z]|\brpps\b|\badeli\b|\bfiness\b|\bpr\b\.? [a-z]"
PATIENT = r"\b(monsieur|madame|mme|mlle|mademoiselle|mr)\b|\bm\.? [a-z]|\bnom\s*:|\bpatient"
DATE_LE = r"\ble\s*\d{1,2}\s*([/.\-]\s*\d{1,2}|1?er|[a-z]{3,})"
MARQUEURS_MUTUELLE = r"tiers payant|\bamc\b|validite|adherent|beneficiaire|mutuelle|mutualiste|complementaire"

SEUIL_CERTAIN = 5
SEUIL_DOUTE = 3


def _score(texte: str, indices) -> int:
    return sum(poids for motif, poids in indices if re.search(motif, texte))


def classer(lignes: list[str]) -> tuple[str, int, int, bool]:
    """Renvoie (type, score_ordonnance, score_mutuelle, certain)."""
    texte = normaliser(" \n ".join(lignes))
    so = _score(texte, INDICES_ORDONNANCE)
    sm = _score(texte, INDICES_MUTUELLE)

    structure_ordo = bool(re.search(PRESCRIPTEUR, texte)) and bool(
        re.search(PATIENT, texte) or re.search(DATE_LE, texte))
    structure_mut = len(set(re.findall(MARQUEURS_MUTUELLE, texte))) >= 2
    if not structure_ordo:
        so = min(so, SEUIL_DOUTE - 1)
    if not structure_mut:
        sm = min(sm, SEUIL_DOUTE - 1)

    meilleur = max(so, sm)
    if meilleur < SEUIL_DOUTE:
        return AUTRE, so, sm, True
    type_ = ORDONNANCE if so >= sm else MUTUELLE
    certain = meilleur >= SEUIL_CERTAIN and abs(so - sm) >= 3
    # Un cours ou une note est long ; une ordonnance tient en quelques dizaines de lignes.
    if type_ == ORDONNANCE and len(lignes) > 70:
        certain = False
    return type_, so, sm, certain
