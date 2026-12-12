"""Particularités des fichiers reçus via WhatsApp et Syncthing."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from .ocr import EXTENSIONS_ACCEPTEES

NOM_WHATSAPP = re.compile(r"-(20\d{6})-WA\d+", re.IGNORECASE)  # IMG-20261130-WA0012.jpg
DOSSIERS_SYNCTHING = {".stfolder", ".stversions"}


def date_reception(chemin: Path) -> date:
    """Date de réception : celle du nom WhatsApp, sinon la date de modification du fichier."""
    m = NOM_WHATSAPP.search(chemin.name)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d").date()
        except ValueError:
            pass
    return date.fromtimestamp(chemin.stat().st_mtime)


def est_candidat(chemin: Path) -> bool:
    """Photo ou PDF complet (pas un fichier temporaire de Syncthing ni un fichier caché)."""
    return (chemin.is_file()
            and chemin.suffix.lower() in EXTENSIONS_ACCEPTEES
            and not chemin.name.startswith((".", "~"))
            and not DOSSIERS_SYNCTHING.intersection(chemin.parts))
