"""Extraction des informations utiles : patient, date de prescription, année de validité.

Chaque fonction renvoie une valeur ET un niveau de confiance. En cas de doute,
le document part en vérification : on préfère demander que se tromper.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from .texte import normaliser, sans_accents

# ---------------------------------------------------------------- dates

MOIS = {
    "janvier": 1, "janv": 1, "fevrier": 2, "fevr": 2, "fev": 2, "mars": 3,
    "avril": 4, "avr": 4, "mai": 5, "juin": 6, "juillet": 7, "juil": 7,
    "aout": 8, "septembre": 9, "sept": 9, "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11, "decembre": 12, "dec": 12,
}
_MOIS_RE = "|".join(sorted(MOIS, key=len, reverse=True))

DATE_CHIFFRES = re.compile(r"(?<!\d)(\d{1,2})\s?[/.\-]\s?(\d{1,2})\s?[/.\-]\s?(\d{4}|\d{2})(?!\d)")
DATE_LETTRES = re.compile(rf"(?<!\d)(1er|\d{{1,2}})\s*({_MOIS_RE})\.?\s*(\d{{4}})(?!\d)")


def _construire(j: str, m: int, a: str) -> date | None:
    j = 1 if j == "1er" else int(j)
    a = int(a)
    if a < 100:
        a += 2000
    try:
        return date(a, m, j)
    except ValueError:
        return None


def trouver_dates(ligne_norm: str) -> list[tuple[date, int]]:
    """Dates d'une ligne normalisée, avec la position de leur début."""
    trouvees = []
    for m in DATE_CHIFFRES.finditer(ligne_norm):
        d = _construire(m.group(1), int(m.group(2)), m.group(3))
        if d:
            trouvees.append((d, m.start()))
    for m in DATE_LETTRES.finditer(ligne_norm):
        d = _construire(m.group(1), MOIS[m.group(2)], m.group(3))
        if d:
            trouvees.append((d, m.start()))
    return sorted(trouvees, key=lambda t: t[1])


@dataclass
class Valeur:
    valeur: object = None
    fiable: bool = False
    raison: str = ""


_EXCLURE_AVANT = re.compile(
    r"\bnee?s?\b|\bne\(e\)|naissance|\bddn\b"           # date de naissance
    r"|jusqu|\bau\s*$|\bdu\s*$|a partir|a compter"       # bornes d'une durée de soins
    r"|rdv|rendez|operation|intervention|opere|chirurgi|hospitalis|edite|imprime"
)
_FORMULE_FORTE = re.compile(
    r"([a-z]\s*,\s*le|\bfait\b.{0,30}\ble|\bdate\s*(de prescription|d'edition)?\s*:?"
    r"|\bordonnance\s+(?:du|le)|\bprescrit[e]?\s+le|\bprescription\s+du)\s*$")
_JOURS = r"(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)"
# « Le 9 déc. 2026 », « Le lundi 15 décembre 2026 » seuls en début de ligne (logiciels médicaux)
_LE_DEBUT_LIGNE = re.compile(rf"^\W*le[\s\-:.]*(?:{_JOURS}\s*)?$")     # aussi « Le-27-12-2026 »
_LE_AVANT = re.compile(rf"\ble[\s\-:.]*(?:{_JOURS}\s*)?$")


def date_prescription(lignes: list[str], aujourdhui: date | None = None) -> Valeur:
    """La date de prescription : « <Ville>, le <date> », « Fait à …, le », « Date : … ».

    On écarte les dates de naissance, les bornes de durée (« jusqu'au »), les dates
    d'opération ou de rendez-vous, et les dates impossibles.
    """
    aujourdhui = aujourdhui or date.today()
    candidats = []  # (score, ordre, date)
    hors_periode = []
    for i, ligne in enumerate(lignes):
        n = normaliser(ligne)
        for d, pos in trouver_dates(n):
            avant = n[max(0, pos - 30):pos]
            horodatee = re.match(r"\S+\s*a\s*\d{1,2}\s*[:h]\s*\d{2}", n[pos:])   # « du 28/12/2026 à 10:30 »
            if _EXCLURE_AVANT.search(avant) and not _FORMULE_FORTE.search(avant) \
                    and not (horodatee and re.search(r"\bdu\s*$", avant)):
                continue
            if d > aujourdhui + timedelta(days=2) or d < aujourdhui - timedelta(days=3 * 365):
                if _FORMULE_FORTE.search(avant) and d.year >= 2015:
                    hors_periode.append((i, d))      # « Ville, le … » : gardée en dernier recours
                continue
            if re.search(r"le$", avant) and re.match(r"\d(?!\d)", n[pos:]):
                score = 1   # « Le9 déc. » : chiffre collé, souvent un « 1 » ou « 2 » perdu à la lecture
            elif _FORMULE_FORTE.search(avant) or _LE_DEBUT_LIGNE.match(n[:pos]):
                score = 3
            elif horodatee and re.search(r"\bdu\s*$", avant):
                score = 2
            elif _LE_AVANT.search(avant):
                score = 2
            else:
                score = 1
            candidats.append((score, i, d))
    if not candidats and hors_periode:
        return Valeur(hors_periode[0][1], False, "date « Ville, le … » éloignée de la date de réception")
    if not candidats:
        return Valeur(None, False, "date de prescription introuvable")
    distinctes = {c[2] for c in candidats}
    meilleur = max(c[0] for c in candidats)
    retenus = {c[2] for c in candidats if c[0] == meilleur}
    d = min((c for c in candidats if c[0] == meilleur), key=lambda c: c[1])[2]
    if meilleur == 3 and len(retenus) == 1:
        return Valeur(d, True)
    if meilleur == 3:
        return Valeur(d, False, "plusieurs dates « Ville, le … » différentes")
    if len(distinctes) == 1 and meilleur >= 2:
        return Valeur(d, True)  # « Le 27/11/2026 » seule date plausible du document
    return Valeur(d, False, "date incertaine (plusieurs dates sans formule « Ville, le … »)")


# « 01/02/1950-1-1234567890123-45 DUPONT Marie » : naissance - rang - n° de sécurité sociale
_NAISSANCE_RANG_NSS = re.compile(r"\d{1,2}\s?/\s?\d{1,2}\s?/\s?\d{4}\s*-\s*\d{1,2}\s*-\s*\d{13}(?:\s*-\s*\d{2})?")


_PAIRE_AU = re.compile(r"\d{1,2}\s?/\s?\d{1,2}\s?/\s?\d{4}\s*au\s*\d{1,2}\s?/\s?\d{1,2}\s?/\s?\d{4}")


def annee_validite(lignes: list[str]) -> Valeur:
    """Année de la « Période de validité » d'une carte ou attestation de mutuelle."""
    norm = [_NAISSANCE_RANG_NSS.sub(" ", normaliser(l)) for l in lignes]
    zones = []
    for i, n in enumerate(norm):
        if "validit" in n:
            # « 01/01/2027 au 31/12/2027 PÉRIODE DE VALIDITÉ » : la paire peut précéder le mot
            paire = _PAIRE_AU.search(n)
            if paire:
                zones.append(paire.group(0))
            # sinon à partir du mot, pas avant (« éditée le … Période de validité : »)
            zones.append(" ".join([n[n.index("validit"):], *norm[i + 1:i + 4]]))
    if not zones:
        zones = [n for n in norm if re.search(r"\bdu\b.*\bau\b", n)]
    if not zones:   # « 01/01/2027 au31/12/2027 » sans le mot « validité »
        zones = [m.group(0) for n in norm for m in [_PAIRE_AU.search(n)] if m]
    if not zones:   # « DROITS EN COURS OUVERTS 31/12/2027 » : fin des droits
        for n in norm:
            m = re.search(r"droits\b.{0,25}\bouverts?\b(.{0,30})", n)
            if m and trouver_dates(m.group(1)):
                return Valeur(trouver_dates(m.group(1))[0][0].year, False, "année lue d'après « droits ouverts »")
    for zone in zones:
        dates = [d for d, _ in trouver_dates(zone)]
        partiel = re.search(r"\bau\s*\d{1,2}\s?/\s?\d{1,2}\b(?!\s?/)", zone)
        if len(dates) >= 2:
            a1, a2 = dates[0].year, dates[1].year
            if a1 == a2:
                return Valeur(a1, True)
            # à cheval sur deux années : l'infirmière retient l'année de FIN
            return Valeur(a2, a2 == a1 + 1)
        if len(dates) == 1:
            if partiel:  # « 01/01/2026 au 31/12 » : fin coupée sur la photo
                return Valeur(dates[0].year, True)
            return Valeur(dates[0].year, False, "une seule date de validité lue")
    for i, n in enumerate(norm):
        # Tableau « Droits du | au » : ligne suivante = naissance, début, fin (« 01/02/50 01/01/27 31/12/27 »)
        if re.search(r"droits du\s*(?:\S+\s*)?au\b", n) and i + 1 < len(norm):
            dates = [d for d, _ in trouver_dates(norm[i + 1])]
            if len(dates) >= 2:
                return Valeur(dates[-1].year, len(dates) >= 3, "" if len(dates) >= 3 else "année lue d'après « droits du … au … »")
        # « Période de validité 2027 » : l'année seule
        m = re.search(r"validit\w*\s*:?\s*(20\d{2})(?![\d/])", n)
        if m and not trouver_dates(n[m.start():]):
            return Valeur(int(m.group(1)), False, "année de validité écrite seule")
    return Valeur(None, False, "période de validité introuvable")


# ---------------------------------------------------------------- patient

CIVILITES = {
    "madame": "MME", "mme": "MME", "mademoiselle": "MME", "mlle": "MME",
    "melle": "MME", "monsieur": "M", "mr": "M", "m.": "M",
}
_CIV_RE = re.compile(r"(?<![a-z])(madame|mademoiselle|monsieur|mme|mlle|melle|mr|m\.)(?![a-z])\s*")
# Fin du nom : « née le », âge, numéro, parenthèse, virgule (« Madame DUPONT Marie, âgée de… »)
_COUPURE = re.compile(r"\b(nee?s?|ne\(e\)|ne·e|date de naissance|agee?|ddn|n[°o]|secu|nir|adresse|tel)\b"
                      r"|\d|\(|,")

MOTS_EXCLUS = {
    # colonnes et mots fréquents sur les attestations de mutuelle
    "phar", "pharma", "med", "mede", "svil", "cste", "tran", "hosp", "exte", "opti",
    "audi", "depr", "phno", "phco", "phor", "opau", "dent", "kais", "pec", "sp", "oc",
    "se", "gg", "roc", "is", "rang", "typ", "conv", "date", "naissance", "nom",
    "prenom", "beneficiaire", "beneficiaires", "assure", "social", "tiers", "payant",
    "reseau", "conventionne", "operateur", "code", "cle", "nss", "du", "de", "la",
    "le", "et", "rg", "ss", "amc", "csr", "contrat",
    # en-têtes d'ordonnance et civilités
    "docteur", "dr", "ordonnance", "patient", "patiente", "madame", "monsieur",
    "mademoiselle", "mme", "mlle", "mr", "enfant", "bebe", "titulaire", "assuree",
    "adherent", "adherente", "numero",
}


# Mots d'en-tête des attestations : une suite de mots qui en contient un n'est pas un nom.
MOTS_NON_NOM = {
    "sante", "par", "droits", "droit", "soins", "ouverts", "service", "centre", "attestation",
    "carte", "organisme", "professionnels", "professionnel", "concernes", "prise", "charge",
    "cours", "validite", "periode", "mutuelle", "complementaire", "regime", "obligatoire",
    "cedex", "avenue", "rue", "boulevard", "assurance", "maladie", "remboursement",
}


@dataclass
class Patient:
    nom: str | None = None
    prenom: str | None = None
    civilite: str | None = None
    fiable: bool = False
    raison: str = ""
    candidats: list[str] = field(default_factory=list)


def _mots(segment: str) -> list[str]:
    """Mots alphabétiques d'un segment (texte original, accents conservés)."""
    segment = segment.replace("’", "'")
    bruts = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'\-]*", segment)
    garder = [sans_accents(m).lower() not in MOTS_EXCLUS for m in bruts]
    # Particule en majuscules devant un NOM : « LE GALL », « DE LA FONTAINE »
    for i in range(len(bruts) - 2, -1, -1):
        if (not garder[i] and bruts[i].upper() in _PARTICULES and bruts[i].isupper()
                and garder[i + 1] and _est_majuscule(bruts[i + 1])):
            garder[i] = True
    return [m for m, g in zip(bruts, garder) if g]


_PARTICULES = {"LE", "LA", "DE", "DU", "DES"}


def _est_majuscule(mot: str) -> bool:
    lettres = [c for c in mot if c.isalpha()]
    return len(lettres) >= 2 and all(c.isupper() for c in lettres)


def separer_nom_prenom(mots: list[str], ordre_nom_dabord: bool) -> Patient:
    """Le NOM est en majuscules quand le document mélange les casses.

    Sinon on applique l'ordre habituel du type de document, mais on le signale
    comme peu fiable.
    """
    if not mots:
        return Patient(raison="nom introuvable")
    if len(mots) == 1:
        # un nom isolé de 2 lettres est plus souvent un fragment mal lu qu'un vrai nom
        fiable = len(mots[0]) >= 3
        return Patient(nom=mots[0], fiable=fiable, raison="" if fiable else "nom trop court")
    maj = [m for m in mots if _est_majuscule(m)]
    if maj and len(maj) < len(mots):
        return Patient(nom=" ".join(maj), prenom=" ".join(m for m in mots if m not in maj), fiable=True)
    if ordre_nom_dabord:
        nom, prenom = mots[:-1], mots[-1:]
    else:
        nom, prenom = mots[-1:], mots[:-1]
    fiable = len(mots) == 2 and bool(maj)
    return Patient(nom=" ".join(nom), prenom=" ".join(prenom), fiable=fiable,
                   raison="" if fiable else "impossible de distinguer sûrement le nom du prénom")


def _segment_patient(ligne: str) -> str:
    """Partie utile d'une ligne : on coupe à « Née le », aux chiffres, etc."""
    n = sans_accents(ligne).lower()
    m = _COUPURE.search(n)
    return ligne[:m.start()] if m else ligne


_M_SANS_POINT = re.compile(r"(?<![A-Za-zÀ-ÖØ-öø-ÿ])M\.?\s+(?=[A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ'\-]+\b)")
_LIBELLE_NOM = re.compile(r"\bnom(?:\s+(?:de naissance|d'usage|du patient|de famille|marital))?\s*:\s*", re.I)
_LIBELLE_PRENOM = re.compile(r"\bpr[eé]noms?\s*:\s*", re.I)
_LIBELLE_NOM_NAISSANCE = re.compile(r"\bnom\s+de\s+naissance\s*:\s*", re.I)
_LIBELLE_PRENOM_USAGE = re.compile(r"\bpr[eé]nom\s+(?:utilise|usuel|d'usage)\s*:\s*", re.I)
# « Nom de naissance DUPONT MARIE Né(e) le » : sans deux-points, NOM en majuscules
_NAISSANCE_SANS_DEUX_POINTS = re.compile(r"\bnom\s+de\s+naissance\s+(?=[A-Z]{2})", re.I)
_LIBELLE_NOM_USAGE = re.compile(r"\bnom\s+(?:d'usage|usuel|utilise|marital|d'epouse)\s*:\s*", re.I)
# « NOM/Prénom : », « Nom et prénom : », « Prénom de naissance / Nom de naissance : »
_LIBELLE_COMBINE = re.compile(r"\b(nom|pr[eé]noms?)(?:\s+de naissance)?\s*(?:/|-|&|\bet\b)?\s*"
                              r"(pr[eé]noms?|nom)(?:\s+de naissance|\s+du patient)?\s*:\s*", re.I)
# Ligne lisible du code 2D des ordonnances : « [N.Nai] DUPONT |[Pr.1] MARIE |[DDN] … »
_CODE_2D = re.compile(r"\[N\.?\w*\]\s*([^|\[]+?)\s*\|?\s*\[Pr\.?\d?\]\s*([^|\[]+?)\s*\|")
# Bandeau de logiciel hospitalier : « Pat.: Marie DUPONT|F|01/02/1950|… »
_BANDEAU = re.compile(r"([A-Za-zÀ-ÖØ-öø-ÿ'\- ]{3,40})\|\s*[MF]\s*\|\s*\d{2}/\d{2}/\d{4}")
_LIBELLE_PATIENT = re.compile(r"\b(?:patient|patiente|beneficiaire|assure|assuree|titulaire)\s*(?:\(e\))?"
                              r"(?:\s+social)?\s*:\s*", re.I)
# Logiciels hospitaliers : « N. Usu. : DUPONT », « Pr. 1: Marie », « N. et Pr. Usu. : DUPONT, MARIE »
_N_USAGE = re.compile(r"\bN\.\s*(?:usu|usa)\w*\.?\s*:\s*", re.I)
_N_NAISS = re.compile(r"\bN\.\s*nai\w*\.?\s*:\s*", re.I)
_PR1 = re.compile(r"\bPr\.?\s*1\s*:\s*", re.I)
_N_ET_PR = re.compile(r"\bN\.?\s*et\s*Pr\.?\s*(?:usu|usa)?\w*\.?\s*:\s*([^,]+),\s*([A-Za-zÀ-ÿ'\-]+)", re.I)


def _apres_libelle(ligne: str, motif: re.Pattern) -> list[str] | None:
    """Mots qui suivent un libellé (« Nom : DUPONT »), en s'arrêtant au libellé suivant."""
    m = motif.search(sans_accents(ligne))
    if not m:
        return None
    reste = ligne[m.end():]
    # s'arrête au libellé suivant, ou à « - » (« Nom : X - 1er prénom : Y »)
    reste = re.split(r"\s[-–]\s|\b(?:pr[eé]noms?|nom|n[ée]e?|date|sexe|age|adresse)\b\s*[:(]|\bn\s*[°ºo]\s",
                     reste, flags=re.I)[0]
    return _mots(_segment_patient(reste)) or None


_MAJ = r"[A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ'\-]+"
_NEE_NOM = re.compile(rf"\s*,?\s*[nN][ée](?:e|\(e\)|·e)?\s+(?!le\b)({_MAJ})(?![a-zà-ÿ])"
                      r"(?:\s+([A-ZÀ-ÖØ-Þ][a-zà-ÿ'\-]+))?")
_EPOUSE = re.compile(rf"^(\s*)({_MAJ})\s+(?:[ée]pouse|[ée]p\.)\s+({_MAJ})")


def _ajouter_nom_naissance(p: Patient, texte_apres: str) -> None:
    """Femmes mariées : le fichier porte le nom d'usage seul (choix de l'infirmière).
    « MERCIER née LAMBERT Suzanne » -> nom « MERCIER » ; le prénom est pris après
    le nom de naissance s'il manque."""
    m = _NEE_NOM.match(texte_apres)
    if not m or not p.nom:
        return
    if not p.prenom and m.group(2):
        p.prenom = m.group(2)


def patient_par_libelles(lignes: list[str]) -> Patient | None:
    """Voir _patient_par_libelles ; le « Prénom utilisé » l'emporte sur le prénom d'état civil."""
    p = _patient_par_libelles(lignes)
    if p:
        for l in lignes:
            usage = _apres_libelle(l, _LIBELLE_PRENOM_USAGE)
            if usage:
                p.prenom = " ".join(usage[:2])
                break
    return p


def _patient_par_libelles(lignes: list[str]) -> Patient | None:
    """« Nom : DUPONT  Prénom : Marie » (logiciels médicaux, formulaires).

    Libellé combiné (« NOM/Prénom : DUPONT Marie ») : on sépare par la casse, dans
    l'ordre du libellé. Le nom d'usage passe avant le nom de naissance : c'est
    celui sous lequel la patiente est connue."""
    for i, ligne in enumerate(lignes):
        m = _LIBELLE_COMBINE.search(sans_accents(ligne))
        if m:
            mots = _apres_libelle(ligne, _LIBELLE_COMBINE)
            if not mots and not ligne[m.end():].strip() and i + 1 < len(lignes):
                # valeur sur la ligne suivante ; « DUPONT99 » : chiffres collés par la lecture
                mots = _mots(_segment_patient(re.sub(r"(?<=[A-Za-zÀ-ÿ])\d+", "", lignes[i + 1])))
            if mots:
                prenom_dabord = m.group(1).lower().startswith("pr")
                return separer_nom_prenom(_deux_groupes(mots[:4]), ordre_nom_dabord=not prenom_dabord)
    nom_usage = nom_naissance = nom = prenom = None
    for ligne in lignes:
        nom_usage = nom_usage or _apres_libelle(ligne, _LIBELLE_NOM_USAGE)
        nom_naissance = nom_naissance or _apres_libelle(ligne, _LIBELLE_NOM_NAISSANCE)
        nom = nom or _apres_libelle(ligne, _LIBELLE_NOM)
        prenom = prenom or _apres_libelle(ligne, _LIBELLE_PRENOM)
    if not (nom_usage or nom or nom_naissance):
        for ligne in lignes:
            m = _NAISSANCE_SANS_DEUX_POINTS.search(ligne)
            if m:
                mots = _deux_groupes(_mots(_segment_patient(ligne[m.end():]))[:4])
                if mots:
                    p = separer_nom_prenom(mots, ordre_nom_dabord=True)
                    p.fiable, p.raison = False, "nom lu après « Nom de naissance » (sans deux-points)"
                    return p
    nom_naissance_seul = nom_naissance if not (nom_usage or nom) else None
    deux_noms = bool(nom_usage and nom_naissance
                     and [m.upper() for m in nom_usage] != [m.upper() for m in nom_naissance])
    nom = nom_usage or nom or nom_naissance_seul   # le nom d'usage (marital) passe avant le nom de naissance
    if not nom:
        return None
    if prenom is None and len(nom) >= 2:
        p = separer_nom_prenom(_deux_groupes(nom[:4]), ordre_nom_dabord=True)
    else:
        p = Patient(nom=" ".join(nom), prenom=" ".join(prenom) if prenom else None, fiable=True)
    if deux_noms:   # cas déjà corrigé à la main : on fait vérifier
        p.fiable, p.raison = False, "nom d'usage et nom de naissance différents"
    return p


def _deux_groupes(mots: list[str], depuis_la_fin: bool = False) -> list[str]:
    """Garde au plus deux groupes de casse : « DUPONT Jean UNE FOIS » -> « DUPONT Jean ».

    Un nom s'écrit « NOM Prénom » ou « Prénom NOM » : au-delà d'un changement de
    casse, ce sont d'autres mots de la ligne (colonnes fusionnées par la lecture)."""
    if not mots:
        return mots
    groupes: list[list[str]] = []
    for m in (reversed(mots) if depuis_la_fin else mots):
        if groupes and _est_majuscule(m) == _est_majuscule(groupes[-1][-1]):
            groupes[-1].append(m)
        else:
            groupes.append([m])
    garde = [m for g in groupes[:2] for m in g]
    return list(reversed(garde)) if depuis_la_fin else garde


_ROLE_AVANT = re.compile(r"(cadre|secretari|chef|direct|contact|responsable|assistante?|interne)\W*$")
_AGE = re.compile(r"\b\d{1,3}\s*ans\b")
_NE_AGE = re.compile(r"\bn[ée](?:e|\(e\)|·e)?(?![a-z])(?!\s*le\b)(?:\s+[A-Za-zÀ-ÖØ-öø-ÿ'\-]+){0,2}\s*(?:\d{1,3}\s*ans\b|$)",
                     re.I)
_NE_LE = re.compile(r"\bn[ée](?:e|\(e\)|·e)?\s*le\s*\d")
_DOCTEUR = re.compile(r"\b(?:docteur|dr|pr)\b\.?\s*(?:[A-Za-zÀ-ÖØ-öø-ÿ]\.\s*)?(?:[A-Za-zÀ-ÖØ-öø-ÿ'\-]+\s*){1,2}", re.I)


def _candidats_civilite(lignes: list[str]):
    """(score, ordre, Patient) pour chaque « Madame / Monsieur / M. / Pour … » trouvé."""
    for i, ligne in enumerate(lignes):
        n = sans_accents(ligne).lower()
        suivante = lignes[i + 1] if i + 1 < len(lignes) else ""
        reperes = []                       # (position de fin de la civilité, civilité)
        for m in _CIV_RE.finditer(n):
            reperes.append((m.start(), m.end(), CIVILITES[m.group(1)], False))
        for m in _M_SANS_POINT.finditer(ligne):
            reperes.append((m.start(), m.end(), "M", False))
        m = re.match(r"\s*pour\s+(?:(madame|mademoiselle|monsieur|mme|mlle|melle|mr|m)\b\.?|[a-z]{1,4}\.)?\s*", n)
        if m and m.end() < len(n):
            reperes.append((m.start(), m.end(), CIVILITES.get(m.group(1) or "", "M" if m.group(1) == "m" else None),
                            False))
        m = _LIBELLE_PATIENT.search(sans_accents(ligne))
        if m:   # « Patient(e) : DUPONT MARIE » : les logiciels écrivent le NOM d'abord
            reperes.append((m.start(), m.end(), None, True))
        for debut, fin, civ, nom_dabord in reperes:
            avant = n[:debut]
            # « Dr M. DUPONT » : c'est le médecin ; « Cadre de santé : Mme X » : un soignant
            if re.search(r"\b(docteur|dr|pr)\b\.?\s*$", avant) or _ROLE_AVANT.search(avant.rstrip(" :")):
                continue
            # « DUPONT (née MARTIN) Marie », « DUPONT (MARTIN) Pierre » : nom de naissance entre parenthèses
            reste = re.sub(r"\(\s*(?:n[ée]e?\s+[^)]*|[A-ZÀ-ÖØ-Þ][A-ZÀ-ÖØ-Þ' \-]+)\)", " ", ligne[fin:])
            reste = _EPOUSE.sub(r"\1\3", reste)   # « LAMBERT épouse MERCIER » -> nom d'usage « MERCIER »
            mots = _deux_groupes(_mots(_segment_patient(reste))[:5])
            mots_reste = bool(mots)
            if not mots and suivante:      # nom écrit sur la ligne suivante
                mots = _deux_groupes(_mots(_segment_patient(suivante))[:5])
            if not mots or not all(m[0].isupper() for m in mots):   # « Pour une durée de… »
                continue
            # Un âge ou une date de naissance juste après : c'est bien le patient.
            proche = sans_accents(reste + " " + suivante).lower()
            score = 2 + (2 if _AGE.search(proche) or _NE_LE.search(proche) else 0)
            p = separer_nom_prenom(mots, ordre_nom_dabord=nom_dabord)
            p.civilite = civ
            if mots_reste:
                _ajouter_nom_naissance(p, reste[len(_segment_patient(reste)):])
            yield score, i, p


_AGEE_DE = re.compile(r"\bag[ée]e?s?\s+de\s+\d{1,3}\s*ans", re.I)


def _candidats_age(lignes: list[str]):
    """« DUPONT Marie Né(e) DUPONT 72 ans » (logiciels hospitaliers), sans civilité,
    et « … DUPONT Marie Âgée de 72 ans »."""
    for i, ligne in enumerate(lignes):
        m = _AGEE_DE.search(ligne)
        if m:
            avant = _DOCTEUR.sub(" ", re.split(r"[:)]", ligne[:m.start()])[-1])
            mots = _deux_groupes(_mots(avant)[-4:], depuis_la_fin=True)
            if len(mots) >= 2:
                yield 3, i, separer_nom_prenom(mots, ordre_nom_dabord=True)
                continue
        n = sans_accents(ligne)
        m = _NE_AGE.search(n)
        if not m:
            continue
        # l'âge suit, sur la même ligne ou seul sur l'une des deux lignes suivantes
        if not _AGE.search(n[m.start():]) and not any(_AGE.fullmatch(l.strip()) for l in lignes[i + 1:i + 3]):
            continue
        avant = ligne[:m.start()]
        avant = re.split(r"[:)]", avant)[-1]
        avant = _DOCTEUR.sub(" ", avant)
        mots = _deux_groupes(_mots(avant)[-4:], depuis_la_fin=True)
        if len(mots) >= 2:
            p = separer_nom_prenom(mots, ordre_nom_dabord=True)
            _ajouter_nom_naissance(p, n[m.start():])     # « MERCIER Suzanne Née LAMBERT 79 ans »
            yield 3, i, p


def _candidat_virgule_nee(lignes: list[str]):
    """« … DUPONT Marie, de nom d'usage …, née le 12/03/1951 » : le nom avant la 1re virgule."""
    for i, ligne in enumerate(lignes):
        n = sans_accents(ligne).lower()
        m = _NE_LE.search(n)
        if not m or "," not in ligne[:m.start()] or re.match(r"\s*n[ée]", n):
            continue
        avant = ligne[:ligne.index(",")]
        mots = _deux_groupes(_mots(avant)[-4:], depuis_la_fin=True)
        if len(mots) >= 2:
            p = separer_nom_prenom(mots, ordre_nom_dabord=True)
            p.fiable = False
            p.raison = "nom trouvé sans civilité (avant « née le »)"
            yield 1, i, p


def _patient_code(lignes: list[str]) -> Patient | None:
    """Lignes écrites par les logiciels (code 2D, bandeau hospitalier) : très fiables."""
    texte = " ".join(lignes)
    m = _N_ET_PR.search(texte)
    if m and _mots(m.group(1)) and _mots(m.group(2)):
        return Patient(nom=" ".join(_mots(m.group(1))), prenom=_mots(m.group(2))[0], fiable=True)
    nom = next((x for l in lignes for x in [_apres_libelle(l, _N_USAGE)] if x), None) \
        or next((x for l in lignes for x in [_apres_libelle(l, _N_NAISS)] if x), None)
    prenom = next((x for l in lignes for x in [_apres_libelle(l, _PR1)] if x), None)
    if nom and prenom:
        return Patient(nom=" ".join(nom[:3]), prenom=prenom[0], fiable=True)
    for l in lignes:
        m = _CODE_2D.search(l)
        if m:
            nom, prenom = _mots(m.group(1)), _mots(m.group(2))
            if nom and prenom:
                return Patient(nom=" ".join(nom), prenom=" ".join(prenom), fiable=True)
    for l in lignes:
        m = _BANDEAU.search(l)
        if m:
            mots = _deux_groupes(_mots(re.split(r"[:]", m.group(1))[-1])[-4:], depuis_la_fin=True)
            if len(mots) >= 2:
                return separer_nom_prenom(mots, ordre_nom_dabord=False)
    return None


def patient_ordonnance(lignes: list[str]) -> Patient:
    p = patient_par_libelles(lignes) or _patient_code(lignes)
    if p and not p.prenom:
        # « M. DUPONT Pierre » plus haut, puis « Nom de naissance : DUPONT » : le prénom est là
        autres = [c for c in _candidats_civilite(lignes) if c[2].prenom]
        meme = [c for c in autres if normaliser(c[2].nom or "") == normaliser(p.nom or "")]
        if meme:
            return max(meme, key=lambda c: (c[0], -c[1]))[2]
    if p:
        return p
    # Plusieurs personnes peuvent être citées (médecins, cadre de santé…) : on garde
    # celle qui a l'air d'être le patient (âge, date de naissance), sinon la première.
    candidats = [*_candidats_civilite(lignes), *_candidats_age(lignes), *_candidat_virgule_nee(lignes)]
    if candidats:
        return max(candidats, key=lambda c: (c[0], -c[1]))[2]
    # Repli : la ligne juste avant « Né(e) le … »
    for i, ligne in enumerate(lignes[1:], start=1):
        if re.match(r"\s*(nee?|ne\(e\))\s+le\b", sans_accents(ligne).lower()):
            mots = _mots(_segment_patient(lignes[i - 1]))
            if 2 <= len(mots) <= 4:
                p = separer_nom_prenom(mots, ordre_nom_dabord=True)
                p.fiable = False
                p.raison = "nom trouvé sans civilité (au-dessus de « Né(e) le »)"
                return p
    return Patient(raison="patient introuvable (ni civilité, ni « Nom : »)")


def _candidat_nom(mots: list[str]) -> bool:
    """Ressemble à « DUPONT MARIE » / « Marie DUPONT » : 2 à 5 mots, au moins un en capitales."""
    mots = [m for m in mots if len(m) >= 2]
    return 2 <= len(mots) <= 5 and any(_est_majuscule(m) for m in mots)


def _est_connu(mots: list[str], connus) -> bool:
    if hasattr(connus, "contient"):           # répertoire : toutes les coupures nom / prénom
        return any(connus.contient(" ".join(a), " ".join(b))
                   for k in range(1, len(mots)) for a, b in ((mots[:k], mots[k:]), (mots[k:], mots[:k])))
    return normaliser(" ".join(mots)) in connus or normaliser(" ".join(reversed(mots))) in connus


# N° de sécurité sociale (15 chiffres, groupés ou non) et date de naissance, de part et d'autre du nom :
# « 01/02/1950 250029912345612 DUPONT MARIE » ou « DUPONT MARIE 2 50 02 99 123 456 12 01/02/1950 »
_NSS = r"[12]\s?\d{2}\s?\d{2}\s?\d{2}\s?\d{3}\s?\d{3}\s?\d{2}(?!\d)"
_DATE_COURTE = r"\d{2}\s?/\s?\d{2}\s?/\s?\d{4}"
_DATE_NSS = re.compile(rf"{_DATE_COURTE}\s+{_NSS}\s+")
_NSS_DATE = re.compile(rf"(?<!\d){_NSS}\s+\d{{2}}\s?/\s?\d{{2}}\s?/\s?\d{{2}}")   # année sur 2 ou 4 chiffres
_NOM_NAISSANCE_RANG = re.compile(rf"{_DATE_COURTE}\s+\d\s+\d{{13}}")
# « Né(e) le 01/02/1950 LE GALL MARIE 2500299123456 » : le nom entre la naissance et le n° de sécu
_DATE_NOM_NSS = re.compile(rf"{_DATE_COURTE}\s+((?:[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'\-]*\s+){{1,4}})\d{{13}}")


# Civilité suivie de mots en MAJUSCULES, éventuellement d'un prénom : « MME DUPONT MARIE », « M. DUPONT Paul »
_CIV_MUTUELLE = re.compile(rf"\b(MADAME|Madame|MONSIEUR|Monsieur|MME|Mme|MR|M\.)\s+"
                           rf"((?:{_MAJ}\s+){{0,3}}{_MAJ}(?:\s+[A-ZÀ-ÖØ-Þ][a-zà-ÿ'\-]+(?![\wà-ÿ]))?)")


def patient_mutuelle(lignes: list[str], patients_connus: set[str] | None = None) -> Patient:
    """Bénéficiaire(s) d'une carte ou attestation de mutuelle.

    Sources, dans l'ordre : tableau sous l'en-tête « Nom - Prénom » / « Bénéficiaire(s) »,
    puis libellés « Nom : », « Bénéficiaire : », « Assuré : », « Titulaire : ».
    """
    candidats: list[list[str]] = []

    def ajouter(mots):
        mots = [m for m in mots if len(m) >= 2]
        if any(sans_accents(m).lower() in MOTS_NON_NOM for m in mots):   # « … SANTÉ … PAR LE TIERS PAYANT »
            return
        if _candidat_nom(mots) and " ".join(mots) not in {" ".join(c) for c in candidats}:
            candidats.append(mots)

    for l in lignes:
        for m in _NAISSANCE_RANG_NSS.finditer(l):
            ajouter(_deux_groupes(_mots(_segment_patient(l[m.end():]))[:5]))
        for m in _DATE_NSS.finditer(l):
            ajouter(_deux_groupes(_mots(re.split(r"\S*\d", l[m.end():])[0])[:4]))
        for m in _DATE_NOM_NSS.finditer(l):
            ajouter(_deux_groupes(_mots(m.group(1))[:4]))
        for m in _NOM_NAISSANCE_RANG.finditer(l):     # « DUPONT MARIE 01/02/1950 1 2500299123456 12 »
            ajouter(_deux_groupes(_mots(re.split(r"[:)\d]", l[:m.start()])[-1])[-4:], depuis_la_fin=True))
        for m in _NSS_DATE.finditer(l):
            avant = re.split(r"[:)\d]", l[:m.start()])[-1]
            ajouter(_deux_groupes(_mots(avant)[-4:], depuis_la_fin=True))
    for i, l in enumerate(lignes):
        if candidats:
            break
        n = normaliser(l)
        # En-tête de tableau, pas une phrase (« …la carte du ou des bénéficiaires concernés… »)
        en_tete = ("nom" in n and "prenom" in n) or ("beneficiaire" in n and len(n.split()) <= 12)
        if en_tete:
            # suite de la ligne d'en-tête (l'OCR fusionne parfois en-tête et première ligne)
            m = re.search(r"(pr[eé]noms?|b[ée]n[ée]ficiaires?(\s*\(s\))?)", l, re.I)
            if m:
                ajouter(_mots(_segment_patient(l[m.end():])))
            for suivante in lignes[i + 1:i + 10]:
                ajouter(_mots(_segment_patient(suivante)))
            break
    if not candidats:
        p = patient_par_libelles(lignes)
        if p:
            p.fiable = bool(p.prenom)
            p.raison = "" if p.fiable else "prénom introuvable"
            return p
        for l in lignes:
            mots = _apres_libelle(l, _LIBELLE_PATIENT)
            if mots:
                ajouter(mots)
    if not candidats:                          # « … de MME DUPONT MARIE Carte mutuelle … »
        for l in lignes:
            m = _CIV_MUTUELLE.search(l)
            if m:
                mots = m.group(2).split()
                if len(mots) >= 3 and not _est_majuscule(mots[-1]):
                    mots = mots[:-1]        # « MERCIER SUZANNE Carte » : « Carte » n'est pas un prénom
                p = separer_nom_prenom(mots, ordre_nom_dabord=True)
                p.civilite = CIVILITES.get(m.group(1).lower().rstrip(".") if m.group(1) != "M." else "m.")
                p.fiable, p.raison = False, "bénéficiaire trouvé par sa civilité seulement"
                return p
    textes = [" ".join(c) for c in candidats]
    if not candidats:
        return Patient(raison="aucun bénéficiaire lisible")
    if len(candidats) > 1:
        if patients_connus:
            connus = [c for c in candidats if _est_connu(c, patients_connus)]
            if len(connus) == 1:
                p = separer_nom_prenom(connus[0], ordre_nom_dabord=True)
                p.candidats = textes
                return p
        p = separer_nom_prenom(candidats[0], ordre_nom_dabord=True)
        p.fiable = False
        p.raison = f"{len(candidats)} bénéficiaires sur la carte"
        p.candidats = textes
        return p
    p = separer_nom_prenom(candidats[0], ordre_nom_dabord=True)
    p.candidats = textes
    return p
