"""Détection des doublons, à trois niveaux.

1. IDENTIQUE : même fichier octet pour octet (empreinte SHA-256).
   → ignoré sans rien demander.
2. VISUEL : même image, mais recompressée ou redimensionnée par WhatsApp
   (photo transférée, renvoyée…). Détecté par une empreinte visuelle (dHash).
   → ignoré sans rien demander.
3. CONTENU : autre photo du même document (reprise sous un autre angle) :
   même nom de fichier proposé ET texte très proche.
   → mis « À vérifier » : ce peut aussi être deux ordonnances différentes
     du même jour pour le même patient (dans ce cas : suffixe _2).
"""

from __future__ import annotations

import re

from PIL import Image

from .texte import normaliser

IDENTIQUE = "identique"
VISUEL = "visuel"
CONTENU = "contenu"

SEUIL_VISUEL = 6        # bits différents sur 64 (0 = images identiques)
SEUIL_VISUEL_TEXTE = 0.75
SEUIL_CONTENU = 0.80    # part de mots communs entre les deux textes


def empreinte_visuelle(image: Image.Image) -> int:
    """dHash 64 bits : compare chaque pixel à son voisin sur une image réduite 9x8."""
    petite = image.convert("L").resize((9, 8), Image.LANCZOS)
    px = list(petite.tobytes())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (px[y * 9 + x] > px[y * 9 + x + 1])
    return bits


def distance(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def mots(lignes: list[str]) -> set[str]:
    return {m for m in re.findall(r"[a-z0-9]{3,}", normaliser(" ".join(lignes)))}


def similarite(a: list[str], b: list[str]) -> float:
    ma, mb = mots(a), mots(b)
    if not ma or not mb:
        return 0.0
    return len(ma & mb) / len(ma | mb)


def comparer(a, b) -> tuple[str | None, float]:
    """Compare deux résultats d'analyse. Renvoie (type de doublon ou None, similarité du texte)."""
    if a.empreinte and a.empreinte == b.empreinte:
        return IDENTIQUE, 1.0
    if a.dhash is not None and b.dhash is not None and distance(a.dhash, b.dhash) <= SEUIL_VISUEL:
        # Deux ordonnances différentes du même médecin, posées sur la même table, peuvent
        # se ressembler en miniature : on exige aussi que le texte lu soit quasi identique,
        # sinon un vrai document serait ignoré à tort.
        s = similarite(a.lignes, b.lignes)
        if s >= SEUIL_VISUEL_TEXTE:
            return VISUEL, s
    if a.nom_propose and a.nom_propose == b.nom_propose:
        s = similarite(a.lignes, b.lignes)
        if s >= SEUIL_CONTENU:
            return CONTENU, s
        return None, s
    return None, 0.0
