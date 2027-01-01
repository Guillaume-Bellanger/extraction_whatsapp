"""Journal SQLite : ce qui a été vu, traité, classé, et ce qui attend une validation.

Aucun texte de document classé n'est stocké. Pour reconnaître une autre photo du même
document, on garde une « signature » : l'empreinte de chaque mot, illisible.
Seul le texte lu des documents EN ATTENTE est gardé (comme leur PDF dans A_VERIFIER),
pour refaire la proposition quand un patient vient d'être validé ; il disparaît à la
validation ou au rejet.
Les noms des patients n'apparaissent que là où ils sont indispensables (documents
en attente de validation, liste des patients connus), comme dans les noms de fichiers.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from functools import wraps
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS fichiers (
    empreinte    TEXT PRIMARY KEY,   -- SHA-256 du fichier reçu
    dhash        TEXT,               -- empreinte visuelle (hexadécimal)
    signature    TEXT,               -- empreintes des mots (JSON), illisibles
    nom_recu     TEXT,               -- ex. IMG-20261130-WA0012.jpg
    statut       TEXT NOT NULL,      -- ignore / doublon / attente / classe / rejete / erreur
    type         TEXT,
    fichier      TEXT,               -- chemin du PDF (attente ou final)
    nom_propose  TEXT,               -- nom de fichier proposé ou retenu
    doublon_de   TEXT,
    traite_le    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attente (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    empreinte    TEXT NOT NULL,
    pdf          TEXT NOT NULL,      -- PDF provisoire dans A_VERIFIER
    original     TEXT,               -- copie de la photo d'origine
    type         TEXT,
    nom          TEXT, prenom TEXT, civilite TEXT,
    date         TEXT, annee INTEGER,
    raisons      TEXT,               -- JSON
    doublon_de   TEXT,               -- fichier final dont c'est peut-être un doublon
    recu_le      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS corrections (
    -- Suivi anonyme : la proposition était-elle juste ? Aucun nom, aucune date de soin.
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    le             TEXT NOT NULL,      -- date de la vérification
    version        TEXT,               -- version des règles qui avaient fait la proposition
    type_propose   TEXT,
    type_final     TEXT NOT NULL,      -- ordonnance / mutuelle / rejete / doublon
    auto_possible  INTEGER NOT NULL,   -- aurait été rangé seul en classement automatique
    exact          INTEGER NOT NULL,   -- nom de fichier proposé = nom retenu
    erreurs        TEXT,               -- JSON : codes (nom_faux, date_absente…)
    motifs         TEXT,               -- JSON : raisons de doute, sans chiffres
    doublon_signale INTEGER NOT NULL,
    squelette      TEXT                -- JSON : mise en page anonyme, seulement si mal lu
);
CREATE TABLE IF NOT EXISTS patients (
    cle          TEXT PRIMARY KEY    -- « nom prenom » normalisé
);
"""


def signature(lignes: list[str]) -> list[str]:
    from .doublons import mots

    return sorted({hashlib.sha1(m.encode()).hexdigest()[:10] for m in mots(lignes)})


def similarite_signatures(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def _protege(methode):
    """Le journal est utilisé par la surveillance, la fenêtre et l'icône : un appel à la fois."""
    @wraps(methode)
    def enveloppe(self, *args, **kwargs):
        with self._verrou:
            return methode(self, *args, **kwargs)
    return enveloppe


class Journal:
    def __init__(self, chemin: Path):
        self._verrou = threading.RLock()
        self.db = sqlite3.connect(chemin, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._migrer()
        self.db.commit()

    def _migrer(self) -> None:
        """Ajoute les colonnes des versions récentes à une base existante."""
        colonnes = {r[1] for r in self.db.execute("PRAGMA table_info(attente)")}
        for nom, type_ in (("auto_possible", "INTEGER DEFAULT 0"), ("squelette", "TEXT"),
                           ("version", "TEXT"), ("lignes", "TEXT")):
            if nom not in colonnes:
                self.db.execute(f"ALTER TABLE attente ADD COLUMN {nom} {type_}")

    @_protege
    def fermer(self) -> None:
        self.db.close()

    # -------------------------------------------------------------- fichiers

    @_protege
    def connu(self, empreinte: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM fichiers WHERE empreinte = ?", (empreinte,)).fetchone()

    @_protege
    def enregistrer(self, empreinte: str, statut: str, *, dhash: int | None = None,
                    signature_mots: list[str] | None = None, nom_recu: str = "",
                    type_: str | None = None, fichier: str | None = None,
                    nom_propose: str | None = None, doublon_de: str | None = None) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO fichiers VALUES (?,?,?,?,?,?,?,?,?,?)",
            (empreinte, f"{dhash:016x}" if dhash is not None else None,
             json.dumps(signature_mots) if signature_mots is not None else None,
             nom_recu, statut, type_, fichier, nom_propose, doublon_de,
             datetime.now().isoformat(timespec="seconds")))
        self.db.commit()

    @_protege
    def mettre_a_jour(self, empreinte: str, **champs) -> None:
        cles = ", ".join(f"{k} = ?" for k in champs)
        self.db.execute(f"UPDATE fichiers SET {cles} WHERE empreinte = ?", (*champs.values(), empreinte))
        self.db.commit()

    @_protege
    def documents(self) -> list[sqlite3.Row]:
        """Documents retenus (en attente ou classés), pour la recherche de doublons."""
        return self.db.execute(
            "SELECT * FROM fichiers WHERE statut IN ('attente', 'classe', 'classe_non_verifie')").fetchall()

    @_protege
    def non_verifies(self) -> list[sqlite3.Row]:
        """Documents rangés par « classer sans validation »."""
        return self.db.execute("SELECT empreinte, nom_recu, fichier, type FROM fichiers "
                               "WHERE statut = 'classe_non_verifie' ORDER BY traite_le DESC, rowid DESC").fetchall()

    @_protege
    def nom_recu(self, fichier: str) -> str | None:
        r = self.db.execute("SELECT nom_recu FROM fichiers WHERE fichier = ?", (fichier,)).fetchone()
        return r[0] if r else None

    @_protege
    def changer_chemin(self, ancien: str, nouveau: str) -> None:
        """Un fichier classé a été déplacé (rangement par année)."""
        self.db.execute("UPDATE fichiers SET fichier = ? WHERE fichier = ?", (nouveau, ancien))
        self.db.execute("UPDATE attente SET doublon_de = ? WHERE doublon_de = ?", (nouveau, ancien))
        self.db.commit()

    # -------------------------------------------------------------- attente

    @_protege
    def mettre_en_attente(self, **champs) -> int:
        champs.setdefault("recu_le", datetime.now().isoformat(timespec="seconds"))
        if "raisons" in champs:
            champs["raisons"] = json.dumps(champs["raisons"], ensure_ascii=False)
        cles = ", ".join(champs)
        cur = self.db.execute(f"INSERT INTO attente ({cles}) VALUES ({', '.join('?' * len(champs))})",
                              tuple(champs.values()))
        self.db.commit()
        return cur.lastrowid

    @_protege
    def en_attente(self) -> list[dict]:
        lignes = self.db.execute("SELECT * FROM attente ORDER BY id").fetchall()
        res = []
        for l in lignes:
            d = dict(l)
            d["raisons"] = json.loads(d["raisons"] or "[]")
            res.append(d)
        return res

    @_protege
    def attente_existe(self, id_: int) -> bool:
        return self.db.execute("SELECT 1 FROM attente WHERE id = ?", (id_,)).fetchone() is not None

    @_protege
    def modifier_attente(self, id_: int, **champs) -> None:
        if "raisons" in champs:
            champs["raisons"] = json.dumps(champs["raisons"], ensure_ascii=False)
        cles = ", ".join(f"{k} = ?" for k in champs)
        self.db.execute(f"UPDATE attente SET {cles} WHERE id = ?", (*champs.values(), id_))
        self.db.commit()

    @_protege
    def nombre_en_attente(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM attente").fetchone()[0]

    @_protege
    def retirer_attente(self, id_: int) -> None:
        self.db.execute("DELETE FROM attente WHERE id = ?", (id_,))
        self.db.commit()

    # -------------------------------------------------------------- corrections

    @_protege
    def ajouter_correction(self, **champs) -> None:
        champs.setdefault("le", datetime.now().isoformat(timespec="seconds"))
        for cle in ("erreurs", "motifs", "squelette"):
            if isinstance(champs.get(cle), list):
                champs[cle] = json.dumps(champs[cle], ensure_ascii=False)
        cles = ", ".join(champs)
        self.db.execute(f"INSERT INTO corrections ({cles}) VALUES ({', '.join('?' * len(champs))})",
                        tuple(champs.values()))
        self.db.commit()

    @_protege
    def corrections(self) -> list[dict]:
        res = []
        for r in self.db.execute("SELECT * FROM corrections ORDER BY id"):
            d = dict(r)
            d["erreurs"] = json.loads(d["erreurs"] or "[]")
            d["motifs"] = json.loads(d["motifs"] or "[]")
            d["exact"], d["auto_possible"] = bool(d["exact"]), bool(d["auto_possible"])
            d["doublon_signale"] = bool(d["doublon_signale"])
            res.append(d)
        return res

    # -------------------------------------------------------------- patients

    @_protege
    def ajouter_patient(self, cle: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO patients VALUES (?)", (cle,))
        self.db.commit()

    @_protege
    def patients(self) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT cle FROM patients")}
