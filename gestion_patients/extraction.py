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


def date_prescription(lignes: list[str], aujourdhui: date | None = None) -> Valeur:
    """La date de prescription suit la formule « <Ville>, le <date> ».

    On écarte les dates de naissance (« Né(e) le ») et les dates impossibles.
    """
    aujourdhui = aujourdhui or date.today()
    candidats = []  # (score, ordre, date)
    for i, ligne in enumerate(lignes):
        n = normaliser(ligne)
        for d, pos in trouver_dates(n):
            avant = n[max(0, pos - 30):pos]
            if re.search(r"\bnee?s?\b|\bne\(e\)|naissance|\bddn\b", avant):
                continue
            if d > aujourdhui + timedelta(days=2) or d < aujourdhui - timedelta(days=3 * 365):
                continue
            if re.search(r"[a-z]\s*,\s*le\s*$", avant):
                score = 3
            elif re.search(r"\ble\s*$", avant):
                score = 2
            else:
                score = 1
            candidats.append((score, i, d))
    if not candidats:
        return Valeur(None, False, "date de prescription introuvable")
    meilleur = max(c[0] for c in candidats)
    retenus = sorted({c[2] for c in candidats if c[0] == meilleur})
    d = min((c for c in candidats if c[0] == meilleur), key=lambda c: c[1])[2]
    if meilleur == 3 and len(retenus) == 1:
        return Valeur(d, True)
    if meilleur == 3:
        return Valeur(d, False, "plusieurs dates « Ville, le … » différentes")
    return Valeur(d, False, "date trouvée sans la formule « Ville, le … »")


def annee_validite(lignes: list[str]) -> Valeur:
    """Année de la « Période de validité » d'une carte ou attestation de mutuelle."""
    norm = [normaliser(l) for l in lignes]
    zones = []
    for i, n in enumerate(norm):
        if "validit" in n:
            zones.append(" ".join(norm[i:i + 3]))
    if not zones:
        zones = [n for n in norm if re.search(r"\bdu\b.*\bau\b", n)]
    for zone in zones:
        dates = [d for d, _ in trouver_dates(zone)]
        partiel = re.search(r"\bau\s*\d{1,2}\s?/\s?\d{1,2}\b(?!\s?/)", zone)
        if len(dates) >= 2:
            a1, a2 = dates[0].year, dates[1].year
            if a1 == a2:
                return Valeur(a1, True)
            return Valeur(a1, False, f"période à cheval sur deux années ({a1}-{a2})")
        if len(dates) == 1:
            if partiel:  # « 01/01/2026 au 31/12 » : fin coupée sur la photo
                return Valeur(dates[0].year, True)
            return Valeur(dates[0].year, False, "une seule date de validité lue")
    return Valeur(None, False, "période de validité introuvable")


# ---------------------------------------------------------------- patient

CIVILITES = {
    "madame": "MME", "mme": "MME", "mademoiselle": "MME", "mlle": "MME",
    "monsieur": "M", "mr": "M", "m.": "M",
}
_CIV_RE = re.compile(r"(?<![a-z])(madame|mademoiselle|monsieur|mme|mlle|mr|m\.)(?![a-z])\s*")
_COUPURE = re.compile(r"\b(nee?s?|ne\(e\)|date de naissance|age|ddn|n[°o]|secu|nir|adresse|tel)\b|\d|\(")

MOTS_EXCLUS = {
    # colonnes et mots fréquents sur les attestations de mutuelle
    "phar", "pharma", "med", "mede", "svil", "cste", "tran", "hosp", "exte", "opti",
    "audi", "depr", "phno", "phco", "phor", "opau", "dent", "kais", "pec", "sp", "oc",
    "se", "gg", "roc", "is", "rang", "typ", "conv", "date", "naissance", "nom",
    "prenom", "beneficiaire", "beneficiaires", "assure", "social", "tiers", "payant",
    "reseau", "conventionne", "operateur", "code", "cle", "nss", "du", "de", "la",
    "le", "et", "rg", "ss", "amc", "csr", "contrat",
    # en-têtes d'ordonnance
    "docteur", "dr", "ordonnance", "patient", "patiente",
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
    return [m for m in re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'\-]*", segment)
            if sans_accents(m).lower() not in MOTS_EXCLUS]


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


def patient_ordonnance(lignes: list[str]) -> Patient:
    for i, ligne in enumerate(lignes):
        n = sans_accents(ligne).lower()
        if re.search(r"\b(docteur|dr)\b", n):
            continue
        m = _CIV_RE.search(n)
        if not m:
            continue
        civ = CIVILITES[m.group(1)]
        reste = _segment_patient(ligne[m.end():])
        mots = _mots(reste)
        if not mots and i + 1 < len(lignes):  # nom écrit sur la ligne suivante
            mots = _mots(_segment_patient(lignes[i + 1]))
        if not mots:
            continue
        # « Monsieur Jean DUPONT » : prénom puis nom dans un courrier de médecin
        p = separer_nom_prenom(mots, ordre_nom_dabord=False)
        p.civilite = civ
        return p
    # Repli : la ligne juste avant « Né(e) le … »
    for i, ligne in enumerate(lignes[1:], start=1):
        if re.match(r"\s*(nee?|ne\(e\))\s+le\b", sans_accents(ligne).lower()):
            mots = _mots(_segment_patient(lignes[i - 1]))
            if 2 <= len(mots) <= 4:
                p = separer_nom_prenom(mots, ordre_nom_dabord=True)
                p.fiable = False
                p.raison = "nom trouvé sans civilité (au-dessus de « Né(e) le »)"
                return p
    return Patient(raison="patient introuvable (pas de Madame/Monsieur)")


def patient_mutuelle(lignes: list[str], patients_connus: set[str] | None = None) -> Patient:
    """Bénéficiaire(s) listés sous l'en-tête « Nom - Prénom » / « Bénéficiaire »."""
    debut = None
    for i, l in enumerate(lignes):
        n = normaliser(l)
        if ("nom" in n and "prenom" in n) or "beneficiaire" in n:
            debut = i
            break
    if debut is None:
        return Patient(raison="tableau des bénéficiaires introuvable")
    candidats: list[list[str]] = []
    for l in lignes[debut + 1:debut + 10]:
        mots = [m for m in _mots(_segment_patient(l)) if len(m) >= 2]
        if len(mots) >= 2 and sum(_est_majuscule(m) for m in mots) >= 1:
            candidats.append(mots)
    textes = [" ".join(c) for c in candidats]
    if not candidats:
        return Patient(raison="aucun bénéficiaire lisible")
    if len(candidats) > 1:
        if patients_connus:
            connus = [c for c in candidats
                      if normaliser(" ".join(c)) in patients_connus
                      or normaliser(" ".join(reversed(c))) in patients_connus]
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
