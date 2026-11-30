"""Lecture du texte d'une photo ou d'un PDF, entièrement en local.

Moteur : RapidOCR (modèles PP-OCRv6, exécutés avec onnxruntime sur le PC).
Aucune image ni aucun texte n'est envoyé sur Internet. Au tout premier
lancement, RapidOCR télécharge ses modèles (environ 30 Mo), puis travaille
hors ligne.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

EXTENSIONS_IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
EXTENSIONS_PDF = {".pdf"}
EXTENSIONS_ACCEPTEES = EXTENSIONS_IMAGES | EXTENSIONS_PDF

# Taille minimale (en pixels) du petit côté de l'image analysée.
# 736 (valeur par défaut de RapidOCR) rate les petits caractères des captures
# d'écran de cartes de mutuelle ; 1200 les lit, pour environ 3 à 5 s par image.
RESOLUTION_DETECTION = 1200

PAGES_PDF_MAX = 3
DPI_PDF = 200


@dataclass
class Ligne:
    """Une ligne de texte reconstituée, avec sa position sur la page."""

    texte: str
    x: float
    y: float
    hauteur: float
    page: int = 0


def charger_pages(chemin: Path) -> list[Image.Image]:
    """Renvoie les pages du document sous forme d'images, bien orientées."""
    if chemin.suffix.lower() in EXTENSIONS_PDF:
        import pymupdf

        pages = []
        with pymupdf.open(chemin) as doc:
            for page in list(doc)[:PAGES_PDF_MAX]:
                pix = page.get_pixmap(dpi=DPI_PDF)
                pages.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
        return pages
    with Image.open(chemin) as img:
        img = ImageOps.exif_transpose(img)
        return [img.convert("RGB")]


def texte_pdf(chemin: Path) -> list[Ligne] | None:
    """Texte d'un PDF « numérique » (sans OCR). None si le PDF n'est qu'une image."""
    import pymupdf

    lignes: list[Ligne] = []
    with pymupdf.open(chemin) as doc:
        for num, page in enumerate(list(doc)[:PAGES_PDF_MAX]):
            for bloc in page.get_text("dict")["blocks"]:
                for l in bloc.get("lines", []):
                    texte = " ".join(s["text"] for s in l["spans"]).strip()
                    if texte:
                        x0, y0, _, y1 = l["bbox"]
                        lignes.append(Ligne(texte, x0, y0 + num * 10_000, y1 - y0, num))
    if sum(len(l.texte) for l in lignes) < 40:
        return None
    return regrouper([(l.texte, l.x, l.y, l.y + l.hauteur, l.x, l.page) for l in lignes])


def regrouper(boites: list[tuple[str, float, float, float, float, int]]) -> list[Ligne]:
    """Regroupe les morceaux de texte situés à la même hauteur en une seule ligne.

    Chaque boîte : (texte, x_min, y_min, y_max, x_tri, page).
    """
    boites = sorted(boites, key=lambda b: (b[5], (b[2] + b[3]) / 2))
    groupes: list[list[tuple]] = []
    for b in boites:
        if groupes:
            dernier = groupes[-1]
            y0 = min(g[2] for g in dernier)
            y1 = max(g[3] for g in dernier)
            h = min(b[3] - b[2], y1 - y0)
            recouvrement = min(y1, b[3]) - max(y0, b[2])
            if b[5] == dernier[0][5] and h > 0 and recouvrement > 0.5 * h:
                dernier.append(b)
                continue
        groupes.append([b])
    lignes = []
    for g in groupes:
        g.sort(key=lambda b: b[4])
        y0 = min(b[2] for b in g)
        y1 = max(b[3] for b in g)
        lignes.append(Ligne(" ".join(b[0] for b in g), g[0][1], y0, y1 - y0, g[0][5]))
    return lignes


class MoteurOCR:
    """Enveloppe de RapidOCR, chargée une seule fois (le chargement prend quelques secondes)."""

    def __init__(self, resolution: int = RESOLUTION_DETECTION):
        from rapidocr import RapidOCR

        self._ocr = RapidOCR(
            params={
                "Det.lang_type": "fr",
                "Rec.lang_type": "fr",
                "Det.limit_side_len": resolution,
                "Global.log_level": "error",
            }
        )

    def lire_image(self, image: Image.Image, page: int = 0) -> list[Ligne]:
        res = self._ocr(image)
        if res.boxes is None or res.txts is None:
            return []
        boites = []
        for box, texte in zip(res.boxes, res.txts):
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            boites.append((texte, min(xs), min(ys), max(ys), min(xs), page))
        return regrouper(boites)

    def lire(self, chemin: Path) -> tuple[list[Ligne], str]:
        """Lit un fichier. Renvoie (lignes, source) avec source = 'pdf-texte' ou 'ocr'."""
        if chemin.suffix.lower() in EXTENSIONS_PDF:
            lignes = texte_pdf(chemin)
            if lignes:
                return lignes, "pdf-texte"
        lignes: list[Ligne] = []
        for num, image in enumerate(charger_pages(chemin)):
            lignes.extend(self.lire_image(image, num))
        return lignes, "ocr"
