"""Application en arrière-plan : surveillance d'Entree, icône, notifications, fenêtre.

Lancement : pythonw -m gestion_patients   (sans fenêtre de console)

Une seule instance tourne à la fois : relancer le raccourci ouvre simplement la
fenêtre de validation de l'instance déjà active.
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import queue
import socket
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path

from .config import RACINE_DEFAUT, charger, prochaine_echeance
from .journal import Journal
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
                    if conn.recv(16) == b"ouvrir":
                        self.evenements.put("ouvrir")
            except OSError:
                return

    def verifier(self) -> None:
        """Une vérification du dossier Entree, puis libération du moteur de lecture."""
        try:
            bilan = self.traitement.passe()
            log.info("Vérification terminée : %s", bilan)
            if bilan.nouveaux_en_attente or bilan.erreurs:
                self.evenements.put("nouveaux")
            if bilan.classes:
                self.evenements.put("classes")
        except Exception:
            log.exception("Erreur pendant la vérification")
        finally:
            self.traitement.liberer_moteur()

    def surveiller(self) -> None:
        """Une vérification à l'ouverture de session, puis une par jour à l'heure choisie.

        On consulte l'horloge chaque minute (et non une longue attente) : si le PC était
        en veille à l'heure prévue, la vérification se fait dès le réveil.
        """
        log.info("Dossier surveillé : %s · vérification quotidienne à %s · fichiers reçus depuis le %s",
                 self.emp.entree, self.reglages.heure_verification, self.reglages.traiter_depuis)
        if self.reglages.verifier_au_demarrage:
            self.verifier()
        echeance = prochaine_echeance(self.reglages.heure_verification, datetime.now())
        while not self.arret.is_set():
            demande = self.reveil.wait(60)
            if self.arret.is_set():
                break
            if demande:                               # « Vérifier maintenant »
                self.reveil.clear()
                self.verifier()
            elif datetime.now() >= echeance:
                self.verifier()
                echeance = prochaine_echeance(self.reglages.heure_verification, datetime.now())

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
            pystray.MenuItem("Ouvrir le dossier des documents", action("dossier")),
            pystray.MenuItem("Vérifier les nouveaux fichiers maintenant", action("maintenant")),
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
        threading.Thread(target=self.surveiller, daemon=True).start()
        self.creer_icone()
        if self.journal.nombre_en_attente():
            self.evenements.put("nouveaux")
        self.racine_tk.after(300, self.traiter_evenements)
        self.racine_tk.mainloop()
        self.journal.fermer()


def main() -> int:
    ap = argparse.ArgumentParser(description="Classement des ordonnances et mutuelles reçues par WhatsApp.")
    ap.add_argument("--racine", type=Path, default=RACINE_DEFAUT, help=f"dossier racine (défaut : {RACINE_DEFAUT})")
    ap.add_argument("--une-passe", action="store_true", help="traite Entree une fois, sans interface, puis s'arrête")
    a = ap.parse_args()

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
    return 0


if __name__ == "__main__":
    sys.exit(main())
