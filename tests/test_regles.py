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
