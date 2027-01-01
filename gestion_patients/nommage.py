"""Construction du nom de fichier final.

  Ordonnance : NOM_PRENOM_AAAA-MM-JJ.pdf   (sans prénom : NOM_MME_… ou NOM_M_…)
  Mutuelle   : NOM_PRENOM_AAAA.pdf   (période sur deux années : année de fin)
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .texte import sans_accents


def normaliser_nom(s: str) -> str:
    """« Le Gall-Martin » -> « LE-GALL-MARTIN » : majuscules, sans accents, tirets."""
    s = sans_accents(s).upper().replace("'", "-").replace("’", "-")
    s = re.sub(r"[^A-Z\-]+", "-", s)
    return re.sub(r"-{2,}", "-", s).strip("-")


def nom_ordonnance(nom: str, prenom: str | None, civilite: str | None, d: date) -> str:
    second = normaliser_nom(prenom) if prenom else (civilite or "INCONNU")
    return f"{normaliser_nom(nom)}_{second}_{d.isoformat()}.pdf"


def nom_mutuelle(nom: str, prenom: str | None, civilite: str | None, annee: int) -> str:
    second = normaliser_nom(prenom) if prenom else (civilite or "INCONNU")
    return f"{normaliser_nom(nom)}_{second}_{annee}.pdf"


def chemin_libre(dossier: Path, nom_fichier: str) -> Path:
    """Jamais d'écrasement : ajoute _2, _3… si le nom existe déjà."""
    cible = dossier / nom_fichier
    base, ext = cible.stem, cible.suffix
    n = 2
    while cible.exists():
        cible = dossier / f"{base}_{n}{ext}"
        n += 1
    return cible
