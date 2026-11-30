"""Tests des règles métier sur du texte (aucune image, aucun patient réel).

Les lignes reproduisent la mise en page des exemples reçus, avec des noms fictifs.
Lancer : python -m pytest
"""

from datetime import date
from pathlib import Path

from gestion_patients.analyse import A_VERIFIER, CLASSE, IGNORE, Resultat, decider
from gestion_patients.extraction import annee_validite, date_prescription, patient_ordonnance
from gestion_patients.nommage import chemin_libre, nom_ordonnance, normaliser_nom

AUJ = date(2026, 11, 30)


def analyser_texte(lignes, connus=None):
    r = Resultat(chemin=Path("x.jpg"), lignes=lignes)
    return decider(r, connus, AUJ)


ORDO_IMPRIMEE = [
    "Docteur Jean EXEMPLE",
    "RPPS 10101010101",
    "Madame Claire MARTIN-DURAND",
    "Née le 12/03/1951",
    "Champigny-Sur-Marne, le 26 Novembre 2026",
    "ORDONNANCE",
    "Faire pratiquer par un(e) infirmier(e) diplômé(e) d'Etat : un pansement",
    "A domicile, y compris week end et jours fériés",
]

ORDO_SANS_TITRE_SANS_PRENOM = [
    "Docteur Paul TEST",
    "RPPS : 10 100 18 17 66",
    "Thiais, le 27/11/2026",
    "Monsieur LEFEBVRE",
    "Faire pansement tous les 2 jours (dimanches et jours fériés compris)",
    "par une IDE à domicile jusqu'à cicatrisation complète",
]

MUTUELLE_UN_BENEFICIAIRE = [
    "ATTESTATION DE TIERS PAYANT",
    "N° AMC : 09470006  Période de validité :",
    "01/01/2026 au 31/12",
    "N° adhérent : W0000000",
    "Bénéficiaire(s) du Tiers Payant Nom - Prénom Rang PHAR* MED* SP 100%",
    "BERNARD SOPHIE 1 100% 100% PEC",
    "17/02/1980",
]

MUTUELLE_FAMILLE = [
    "CARTE D'ADHÉRENT MUTUALISTE  TIERS PAYANT",
    "Période de validité :",
    "Du 01/01/2027 au 31/12/2027",
    "N° adhérent : 20000000  N°AMC : 775 606 361",
    "Nom - Prénom  Réseau conventionné/Opérateur PHNO PHCO",
    "PETIT ANNE 02/11/1970 100% 100%",
    "PETIT LUCAS 14/05/2005 100% 100%",
]


def test_ordonnance_complete_classee():
    r = analyser_texte(ORDO_IMPRIMEE)
    assert r.type == "ordonnance"
    assert r.statut == CLASSE
    assert r.nom_propose == "MARTIN-DURAND_CLAIRE_2026-11-26.pdf"


def test_date_de_naissance_ignoree():
    v = date_prescription(ORDO_IMPRIMEE, AUJ)
    assert v.valeur == date(2026, 11, 26) and v.fiable


def test_ordonnance_sans_titre_ni_prenom():
    r = analyser_texte(ORDO_SANS_TITRE_SANS_PRENOM)
    assert r.type == "ordonnance"
    assert r.nom_propose == "LEFEBVRE_M_2026-11-27.pdf"
    assert r.statut == CLASSE


def test_mutuelle_annee_fin_coupee():
    r = analyser_texte(MUTUELLE_UN_BENEFICIAIRE)
    assert r.type == "mutuelle"
    assert r.nom_propose == "BERNARD_SOPHIE_2026.pdf"
    assert r.statut == CLASSE


def test_mutuelle_famille_a_verifier_sans_patient_connu():
    r = analyser_texte(MUTUELLE_FAMILLE)
    assert r.annee == 2027
    assert r.statut == A_VERIFIER
    assert len(r.candidats) == 2


def test_mutuelle_famille_resolue_par_patient_connu():
    r = analyser_texte(MUTUELLE_FAMILLE, connus={"petit lucas"})
    assert r.nom_propose == "PETIT_LUCAS_2027.pdf"
    assert r.statut == CLASSE


def test_validite_a_cheval_sur_deux_annees():
    v = annee_validite(["Période de validité", "du 01/07/2026 au 30/06/2027"])
    assert not v.fiable


def test_photo_privee_ignoree():
    r = analyser_texte(["Joyeux anniversaire !", "Bisous", "12:36"])
    assert r.statut == IGNORE


def test_nom_prenom_en_minuscules_a_verifier():
    p = patient_ordonnance(["Mme durand claire", "Paris, le 02/11/2026"])
    assert not p.fiable


def test_fragment_de_nom_a_verifier():
    p = patient_ordonnance(["Monsieur KE"])
    assert not p.fiable


def test_normalisation_nom():
    assert normaliser_nom("Le Gall-Hervé") == "LE-GALL-HERVE"
    assert normaliser_nom("D'Arc") == "D-ARC"
    assert nom_ordonnance("Dupont", None, "MME", date(2026, 1, 5)) == "DUPONT_MME_2026-01-05.pdf"


def test_jamais_d_ecrasement(tmp_path):
    (tmp_path / "A_B_2026.pdf").write_text("x")
    (tmp_path / "A_B_2026_2.pdf").write_text("x")
    assert chemin_libre(tmp_path, "A_B_2026.pdf").name == "A_B_2026_3.pdf"


# ---------------------------------------------------------------- v2 : formats et tri

from gestion_patients.anonymisation import squelette
from gestion_patients.classification import classer
from gestion_patients.doublons import CONTENU, IDENTIQUE, VISUEL, comparer, empreinte_visuelle


def test_m_sans_point():
    p = patient_ordonnance(["Docteur A. TEST", "M DUBOIS Pierre", "Le 03/11/2026"])
    assert (p.nom, p.prenom, p.civilite, p.fiable) == ("DUBOIS", "Pierre", "M", True)


def test_libelles_nom_prenom():
    lignes = ["Dr Paul TEST  RPPS 1010", "Nom : ROUSSEAU   Prénom : Léa", "Date : 05/11/2026", "Soins infirmiers"]
    r = analyser_texte(lignes)
    assert r.nom_propose == "ROUSSEAU_LEA_2026-11-05.pdf"
    assert r.statut == CLASSE


def test_date_seule_en_debut_de_ligne_fiable():
    v = date_prescription(["Dr TEST", "Le 12/11/2026", "Pansement à domicile"], AUJ)
    assert v.valeur == date(2026, 11, 12) and v.fiable


def test_date_de_fin_de_soins_ignoree():
    v = date_prescription(["Paris, le 02/11/2026", "Soins jusqu'au 30/11/2026"], AUJ)
    assert v.valeur == date(2026, 11, 2) and v.fiable


def test_cours_infirmier_ignore():
    cours = ["Le pansement simple", "L'IDE réalise les soins à domicile", "Injection sous-cutanée",
             "Prise de sang : matériel", "Pilulier et glycémie capillaire"]
    assert classer(cours)[0] == "autre"


def test_note_avec_patient_sans_prescripteur_ignoree():
    note = ["Mme Dupont pansement 8h", "M Martin injection", "prise de sang 7h30 à domicile"]
    assert classer(note)[0] == "autre"


def test_mutuelle_libelle_beneficiaire():
    lignes = ["Carte mutuelle  Tiers payant", "N° adhérent 123", "Bénéficiaire : GIRARD Julie",
              "Période de validité du 01/01/2027 au 31/12/2027"]
    r = analyser_texte(lignes)
    assert r.nom_propose == "GIRARD_JULIE_2027.pdf"


def test_squelette_sans_nom_ni_chiffre():
    sq = squelette(["Madame Claire MARTIN, née le 12/03/1951", "Thiais, le 27 novembre 2026"])
    assert sq == ["Madame Xxx XXX, née le 99/99/9999", "Xxx, le 99 novembre 9999"]


class _R:
    def __init__(self, empreinte="", dhash=None, nom=None, lignes=()):
        self.empreinte, self.dhash, self.nom_propose, self.lignes = empreinte, dhash, nom, list(lignes)


def test_doublons():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (600, 800), "white")
    ImageDraw.Draw(img).rectangle((50, 50, 400, 300), fill="black")
    recompressee = img.resize((300, 400))
    texte = ["Docteur TEST", "Paris, le 02/11/2026", "Monsieur DUBOIS Pierre", "pansement tous les jours"]
    a = _R("h1", empreinte_visuelle(img), "DUBOIS_PIERRE_2026-11-02.pdf", texte)
    assert comparer(a, _R("h1"))[0] == IDENTIQUE
    assert comparer(a, _R("h2", empreinte_visuelle(recompressee), None, texte))[0] == VISUEL
    # même miniature mais texte différent : surtout PAS un doublon
    assert comparer(a, _R("h2", empreinte_visuelle(recompressee), None, ["autre chose"]))[0] is None
    assert comparer(a, _R("h3", 0, "DUBOIS_PIERRE_2026-11-02.pdf", texte))[0] == CONTENU
    autre_ordo = ["Docteur TEST", "Paris, le 02/11/2026", "Monsieur DUBOIS Pierre", "injection insuline matin soir"]
    assert comparer(a, _R("h4", 0, "DUBOIS_PIERRE_2026-11-02.pdf", autre_ordo))[0] is None
