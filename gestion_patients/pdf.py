"""Conversion en PDF et déplacement sans écrasement."""

from __future__ import annotations

import io
import shutil
from pathlib import Path

from .nommage import chemin_libre
from .ocr import EXTENSIONS_PDF, charger_pages


def vers_pdf(source: Path, cible: Path) -> Path:
    """Crée un PDF à partir d'une photo (redressée selon l'EXIF) ; copie un PDF tel quel.

    Écrit d'abord dans un fichier temporaire, puis renomme : jamais de PDF à moitié écrit.
    """
    cible.parent.mkdir(parents=True, exist_ok=True)
    temp = cible.with_suffix(".tmp")
    if source.suffix.lower() in EXTENSIONS_PDF:
        shutil.copyfile(source, temp)
    else:
        import pymupdf

        image = charger_pages(source)[0]
        tampon = io.BytesIO()
        image.save(tampon, "JPEG", quality=92)
        doc = pymupdf.open()
        # Page au format de l'image, à 150 dpi : impression correcte sur A4.
        largeur, hauteur = image.width * 72 / 150, image.height * 72 / 150
        page = doc.new_page(width=largeur, height=hauteur)
        page.insert_image(page.rect, stream=tampon.getvalue())
        doc.save(temp, garbage=3, deflate=True)
        doc.close()
    temp.replace(cible)
    return cible


def deplacer_sans_ecraser(source: Path, dossier: Path, nom_fichier: str) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    cible = chemin_libre(dossier, nom_fichier)
    # os.replace ne traverse pas les disques ; shutil.move gère tous les cas.
    shutil.move(str(source), str(cible))
    return cible
