"""Réévaluation : relire les documents déjà validés avec les règles actuelles.

Après une mise à jour des règles, on relit les photos d'origine (Documents\\Originaux)
des ordonnances et mutuelles validées, et on compare ce que l'application propose
MAINTENANT au nom retenu par l'infirmière (nom du PDF rangé). Le résultat est un
bilan anonyme, au même format que le bilan de lecture.

Tout se passe sur le PC ; seul le bilan anonyme est destiné à être transmis.
Limites :
  - les photos rejetées (« pas un document ») ne sont plus disponibles : les
    fausses détections ne sont pas remesurées ici ;
  - les règles ayant été corrigées à partir de ces mêmes documents, le résultat
    est optimiste : la vraie mesure reste le bilan des nouveaux documents.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from . import __version__
from . import classification as cl
from .analyse import CLASSE, analyser, empreinte
from .anonymisation import squelette
from .config import Emplacements
from .journal import Journal
from .suivi import bilan_texte, comparer, motif_anonyme, structures_texte

_NOM_ORDONNANCE = re.compile(r"^(?P<nom>[^_]+)_(?P<second>[^_]+)_(?P<date>\d{4}-\d{2}-\d{2})(?:_\d+)?\.\w+$")
_NOM_MUTUELLE = re.compile(r"^(?P<nom>[^_]+)_(?P<second>[^_]+)_(?P<annee>\d{4})(?:_\d+)?\.\w+$")


def lire_nom_final(type_: str, nom_fichier: str) -> dict | None:
    """« DUPONT_MARIE_2026-12-09.pdf » -> nom, prénom ou civilité, date ou année."""
    m = (_NOM_ORDONNANCE if type_ == cl.ORDONNANCE else _NOM_MUTUELLE).match(nom_fichier)
    if not m:
        return None
    second = m["second"]
    civilite = second if second in ("MME", "M") else None
    return {
        "nom": m["nom"], "prenom": None if civilite or second == "INCONNU" else second,
        "civilite": civilite,
        "date_": date.fromisoformat(m["date"]) if type_ == cl.ORDONNANCE else None,
        "annee": int(m["annee"]) if type_ == cl.MUTUELLE else None,
    }


def originaux_par_empreinte(emp: Emplacements) -> dict[str, Path]:
    res = {}
    for p in emp.originaux.rglob("*"):
        if p.is_file():
            try:
                res[empreinte(p)] = p
            except OSError:
                continue
    return res


def reevaluer(emp: Emplacements, journal: Journal, moteur=None, progression=print) -> tuple[str, str]:
    """Renvoie (bilan anonyme, structures anonymes des documents encore mal lus)."""
    if moteur is None:
        from .ocr import MoteurOCR
        moteur = MoteurOCR()
    valides = journal.db.execute(
        "SELECT empreinte, type, fichier, traite_le FROM fichiers "
        "WHERE statut = 'classe' AND type IN (?, ?) AND fichier IS NOT NULL",
        (cl.ORDONNANCE, cl.MUTUELLE)).fetchall()
    originaux = originaux_par_empreinte(emp)
    patients = journal.patients()
    lignes_suivi, manquants = [], 0
    for n, v in enumerate(valides, 1):
        final = lire_nom_final(v["type"], Path(v["fichier"]).name)
        original = originaux.get(v["empreinte"])
        if final is None or original is None:
            manquants += 1
            continue
        progression(f"Document {n}/{len(valides)}...")
        r = analyser(original, moteur, patients)
        propose = {"type": r.type if r.type != cl.AUTRE else None, "nom": r.nom, "prenom": r.prenom,
                   "civilite": r.civilite, "date": r.date.isoformat() if r.date else None,
                   "annee": r.annee}
        c = comparer(propose, v["type"], **final)
        lignes_suivi.append({
            "version": __version__, "le": v["traite_le"], "type_propose": propose["type"],
            "type_final": v["type"], "auto_possible": r.statut == CLASSE, "exact": c["exact"],
            "erreurs": c["erreurs"], "motifs": [motif_anonyme(m) for m in r.raisons],
            "doublon_signale": False,
            "squelette": None if c["exact"] else json.dumps(squelette(r.lignes), ensure_ascii=False),
        })
    entete = [
        f"RÉÉVALUATION des documents déjà validés avec les règles version {__version__}",
        f"{len(lignes_suivi)} document(s) relu(s)"
        + (f", {manquants} ignoré(s) (photo d'origine ou nom de fichier introuvable)" if manquants else ""),
        "Attention : règles corrigées à partir de ces mêmes documents, résultat optimiste.",
        "Les photos rejetées (pas des documents) ne sont pas remesurées ici.",
        "", ""]
    return "\n".join(entete) + bilan_texte(lignes_suivi), structures_texte(lignes_suivi)
