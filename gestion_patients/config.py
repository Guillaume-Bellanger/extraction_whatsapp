"""Emplacements et réglages de l'application.

Les réglages modifiables sont dans `C:\\GestionPatients\\config.json`, créé au premier
lancement avec les valeurs par défaut ci-dessous.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

RACINE_DEFAUT = Path(r"C:\GestionPatients") if os.name == "nt" else Path.home() / "GestionPatients"


@dataclass
class Reglages:
    # Tant que la lecture n'est pas assez fiable, TOUT document passe par la fenêtre
    # de validation (nom proposé pré-rempli, deux clics pour confirmer).
    validation_systematique: bool = True
    # Supprimer de « Entree » les copies une fois traitées (les originaux des
    # documents sont archivés ; les photos privées ne sont pas conservées).
    supprimer_apres_traitement: bool = True
    # Ne traiter que les fichiers reçus à partir de cette date (AAAA-MM-JJ).
    # Fixée au premier lancement : l'historique WhatsApp n'est pas repris.
    traiter_depuis: str = ""
    # Vérifier à l'ouverture du PC : après un démarrage ET après une sortie de veille.
    verifier_a_l_ouverture: bool = True
    # Délai avant cette vérification, le temps que le Wi-Fi revienne et que Syncthing
    # recopie les photos reçues sur le téléphone pendant que le PC était éteint.
    delai_apres_ouverture_minutes: int = 3
    # Vérification supplémentaire chaque jour à cette heure (HH:MM) si le PC est allumé.
    # Laisser vide ("") pour ne vérifier qu'à l'ouverture.
    heure_verification: str = "19:00"
    # Fichiers rangés tels quels, d'après le début de leur nom (sans lecture ni validation) :
    # « début du nom » -> sous-dossier de Documents. Majuscules et accents indifférents.
    classer_par_nom: dict = field(default_factory=lambda: {"TRANSMISSIONS": "Transmissions"})
    # Sauvegarde (étape suivante du projet)
    dossier_sauvegarde: str = ""


@dataclass
class Emplacements:
    racine: Path
    entree: Path = field(init=False)
    ordonnances: Path = field(init=False)
    mutuelles: Path = field(init=False)
    a_verifier: Path = field(init=False)
    originaux: Path = field(init=False)
    historique: Path = field(init=False)
    non_trie: Path = field(init=False)

    def __post_init__(self):
        r = self.racine
        self.entree = r / "Entree"
        self.ordonnances = r / "Documents" / "Ordonnances"
        self.mutuelles = r / "Documents" / "Mutuelles"
        self.a_verifier = r / "Documents" / "A_VERIFIER"
        self.originaux = r / "Documents" / "Originaux"
        self.historique = r / "Historique"
        self.non_trie = r / "Documents" / "Historique non trié"

    @property
    def base(self) -> Path:
        return self.historique / "journal.db"

    @property
    def fichier_reglages(self) -> Path:
        return self.racine / "config.json"

    def creer(self) -> None:
        for d in (self.entree, self.ordonnances, self.mutuelles, self.a_verifier,
                  self.originaux, self.historique):
            d.mkdir(parents=True, exist_ok=True)


def charger(racine: Path = RACINE_DEFAUT) -> tuple[Emplacements, Reglages]:
    emp = Emplacements(Path(racine))
    emp.creer()
    reglages = Reglages()
    if emp.fichier_reglages.exists():
        donnees = json.loads(emp.fichier_reglages.read_text(encoding="utf-8"))
        for k, v in donnees.items():
            if hasattr(reglages, k):
                setattr(reglages, k, v)
    if reglages.heure_verification and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d",
                                                        str(reglages.heure_verification)):
        reglages.heure_verification = "19:00"     # valeur illisible : on revient au défaut
    if not reglages.traiter_depuis:
        reglages.traiter_depuis = date.today().isoformat()
    emp.fichier_reglages.write_text(json.dumps(asdict(reglages), indent=2, ensure_ascii=False),
                                    encoding="utf-8")
    return emp, reglages

