"""Répertoire des patients déjà validés par l'infirmière.

Construit à partir des noms des PDF rangés (NOM_PRENOM_…), il sert à reconnaître
un patient dans le texte d'un nouveau document, même quand les règles de lecture
ne trouvent ni civilité ni libellé « Nom : ». Le nom proposé est alors écrit
exactement comme elle l'a déjà validé.
"""

from __future__ import annotations

import re

from . import classification as cl
from .nommage import normaliser_nom

_NOM_FINAL = re.compile(r"^(?P<nom>[^_]+)_(?P<second>[^_]+)_\d{4}(?:-\d{2}-\d{2})?(?:_\d+)?\.\w+$")
CIVILITES = {"MME", "M", "INCONNU"}


def est_illisible(nom: str | None, prenom: str | None) -> bool:
    """Convention de l'infirmière : « NON LISIBLE » = illisible ou pas de nom de patient."""
    return normaliser_nom(nom or "") == "NON" and normaliser_nom(prenom or "") == "LISIBLE"


def _cle(texte: str) -> str:
    return f"-{normaliser_nom(texte)}-"


class Repertoire:
    def __init__(self, paires=()):
        # (NOM, PRENOM) au format des noms de fichiers : majuscules, tirets
        self.paires: set[tuple[str, str]] = set()
        for nom, prenom in paires:
            self.ajouter(nom, prenom)

    @classmethod
    def depuis_journal(cls, journal) -> "Repertoire":
        rep = cls()
        for doc in journal.documents():
            if doc["statut"] == "classe" and doc["type"] in (cl.ORDONNANCE, cl.MUTUELLE):
                m = _NOM_FINAL.match(doc["nom_propose"] or "")
                if m:
                    rep.ajouter(m["nom"], m["second"])
        return rep

    def ajouter(self, nom: str | None, prenom: str | None) -> None:
        nom, prenom = normaliser_nom(nom or ""), normaliser_nom(prenom or "")
        # Sans prénom (MME / M), un nom seul ne suffit pas à reconnaître quelqu'un.
        if len(nom) >= 3 and len(prenom) >= 2 and prenom not in CIVILITES and not est_illisible(nom, prenom):
            self.paires.add((nom, prenom))

    def __len__(self) -> int:
        return len(self.paires)

    def contient(self, nom: str | None, prenom: str | None) -> bool:
        return (normaliser_nom(nom or ""), normaliser_nom(prenom or "")) in self.paires

    def chercher(self, lignes: list[str]) -> list[tuple[str, str]]:
        """Patients connus dont le nom et le prénom se suivent dans le texte
        (« DUPONT Marie » ou « Marie DUPONT »)."""
        texte = _cle(" ".join(lignes))
        return sorted((nom, prenom) for nom, prenom in self.paires
                      if f"-{nom}-{prenom}-" in texte or f"-{prenom}-{nom}-" in texte)
