"""Fenêtre de validation : un document à la fois, nom proposé pré-rempli.

Entrée = valider · Échap = plus tard.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tkinter as tk
import webbrowser
from datetime import date
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from . import classification as cl
from .traitement import Traitement

APERCU = (520, 680)
CIVILITES = {"": None, "Madame": "MME", "Monsieur": "M"}


def lire_date(texte: str) -> date | None:
    try:
        return _lire_date(texte)
    except ValueError:
        raise ValueError("Date attendue au format JJ/MM/AAAA, par exemple 27/11/2026.") from None


def _lire_date(texte: str) -> date | None:
    texte = texte.strip()
    m = re.fullmatch(r"(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{2}|\d{4})", texte)
    if m:
        j, mo, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a += 2000 if a < 100 else 0
        return date(a, mo, j)
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", texte)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    raise ValueError("Date attendue au format JJ/MM/AAAA.")


def ouvrir_fichier(chemin: Path) -> None:
    if os.name == "nt":
        os.startfile(chemin)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(chemin)])
    else:
        webbrowser.open(chemin.as_uri())


class Visionneuse(tk.Toplevel):
    """Document en grand, dans l'application (pas d'application Windows qui s'ouvrirait
    derrière la fenêtre de validation). Molette : zoom · glisser : déplacer ·
    R : pivoter · Échap : fermer."""

    def __init__(self, maitre: tk.Misc, chemin: Path):
        from .ocr import charger_pages

        super().__init__(maitre)
        self.title("Document en grand — molette : zoom, glisser : déplacer, Échap : fermer")
        self.pages = charger_pages(chemin)
        self.page, self.zoom, self.rotation = 0, None, 0
        self._photo = None
        largeur, hauteur = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{int(largeur * 0.9)}x{int(hauteur * 0.9)}+{int(largeur * 0.05)}+{int(hauteur * 0.03)}")
        try:
            self.state("zoomed")            # Windows : plein écran avec barre de titre
        except tk.TclError:
            pass

        barre = ttk.Frame(self, padding=6)
        barre.pack(fill="x")
        for texte, action in (("Zoom +", lambda: self.zoomer(1.25)), ("Zoom −", lambda: self.zoomer(0.8)),
                              ("Ajuster à l'écran", self.ajuster), ("Pivoter ↻", self.pivoter)):
            ttk.Button(barre, text=texte, command=action).pack(side="left", padx=(0, 8))
        if len(self.pages) > 1:
            ttk.Button(barre, text="◀ Page", command=lambda: self.changer_page(-1)).pack(side="left", padx=(16, 4))
            self.l_page = ttk.Label(barre)
            self.l_page.pack(side="left")
            ttk.Button(barre, text="Page ▶", command=lambda: self.changer_page(1)).pack(side="left", padx=4)
        ttk.Button(barre, text="Fermer (Échap)", command=self.destroy).pack(side="right")

        self.canevas = tk.Canvas(self, background="#3a3a3a", highlightthickness=0)
        self.canevas.pack(fill="both", expand=True)
        self.canevas.bind("<ButtonPress-1>", lambda e: self.canevas.scan_mark(e.x, e.y))
        self.canevas.bind("<B1-Motion>", lambda e: self.canevas.scan_dragto(e.x, e.y, gain=1))
        self.canevas.bind("<MouseWheel>", lambda e: self.zoomer(1.2 if e.delta > 0 else 1 / 1.2))
        self.canevas.bind("<Button-4>", lambda e: self.zoomer(1.2))      # Linux
        self.canevas.bind("<Button-5>", lambda e: self.zoomer(1 / 1.2))
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<r>", lambda e: self.pivoter())
        self.transient(maitre)
        self.lift()
        self.focus_force()
        self.after(50, self.ajuster)

    def image(self) -> Image.Image:
        img = self.pages[self.page]
        return img.rotate(-self.rotation, expand=True) if self.rotation else img

    def ajuster(self) -> None:
        self.update_idletasks()
        img = self.image()
        l, h = max(self.canevas.winfo_width(), 200), max(self.canevas.winfo_height(), 200)
        self.zoom = min(l / img.width, h / img.height)
        self.dessiner()

    def zoomer(self, facteur: float) -> None:
        img = self.image()
        # au plus 6000 pixels de large : au-delà, l'affichage devient lent
        self.zoom = max(0.05, min((self.zoom or 1) * facteur, 6000 / img.width, 6000 / img.height))
        self.dessiner()

    def pivoter(self) -> None:
        self.rotation = (self.rotation + 90) % 360
        self.ajuster()

    def changer_page(self, sens: int) -> None:
        self.page = (self.page + sens) % len(self.pages)
        self.ajuster()

    def dessiner(self) -> None:
        img = self.image()
        taille = (max(1, int(img.width * self.zoom)), max(1, int(img.height * self.zoom)))
        self._photo = ImageTk.PhotoImage(img.resize(taille, Image.BILINEAR))
        self.canevas.delete("all")
        l, h = self.canevas.winfo_width(), self.canevas.winfo_height()
        self.canevas.create_image(max(l // 2, taille[0] // 2), max(h // 2, taille[1] // 2), image=self._photo)
        self.canevas.configure(scrollregion=(0, 0, max(l, taille[0]), max(h, taille[1])))
        if len(self.pages) > 1:
            self.l_page.configure(text=f"{self.page + 1} / {len(self.pages)}")


def image_apercu(doc: dict) -> Image.Image | None:
    """Aperçu depuis l'original (meilleure qualité), sinon depuis le PDF."""
    from .ocr import charger_pages

    for f in (doc.get("original"), doc.get("pdf")):
        if f and Path(f).exists():
            try:
                img = charger_pages(Path(f))[0]
                img.thumbnail(APERCU)
                return img
            except Exception:
                continue
    return None


class FenetreValidation(tk.Toplevel):
    def __init__(self, maitre: tk.Misc, traitement: Traitement, a_la_fermeture=None):
        super().__init__(maitre)
        self.traitement = traitement
        self.a_la_fermeture = a_la_fermeture
        self.title("Documents à vérifier")
        self.minsize(980, 720)
        self.protocol("WM_DELETE_WINDOW", self.fermer)
        self.docs: list[dict] = []
        self.position = 0
        self._photo = None

        self.v_type = tk.StringVar()
        self.v_nom = tk.StringVar()
        self.v_prenom = tk.StringVar()
        self.v_civ = tk.StringVar()
        self.v_date = tk.StringVar()
        self.v_annee = tk.StringVar()
        self.v_apercu_nom = tk.StringVar()
        for v in (self.v_type, self.v_nom, self.v_prenom, self.v_civ, self.v_date, self.v_annee):
            v.trace_add("write", lambda *_: self.maj_nom())

        self._construire()
        self.bind("<Return>", lambda e: self.valider())
        self.bind("<Escape>", lambda e: self.suivant())
        self.recharger()
        self.lift()
        self.attributes("-topmost", True)
        self.after(500, lambda: self.attributes("-topmost", False))
        self.focus_force()

    # ------------------------------------------------------------ interface

    def _construire(self) -> None:
        style = ttk.Style(self)
        style.configure("Titre.TLabel", font=("Segoe UI", 14, "bold"))
        style.configure("Nom.TLabel", font=("Consolas", 13), foreground="#1f7a4d")
        style.configure("Erreur.TLabel", foreground="#b42318")
        style.configure("Raison.TLabel", foreground="#a35a00")
        style.configure("Valider.TButton", font=("Segoe UI", 11, "bold"))

        cadre = ttk.Frame(self, padding=14)
        cadre.pack(fill="both", expand=True)
        cadre.columnconfigure(1, weight=1)
        cadre.rowconfigure(0, weight=1)

        gauche = ttk.Frame(cadre)
        gauche.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        self.l_image = ttk.Label(gauche, anchor="center", relief="solid", borderwidth=1)
        self.l_image.pack(fill="both", expand=True)
        self.l_image.configure(cursor="hand2")
        self.l_image.bind("<Button-1>", lambda e: self.ouvrir_grand())      # clic sur l'aperçu
        ttk.Button(gauche, text="Ouvrir en grand (ou clic sur l'image)", command=self.ouvrir_grand).pack(pady=(8, 0))

        d = ttk.Frame(cadre)
        d.grid(row=0, column=1, sticky="nsew")
        d.columnconfigure(0, minsize=190)
        d.columnconfigure(1, weight=1)
        self.l_compteur = ttk.Label(d, style="Titre.TLabel")
        self.l_compteur.grid(row=0, column=0, columnspan=2, sticky="w")
        self.b_surs = ttk.Button(d, command=self.ranger_surs)
        self.l_raisons = ttk.Label(d, style="Raison.TLabel", wraplength=400, justify="left")
        self.l_raisons.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 10))

        self.f_doublon = ttk.Frame(d)
        self.l_doublon = ttk.Label(self.f_doublon, wraplength=400, justify="left")
        self.l_doublon.pack(anchor="w")
        ttk.Button(self.f_doublon, text="C'est un doublon : le supprimer",
                   command=lambda: self.rejeter("doublon")).pack(anchor="w", pady=4)

        ttk.Label(d, text="Type").grid(row=3, column=0, sticky="w", pady=4)
        f_type = ttk.Frame(d)
        f_type.grid(row=3, column=1, sticky="w")
        ttk.Radiobutton(f_type, text="Ordonnance", value=cl.ORDONNANCE, variable=self.v_type,
                        command=self.maj_champs).pack(side="left", padx=(0, 16))
        ttk.Radiobutton(f_type, text="Mutuelle", value=cl.MUTUELLE, variable=self.v_type,
                        command=self.maj_champs).pack(side="left")

        def champ(ligne, texte, var, largeur=32, bouton=None):
            ttk.Label(d, text=texte).grid(row=ligne, column=0, sticky="w", pady=4)
            f = ttk.Frame(d)
            f.grid(row=ligne, column=1, sticky="w")
            e = ttk.Entry(f, textvariable=var, width=largeur, font=("Segoe UI", 11))
            e.pack(side="left")
            if bouton:
                ttk.Button(f, text=bouton[0], command=bouton[1]).pack(side="left", padx=(10, 0))
            return e

        self.e_nom = champ(4, "Nom", self.v_nom,
                           bouton=("Illisible / sans nom : classer", self.illisible))
        champ(5, "Prénom", self.v_prenom)
        ttk.Label(d, text="Sans prénom").grid(row=6, column=0, sticky="w", pady=4)
        ttk.Combobox(d, textvariable=self.v_civ, values=list(CIVILITES), state="readonly",
                     width=12).grid(row=6, column=1, sticky="w")
        self.l_date = ttk.Label(d, text="Date de l'ordonnance")
        self.e_date = ttk.Entry(d, textvariable=self.v_date, width=14, font=("Segoe UI", 11))
        self.l_annee = ttk.Label(d, text="Année de validité")
        self.e_annee = ttk.Entry(d, textvariable=self.v_annee, width=8, font=("Segoe UI", 11))

        ttk.Label(d, text="Nom du fichier").grid(row=8, column=0, sticky="w", pady=(18, 4))
        self.l_nom_fichier = ttk.Label(d, textvariable=self.v_apercu_nom, style="Nom.TLabel")
        self.l_nom_fichier.grid(row=8, column=1, sticky="w", pady=(18, 4))

        boutons = ttk.Frame(d)
        boutons.grid(row=9, column=0, columnspan=2, sticky="w", pady=(18, 0))
        ttk.Button(boutons, text="Valider et classer  ⏎", style="Valider.TButton",
                   command=self.valider).pack(side="left", padx=(0, 10), ipadx=8, ipady=4)
        ttk.Button(boutons, text="Plus tard", command=self.suivant).pack(side="left", padx=(0, 10))
        ttk.Button(boutons, text="Ni ordonnance ni mutuelle : supprimer",
                   command=lambda: self.rejeter("rejete")).pack(side="left")

    def illisible(self) -> None:
        """Document illisible ou sans nom de patient : fichier « NON_LISIBLE_… », classé
        aussitôt. S'il manque la date (ou l'année), un message le dit et rien n'est classé."""
        self.v_nom.set("NON")
        self.v_prenom.set("LISIBLE")
        self.v_civ.set("")
        self.valider()

    # ------------------------------------------------------------ données

    def recharger(self) -> None:
        self.docs = self.traitement.documents_en_attente()
        if not self.docs:
            messagebox.showinfo("Documents à vérifier", "Tous les documents sont classés.", parent=self)
            self.fermer()
            return
        self.position %= len(self.docs)
        self.afficher()

    def doc(self) -> dict:
        return self.docs[self.position]

    def afficher(self) -> None:
        from .suivi import avis_rangement
        surs = self.traitement.documents_surs()
        if surs and avis_rangement(self.traitement.journal.corrections())[0]:
            self.b_surs.configure(text=f"Ranger d'un coup les {len(surs)} document(s) sûr(s)")
            self.b_surs.grid(row=0, column=1, sticky="e")
        else:
            self.b_surs.grid_forget()
        d = self.doc()
        self.l_compteur.configure(text=f"Document {self.position + 1} sur {len(self.docs)}")
        self.l_raisons.configure(text="\n".join(f"• {r}" for r in d["raisons"]))
        if d["doublon_de"]:
            self.l_doublon.configure(text=f"Ressemble à un document déjà reçu :\n{Path(d['doublon_de']).name}")
            self.f_doublon.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 10))
        else:
            self.f_doublon.grid_forget()

        self.v_type.set(d["type"] or "")
        self.v_nom.set(d["nom"] or "")
        self.v_prenom.set(d["prenom"] or "")
        civ = {v: k for k, v in CIVILITES.items()}.get(d["civilite"], "")
        self.v_civ.set(civ)
        self.v_date.set(date.fromisoformat(d["date"]).strftime("%d/%m/%Y") if d["date"] else "")
        self.v_annee.set(str(d["annee"]) if d["annee"] else "")
        self.maj_champs()

        img = image_apercu(d)
        if img:
            self._photo = ImageTk.PhotoImage(img)
            self.l_image.configure(image=self._photo, text="")
        else:
            self._photo = None
            self.l_image.configure(image="", text="Aperçu indisponible\n(utilisez « Ouvrir en grand »)")
        self.e_nom.focus_set()
        self.e_nom.icursor("end")

    def maj_champs(self) -> None:
        for w in (self.l_date, self.e_date, self.l_annee, self.e_annee):
            w.grid_forget()
        if self.v_type.get() == cl.ORDONNANCE:
            self.l_date.grid(row=7, column=0, sticky="w", pady=4)
            self.e_date.grid(row=7, column=1, sticky="w")
        elif self.v_type.get() == cl.MUTUELLE:
            self.l_annee.grid(row=7, column=0, sticky="w", pady=4)
            self.e_annee.grid(row=7, column=1, sticky="w")
        self.maj_nom()

    def lire_saisie(self) -> dict:
        type_ = self.v_type.get()
        d = lire_date(self.v_date.get()) if type_ == cl.ORDONNANCE and self.v_date.get().strip() else None
        annee = None
        if type_ == cl.MUTUELLE and self.v_annee.get().strip():
            if not re.fullmatch(r"20\d{2}", self.v_annee.get().strip()):
                raise ValueError("Année attendue sur 4 chiffres, par exemple 2027.")
            annee = int(self.v_annee.get().strip())
        return dict(type_=type_, nom=self.v_nom.get().strip(), prenom=self.v_prenom.get().strip() or None,
                    civilite=CIVILITES.get(self.v_civ.get()), date_=d, annee=annee)

    def maj_nom(self) -> None:
        try:
            s = self.lire_saisie()
            self.v_apercu_nom.set(Traitement.nom_fichier(**s))
            self.l_nom_fichier.configure(style="Nom.TLabel")
        except (ValueError, KeyError) as e:
            self.v_apercu_nom.set(str(e))
            self.l_nom_fichier.configure(style="Erreur.TLabel")

    # ------------------------------------------------------------ actions

    def valider(self) -> None:
        try:
            s = self.lire_saisie()
            self.traitement.valider(self.doc()["id"], **s)
        except ValueError as e:
            messagebox.showwarning("Information manquante", str(e), parent=self)
            return
        self.recharger()

    def rejeter(self, statut: str) -> None:
        question = ("Supprimer ce doublon ?" if statut == "doublon"
                    else "Ce n'est ni une ordonnance ni une mutuelle : supprimer ?")
        if messagebox.askyesno("Confirmer", question, parent=self):
            self.traitement.rejeter(self.doc()["id"], statut)
            self.recharger()

    def ranger_surs(self) -> None:
        n = len(self.traitement.documents_surs())
        question = (f"Ranger {n} document(s) sans les regarder ?\n\n"
                    "Ce sont ceux dont le patient a déjà été validé et dont le nom et la date "
                    "ont été lus avec certitude. La liste sera dans "
                    "Historique\\ranges_sans_verification.txt.")
        if messagebox.askyesno("Ranger les documents sûrs", question, parent=self):
            ranges = self.traitement.ranger_surs()
            messagebox.showinfo("Ranger les documents sûrs", f"{len(ranges)} document(s) rangé(s).", parent=self)
            self.recharger()

    def suivant(self) -> None:
        if len(self.docs) <= 1:
            self.fermer()
            return
        self.position = (self.position + 1) % len(self.docs)
        self.afficher()

    def ouvrir_grand(self) -> None:
        d = self.doc()
        for f in (d.get("original"), d.get("pdf")):
            if f and Path(f).exists():
                try:
                    Visionneuse(self, Path(f))
                    return
                except Exception:
                    continue
        messagebox.showwarning("Ouvrir en grand", "Le fichier de ce document est introuvable.", parent=self)

    def fermer(self) -> None:
        self.destroy()
        if self.a_la_fermeture:
            self.a_la_fermeture()


class FenetreBilan(tk.Toplevel):
    """Bilan anonyme des corrections, à copier et envoyer pour améliorer la lecture."""

    def __init__(self, maitre: tk.Misc, journal):
        from .suivi import bilan_texte, structures_texte

        super().__init__(maitre)
        self.title("Bilan de lecture (anonyme)")
        corrections = journal.corrections()
        self.bilan = bilan_texte(corrections)
        self.structures = structures_texte(corrections)

        texte = tk.Text(self, width=96, height=32, wrap="word", font=("Consolas", 10))
        texte.insert("1.0", self.bilan)
        texte.configure(state="disabled")
        texte.pack(fill="both", expand=True, padx=10, pady=(10, 4))
        ttk.Label(self, text="Ce bilan ne contient ni nom de patient ni date de soin : "
                             "il peut être envoyé par e-mail ou message.").pack(anchor="w", padx=10)
        boutons = ttk.Frame(self)
        boutons.pack(fill="x", padx=10, pady=10)
        self.v_info = tk.StringVar()
        ttk.Button(boutons, text="Copier le bilan",
                   command=lambda: self.copier(self.bilan, "Bilan copié.")).pack(side="left")
        ttk.Button(boutons, text="Copier la structure des documents mal lus",
                   command=lambda: self.copier(self.structures, "Structure copiée.")).pack(side="left", padx=8)
        ttk.Button(boutons, text="Fermer", command=self.destroy).pack(side="right")
        ttk.Label(boutons, textvariable=self.v_info).pack(side="left", padx=8)
        self.bind("<Escape>", lambda e: self.destroy())
        self.lift()
        self.focus_force()

    def copier(self, contenu: str, message: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(contenu)
        self.v_info.set(message + " Collez-le (Ctrl+V) dans un e-mail.")
