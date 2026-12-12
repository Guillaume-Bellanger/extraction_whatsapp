"""Tests du traitement de bout en bout, avec un faux moteur OCR (texte fictif)."""

import os
import time
from datetime import date
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from gestion_patients.config import charger
from gestion_patients.journal import Journal
from gestion_patients.ocr import Ligne
from gestion_patients.traitement import Traitement

ORDO = ["Docteur Jean EXEMPLE", "RPPS 10101010101", "Thiais, le 27/11/2026",
        "Monsieur Pierre DUBOIS", "Faire pansement tous les 2 jours à domicile"]
ORDO_2 = ["Docteur Jean EXEMPLE", "RPPS 10101010101", "Thiais, le 27/11/2026",
          "Monsieur Pierre DUBOIS", "Injection insuline matin et soir", "Glycémie capillaire"]
MUTUELLE = ["ATTESTATION DE TIERS PAYANT", "Période de validité :", "Du 01/01/2027 au 31/12/2027",
            "N° adhérent : 1", "Bénéficiaire(s) Nom - Prénom", "DUBOIS PIERRE 01/02/1950"]
PRIVEE = ["Joyeux anniversaire !"]


class FauxMoteur:
    """Renvoie le texte associé au fichier (par le premier mot du nom de fichier)."""

    def __init__(self):
        self.textes: dict[str, list[str]] = {}

    def lire(self, chemin: Path):
        lignes = self.textes[chemin.name]
        return [Ligne(t, 0, i * 10, 10) for i, t in enumerate(lignes)], "ocr"


def image(chemin: Path, graine: int, taille=(600, 800)) -> None:
    img = Image.new("RGB", (600, 800), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((40 + graine * 37 % 300, 60, 300 + graine * 11 % 200, 200 + graine * 53 % 400), fill="black")
    d.ellipse((graine * 29 % 400, 500, graine * 29 % 400 + 150, 700), fill="gray")
    if taille != (600, 800):          # même image, redimensionnée et recompressée
        img = img.resize(taille)
    img.save(chemin, quality=90 if taille == (600, 800) else 55)


@pytest.fixture
def env(tmp_path):
    emp, reglages = charger(tmp_path / "GP")
    reglages.traiter_depuis = "2026-11-01"
    journal = Journal(emp.base)
    moteur = FauxMoteur()
    t = Traitement(emp, reglages, journal, moteur)
    dossier = emp.entree / "WhatsApp Images"
    dossier.mkdir(parents=True)

    def recevoir(nom: str, lignes: list[str], graine: int, taille=(600, 800)) -> Path:
        p = dossier / nom
        image(p, graine, taille)
        ancien = time.time() - 60
        os.utime(p, (ancien, ancien))      # fichier « stable »
        moteur.textes[nom] = lignes
        return p

    yield emp, reglages, journal, t, recevoir
    journal.fermer()


def fichiers(dossier: Path) -> list[str]:
    return sorted(p.name for p in dossier.rglob("*") if p.is_file())


def test_ordonnance_mise_en_attente_puis_validee(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    bilan = t.passe()
    assert bilan.nouveaux_en_attente == 1
    assert fichiers(emp.entree) == []                       # Entree nettoyé
    assert fichiers(emp.originaux) == ["IMG-20261127-WA0001.jpg"]  # original archivé
    (doc,) = journal.en_attente()
    assert (doc["type"], doc["nom"], doc["prenom"], doc["date"]) == ("ordonnance", "DUBOIS", "Pierre", "2026-11-27")
    assert Path(doc["pdf"]).exists() and Path(doc["pdf"]).suffix == ".pdf"

    final = t.valider(doc["id"], "ordonnance", "DUBOIS", "Pierre", None, date(2026, 11, 27))
    assert final == emp.ordonnances / "DUBOIS_PIERRE_2026-11-27.pdf"
    assert final.read_bytes().startswith(b"%PDF")
    assert journal.en_attente() == [] and fichiers(emp.a_verifier) == []
    assert "dubois pierre" in journal.patients()


def test_photo_privee_ignoree_sans_rien_garder(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0002.jpg", PRIVEE, 2)
    assert t.passe().ignores == 1
    assert fichiers(emp.entree) == [] and fichiers(emp.originaux) == [] and journal.en_attente() == []


def test_historique_non_traite(env):
    emp, _, _, t, recevoir = env
    recevoir("IMG-20250101-WA0001.jpg", ORDO, 3)
    assert t.passe().nouveaux_en_attente == 0
    assert fichiers(emp.entree) == ["IMG-20250101-WA0001.jpg"]     # laissé tel quel


def test_meme_fichier_recu_deux_fois(env):
    emp, _, journal, t, recevoir = env
    p = recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    contenu = p.read_bytes()
    t.passe()
    copie = emp.entree / "WhatsApp Images" / "IMG-20261128-WA0009.jpg"
    copie.write_bytes(contenu)
    os.utime(copie, (time.time() - 60,) * 2)
    t.passe()
    assert len(journal.en_attente()) == 1 and fichiers(emp.entree) == []


def test_image_recompressee_ignoree(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    recevoir("IMG-20261128-WA0003.jpg", ORDO, 1, taille=(450, 600))  # même image, plus petite
    assert t.passe().doublons == 1
    assert len(journal.en_attente()) == 1


def test_autre_photo_du_meme_document_signalee(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    recevoir("IMG-20261128-WA0004.jpg", ORDO, 7)        # image différente, même texte
    t.passe()
    docs = journal.en_attente()
    assert len(docs) == 2
    assert docs[1]["doublon_de"] and "doublon probable" in docs[1]["raisons"][0]


def test_deux_ordonnances_meme_jour_jamais_ecrasees(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    recevoir("IMG-20261127-WA0002.jpg", ORDO_2, 9)
    t.passe()
    for doc in journal.en_attente():
        t.valider(doc["id"], "ordonnance", "DUBOIS", "Pierre", None, date(2026, 11, 27))
    assert fichiers(emp.ordonnances) == ["DUBOIS_PIERRE_2026-11-27.pdf", "DUBOIS_PIERRE_2026-11-27_2.pdf"]


def test_rejet_supprime_les_copies(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    t.rejeter(doc["id"])
    assert fichiers(emp.a_verifier) == [] and fichiers(emp.originaux) == []
    assert journal.connu(doc["empreinte"])["statut"] == "rejete"


def test_classement_direct_hors_validation_systematique(env):
    emp, reglages, journal, t, recevoir = env
    reglages.validation_systematique = False
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    recevoir("IMG-20261128-WA0002.jpg", MUTUELLE, 4)
    bilan = t.passe()
    assert bilan.classes == 2
    assert fichiers(emp.ordonnances) == ["DUBOIS_PIERRE_2026-11-27.pdf"]
    assert fichiers(emp.mutuelles) == ["DUBOIS_PIERRE_2027.pdf"]


def test_validation_refusee_si_incomplete(env):
    _, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    with pytest.raises(ValueError):
        t.valider(doc["id"], "ordonnance", "DUBOIS", "", None, None)
    assert len(journal.en_attente()) == 1


def test_prochaine_echeance():
    from datetime import datetime

    from gestion_patients.planning import prochaine_echeance

    assert prochaine_echeance("19:00", datetime(2026, 12, 12, 8, 30)) == datetime(2026, 12, 12, 19, 0)
    assert prochaine_echeance("19:00", datetime(2026, 12, 12, 19, 0)) == datetime(2026, 12, 13, 19, 0)
    assert prochaine_echeance("07:45", datetime(2026, 12, 31, 22, 0)) == datetime(2027, 1, 1, 7, 45)


def test_pdf_supprime_a_la_main_ne_bloque_pas(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    Path(doc["pdf"]).unlink()
    assert t.documents_en_attente() == [] and journal.en_attente() == []


# ---------------------------------------------------------------- planning

from datetime import datetime, timedelta

from gestion_patients.planning import PAS_SECONDES, Planificateur


def simuler(plan, debut, fin, pas=PAS_SECONDES, sommeil=None):
    """Fait « tourner » le planificateur ; sommeil = (début, fin) pendant lequel le PC dort."""
    t, verifs = debut, []
    while t <= fin:
        if sommeil and sommeil[0] <= t < sommeil[1]:
            t = sommeil[1]
            continue
        if plan.doit_verifier(t):
            verifs.append((t.strftime("%d %H:%M"), plan.motif))
        t += timedelta(seconds=pas)
    return verifs


def test_verification_apres_demarrage():
    debut = datetime(2026, 12, 12, 8, 0)
    plan = Planificateur(debut, delai_ouverture_min=3, heure_quotidienne="")
    assert simuler(plan, debut, debut + timedelta(hours=5)) == [("12 08:03", "ouverture")]


def test_verification_apres_veille_et_quotidienne():
    debut = datetime(2026, 12, 12, 8, 0)
    plan = Planificateur(debut, delai_ouverture_min=3, heure_quotidienne="19:00")
    # le PC dort de 12:00 à 14:00, puis reste allumé jusqu'au lendemain 09:00
    v = simuler(plan, debut, datetime(2026, 12, 13, 9, 0),
                sommeil=(datetime(2026, 12, 12, 12, 0), datetime(2026, 12, 12, 14, 0)))
    assert v == [("12 08:03", "ouverture"), ("12 14:03", "reprise"), ("12 19:00", "quotidienne")]


def test_veille_pendant_l_heure_quotidienne_une_seule_verification():
    debut = datetime(2026, 12, 12, 8, 0)
    plan = Planificateur(debut, delai_ouverture_min=3, heure_quotidienne="19:00")
    # en veille de 18:00 à 22:00 : 19:00 est « rattrapé » par la vérification de reprise
    v = simuler(plan, debut, datetime(2026, 12, 12, 23, 0),
                sommeil=(datetime(2026, 12, 12, 18, 0), datetime(2026, 12, 12, 22, 0)))
    assert v == [("12 08:03", "ouverture"), ("12 22:03", "reprise")]


def test_ouverture_juste_avant_l_heure_quotidienne_pas_de_doublon():
    debut = datetime(2026, 12, 12, 18, 50)
    plan = Planificateur(debut, delai_ouverture_min=3, heure_quotidienne="19:00")
    v = simuler(plan, debut, datetime(2026, 12, 12, 23, 0))
    assert v == [("12 18:53", "ouverture")]
