"""Application en arrière-plan : surveillance d'Entree, icône, notifications, fenêtre.

Lancement : pythonw -m gestion_patients   (sans fenêtre de console)

Une seule instance tourne à la fois : relancer le raccourci ouvre simplement la
fenêtre de validation de l'instance déjà active. La commande « quitter » envoyée
sur le même port local arrête proprement l'application (utilisée par installer.bat
et mettre_a_jour.bat).
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import queue
import socket
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path

from . import __version__
from .config import RACINE_DEFAUT, charger
from .journal import Journal
from .planning import PAS_SECONDES, Planificateur
from .traitement import Traitement

PORT_INSTANCE = 47613        # port local (127.0.0.1) pour détecter une instance déjà lancée
log = logging.getLogger("gestion_patients")


def configurer_journal_texte(dossier: Path) -> None:
    """Journal technique : noms des fichiers WhatsApp et événements, jamais de nom de patient."""
    gestion = logging.handlers.RotatingFileHandler(dossier / "application.log", maxBytes=1_000_000,
                                                   backupCount=3, encoding="utf-8")
    gestion.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(gestion)
    log.setLevel(logging.INFO)
    if sys.stderr is not None:   # pythonw n'a pas de console
        log.addHandler(logging.StreamHandler())


def instance_existante() -> bool:
    """Si l'application tourne déjà, lui demande d'ouvrir sa fenêtre et renvoie True."""
    try:
        with socket.create_connection(("127.0.0.1", PORT_INSTANCE), timeout=1) as s:
            s.sendall(b"ouvrir")
        return True
    except OSError:
        return False


class Application:
    def __init__(self, racine: Path):
        self.emp, self.reglages = charger(racine)
        configurer_journal_texte(self.emp.historique)
        self.journal = Journal(self.emp.base)
        self.traitement = Traitement(self.emp, self.reglages, self.journal)
        self.evenements: queue.Queue[str] = queue.Queue()
        self.arret = threading.Event()
        self.reveil = threading.Event()
        self.fenetre = None
        self.icone = None
        self.racine_tk = tk.Tk()
        self.racine_tk.withdraw()

    # -------------------------------------------------------------- fils de fond

    def ecouter_instance(self, serveur: socket.socket) -> None:
        while not self.arret.is_set():
            try:
                conn, _ = serveur.accept()
                with conn:
                    commande = conn.recv(16)
                    if commande in (b"ouvrir", b"quitter"):
                        self.evenements.put(commande.decode())
            except OSError:
                return

    def verifier(self, motif: str) -> None:
        """Une vérification du dossier Entree, puis libération du moteur de lecture."""
        signale = False

        def au_fil(statut: str) -> None:   # reprise longue : prévenir dès le premier document
            nonlocal signale
            if statut == "attente" and not signale:
                signale = True
                self.evenements.put("nouveaux")

        try:
            # documents mis en attente par une version précédente : nouvelle proposition
            self.traitement.reproposer(self.arret)
            if not self.reglages.validation_systematique:    # rangement automatique des sûrs
                self.traitement.ranger_surs()
            bilan = self.traitement.passe(self.arret, au_fil)
            log.info("Vérification (%s) : %s", motif, bilan)
            # Rappel à chaque vérification tant que des documents attendent.
            if self.journal.nombre_en_attente():
                self.evenements.put("nouveaux")
            if bilan.classes:
                self.evenements.put("classes")
        except Exception:
            log.exception("Erreur pendant la vérification")
        finally:
            self.traitement.liberer_moteur()

    def surveiller(self) -> None:
        r = self.reglages
        log.info("Démarrage, version %s", __version__)
        log.info("Dossier surveillé : %s · à l'ouverture : %s (après %d min) · chaque jour : %s · "
                 "fichiers reçus depuis le %s", self.emp.entree, "oui" if r.verifier_a_l_ouverture else "non",
                 r.delai_apres_ouverture_minutes, r.heure_verification or "non", r.traiter_depuis)
        plan = Planificateur(datetime.now(), delai_ouverture_min=r.delai_apres_ouverture_minutes,
                             heure_quotidienne=r.heure_verification, au_demarrage=r.verifier_a_l_ouverture)
        while not self.arret.is_set():
            demande = self.reveil.wait(PAS_SECONDES)
            if self.arret.is_set():
                break
            if demande:                               # « Vérifier maintenant »
                self.reveil.clear()
                self.verifier("à la demande")
            elif plan.doit_verifier(datetime.now()):
                self.verifier(plan.motif)

    # -------------------------------------------------------------- icône

    def creer_icone(self) -> None:
        try:
            import pystray
            from PIL import Image, ImageDraw
        except Exception as e:   # pas d'icône (ex. développement sous Linux sans écran)
            log.info("Icône indisponible : %s", e)
            return
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        dessin = ImageDraw.Draw(img)
        dessin.rounded_rectangle((8, 4, 56, 60), radius=6, fill=(37, 87, 214))
        dessin.rectangle((28, 14, 36, 46), fill="white")
        dessin.rectangle((16, 26, 48, 34), fill="white")

        def action(nom):
            return lambda icon, item: self.evenements.put(nom)

        menu = pystray.Menu(
            pystray.MenuItem(lambda item: f"Documents à vérifier ({self.journal.nombre_en_attente()})",
                             action("ouvrir"), default=True),
            pystray.MenuItem(lambda item: "Lecture en cours : {} / {} fichiers".format(*self.traitement.progression),
                             None, enabled=False, visible=lambda item: self.traitement.progression[1] > 1),
            pystray.MenuItem("Ouvrir le dossier des documents", action("dossier")),
            pystray.MenuItem("Vérifier les nouveaux fichiers maintenant", action("maintenant")),
            pystray.MenuItem("Bilan de lecture (anonyme)", action("bilan")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quitter", action("quitter")),
        )
        self.icone = pystray.Icon("gestion_patients", img, "Ordonnances et mutuelles", menu)
        self.icone.run_detached()

    def notifier(self, titre: str, message: str) -> None:
        """Notification Windows. JAMAIS de nom de patient ni d'information médicale."""
        if self.icone is not None:
            try:
                self.icone.notify(message, titre)
                return
            except Exception:
                pass
        log.info("%s : %s", titre, message)

    # -------------------------------------------------------------- boucle principale

    def traiter_evenements(self) -> None:
        try:
            while True:
                ev = self.evenements.get_nowait()
                if ev == "ouvrir":
                    self.ouvrir_fenetre()
                elif ev == "nouveaux":
                    n = self.journal.nombre_en_attente()
                    if n:
                        self.notifier("Document à vérifier",
                                      f"{n} document(s) en attente de validation. "
                                      "Cliquez sur l'icône pour les vérifier.")
                    if self.icone is None:   # sans icône, on ouvre directement la fenêtre
                        self.ouvrir_fenetre()
                elif ev == "classes":
                    if self.icone is not None:
                        self.icone.update_menu()
                elif ev == "dossier":
                    from .fenetre import ouvrir_fichier
                    ouvrir_fichier(self.emp.racine / "Documents")
                elif ev == "bilan":
                    from .fenetre import FenetreBilan
                    FenetreBilan(self.racine_tk, self.journal)
                elif ev == "maintenant":
                    self.reveil.set()
                elif ev == "quitter":
                    self.quitter()
                    return
        except queue.Empty:
            pass
        self.racine_tk.after(300, self.traiter_evenements)

    def ouvrir_fenetre(self) -> None:
        from .fenetre import FenetreValidation

        if self.fenetre is not None and self.fenetre.winfo_exists():
            self.fenetre.lift()
            self.fenetre.focus_force()
            return
        if self.journal.nombre_en_attente() == 0:
            self.notifier("Documents à vérifier", "Aucun document en attente.")
            return

        def fermee():
            self.fenetre = None
            if self.icone is not None:
                self.icone.update_menu()

        self.fenetre = FenetreValidation(self.racine_tk, self.traitement, fermee)

    def quitter(self) -> None:
        log.info("Arrêt demandé")
        self.arret.set()
        self.reveil.set()
        if self.icone is not None:
            self.icone.stop()
        self.racine_tk.quit()

    def lancer(self, serveur: socket.socket) -> None:
        threading.Thread(target=self.ecouter_instance, args=(serveur,), daemon=True).start()
        surveillance = threading.Thread(target=self.surveiller, daemon=True)
        surveillance.start()
        self.creer_icone()
        if self.journal.nombre_en_attente():
            self.evenements.put("nouveaux")
        self.racine_tk.after(300, self.traiter_evenements)
        self.racine_tk.mainloop()
        # Laisse finir le fichier en cours de lecture avant de fermer le journal.
        surveillance.join(timeout=120)
        self.journal.fermer()


def main() -> int:
    ap = argparse.ArgumentParser(description="Classement des ordonnances et mutuelles reçues par WhatsApp.")
    ap.add_argument("--racine", type=Path, default=RACINE_DEFAUT, help=f"dossier racine (défaut : {RACINE_DEFAUT})")
    ap.add_argument("--une-passe", action="store_true", help="traite Entree une fois, sans interface, puis s'arrête")
    ap.add_argument("--bilan", action="store_true", help="affiche le bilan anonyme des corrections")
    ap.add_argument("--structures", action="store_true",
                    help="affiche la structure anonyme des documents mal lus")
    ap.add_argument("--reevaluer", type=Path, metavar="FICHIER",
                    help="relit les documents déjà validés avec les règles actuelles ; bilan anonyme dans FICHIER")
    ap.add_argument("--traiter-depuis", metavar="AAAA-MM-JJ",
                    help="change la date à partir de laquelle les fichiers reçus sont traités, puis s'arrête")
    ap.add_argument("--classer-sans-validation", "--mettre-de-cote", action="store_true",
                    help="range, sans vérification et par année, TOUS les documents en attente")
    ap.add_argument("--remettre-en-validation", action="store_true",
                    help="remet dans la fenêtre les documents rangés sans validation, sauf les sûrs")
    ap.add_argument("--rangement-auto", choices=["oui", "non"],
                    help="oui : les documents sûrs sont rangés sans validation ; non : tout est validé")
    a = ap.parse_args()

    if a.remettre_en_validation:
        emp, reglages = charger(a.racine)
        configurer_journal_texte(emp.historique)
        journal = Journal(emp.base)
        try:
            t = Traitement(emp, reglages, journal)
            remis, laisses = t.remettre_en_validation()
            print(f"{remis} document(s) remis en validation"
                  + (f" ({laisses} déplacé(s) ou renommé(s) à la main : laissé(s) où ils sont)" if laisses else ""))
            print("Relecture des documents (plusieurs secondes chacun, ne pas fermer cette fenêtre)...")

            def afficher(k, total):
                if k % 10 == 0 or k == total:
                    print(f"  {k} / {total}", flush=True)
            t.reproposer(afficher=afficher)
            ranges = t.ranger_surs() if not reglages.validation_systematique else []
            print(f"Documents sûrs rangés automatiquement : {len(ranges)}")
            print(f"Documents à valider dans la fenêtre : {journal.nombre_en_attente()}")
        finally:
            journal.fermer()
        return 0

    if a.rangement_auto:
        import json
        emp, _ = charger(a.racine)
        donnees = json.loads(emp.fichier_reglages.read_text(encoding="utf-8"))
        donnees["validation_systematique"] = a.rangement_auto == "non"
        emp.fichier_reglages.write_text(json.dumps(donnees, indent=2, ensure_ascii=False), encoding="utf-8")
        print("Rangement automatique des documents sûrs : " + ("ACTIVÉ" if a.rangement_auto == "oui" else "désactivé"))
        return 0

    if a.classer_sans_validation:
        emp, reglages = charger(a.racine)
        configurer_journal_texte(emp.historique)
        journal = Journal(emp.base)
        try:
            t = Traitement(emp, reglages, journal)
            compte = t.classer_sans_validation()
            t.ranger_par_annee()
        finally:
            journal.fermer()
        print(f"  Ordonnances : {compte['ordonnances']}")
        print(f"  Mutuelles   : {compte['mutuelles']}")
        print(f"  dont à renommer (nom ou date non lus) : {compte['a_renommer']}")
        print(f"  Type inconnu (Documents\\Historique non trié) : {compte['non_tries']}")
        return 0

    if a.traiter_depuis:
        import json
        from datetime import date as _date
        _date.fromisoformat(a.traiter_depuis)            # refuse une date mal écrite
        emp, _ = charger(a.racine)
        donnees = json.loads(emp.fichier_reglages.read_text(encoding="utf-8"))
        donnees["traiter_depuis"] = a.traiter_depuis
        emp.fichier_reglages.write_text(json.dumps(donnees, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Fichiers traités à partir du {a.traiter_depuis}")
        return 0

    if a.reevaluer:
        from .reevaluation import reevaluer
        emp, _ = charger(a.racine)
        journal = Journal(emp.base)
        try:
            bilan, structures = reevaluer(emp, journal)
        finally:
            journal.fermer()
        a.reevaluer.write_text(bilan + "\n\n\n" + structures + "\n", encoding="utf-8")
        print(f"Bilan anonyme écrit dans {a.reevaluer}")
        return 0

    if a.bilan or a.structures:
        from .suivi import bilan_texte, structures_texte
        emp, _ = charger(a.racine)
        journal = Journal(emp.base)
        corrections = journal.corrections()
        journal.fermer()
        print(bilan_texte(corrections) if a.bilan else structures_texte(corrections))
        return 0

    if a.une_passe:
        emp, reglages = charger(a.racine)
        configurer_journal_texte(emp.historique)
        journal = Journal(emp.base)
        bilan = Traitement(emp, reglages, journal).passe()
        print(bilan)
        journal.fermer()
        return 0

    if instance_existante():
        return 0
    serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        serveur.bind(("127.0.0.1", PORT_INSTANCE))
    except OSError:
        return 0   # une autre instance vient de démarrer
    serveur.listen(2)
    try:
        Application(a.racine).lancer(serveur)
    finally:
        serveur.close()
    # Journal fermé : on sort sans attendre un éventuel fil de l'icône resté bloqué,
    # pour que la mise à jour puisse remplacer les fichiers.
    logging.shutdown()
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
