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
    assert final == emp.ordonnances / "2026" / "DUBOIS_PIERRE_2026-11-27.pdf"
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
    liste = (emp.historique / "ranges_sans_verification.txt").read_text(encoding="utf-8")
    assert "DUBOIS_PIERRE_2026-11-27.pdf" in liste and "2026" in liste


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


# ------------------------------------------------------------------ suivi des corrections

import sqlite3
import threading

from gestion_patients import __version__
from gestion_patients.suivi import MIN_AUTOMATIQUES, MIN_DOCUMENTS, avis_bascule, bilan_texte, \
    comparer, statistiques, structures_texte


def contenu_brut(journal) -> str:
    return " ".join(str(v) for r in journal.db.execute("SELECT * FROM corrections") for v in tuple(r))


def test_correction_exacte_ne_garde_rien_de_lisible(env):
    _, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    t.valider(doc["id"], "ordonnance", "Dubois", "pierre", None, date(2026, 11, 27))
    (c,) = journal.corrections()
    assert c["exact"] and c["auto_possible"] and c["erreurs"] == [] and c["squelette"] is None
    assert c["version"] == __version__
    assert "DUBOIS" not in contenu_brut(journal).upper()


def test_correction_du_nom_notee_avec_squelette_anonyme(env):
    _, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    t.valider(doc["id"], "ordonnance", "DUBOIS-LEROY", "Pierre", None, date(2026, 11, 26))
    (c,) = journal.corrections()
    assert not c["exact"] and c["erreurs"] == ["nom_faux", "date_fausse"]
    brut = contenu_brut(journal).upper()
    assert "DUBOIS" not in brut and "PIERRE" not in brut and "27/11" not in brut
    assert "Monsieur Xxx XXX" in structures_texte(journal.corrections())


def test_rejet_et_doublon_suivis(env):
    _, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    recevoir("IMG-20261128-WA0004.jpg", ORDO, 7)        # autre photo du même document
    t.passe()
    premier, second = journal.en_attente()
    t.rejeter(premier["id"])
    t.rejeter(second["id"], "doublon")
    rejet, doublon = journal.corrections()
    assert rejet["type_final"] == "rejete" and rejet["auto_possible"] and rejet["squelette"]
    assert doublon["type_final"] == "doublon" and doublon["doublon_signale"] and not doublon["auto_possible"]
    s = statistiques(journal.corrections())
    assert len(s["auto_fautifs"]) == 1                 # rangé seul alors que ce n'était pas un document
    assert avis_bascule(s)[0] is False
    texte = bilan_texte(journal.corrections())
    assert "1 lue(s) comme ordonnance" in texte and "DUBOIS" not in texte.upper()


def test_comparer_cas_particuliers():
    p = {"type": "ordonnance", "nom": "PIERRE", "prenom": "Dubois", "civilite": "M", "date": "2026-11-27"}
    assert comparer(p, "ordonnance", "DUBOIS", "Pierre", None, date(2026, 11, 27), None)["erreurs"] == ["inverse"]
    p = {"type": "ordonnance", "nom": "MARTIN", "prenom": None, "civilite": "MME", "date": None}
    assert comparer(p, "ordonnance", "Martin", None, "MME", date(2026, 1, 2), None)["erreurs"] == ["date_absente"]
    p = {"type": "mutuelle", "nom": "MARTIN", "prenom": "Anne", "annee": 2026}
    r = comparer(p, "ordonnance", "Martin", "Anne", None, date(2026, 1, 2), None)
    assert r["erreurs"] == ["type", "date_absente"]
    assert comparer(p, "mutuelle", "Martin", "Anne", None, None, 2027)["erreurs"] == ["annee_fausse"]


def test_critere_de_bascule():
    def c(auto, exact=True, type_final="ordonnance"):
        return {"version": __version__, "le": "2026-12-01T10:00:00", "type_propose": "ordonnance",
                "type_final": type_final, "auto_possible": auto, "exact": exact, "erreurs": [],
                "motifs": [], "doublon_signale": False, "squelette": None}
    lot = [c(True)] * MIN_AUTOMATIQUES + [c(False)] * (MIN_DOCUMENTS - MIN_AUTOMATIQUES)
    assert avis_bascule(statistiques(lot))[0] is True
    assert avis_bascule(statistiques(lot[:-1]))[0] is False                    # pas assez de recul
    assert avis_bascule(statistiques(lot + [c(True, exact=False)]))[0] is False  # une erreur
    ancienne = [dict(x, version="ancienne") for x in lot]
    assert statistiques(ancienne)["total"] == 0                                  # compté par version


def test_ancienne_base_migree(tmp_path):
    base = tmp_path / "journal.db"
    db = sqlite3.connect(base)
    db.execute("CREATE TABLE attente (id INTEGER PRIMARY KEY AUTOINCREMENT, empreinte TEXT NOT NULL, "
               "pdf TEXT NOT NULL, original TEXT, type TEXT, nom TEXT, prenom TEXT, civilite TEXT, "
               "date TEXT, annee INTEGER, raisons TEXT, doublon_de TEXT, recu_le TEXT NOT NULL)")
    db.execute("INSERT INTO attente (empreinte, pdf, recu_le) VALUES ('x', 'a.pdf', '2026-12-01')")
    db.commit()
    db.close()
    j = Journal(base)
    (doc,) = j.en_attente()
    assert doc["auto_possible"] == 0 and doc["squelette"] is None
    j.fermer()


def test_passe_interrompue_entre_deux_fichiers(env):
    _, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    recevoir("IMG-20261127-WA0002.jpg", ORDO_2, 9)
    arret = threading.Event()
    arret.set()
    assert t.passe(arret).nouveaux_en_attente == 0


# ------------------------------------------------------------------ rangement d'après le nom

def recevoir_pdf(emp, nom: str, texte: str, sous_dossier="WhatsApp Documents") -> Path:
    import pymupdf
    dossier = emp.entree / sous_dossier
    dossier.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), texte)
    p = dossier / nom
    doc.save(p)
    doc.close()
    ancien = time.time() - 60
    os.utime(p, (ancien, ancien))
    return p


def test_transmissions_rangees_telles_quelles(env):
    emp, _, journal, t, _ = env
    recevoir_pdf(emp, "TRANSMISSIONS 12-12.pdf", "semaine 1")
    recevoir_pdf(emp, "Transmissions 12-12.pdf", "semaine 2", "WhatsApp Documents/Private")
    recevoir_pdf(emp, "transmission_du_jour.pdf", "pas le bon préfixe")   # sans S : analysé normalement
    t.moteur.textes["transmission_du_jour.pdf"] = PRIVEE
    bilan = t.passe()
    assert bilan.classes == 2 and bilan.ignores == 1
    dossier = emp.racine / "Documents" / "Transmissions"
    assert fichiers(dossier) == ["TRANSMISSIONS 12-12.pdf", "Transmissions 12-12_2.pdf"] or \
        fichiers(dossier) == ["TRANSMISSIONS 12-12.pdf", "Transmissions 12-12.pdf"]
    assert journal.en_attente() == [] and fichiers(emp.entree) == []


def test_transmission_recue_deux_fois_gardee_une_fois(env):
    emp, _, _, t, _ = env
    p = recevoir_pdf(emp, "TRANSMISSIONS.pdf", "contenu")
    copie = emp.entree / "WhatsApp Documents" / "Sent"
    copie.mkdir()
    (copie / "TRANSMISSIONS.pdf").write_bytes(p.read_bytes())
    os.utime(copie / "TRANSMISSIONS.pdf", (time.time() - 60,) * 2)
    t.passe()
    assert fichiers(emp.racine / "Documents" / "Transmissions") == ["TRANSMISSIONS.pdf"]


def test_transmissions_anciennes_non_reprises(env):
    emp, reglages, _, t, _ = env
    p = recevoir_pdf(emp, "TRANSMISSIONS vieux.pdf", "x")
    vieux = time.mktime((2026, 10, 1, 12, 0, 0, 0, 0, -1))
    os.utime(p, (vieux, vieux))
    t.passe()
    assert not (emp.racine / "Documents" / "Transmissions").exists()


def test_reglage_dossier_par_nom_reste_dans_documents(env):
    emp, reglages, _, t, _ = env
    reglages.classer_par_nom = {"BILAN": "../../Ailleurs"}
    recevoir_pdf(emp, "BILAN sanguin.pdf", "x")
    t.passe()
    assert fichiers(emp.racine / "Documents" / "Ailleurs") == ["BILAN sanguin.pdf"]


# ------------------------------------------------------------------ réévaluation

from gestion_patients.reevaluation import lire_nom_final, reevaluer


def test_lire_nom_final():
    assert lire_nom_final("ordonnance", "LE-GALL_MME_2026-12-09_2.pdf") == {
        "nom": "LE-GALL", "prenom": None, "civilite": "MME", "date_": date(2026, 12, 9), "annee": None}
    assert lire_nom_final("mutuelle", "DUBOIS_PIERRE_2027.pdf")["annee"] == 2027
    assert lire_nom_final("ordonnance", "scan.pdf") is None


def test_reevaluation_des_documents_valides(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    recevoir("IMG-20261128-WA0002.jpg", MUTUELLE, 4)
    t.passe()
    ordo, mut = journal.en_attente()
    t.valider(ordo["id"], "ordonnance", "DUBOIS", "Pierre", None, date(2026, 11, 27))   # proposition juste
    t.valider(mut["id"], "mutuelle", "DUBOIS-LEROY", "Pierre", None, None, 2027)        # nom corrigé
    bilan, structures = reevaluer(emp, journal, t.moteur, progression=lambda *_: None)
    assert "2 document(s) relu(s)" in bilan
    assert "Nom de fichier proposé exact, sans retouche : 1/2" in bilan
    assert "1 × nom faux" in bilan
    assert "DUBOIS" not in (bilan + structures).upper()
    assert "Document 1 : proposé mutuelle" in structures


# ------------------------------------------------------------------ reprise de l'historique

def test_reprise_progression_et_date_de_reference(env):
    emp, reglages, journal, t, recevoir = env
    reglages.traiter_depuis = "2024-01-01"
    vieille = ["Docteur Jean EXEMPLE", "RPPS 10101010101", "Thiais, le 28/12/2023",
               "Monsieur Pierre DUBOIS", "Faire pansement tous les 2 jours à domicile"]
    recevoir("IMG-20240102-WA0001.jpg", vieille, 1)     # reçue en 2024, datée de fin 2023
    recevoir("IMG-20261127-WA0002.jpg", PRIVEE, 2)
    vus = []
    bilan = t.passe(au_fil=vus.append)
    assert vus == ["attente", "ignore"] and t.progression == (0, 0)
    assert bilan.nouveaux_en_attente == 1
    (doc,) = journal.en_attente()
    assert doc["date"] == "2023-12-28"        # jugée par rapport à la date de réception


# ------------------------------------------------------------------ nouvelles propositions

def test_valider_repropose_les_autres_documents_du_patient(env):
    emp, reglages, journal, t, recevoir = env
    sans_civilite = ["Docteur Jean EXEMPLE", "RPPS 10101010101", "Thiais, le 27/11/2026",
                     "DUBOIS Pierre", "Injection tous les jours"]
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    recevoir("IMG-20261128-WA0002.jpg", sans_civilite, 2)
    t.passe()
    premier, second = journal.en_attente()
    assert second["nom"] is None or second["prenom"] is None          # pas trouvé par les règles
    t.valider(premier["id"], "ordonnance", "DUBOIS", "Pierre", None, date(2026, 11, 27))
    (second,) = journal.en_attente()
    assert (second["nom"], second["prenom"]) == ("DUBOIS", "PIERRE")
    assert second["auto_possible"] and [d["id"] for d in t.documents_surs()] == [second["id"]]


def test_reproposer_relit_les_documents_d_une_ancienne_version(env):
    emp, reglages, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    journal.modifier_attente(doc["id"], lignes=None, version="ancienne", nom=None)
    assert t.reproposer() == 1
    (doc,) = journal.en_attente()
    assert doc["nom"] == "DUBOIS" and doc["version"] != "ancienne" and doc["lignes"]


def test_structures_mettent_en_tete_les_erreurs_en_automatique():
    from gestion_patients.suivi import structures_texte
    base = dict(version="v", type_propose="ordonnance", type_final="ordonnance", exact=False,
                doublon_signale=False, motifs=[])
    corr = [dict(base, auto_possible=False, erreurs=["nom_absent"], squelette='["A"]'),
            dict(base, auto_possible=True, erreurs=["nom_faux"], squelette='["B"]')]
    texte = structures_texte(corr, "v")
    assert texte.index("AURAIT ÉTÉ RANGÉ SEUL") < texte.index("nom non trouvé")


def test_non_lisible_compte_a_part_et_pas_dans_le_repertoire():
    from gestion_patients.repertoire import Repertoire
    from gestion_patients.suivi import bilan_texte, comparer
    propose = {"type": "ordonnance", "nom": "DUPONT", "prenom": "Marie", "date": "2026-11-27"}
    c = comparer(propose, "ordonnance", "NON", "LISIBLE", None, date(2026, 11, 27), None)
    assert c["erreurs"] == ["illisible"]
    corr = [dict(version="v", le="2027-01-01", type_propose="ordonnance", type_final="ordonnance",
                 auto_possible=False, exact=False, erreurs=["illisible"], motifs=[],
                 doublon_signale=False, squelette=None)]
    texte = bilan_texte(corr, "v")
    assert "Illisibles ou sans nom (NON LISIBLE) : 1" in texte and "exact, sans retouche : 0/0" in texte
    assert len(Repertoire([("NON", "LISIBLE")])) == 0


def test_ranger_les_documents_surs(env):
    from gestion_patients.repertoire import Repertoire
    emp, reglages, journal, t, recevoir = env
    autre = ["Docteur Jean EXEMPLE", "RPPS 10101010101", "Thiais, le 28/11/2026",
             "Monsieur Pierre DUBOIS", "Injection tous les jours"]
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    t.valider(doc["id"], "ordonnance", "DUBOIS", "Pierre", None, date(2026, 11, 27))   # patient connu
    recevoir("IMG-20261128-WA0002.jpg", autre, 2)
    t.passe()
    assert len(t.documents_surs()) == 1
    (final,) = t.ranger_surs()
    assert final.name == "DUBOIS_PIERRE_2026-11-28.pdf" and not journal.en_attente()
    assert "DUBOIS_PIERRE_2026-11-28.pdf" in (emp.historique / "ranges_sans_verification.txt").read_text(encoding="utf-8")
    assert len(journal.corrections()) == 1            # le rangement d'un coup n'est pas compté


def test_avis_rangement_cumule_depuis_le_palier():
    from gestion_patients.suivi import avis_rangement
    base = dict(le="2027-01-01", type_propose="ordonnance", type_final="ordonnance", exact=True,
                erreurs=[], motifs=[], doublon_signale=False, squelette=None)
    corr = ([dict(base, version="2027.01.01.2", auto_possible=True)] * 18
            + [dict(base, version="2027.01.01.4", auto_possible=True)] * 2
            + [dict(base, version="2027.01.01.4", auto_possible=False)] * 40)
    assert avis_rangement(corr)[0]
    assert not avis_rangement(corr + [dict(base, version="2027.01.01.4", auto_possible=True, exact=False)])[0]


def test_classer_sans_validation_par_annee(env):
    emp, reglages, journal, t, recevoir = env
    reglages.traiter_depuis = "2024-01-01"
    recevoir("IMG-20250310-WA0001.jpg", ORDO, 1)
    recevoir("IMG-20261127-WA0002.jpg", ["Bonjour", "a demain"], 2, (640, 820))
    t.passe()
    n = len(journal.en_attente())
    compte = t.classer_sans_validation()
    assert journal.en_attente() == []
    assert sum(compte[k] for k in ("ordonnances", "mutuelles", "non_tries")) == n
    (ordo,) = [p for p in emp.ordonnances.rglob("*") if p.is_file()]
    assert ordo.parent == emp.ordonnances / "2026" and ordo.name.endswith("(non vérifié).pdf")
    assert "dubois pierre" not in journal.patients()         # pas une référence
    from gestion_patients.repertoire import Repertoire
    assert not Repertoire.depuis_journal(journal).contient("DUBOIS", "Pierre")


def test_validation_et_anciens_fichiers_ranges_par_annee(env):
    emp, _, journal, t, recevoir = env
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    final = t.valider(doc["id"], "ordonnance", "DUBOIS", "Pierre", None, date(2025, 11, 27))
    assert final == emp.ordonnances / "2025" / "DUBOIS_PIERRE_2025-11-27.pdf"
    ancien = emp.mutuelles / "MARTIN_MARIE_2026.pdf"
    ancien.write_bytes(b"%PDF")
    assert t.ranger_par_annee() == 1 and (emp.mutuelles / "2026" / "MARTIN_MARIE_2026.pdf").exists()
    assert t.ranger_par_annee() == 0


def test_annee_du_nom():
    from gestion_patients.nommage import annee_du_nom
    assert annee_du_nom("DUPONT_MARIE_2026-11-27.pdf") == 2026
    assert annee_du_nom("DUPONT_MARIE_2027_2.pdf") == 2027
    assert annee_du_nom("DUPONT_MARIE_2027 (non vérifié).pdf") == 2027
    assert annee_du_nom("scan.pdf") is None


def test_transmissions_rangees_par_annee(env):
    emp, _, journal, t, _ = env
    p = recevoir_pdf(emp, "TRANSMISSIONS 12-12.pdf", "semaine 1")
    annee = date.fromtimestamp(p.stat().st_mtime).year
    dossier = emp.racine / "Documents" / "Transmissions"
    dossier.mkdir(parents=True)
    ancien = dossier / "TRANSMISSIONS ancien.pdf"
    ancien.write_bytes(b"%PDF")
    vieux = time.mktime((2025, 6, 1, 12, 0, 0, 0, 0, -1))
    os.utime(ancien, (vieux, vieux))
    t.passe()
    assert (dossier / str(annee) / "TRANSMISSIONS 12-12.pdf").exists()
    assert (dossier / "2025" / "TRANSMISSIONS ancien.pdf").exists()


def test_remettre_en_validation_apres_classement_sans_validation(env):
    emp, reglages, journal, t, recevoir = env
    autre = ["Docteur Jean EXEMPLE", "RPPS 10101010101", "Thiais, le 28/11/2026",
             "Monsieur Pierre DUBOIS", "Injection tous les jours"]
    inconnu = ["Docteur Jean EXEMPLE", "Thiais, le 28/11/2026", "Madame Lucie MARTIN", "Pansement"]
    recevoir("IMG-20261127-WA0001.jpg", ORDO, 1)
    t.passe()
    (doc,) = journal.en_attente()
    t.valider(doc["id"], "ordonnance", "DUBOIS", "Pierre", None, date(2026, 11, 27))   # patient connu
    recevoir("IMG-20261128-WA0002.jpg", autre, 2)
    recevoir("IMG-20261128-WA0003.jpg", inconnu, 3)
    t.passe()
    t.classer_sans_validation()
    assert journal.en_attente() == []
    deplace = next(p for p in emp.ordonnances.rglob("*MARTIN*"))
    deplace.rename(deplace.with_name("MARTIN_LUCIE_2026-11-28.pdf"))    # corrigé à la main entre-temps
    recevoir("IMG-20261129-WA0004.jpg", inconnu[:3] + ["Madame Anne ROUX"], 4)
    t.passe()
    t.classer_sans_validation()

    remis, laisses = t.remettre_en_validation()
    assert (remis, laisses) == (2, 1)
    assert not [p for p in emp.racine.rglob("*non vérifié*")]
    vus = []
    t.reproposer(afficher=lambda k, n: vus.append((k, n)))
    assert vus == [(1, 2), (2, 2)]
    reglages.validation_systematique = False
    (final,) = t.ranger_surs()
    assert final.name == "DUBOIS_PIERRE_2026-11-28.pdf"
    (reste,) = journal.en_attente()
    assert reste["original"] and "WA0004" in reste["original"] and reste["version"]
