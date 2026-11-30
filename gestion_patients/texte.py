"""Petits outils de normalisation du texte."""

import re
import unicodedata


def sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def normaliser(s: str) -> str:
    """Minuscules, sans accents, espaces simplifiés : pour les comparaisons."""
    s = sans_accents(s).lower().replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()
