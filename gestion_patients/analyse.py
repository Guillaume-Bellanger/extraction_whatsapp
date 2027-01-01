"""Analyse complète d'un fichier : lecture, tri, extraction, nom proposé, décision."""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import classification as cl
from .extraction import Patient, annee_validite, date_prescription, patient_mutuelle, patient_ordonnance
from .nommage import nom_mutuelle, nom_ordonnance
from .doublons import CONTENU, comparer, empreinte_visuelle
from .ocr import MoteurOCR, charger_pages
from .repertoire import Repertoire
from .texte import normaliser

CLASSE = "classe"
A_VERIFIER = "a_verifier"
IGNORE = "ignore"
ERREUR = "erreur"
DOUBLON = "doublon"


@dataclass
class Resultat:
    chemin: Path
    empreinte: str = ""
    source: str = ""
    type: str = cl.AUTRE
    score_ordonnance: int = 0
    score_mutuelle: int = 0
    nom: str | None = None
    prenom: str | None = None
    civilite: str | None = None
    date: date | None = None
    annee: int | None = None
    candidats: list[str] = field(default_factory=list)
    nom_propose: str | None = None
    statut: str = IGNORE
    raisons: list[str] = field(default_factory=list)
    duree: float = 0.0
    lignes: list[str] = field(default_factory=list)
    dhash: int | None = None
    doublon_de: int | None = None      # index du document d'origine
    doublon_type: str | None = None    # identique / visuel / contenu
    doublon_similarite: float = 0.0


def empreinte(chemin: Path) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def analyser(chemin: Path, moteur: MoteurOCR, patients_connus: set[str] | None = None,
             aujourdhui: date | None = None) -> Resultat:
    r = Resultat(chemin=chemin)
    debut = time.perf_counter()
    try:
        r.empreinte = empreinte(chemin)
        r.dhash = empreinte_visuelle(charger_pages(chemin)[0])
        lignes, r.source = moteur.lire(chemin)
        r.lignes = [l.texte for l in lignes]
        decider(r, patients_connus, aujourdhui)
    except Exception as e:  # un fichier abîmé ne doit pas arrêter le traitement
        r.statut = ERREUR
        r.raisons.append(f"{type(e).__name__}: {e}")
    r.duree = time.perf_counter() - debut
    return r


def _avec_repertoire(p: Patient, lignes: list[str], rep: Repertoire, ordonnance: bool = False) -> Patient:
    """Confronte le patient lu aux patients déjà validés par l'infirmière.

    - patient lu et déjà connu : rien ne change (seul cas rangé sans vérification) ;
    - un seul patient connu présent dans le texte : il est proposé, écrit comme
      elle l'a validé ; sûr pour une ordonnance (nom et prénom justes 101 fois sur 101
      dans les bilans), à vérifier pour une mutuelle ;
    - patient jamais validé : proposé, mais à vérifier.
    """
    if p.nom and rep.contient(p.nom, p.prenom):
        return p
    trouves = rep.chercher(lignes)
    if len(trouves) == 1:
        nom, prenom = trouves[0]
        return Patient(nom=nom, prenom=prenom, fiable=ordonnance,
                       raison="patient reconnu parmi ceux déjà validés", candidats=p.candidats)
    if p.nom and p.fiable:
        p.fiable, p.raison = False, "nouveau patient (jamais validé)"
    return p


_MARQUE_ORDONNANCE = re.compile(
    r"\bordonnance|\bprescri|\bide\b|infirmi|faire (?:pratiquer|realiser|faire|par)|"
    r"\bpansements?\b|\binjections?\b|\bprise de sang\b")


def decider(r: Resultat, patients_connus: Repertoire | set[str] | None = None,
            aujourdhui: date | None = None) -> Resultat:
    """Applique les règles métier au texte lu (séparé de l'OCR pour être testable).

    `patients_connus` : répertoire des patients déjà validés. Une fois qu'il n'est
    plus vide, seul un patient déjà connu peut être rangé sans vérification."""
    r.type, r.score_ordonnance, r.score_mutuelle, type_certain = cl.classer(r.lignes)
    if r.type == cl.AUTRE:
        r.statut = IGNORE
        return r
    if not type_certain:
        r.raisons.append("type de document incertain")

    if r.type == cl.ORDONNANCE:
        p = patient_ordonnance(r.lignes)
        v = date_prescription(r.lignes, aujourdhui)
        r.date = v.valeur
    else:
        p = patient_mutuelle(r.lignes, patients_connus)
        v = annee_validite(r.lignes)
        r.annee = v.valeur
    if isinstance(patients_connus, Repertoire) and len(patients_connus):
        p = _avec_repertoire(p, r.lignes, patients_connus, r.type == cl.ORDONNANCE)
    r.nom, r.prenom, r.civilite, r.candidats = p.nom, p.prenom, p.civilite, p.candidats
    for ok, raison in ((p.fiable, p.raison), (v.fiable, v.raison)):
        if not ok and raison:
            r.raisons.append(raison)

    if r.nom and r.type == cl.ORDONNANCE and r.date:
        r.nom_propose = nom_ordonnance(r.nom, r.prenom, r.civilite, r.date)
    elif r.nom and r.type == cl.MUTUELLE and r.annee:
        r.nom_propose = nom_mutuelle(r.nom, r.prenom, r.civilite, r.annee)

    # Une ordonnance rangée seule doit le dire : « ordonnance », « prescription » ou un soin
    # infirmier. Sinon (compte rendu, bulletin d'hospitalisation, courrier…) : vérification.
    marque = r.type != cl.ORDONNANCE or _MARQUE_ORDONNANCE.search(normaliser(" ".join(r.lignes)))
    if not marque:
        r.raisons.append("ni « ordonnance » ni soin infirmier écrit (compte rendu ? courrier ?)")
    fiable = type_certain and marque and p.fiable and v.fiable and r.nom_propose
    r.statut = CLASSE if fiable else A_VERIFIER
    return r


def marquer_doublons(resultats: list[Resultat]) -> None:
    """Compare chaque document aux précédents (ordre chronologique de réception).

    Doublon identique ou visuel : le second est ignoré (statut DOUBLON).
    Doublon de contenu : le second passe « À vérifier ».
    Les photos ignorées (pas des documents) ne sont pas concernées.
    """
    vus: list[int] = []
    for i, r in enumerate(resultats):
        if r.statut in (IGNORE, ERREUR):
            continue
        for j in vus:
            type_, sim = comparer(resultats[j], r)
            if type_:
                r.doublon_de, r.doublon_type, r.doublon_similarite = j, type_, sim
                if type_ == CONTENU:
                    r.statut = A_VERIFIER
                    r.raisons.append("doublon probable (même nom, texte très proche)")
                else:
                    r.statut = DOUBLON
                break
        else:
            vus.append(i)
