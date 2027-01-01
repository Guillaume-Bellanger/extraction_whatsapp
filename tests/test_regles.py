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
    assert v.valeur == 2027 and v.fiable            # l'infirmière retient l'année de fin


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


# ---------------------------------------------------------------------------
# Mises en page relevées dans le bilan du 30/12/2026 (squelettes anonymes,
# noms et dates fictifs).

from gestion_patients.extraction import patient_mutuelle  # noqa: E402
from gestion_patients.classification import AUTRE, classer  # noqa: E402


def nom_prenom(p):
    return (p.nom, p.prenom)


def test_patient_apres_pour():
    lignes = ["HÔPITAL SAINT EXEMPLE", "Docteur MARTIN Paul", "Créteil, le 12/12/2026",
              "Pour Mrne. Lucie BERNARD", "ORDONNANCE", "Faire pratiquer par IDE à domicile"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("BERNARD", "Lucie")


def test_pour_une_duree_n_est_pas_un_patient():
    lignes = ["Docteur MARTIN Paul", "Pour une durée de 15 jours"]
    assert patient_ordonnance(lignes).nom is None


def test_hopital_patient_avec_age_prefere_au_cadre_de_sante():
    lignes = ["HÔPITAL SERVICE DES BRÛLÉS", "Docteur DUPRE Anne", "Dr LEROY Marc",
              "Dr ROUX Paul Créteil, le 12/12/2026",
              "Dr BLANC Eve M DURAND Henri 81 ans",
              "Cadre de santé :", "Mme PETIT Julie", "Mme MOREAU Lise"]
    p = patient_ordonnance(lignes)
    assert nom_prenom(p) == ("DURAND", "Henri") and p.civilite == "M"


def test_virgule_coupe_le_prenom():
    lignes = ["Docteur DUPRE Anne", "Créteil, le 12/12/2026 à 10:30",
              "99 9 et les huit jours Madame GARNIER Rose, âgée de 84 ans, née le 01/02/1942, 152 cm"]
    p = patient_ordonnance(lignes)
    assert nom_prenom(p) == ("GARNIER", "Rose") and p.civilite == "MME"


def test_logiciel_hospitalier_nom_prenom_ne_age():
    lignes = ["CENTRE HOSPITALIER EXEMPLE", "N° Pat Ext : FAURE Denise Ne FAURE 79 ans",
              "01 02 03 04 05 Né le 03/04/1947 (F) IPP:1234567890", "Dr Paul RICHARD Unité : CHIR Plaies"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("FAURE", "Denise")


def test_logiciel_hospitalier_tout_en_majuscules():
    lignes = ["Docteur Anne DUPRE", "Né le 03/04/1947 (F) FAURE DENISE Né FAURE 79 ans A CRETEIL"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("FAURE", "DENISE")


def test_medecin_et_patient_sur_la_meme_ligne():
    lignes = ["Dr Anne DUPRE Henri LAMBERT né·e Henri", "médecin généraliste 0 12 34 56 789 999 99",
              "81 ans", "le 12 décembre 2026"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("LAMBERT", "Henri")


def test_colonnes_fusionnees_apres_le_nom():
    lignes = ["HOPITAL EXEMPLE", "9 rue Exemple, 94000 CRETEIL Dr ROUX Paul Date du jour 15/12/2026 "
              "Monsieur VIDAL Louis UNE ADRESSE", "Le lundi 15 décembre 2026",
              "CHEF DU CENTRE M. J.MOREL"]
    p = patient_ordonnance(lignes)
    assert nom_prenom(p) == ("VIDAL", "Louis") and p.civilite == "M"


def test_libelle_combine_prenom_nom():
    lignes = ["Dr Paul ROUX", "Le 12 déc. 2026",
              "Prénom de naissance / Nom de naissance: Claire FONTAINE", "Né(e)le:01/02/1950- Sexe: F"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("FONTAINE", "Claire")


def test_nom_avant_virgule_et_nee_le():
    lignes = ["Docteur Paul ROUX", "Centre de Traitement des", "Brûlés Hôpital Saint BLANC Agnès, de nom d'usage, , née le 01/02/1950,"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("BLANC", "Agnès")


def test_date_le_jour_de_la_semaine():
    lignes = ["Compte rendu du 01/12/2026", "Le lundi 15 décembre 2026", "Monsieur VIDAL Louis"]
    v = date_prescription(lignes, AUJ.replace(month=12, day=20))
    assert v.valeur == date(2026, 12, 15) and v.fiable


def test_date_le_abregee_en_debut_de_ligne():
    lignes = ["Dr Paul ROUX", "Rappel vaccin le 05/12/2026", "Le 9 déc. 2026", "M. VIDAL Louis"]
    v = date_prescription(lignes, AUJ.replace(month=12, day=20))
    assert v.valeur == date(2026, 12, 9) and v.fiable


def test_article_sur_les_ordonnances_n_est_pas_une_ordonnance():
    lignes = ["L'ordonnance infirmière, qu'est-ce que c'est ?", "Le patient s'adresse directement à son infirmière",
              "Le médecin prescrit le soin : pansement à faire par IDE", "Article du 9 mai 2026",
              "« Faire des pansements tous les jours » n'est pas une ordonnance de soins"]
    assert classer(lignes)[0] == AUTRE


def test_mutuelle_phrase_longue_avec_beneficiaires_ignoree():
    lignes = ["94000 CRETEIL CEDEX", "Madame, vous trouverez ci-joint votre carte de tiers payant.",
              "Si vous constatez une erreur, merci de nous retourner la carte du ou des bénéficiaires "
              "concernés à notre adresse ; MUTUELLE EXEMPLE SERVICE CLIENT 94000",
              "94000 CRETEIL CEDEX",
              "votre MGX 2027 Carte éditée le : 01.12.2026",
              "Période de validité : 01/01/2027 au 31/12/2027"]
    p = patient_mutuelle(lignes)
    assert p.nom is None and not p.fiable


# --- deuxième série (réévaluation du 31/12/2026)

def test_libelle_nom_slash_prenom():
    lignes = ["SERVICE DE SOINS DU PATIENT", "12 bis rue Exemple NOM/Prénom : GIRARD Odette",
              "94000 CRETEIL Date de naissance : 01.02.1940", "Date:28.12.2026", "Docteur ROUX Paul RPPS:12345678901"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("GIRARD", "Odette")


def test_nom_d_usage_prefere_au_nom_de_naissance():
    lignes = ["Docteur ROUX Paul", "Créteil, le 28/12/2026",
              "Nom utilisé : MERCIER - Nom de naissance : LAMBERT - 1er prénom : SUZANNE - "
              "Liste Prénoms : SUZANNE MARIE Prénom utilisé : - Sexe : F"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "SUZANNE")   # nom d'usage seul


def test_agee_de_sans_civilite_lisible():
    lignes = ["Docteur ROUX Paul", "Ordonnance du 28/12/2026 à 10:30",
              "N° sécu (à remplir par l'assuré(e))) Mrne GIRARD Odette Agée de 86 ans et 3 mois Née le 01/02/1940"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("GIRARD", "Odette")


def test_libelle_patient_nom_d_abord():
    lignes = ["Docteur ROUX Paul Patient(e) : GIRARD ODETTE", "Né(e) le 01/02/1940", "CRETEIL, le lundi 28 décembre 2026"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("GIRARD", "ODETTE")


def test_date_le_avec_tirets():
    lignes = ["Dr ROUX Paul", "Le-28-12-2026 10.30.00", "Mme Odette GIRARD", "12-03.25"]
    v = date_prescription(lignes, date(2026, 12, 30))
    assert v.valeur == date(2026, 12, 28) and v.fiable


def test_date_chiffre_colle_au_le_incertaine():
    lignes = ["Dr ROUX Paul", "Le9 déc. 2026", "M. VIDAL Louis"]
    v = date_prescription(lignes, date(2026, 12, 30))
    assert v.valeur == date(2026, 12, 9) and not v.fiable


def test_mutuelle_naissance_rang_nss():
    lignes = ["Attestation éditée le: 01/12/2026 N°AMC :12345678 N° adhérent: 1234567 Période de validité:",
              "Nom Prénom DROITS EN COURS OUVERTS Typ. Conv. : CSR",
              "Date de naissance - Rang - N°S.S. - Nom 01/02/1950-1-1234567890123-45 GIRARD Odette DROITS PHAR 100%",
              "Du 01/01/2027 au 31/12/2027"]
    p = patient_mutuelle(lignes)
    assert nom_prenom(p) == ("GIRARD", "Odette")
    assert annee_validite(lignes).valeur == 2027


def test_mutuelle_en_tete_en_majuscules_et_periode_avant_le_mot():
    lignes = ["santé ATTESTATION DE TIERS PAYANT", "TYP CONV: N° AMC: 12345678",
              "BÉNÉFICIAIRE(S) DU TIERS PAYANT N° ADHÉRENT : 12345678 01/01/2027 au31/12/2027 PÉRIODE DE VALIDITE: Droits en cours ouverts",
              "Nom & Prénom PROFESSIONNELS DE SANTÉ CONCERNÉS PAR LE TIERS PAYANT",
              "01/02/1950 02/03/1952 Né(e) le 100% PHAR"]
    assert annee_validite(lignes).valeur == 2027
    p = patient_mutuelle(lignes)
    assert p.nom is None or "SANT" not in p.nom


# --- femmes mariées : nom d'usage seul (choix de l'infirmière)

def test_libelles_usage_et_naissance():
    lignes = ["Docteur ROUX Paul", "Créteil, le 28/12/2026",
              "Nom utilisé : MERCIER - Nom de naissance : LAMBERT - 1er prénom : SUZANNE"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "SUZANNE")


def test_libelle_naissance_identique_pas_double():
    lignes = ["Docteur ROUX Paul", "Nom utilisé : GIRARD - Nom de naissance : GIRARD - 1er prénom : ODETTE"]
    assert patient_ordonnance(lignes).nom == "GIRARD"


def test_madame_x_nee_y_garde_le_nom_d_usage():
    lignes = ["Docteur ROUX Paul", "Créteil, le 28/12/2026", "Madame MERCIER née LAMBERT Suzanne"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_madame_y_epouse_x():
    lignes = ["Docteur ROUX Paul", "Madame LAMBERT épouse MERCIER Suzanne, née le 01/02/1950"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_homme_ne_meme_nom_pas_double():
    lignes = ["Dr Anne DUPRE", "Le 9 déc. 2026", "M. VIDAL Louis Henri, né(e) VIDAL Louis Henri", "Né(e) le 01/02/1950"]
    assert patient_ordonnance(lignes).nom == "VIDAL"


def test_logiciel_hospitalier_nom_de_naissance_different():
    lignes = ["CENTRE HOSPITALIER", "N° Pat Ext : MERCIER Suzanne Née LAMBERT 79 ans"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_mme_x_prenom_nee_y_nom_d_usage_seul():
    lignes = ["Dr Anne DUPRE Cabinet du Dr ROUX", "Créteil, le 28/12/2026", "Identification du patient",
              "Mme MERCIER Suzanne, né(e) LAMBERT Suzanne, né(e) le 01/02/1950"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_deux_noms_differents_a_verifier():
    lignes = ["Docteur ROUX Paul", "Nom utilisé : MERCIER - Nom de naissance : LAMBERT - 1er prénom : SUZANNE"]
    p = patient_ordonnance(lignes)
    assert p.nom == "MERCIER" and not p.fiable


# --- répertoire des patients déjà validés

from gestion_patients.repertoire import Repertoire


def test_repertoire_reconnait_un_patient_sans_civilite():
    rep = Repertoire([("MERCIER", "SUZANNE")])
    lignes = ["Docteur ROUX Paul", "Créteil, le 28/11/2026", "MERCIER Suzanne", "Pansement tous les jours"]
    r = analyser_texte(lignes, rep)
    assert r.nom_propose == "MERCIER_SUZANNE_2026-11-28.pdf"
    assert r.statut == CLASSE and r.raisons == []          # ordonnance : patient reconnu = sûr
    # sans mention d'ordonnance ni de soin : vérification malgré tout
    r = analyser_texte(lignes[:3] + ["Compte rendu de consultation"], rep)
    assert r.statut == A_VERIFIER


def test_repertoire_patient_lu_et_connu_peut_etre_range_seul():
    rep = Repertoire([("MARTIN-DURAND", "CLAIRE")])
    assert analyser_texte(ORDO_IMPRIMEE, rep).statut == CLASSE


def test_repertoire_nouveau_patient_a_verifier():
    rep = Repertoire([("MERCIER", "SUZANNE")])
    r = analyser_texte(ORDO_IMPRIMEE, rep)
    assert r.statut == A_VERIFIER and "nouveau patient (jamais validé)" in r.raisons


def test_repertoire_ignore_civilite_seule_et_noms_courts():
    rep = Repertoire([("DUPONT", "MME"), ("LI", "ANNA")])
    assert len(rep) == 0


def test_repertoire_prenom_compose_et_accents():
    rep = Repertoire([("LE-GALL", "JEAN-PIERRE")])
    assert rep.chercher(["Jean Pierre Le Gall, né le 01/02/1950"]) == [("LE-GALL", "JEAN-PIERRE")]


# --- mutuelles : nom à côté du n° de sécurité sociale, civilité

def test_mutuelle_date_nss_puis_nom():
    lignes = ["ATTESTATION DE TIERS PAYANT", "Période de validité : du 01/01/2027 au 31/12/2027",
              "01/02/1950 250029912345612 MERCIER SUZANNE XY1234"]
    r = analyser_texte(lignes)
    assert (r.nom, r.prenom, r.annee) == ("MERCIER", "SUZANNE", 2027)


def test_mutuelle_nom_puis_nss_espace_puis_date():
    lignes = ["CARTE DE TIERS PAYANT", "PÉRIODE DE VALIDITE : 01/01/2027 au 31/12/2027",
              "Nom & Prénom Rang N° INSEE Né(e) le",
              "MERCIER SUZANNE 2 50 02 99 123 456 12 01/02/1950 100% 100%"]
    r = analyser_texte(lignes)
    assert (r.nom, r.prenom) == ("MERCIER", "SUZANNE")


def test_mutuelle_civilite_en_dernier_recours():
    lignes = ["Carte mutuelle tiers payant", "Période de validité: du 01/01/2027 au 31/12/2027",
              "de MME MERCIER SUZANNE Carte mutuelle tiers payant"]
    r = analyser_texte(lignes)
    assert (r.nom, r.prenom, r.civilite) == ("MERCIER", "SUZANNE", "MME") and r.statut == A_VERIFIER


# --- date « Ordonnance du … »

def test_date_ordonnance_du():
    v = date_prescription(["Ordonnance du 28/11/2026 à 10:30", "Née le 01/02/1950"], AUJ)
    assert v.valeur == date(2026, 11, 28) and v.fiable


def test_date_du_au_reste_exclue():
    v = date_prescription(["Thiais, le 27/11/2026", "pansement du 28/11/2026 au 30/11/2026"], AUJ)
    assert v.valeur == date(2026, 11, 27) and v.fiable


# --- lot du 01/01/2027

def test_particule_en_majuscules_gardee():
    lignes = ["Docteur ROUX Paul", "Thiais, le 27/11/2026", "Monsieur LE GALL Pierre Né le 01/02/1950"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("LE GALL", "Pierre")


def test_particule_pas_gardee_devant_un_mot_exclu():
    from gestion_patients.extraction import _mots
    assert _mots("DATE DE NAISSANCE") == []


def test_nom_et_prenom_du_patient_ligne_suivante():
    lignes = ["HOPITAL TEST", "Nom et Prénom du patient :", "MERCIER99 Suzanne", "Age:"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_ligne_du_code_2d():
    lignes = ["Dr ROUX Paul", "[N.Nai] MERCIER |[Pr.1] SUZANNE |[DDN] 01/02/1950 |[S] F"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "SUZANNE")


def test_bandeau_hospitalier():
    lignes = ["Docteur ROUX Paul", "Pat.: Suzanne MERCIER|F|01/02/1950|1234567890|123456789"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_mutuelle_naissance_nom_nss13():
    from gestion_patients.extraction import patient_mutuelle
    p = patient_mutuelle(["Bénéficiaire Né(e) le 01/02/1950 LE GALL MARIE 2500299123456 Adhérent"])
    assert nom_prenom(p) == ("LE GALL", "MARIE")


# --- lot .4

def test_prenom_utilise_prioritaire():
    lignes = ["Dr ROUX Paul", "Créteil, le 28/11/2026", "Nom et prénom de naissance : MERCIER Suzanne",
              "Sexe : F, né le 01/02/1950 Prénom utilisé : Suzy 123456789"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzy")


def test_nee_entre_parentheses():
    lignes = ["Docteur ROUX Paul", "A Thiais, le 27/11/2026", "Mme MERCIER (née LAMBERT) Suzanne",
              "Né(e) le:01/02/1950"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_nom_de_naissance_sans_deux_points():
    lignes = ["SERVICE", "XY 12 Nom de naissance MERCIER SUZANNE Né(e)le 01/02/1950 IPP 123"]
    p = patient_ordonnance(lignes)
    assert p.nom == "MERCIER" and p.prenom == "SUZANNE" and not p.fiable


def test_date_ville_le_hors_periode_gardee_a_verifier():
    v = date_prescription(["Thiais, le 27/11/2022", "Né le 01/02/1950"], AUJ)
    assert v.valeur == date(2022, 11, 27) and not v.fiable


def test_mutuelle_paire_sans_le_mot_validite():
    assert annee_validite(["Date de fin 01/01/2027 au31/12/2027"]).valeur == 2027


def test_mutuelle_droits_ouverts():
    v = annee_validite(["DROITS EN COURS OUVERTS 31/12/2027", "Nom - Prénom DUPONT MARIE"])
    assert v.valeur == 2027 and not v.fiable


# --- lot .8

def test_nom_de_naissance_entre_parentheses_sans_nee():
    lignes = ["Docteur ROUX Paul", "Thiais, le 27/11/2026", "M. DUPONT (MARTIN) Pierre", "Né le 01/02/1950 à PARIS"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("DUPONT", "Pierre")


def test_mutuelle_tableau_droits_du_au():
    from gestion_patients.extraction import patient_mutuelle
    lignes = ["MUTUELLE TEST Droits du au", "MERCIER SUZANNE 250029912345612 01/02/50 01/01/27 31/12/27",
              "N° AMC: 123 456 789"]
    assert annee_validite(lignes).valeur == 2027
    assert nom_prenom(patient_mutuelle(lignes)) == ("MERCIER", "SUZANNE")


def test_mutuelle_annee_seule_apres_validite():
    assert annee_validite(["N°AMC:12345678 Période de validité 2027"]).valeur == 2027


# --- lot .9

def test_code_2d_sans_barre():
    lignes = ["Dr ROUX Paul", "[N.Nai] MERCIER [Pr.1] SUZANNE |[DDN] 01/02/1950 |S] F"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "SUZANNE")


def test_libelles_hospitaliers_n_usu_pr1():
    lignes = ["ORDONNANCE DU 28/11/2026", "N. Usu. : MERCIER", "Pr. 1: Suzanne", "N. Nai. : LAMBERT"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_nom_prenom_colles_au_numero():
    lignes = ["Docteur ROUX", "NOM:MERCIER PRENOM: Suzanne N° IPP : 123456789 DDN:01/02/1950"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("MERCIER", "Suzanne")


def test_civilite_avec_prenom_plutot_que_nom_de_naissance_seul():
    lignes = ["Docteur ROUX Paul", "Créteil, le Lundi 12 mai 2026", "M. DUPONT Pierre",
              "Nom de naissance : DUPONT", "Né le : 01/02/1950 à PARIS"]
    assert nom_prenom(patient_ordonnance(lignes)) == ("DUPONT", "Pierre")


def test_date_du_avec_heure():
    v = date_prescription(["Patient Xxx du 28/11/2026 à 10:30", "Né le 01/02/1950"], AUJ)
    assert v.valeur == date(2026, 11, 28)


def test_mutuelle_nom_avant_naissance_rang_nss():
    from gestion_patients.extraction import patient_mutuelle
    p = patient_mutuelle(["Nom -Prénom", "MERCIER SUZANNE 01/02/1950 1 2500299123456 12 100% 100%"])
    assert nom_prenom(p) == ("MERCIER", "SUZANNE")


def test_mutuelle_assure_social():
    from gestion_patients.extraction import patient_mutuelle
    assert patient_mutuelle(["Assuré social : MERCIER SUZANNE Code"]).nom is not None


def test_compte_rendu_hospitalisation_jamais_range_seul():
    from gestion_patients.analyse import Resultat, decider, CLASSE
    from gestion_patients.repertoire import Repertoire
    from pathlib import Path
    rep = Repertoire([("DUBOIS", "Pierre")])
    cr = ["HOPITAL TEST", "SERVICE DE MEDECINE", "Docteur Jean EXEMPLE", "Thiais, le 27/11/2026",
          "Monsieur DUBOIS Pierre, né le 01/02/1950, âgé de 76 ans, a été hospitalisé du 01/11/2026 au 20/11/2026",
          "Mode de sortie : Domicile", "Dr Jean EXEMPLE"]
    r = decider(Resultat(chemin=Path("x.jpg"), lignes=cr), rep, AUJ)
    assert r.statut != CLASSE
    ordo = cr[:4] + ["Monsieur DUBOIS Pierre", "Faire pratiquer par IDE à domicile un pansement"]
    r2 = decider(Resultat(chemin=Path("x.jpg"), lignes=ordo), rep, AUJ)
    assert not any("soin infirmier" in x for x in r2.raisons)
