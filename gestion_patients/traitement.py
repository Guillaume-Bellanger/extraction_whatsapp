"""Traitement d'un fichier reçu, et actions de la fenêtre de validation.

Pour chaque photo ou PDF arrivé dans « Entree » :

  déjà vu (même fichier) ............ supprimé de Entree
  pas un document (photo privée) .... supprimé de Entree, rien n'est conservé
  même image recompressée ........... doublon, supprimé de Entree
  nom commençant par TRANSMISSIONS… . copié tel quel dans Documents/Transmissions
                                      (réglage « classer_par_nom »), sans lecture
  ordonnance / mutuelle ............. original archivé, PDF créé, puis
      - validation systématique (réglage par défaut) ou doute → A_VERIFIER + fenêtre
      - sinon ............................................... rangé directement

Règle d'or : un fichier n'est jamais écrasé, et rien n'est supprimé de « Entree »
tant que son original n'est pas archivé.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from . import __version__
from . import classification as cl
from .analyse import CLASSE, ERREUR, IGNORE, Resultat, analyser, decider, empreinte
from .anonymisation import squelette
from .config import Emplacements, Reglages
from .doublons import SEUIL_CONTENU, SEUIL_VISUEL, SEUIL_VISUEL_TEXTE, distance
from .journal import Journal, signature, similarite_signatures
from .nommage import annee_du_nom, chemin_libre, nom_mutuelle, nom_ordonnance
from .pdf import deplacer_sans_ecraser, vers_pdf
from .repertoire import Repertoire
from .suivi import comparer, motif_anonyme
from .texte import normaliser
from .whatsapp import NOM_WHATSAPP, date_reception, est_candidat

log = logging.getLogger("gestion_patients")

DELAI_STABILITE = 5      # secondes sans modification avant de lire un fichier
ESSAIS_MAX = 3           # lectures ratées avant de passer le fichier en vérification


@dataclass
class Bilan:
    nouveaux_en_attente: int = 0
    classes: int = 0
    ignores: int = 0
    doublons: int = 0
    erreurs: int = 0


def date_reception_nom(nom_recu: str) -> int | None:
    """Année de réception d'après un nom WhatsApp (IMG-20250310-WA0001.jpg)."""
    m = NOM_WHATSAPP.search(nom_recu)
    try:
        return datetime.strptime(m.group(1), "%Y%m%d").year if m else None
    except ValueError:
        return None


class Traitement:
    def __init__(self, emp: Emplacements, reglages: Reglages, journal: Journal, moteur=None):
        self.emp, self.reglages, self.journal = emp, reglages, journal
        self._moteur = moteur
        self.verrou = threading.RLock()   # le journal est partagé avec la fenêtre
        self._echecs: dict[Path, int] = {}
        self.progression: tuple[int, int] = (0, 0)   # (fichiers lus, total) de la passe en cours

    @property
    def moteur(self):
        if self._moteur is None:          # chargement du moteur OCR : quelques secondes
            from .ocr import MoteurOCR
            self._moteur = MoteurOCR()
        return self._moteur

    def liberer_moteur(self) -> None:
        """Entre deux vérifications quotidiennes, inutile de garder le moteur en mémoire."""
        self._moteur = None

    # ---------------------------------------------------------------- arrivée

    def fichiers_a_traiter(self) -> list[Path]:
        depuis = date.fromisoformat(self.reglages.traiter_depuis)
        maintenant = time.time()
        res = []
        for p in self.emp.entree.rglob("*"):
            try:
                if (est_candidat(p) and maintenant - p.stat().st_mtime >= DELAI_STABILITE
                        and date_reception(p) >= depuis):
                    res.append(p)
            except OSError:      # fichier disparu entre-temps (Syncthing)
                continue
        return sorted(res, key=lambda p: (date_reception(p), p.name))

    def passe(self, arret: threading.Event | None = None, au_fil=None) -> Bilan:
        """Traite les fichiers en attente dans Entree ; s'interrompt entre deux
        fichiers si `arret` est levé (fermeture de l'application, mise à jour).

        `au_fil(statut)` est appelé après chaque fichier : une reprise d'historique
        peut durer des heures, les documents à valider arrivent au fur et à mesure."""
        bilan = Bilan()
        try:
            self.ranger_par_annee()
        except Exception:
            log.exception("Rangement par année impossible")
        fichiers = self.fichiers_a_traiter()
        self.progression = (0, len(fichiers))
        for n, chemin in enumerate(fichiers, 1):
            if arret is not None and arret.is_set():
                break
            statut = self.traiter(chemin)
            self.progression = (n, len(fichiers))
            if au_fil is not None:
                au_fil(statut)
            if statut == "attente":
                bilan.nouveaux_en_attente += 1
            elif statut == "classe":
                bilan.classes += 1
            elif statut == "ignore":
                bilan.ignores += 1
            elif statut == "doublon":
                bilan.doublons += 1
            elif statut == "erreur":
                bilan.erreurs += 1
        self.progression = (0, 0)
        return bilan

    def _nettoyer(self, chemin: Path) -> None:
        if self.reglages.supprimer_apres_traitement:
            try:
                chemin.unlink()
            except OSError as e:
                log.warning("Suppression impossible de %s : %s", chemin.name, e)

    def traiter(self, chemin: Path) -> str:
        """Traite un fichier d'Entree. Renvoie le statut (voir le tableau en tête du module)."""
        try:
            emp_fichier = empreinte(chemin)
        except OSError:
            return "reessayer"
        with self.verrou:
            if self.journal.connu(emp_fichier):
                self._nettoyer(chemin)
                return "deja_vu"
            dossier_nom = self._dossier_par_nom(chemin)
            if dossier_nom is not None:
                return self._ranger_par_nom(chemin, emp_fichier, dossier_nom)
            patients = Repertoire.depuis_journal(self.journal)

        # Date de référence = date de réception : une ordonnance de 2024 reprise
        # aujourd'hui est jugée par rapport à 2024 (dates impossibles, trop anciennes).
        r = analyser(chemin, self.moteur, patients, aujourdhui=date_reception(chemin))   # long : hors du verrou

        with self.verrou:
            if r.statut == ERREUR:
                n = self._echecs[chemin] = self._echecs.get(chemin, 0) + 1
                log.warning("Lecture impossible (%d/%d) : %s", n, ESSAIS_MAX, r.raisons)
                if n < ESSAIS_MAX:
                    return "reessayer"
                return self._mettre_en_attente(chemin, r, emp_fichier, None, ["lecture impossible"])
            self._echecs.pop(chemin, None)

            if r.statut == IGNORE:
                self.journal.enregistrer(emp_fichier, "ignore", nom_recu=chemin.name)
                self._nettoyer(chemin)
                return "ignore"

            sig = signature(r.lignes)
            origine, type_doublon = self._chercher_doublon(r, sig)
            if type_doublon == "visuel":
                self.journal.enregistrer(emp_fichier, "doublon", dhash=r.dhash, nom_recu=chemin.name,
                                         type_=r.type, doublon_de=origine["empreinte"])
                self._nettoyer(chemin)
                log.info("Doublon (même image) ignoré : %s", chemin.name)
                return "doublon"

            raisons = list(r.raisons)
            if type_doublon == "contenu":
                raisons.insert(0, "doublon probable d'un document déjà reçu")
            if (r.statut == CLASSE and not type_doublon
                    and not self.reglages.validation_systematique):
                return self._classer_directement(chemin, r, emp_fichier, sig)
            return self._mettre_en_attente(chemin, r, emp_fichier, sig, raisons,
                                           origine["fichier"] if origine else None,
                                           auto_possible=r.statut == CLASSE and not type_doublon)

    def _dossier_par_nom(self, chemin: Path) -> Path | None:
        """Dossier de destination si le nom du fichier commence par un préfixe du réglage."""
        nom = normaliser(chemin.stem).replace(" ", "")
        for prefixe, dossier in (self.reglages.classer_par_nom or {}).items():
            p = normaliser(prefixe).replace(" ", "")
            nom_dossier = Path(str(dossier)).name           # jamais en dehors de Documents
            if p and nom_dossier and nom.startswith(p):
                return self.emp.racine / "Documents" / nom_dossier
        return None

    def _ranger_par_nom(self, chemin: Path, emp_fichier: str, dossier: Path) -> str:
        """Copie le fichier sous son nom d'origine (photo convertie en PDF), sans écraser,
        dans le sous-dossier de l'année de réception."""
        dossier = dossier / str(date_reception(chemin).year)
        dossier.mkdir(parents=True, exist_ok=True)
        if chemin.suffix.lower() == ".pdf":
            final = chemin_libre(dossier, chemin.name)
            shutil.copy2(chemin, final)
        else:
            final = chemin_libre(dossier, chemin.stem + ".pdf")
            vers_pdf(chemin, final)
        self.journal.enregistrer(emp_fichier, "classe", nom_recu=chemin.name, type_=dossier.parent.name.lower(),
                                 fichier=str(final), nom_propose=final.name)
        self._nettoyer(chemin)
        log.info("Rangé d'après son nom dans %s : %s", dossier.parent.name, chemin.name)
        return "classe"

    def _chercher_doublon(self, r, sig: list[str]):
        """Doublon visuel (même image recompressée) ou de contenu (autre photo, même document)."""
        base_propose = re.sub(r"(_\d+)?\.pdf$", "", r.nom_propose or "")
        for doc in self.journal.documents():
            sig_doc = json.loads(doc["signature"]) if doc["signature"] else []
            sim = similarite_signatures(sig, sig_doc)
            if (doc["dhash"] and r.dhash is not None
                    and distance(int(doc["dhash"], 16), r.dhash) <= SEUIL_VISUEL
                    and sim >= SEUIL_VISUEL_TEXTE):
                return doc, "visuel"
            base_doc = re.sub(r"(_\d+)?\.pdf$", "", doc["nom_propose"] or "")
            if base_propose and base_propose == base_doc and sim >= SEUIL_CONTENU:
                return doc, "contenu"
        return None, None

    def _archiver_original(self, chemin: Path) -> Path:
        dossier = self.emp.originaux / datetime.now().strftime("%Y-%m")
        dossier.mkdir(parents=True, exist_ok=True)
        cible = chemin_libre(dossier, chemin.name)
        shutil.copy2(chemin, cible)
        return cible

    def _mettre_en_attente(self, chemin: Path, r, emp_fichier: str, sig, raisons: list[str],
                           doublon_de: str | None = None, auto_possible: bool = False) -> str:
        original = self._archiver_original(chemin)
        horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
        pdf = chemin_libre(self.emp.a_verifier, f"a_verifier_{horodatage}.pdf")
        try:
            vers_pdf(chemin, pdf)
        except Exception as e:  # PDF impossible : on présente l'original tel quel
            log.warning("Conversion PDF impossible (%s) : %s", chemin.name, e)
            pdf = chemin_libre(self.emp.a_verifier, f"a_verifier_{horodatage}{chemin.suffix.lower()}")
            shutil.copy2(chemin, pdf)
        self.journal.mettre_en_attente(
            empreinte=emp_fichier, pdf=str(pdf), original=str(original),
            type=r.type if r.type != cl.AUTRE else None,
            nom=r.nom, prenom=r.prenom, civilite=r.civilite,
            date=r.date.isoformat() if r.date else None, annee=r.annee,
            raisons=raisons, doublon_de=doublon_de, auto_possible=int(auto_possible),
            squelette=json.dumps(squelette(r.lignes), ensure_ascii=False), version=__version__,
            lignes=json.dumps(r.lignes, ensure_ascii=False))
        self.journal.enregistrer(emp_fichier, "attente", dhash=r.dhash, signature_mots=sig,
                                 nom_recu=chemin.name, type_=r.type, fichier=str(pdf),
                                 nom_propose=r.nom_propose)
        self._nettoyer(chemin)
        log.info("En attente de validation : %s", chemin.name)
        return "attente"

    def _classer_directement(self, chemin: Path, r, emp_fichier: str, sig) -> str:
        self._archiver_original(chemin)
        dossier = self.dossier_final(r.type, r.nom_propose)
        temp = chemin_libre(self.emp.a_verifier, f"en_cours_{datetime.now():%Y%m%d-%H%M%S}.pdf")
        vers_pdf(chemin, temp)
        final = deplacer_sans_ecraser(temp, dossier, r.nom_propose)
        self.journal.enregistrer(emp_fichier, "classe", dhash=r.dhash, signature_mots=sig,
                                 nom_recu=chemin.name, type_=r.type, fichier=str(final),
                                 nom_propose=final.name)
        if r.type == cl.ORDONNANCE and r.prenom:
            self.journal.ajouter_patient(normaliser(f"{r.nom} {r.prenom}"))
        self._nettoyer(chemin)
        self._noter_sans_verification([final])
        log.info("Classé automatiquement : %s", chemin.name)
        return "classe"

    # ---------------------------------------------------------------- validation

    def documents_en_attente(self) -> list[dict]:
        """Documents à valider. Si un PDF a été déplacé ou supprimé à la main dans
        A_VERIFIER, l'entrée correspondante est retirée (au lieu de bloquer la fenêtre)."""
        with self.verrou:
            docs = []
            for d in self.journal.en_attente():
                if Path(d["pdf"]).exists():
                    docs.append(d)
                else:
                    log.warning("Attente n°%d : fichier introuvable dans A_VERIFIER, retirée", d["id"])
                    self.journal.mettre_a_jour(d["empreinte"], statut="disparu", fichier=None)
                    self.journal.retirer_attente(d["id"])
            return docs

    @staticmethod
    def nom_fichier(type_: str, nom: str, prenom: str | None, civilite: str | None,
                    date_: date | None, annee: int | None) -> str:
        if not nom or not nom.strip():
            raise ValueError("Le nom est obligatoire.")
        if not (prenom and prenom.strip()) and not civilite:
            raise ValueError("Indiquez le prénom, ou à défaut Madame / Monsieur.")
        if type_ == cl.ORDONNANCE:
            if not date_:
                raise ValueError("La date de l'ordonnance est obligatoire.")
            return nom_ordonnance(nom, prenom or None, civilite, date_)
        if type_ == cl.MUTUELLE:
            if not annee:
                raise ValueError("L'année de validité est obligatoire.")
            return nom_mutuelle(nom, prenom or None, civilite, annee)
        raise ValueError("Choisissez Ordonnance ou Mutuelle.")

    def valider(self, id_: int, type_: str, nom: str, prenom: str | None, civilite: str | None,
                date_: date | None = None, annee: int | None = None, verifie: bool = True) -> Path:
        """verifie=False : rangement d'un document sûr sans que l'infirmière l'ait regardé
        (pas compté dans le suivi des corrections, pas de nouvelles propositions)."""
        with self.verrou:
            doc = next(d for d in self.journal.en_attente() if d["id"] == id_)
            nom_final = self.nom_fichier(type_, nom, prenom, civilite, date_, annee)
            dossier = self.dossier_final(type_, nom_final)
            source = Path(doc["pdf"])
            if source.suffix.lower() != ".pdf":
                nom_final = nom_final[:-4] + source.suffix.lower()
            final = deplacer_sans_ecraser(source, dossier, nom_final)
            self.journal.mettre_a_jour(doc["empreinte"], statut="classe", type=type_,
                                       fichier=str(final), nom_propose=final.name)
            if verifie:
                self._noter_correction(doc, type_, comparer(doc, type_, nom, prenom, civilite, date_, annee))
            self.journal.retirer_attente(id_)
            if type_ == cl.ORDONNANCE and prenom:
                self.journal.ajouter_patient(normaliser(f"{nom} {prenom}"))
            log.info("Validé et classé (attente n°%d)", id_)
        if not verifie:
            return final
        try:   # les autres documents de ce patient reçoivent tout de suite la bonne proposition
            self.reproposer(relire=False, seulement=Repertoire([(nom, prenom)]))
        except Exception:
            log.exception("Nouvelle proposition impossible")
        return final

    def documents_surs(self) -> list[dict]:
        """Documents en attente que l'application rangerait seule : patient déjà validé,
        lu par les règles, date sûre, pas de doublon possible."""
        return [d for d in self.documents_en_attente()
                if d.get("auto_possible") and d.get("version") == __version__ and not d.get("doublon_de")
                and d.get("type") in (cl.ORDONNANCE, cl.MUTUELLE)]

    def _noter_sans_verification(self, ranges: list[Path]) -> None:
        """Liste des documents rangés sans que l'infirmière les ait vus (pour les retrouver)."""
        docs = self.emp.racine / "Documents"
        with open(self.emp.historique / "ranges_sans_verification.txt", "a", encoding="utf-8") as f:
            f.write(f"--- {datetime.now():%d/%m/%Y %H:%M} : {len(ranges)} document(s)\n")
            f.writelines(f"{p.relative_to(docs) if p.is_relative_to(docs) else p.name}\n" for p in ranges)

    def ranger_surs(self) -> list[Path]:
        """Range d'un coup les documents sûrs. La liste est ajoutée à
        Historique/ranges_sans_verification.txt pour pouvoir les retrouver."""
        ranges = []
        for d in self.documents_surs():
            try:
                ranges.append(self.valider(
                    d["id"], d["type"], d["nom"], d["prenom"], d["civilite"],
                    date.fromisoformat(d["date"]) if d.get("date") else None, d.get("annee"), verifie=False))
            except Exception as e:
                log.warning("Rangement impossible (attente n°%d) : %s", d["id"], e)
        if ranges:
            self._noter_sans_verification(ranges)
            log.info("Documents sûrs rangés d'un coup : %d", len(ranges))
        return ranges

    # ---------------------------------------------------------------- rangement par année

    def dossier_final(self, type_: str, nom_fichier: str, annee_defaut: int | None = None) -> Path:
        """Documents/Ordonnances/AAAA ou Documents/Mutuelles/AAAA (année du nom de fichier)."""
        base = self.emp.ordonnances if type_ == cl.ORDONNANCE else self.emp.mutuelles
        annee = annee_du_nom(nom_fichier) or annee_defaut or date.today().year
        return base / str(annee)

    def ranger_par_annee(self) -> int:
        """Déplace dans le sous-dossier de leur année les fichiers posés directement dans
        Ordonnances ou Mutuelles (anciens classements, ou déposés à la main). Sans risque à répéter."""
        n = 0
        with self.verrou:
            par_nom = [self.emp.racine / "Documents" / Path(str(d)).name
                       for d in (self.reglages.classer_par_nom or {}).values() if Path(str(d)).name]
            for base in (self.emp.ordonnances, self.emp.mutuelles, *par_nom):
                if not base.exists():
                    continue
                for f in [f for f in base.iterdir() if f.is_file() and not f.name.startswith((".", "~"))]:
                    if base in par_nom:      # transmissions : année de réception
                        recu = self.journal.nom_recu(str(f))
                        annee = (date_reception_nom(recu) if recu else None) \
                            or datetime.fromtimestamp(f.stat().st_mtime).year
                    else:
                        annee = annee_du_nom(f.name) or datetime.fromtimestamp(f.stat().st_mtime).year
                    try:
                        final = deplacer_sans_ecraser(f, base / str(annee), f.name)
                    except OSError as e:     # fichier ouvert dans un autre logiciel : on réessaiera
                        log.warning("Rangement par année impossible pour un fichier : %s", e)
                        continue
                    self.journal.changer_chemin(str(f), str(final))
                    n += 1
        if n:
            log.info("Fichiers rangés par année : %d", n)
        return n

    def date_document(self, d: dict) -> date:
        """Date de réception WhatsApp du document en attente."""
        for chemin in (d.get("original"), d.get("pdf")):
            if chemin and Path(chemin).exists():
                return date_reception(Path(chemin))
        return datetime.fromisoformat(d["recu_le"]).date()

    def classer_sans_validation(self) -> dict[str, int]:
        """Range d'un coup TOUS les documents en attente, sans les faire vérifier, dans
        Ordonnances/AAAA ou Mutuelles/AAAA sous le nom proposé suivi de « (non vérifié) ».
        Proposition incomplète : « A_RENOMMER_<date de réception> ». Type inconnu :
        Documents/Historique non trié/AAAA. Rien n'est supprimé.
        Ces documents ne servent pas de référence (patients déjà validés)."""
        compte = {"ordonnances": 0, "mutuelles": 0, "a_renommer": 0, "non_tries": 0}
        with self.verrou:
            for d in self.documents_en_attente():
                recu = self.date_document(d)
                source = Path(d["pdf"])
                type_ = d.get("type")
                if type_ in (cl.ORDONNANCE, cl.MUTUELLE):
                    try:
                        nom = self.nom_fichier(type_, d["nom"], d["prenom"], d["civilite"],
                                               date.fromisoformat(d["date"]) if d.get("date") else None,
                                               d.get("annee"))
                        nom = nom[:-4] + " (non vérifié)" + source.suffix.lower()
                    except (ValueError, TypeError):
                        nom = f"A_RENOMMER_{recu:%Y-%m-%d}{source.suffix.lower()}"
                        compte["a_renommer"] += 1
                    dossier = self.dossier_final(type_, nom, recu.year)
                    compte["ordonnances" if type_ == cl.ORDONNANCE else "mutuelles"] += 1
                else:
                    nom = f"{recu:%Y-%m-%d} {source.name}"
                    dossier = self.emp.non_trie / str(recu.year)
                    compte["non_tries"] += 1
                final = deplacer_sans_ecraser(source, dossier, nom)
                self.journal.mettre_a_jour(d["empreinte"], statut="classe_non_verifie", type=type_,
                                           fichier=str(final), nom_propose=final.name)
                self.journal.retirer_attente(d["id"])
        log.info("Classés sans validation : %s", compte)
        return compte

    def remettre_en_validation(self) -> tuple[int, int]:
        """Annule « classer_sans_validation » : les documents rangés « (non vérifié) »,
        « A_RENOMMER » ou « Historique non trié » reviennent dans la fenêtre de validation
        (sans proposition : `reproposer` les relit ensuite depuis la photo d'origine).
        Un fichier déplacé ou renommé à la main entre-temps est laissé où il est.
        Renvoie (remis, laissés)."""
        remis = laisses = 0
        with self.verrou:
            pris: set[str] = set()
            # Du plus récent au plus ancien : si un fichier a été renommé à la main, un document
            # rangé après lui a pu reprendre son nom ; le chemin appartient alors au plus récent.
            for row in self.journal.non_verifies():
                fichier = Path(row["fichier"]) if row["fichier"] else None
                if not fichier or not fichier.exists() or str(fichier) in pris:
                    laisses += 1
                    continue
                pris.add(str(fichier))
                original = self._retrouver_original(row["empreinte"], row["nom_recu"])
                pdf = deplacer_sans_ecraser(fichier, self.emp.a_verifier,
                                            f"a_verifier_remis_{remis + 1:04d}{fichier.suffix.lower()}")
                self.journal.mettre_en_attente(
                    empreinte=row["empreinte"], pdf=str(pdf), original=str(original) if original else None,
                    type=row["type"] if row["type"] in (cl.ORDONNANCE, cl.MUTUELLE) else None,
                    raisons=["à relire"], auto_possible=0, version="")
                self.journal.mettre_a_jour(row["empreinte"], statut="attente", fichier=str(pdf))
                remis += 1
        log.info("Remis en validation : %d (laissés : %d)", remis, laisses)
        return remis, laisses

    def _retrouver_original(self, emp_fichier: str, nom_recu: str | None) -> Path | None:
        """Copie archivée de la photo d'origine (même contenu, même nom au suffixe _2 près)."""
        if not nom_recu or not self.emp.originaux.exists():
            return None
        base = Path(nom_recu).stem
        for p in self.emp.originaux.rglob(f"{base}*"):
            try:
                if p.is_file() and empreinte(p) == emp_fichier:
                    return p
            except OSError:
                continue
        return None

    # ---------------------------------------------------------------- nouvelles propositions

    def reproposer(self, arret: threading.Event | None = None, relire: bool = True,
                   seulement: Repertoire | None = None, afficher=None) -> int:
        """Refait la proposition des documents en attente avec les règles actuelles et
        les patients déjà validés.

        relire : un document mis en attente par une version précédente (texte non
        gardé) est relu depuis sa photo d'origine — plusieurs secondes par document.
        seulement : ne refaire que les documents où figure l'un de ces patients.
        Renvoie le nombre de propositions refaites."""
        with self.verrou:
            docs = self.journal.en_attente()
            rep = Repertoire.depuis_journal(self.journal)
        faits = 0
        for k, d in enumerate(docs, 1):
            if arret is not None and arret.is_set():
                break
            if relire:
                self.progression = (k, len(docs))
                if afficher:
                    afficher(k, len(docs))
            original = Path(d["original"]) if d.get("original") else None
            if d.get("lignes"):
                lignes = json.loads(d["lignes"])
            elif relire and original and original.exists() and d.get("version") != __version__:
                try:
                    lignes = [l.texte for l in self.moteur.lire(original)[0]]
                except Exception as e:
                    log.warning("Relecture impossible (attente n°%d) : %s", d["id"], e)
                    continue
            else:
                continue
            if seulement is not None and not seulement.chercher(lignes):
                continue
            r = decider(Resultat(chemin=original or Path(d["pdf"]), lignes=lignes), rep,
                        date_reception(original) if original else None)
            champs = dict(lignes=json.dumps(lignes, ensure_ascii=False), version=__version__)
            if r.type != cl.AUTRE:
                raisons = [x for x in d["raisons"] if x.startswith("doublon")] + r.raisons
                champs.update(type=r.type, nom=r.nom, prenom=r.prenom, civilite=r.civilite,
                              date=r.date.isoformat() if r.date else None, annee=r.annee,
                              raisons=raisons,
                              auto_possible=int(r.statut == CLASSE and not d.get("doublon_de")),
                              squelette=json.dumps(squelette(lignes), ensure_ascii=False))
            with self.verrou:
                if self.journal.attente_existe(d["id"]):        # pas validé entre-temps
                    self.journal.modifier_attente(d["id"], **champs)
                    if r.type != cl.AUTRE:
                        self.journal.mettre_a_jour(d["empreinte"], nom_propose=r.nom_propose)
                    faits += 1
        if relire:
            self.progression = (0, 0)
        if faits:
            log.info("Propositions refaites : %d document(s) en attente", faits)
        return faits

    def rejeter(self, id_: int, statut: str = "rejete") -> None:
        """« Pas un document » (statut rejete) ou « Doublon » (statut doublon) :
        le PDF provisoire et la copie de l'original sont supprimés."""
        with self.verrou:
            doc = next(d for d in self.journal.en_attente() if d["id"] == id_)
            for f in (doc["pdf"], doc["original"]):
                if f:
                    Path(f).unlink(missing_ok=True)
            self.journal.mettre_a_jour(doc["empreinte"], statut=statut, fichier=None)
            self._noter_correction(doc, statut, {"exact": False, "erreurs": []})
            self.journal.retirer_attente(id_)
            log.info("Attente n°%d retirée (%s)", id_, statut)

    def _noter_correction(self, doc: dict, type_final: str, comparaison: dict) -> None:
        """Suivi anonyme (voir suivi.py). Le squelette n'est gardé que si la lecture était fausse."""
        try:
            mal_lu = type_final != "doublon" and not comparaison["exact"]
            self.journal.ajouter_correction(
                version=doc.get("version") or __version__,
                type_propose=doc.get("type"), type_final=type_final,
                auto_possible=int(bool(doc.get("auto_possible"))),
                exact=int(comparaison["exact"]), erreurs=comparaison["erreurs"],
                motifs=[motif_anonyme(m) for m in doc.get("raisons") or []],
                doublon_signale=int(bool(doc.get("doublon_de"))),
                squelette=doc.get("squelette") if mal_lu else None)
        except Exception:      # le suivi ne doit jamais bloquer le classement
            log.exception("Suivi des corrections impossible")
