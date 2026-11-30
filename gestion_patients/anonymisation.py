"""« Squelette » anonyme d'un document, pour comprendre sa mise en page sans le lire.

Tout mot absent d'un vocabulaire administratif générique est remplacé par sa
seule forme (Xxx, XXX ou xxx), et chaque chiffre par 9 :

    « Madame Claire MARTIN, née le 12/03/1951 »  →  « Madame Xxx XXX, née le 99/99/9999 »

Ni nom, ni date, ni médicament, ni ville ne subsistent. Le vocabulaire ne contient
volontairement aucun mot pouvant servir de nom de famille courant.
"""

from __future__ import annotations

import re

from .texte import sans_accents

VOCABULAIRE = set("""
madame monsieur mademoiselle mme mlle mr m enfant bebe patient patiente
nom prenom prenoms naissance usage epouse epoux ne nee nes date fait faite le la les l
de des du d et a au aux en pour par sur avec sans sous dans ou ce cet cette son sa ses
un une deux trois quatre cinq six sept huit neuf dix
ordonnance prescription prescrit prescrite docteur dr pr professeur medecin generaliste
rpps adeli finess am cabinet centre hopital clinique chu chru service consultation
infirmier infirmiere infirmiers infirmieres ide idel diplome diplomee etat
soins soin pansement pansements injection injections prise sang domicile
jours jour fois semaine semaines mois heure heures matin midi soir nuit
tous toutes tout pendant puis si besoin compris dimanche dimanches feries ferie
jusqu jusqu'a cicatrisation renouveler renouvelable
faire pratiquer realiser effectuer
tel telephone fax mail email rue avenue boulevard bd allee chemin place cedex bp
sante mutuelle mutualiste complementaire tiers payant validite periode adherent
beneficiaire beneficiaires contrat attestation carte droits ouverts assure social
amc csr roc rang typ conv code
janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre
janv fev fevr avr juil sept oct nov dec
signature cachet age ans n s e
""".split())


def _forme(mot: str) -> str:
    lettres = [c for c in mot if c.isalpha()]
    if lettres and all(c.isupper() for c in lettres):
        return "XXX"
    if lettres and lettres[0].isupper():
        return "Xxx"
    return "xxx"


def _remplacer(m: re.Match) -> str:
    mot = m.group(0)
    if sans_accents(mot).lower().strip("'-") in VOCABULAIRE:
        return mot
    return _forme(mot)


def squelette(lignes: list[str], max_lignes: int = 45) -> list[str]:
    sortie = []
    for ligne in lignes[:max_lignes]:
        l = re.sub(r"\d", "9", ligne)
        l = re.sub(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'\-]*", _remplacer, l)
        sortie.append(l)
    return sortie
