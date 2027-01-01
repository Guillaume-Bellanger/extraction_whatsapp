"""Suivi des corrections : ce que l'application avait proposé, et ce qui a été retenu.

À chaque document traité dans la fenêtre de validation, on note SI la proposition
était juste (type, nom, prénom, date ou année), jamais les valeurs elles-mêmes.
Le bilan qui en sort est anonyme : il peut être copié et envoyé pour améliorer
les règles de lecture.

Il sert aussi à décider quand passer au classement automatique
(réglage « validation_systematique » à false) : voir `avis_bascule`.

Limite : les photos écartées comme « pas un document » ne passent pas par la
fenêtre ; un document oublié de cette façon n'est donc pas compté ici.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date

from . import __version__
from . import classification as cl
from .nommage import normaliser_nom

# Critères de bascule vers le classement automatique (version actuelle des règles).
MIN_DOCUMENTS = 50          # documents réels vérifiés
MIN_AUTOMATIQUES = 20       # dont « auraient été rangés seuls »
ERREURS_TOLEREES = 0        # erreurs parmi ceux-là

ERREURS = {
    "type": "type faux (ordonnance / mutuelle)",
    "nom_absent": "nom non trouvé",
    "nom_faux": "nom faux",
    "inverse": "nom et prénom inversés",
    "prenom_absent": "prénom (ou Madame/Monsieur) non trouvé",
    "prenom_faux": "prénom faux",
    "date_absente": "date de l'ordonnance non trouvée",
    "date_fausse": "date de l'ordonnance fausse",
    "annee_absente": "année de validité non trouvée",
    "annee_fausse": "année de validité fausse",
    "illisible": "illisible ou sans nom de patient (NON LISIBLE)",
}


def _n(s: str | None) -> str:
    return normaliser_nom(s) if s else ""


def motif_anonyme(raison: str) -> str:
    """Les raisons de doute ne contiennent pas de nom ; on retire tout de même les chiffres."""
    if ":" in raison and raison.split(":")[0].strip().isidentifier():   # message d'exception
        return "lecture impossible"
    return re.sub(r"\d+", "N", raison)


def comparer(propose: dict, type_: str, nom: str, prenom: str | None, civilite: str | None,
             date_: date | None, annee: int | None) -> dict:
    """Compare la proposition (ligne de la table « attente ») à la saisie validée.
    Renvoie uniquement des booléens et des codes d'erreur."""
    erreurs = []
    if propose.get("type") != type_:
        erreurs.append("type")

    nom_p, prenom_p = _n(propose.get("nom")), _n(propose.get("prenom"))
    nom_f, prenom_f = _n(nom), _n(prenom)
    if nom_f == "NON" and prenom_f == "LISIBLE":
        # Illisible ou sans nom : rien à lire, ce n'est pas une erreur des règles…
        # sauf si l'application avait proposé un nom avec assurance (compté en automatique).
        return {"exact": False, "erreurs": erreurs + ["illisible"]}
    if nom_p and prenom_p and nom_p == prenom_f and prenom_p == nom_f and nom_p != nom_f:
        erreurs.append("inverse")
    else:
        if not nom_p:
            erreurs.append("nom_absent")
        elif nom_p != nom_f:
            erreurs.append("nom_faux")
        second_p = prenom_p or (propose.get("civilite") or "")
        second_f = prenom_f or (civilite or "")
        if not second_p:
            erreurs.append("prenom_absent")
        elif second_p != second_f:
            erreurs.append("prenom_faux")

    if type_ == cl.ORDONNANCE:
        if not propose.get("date"):
            erreurs.append("date_absente")
        elif date_ is None or propose["date"] != date_.isoformat():
            erreurs.append("date_fausse")
    elif type_ == cl.MUTUELLE:
        if not propose.get("annee"):
            erreurs.append("annee_absente")
        elif propose["annee"] != annee:
            erreurs.append("annee_fausse")
    return {"exact": not erreurs, "erreurs": erreurs}


# ---------------------------------------------------------------------------- bilan

_ERREURS_NOM = {"nom_absent", "nom_faux", "inverse", "prenom_absent", "prenom_faux", "illisible", "type"}


def _pct(a: int, b: int) -> str:
    return f"{a}/{b} ({100 * a // b} %)" if b else "0/0"


def statistiques(corrections: list[dict], version: str = __version__) -> dict:
    lot = [c for c in corrections if c["version"] == version]
    tous = [c for c in lot if c["type_final"] in (cl.ORDONNANCE, cl.MUTUELLE)]
    docs = [c for c in tous if "illisible" not in c["erreurs"]]
    auto = [c for c in lot if c["auto_possible"]]
    # Une erreur « en automatique » : document rangé seul avec un mauvais nom,
    # ou photo rangée alors que ce n'était pas un document (ni un doublon).
    auto_fautifs = [c for c in auto if c["type_final"] == "rejete"
                    or (c["type_final"] in (cl.ORDONNANCE, cl.MUTUELLE) and not c["exact"])]
    return {
        "version": version,
        "total": len(lot),
        "anciennes_versions": len(corrections) - len(lot),
        "documents": docs,
        "illisibles": [c for c in tous if "illisible" in c["erreurs"]],
        "rejetes": [c for c in lot if c["type_final"] == "rejete"],
        "doublons": [c for c in lot if c["type_final"] == "doublon"],
        "auto": auto,
        "auto_fautifs": auto_fautifs,
        "debut": min((c["le"] for c in lot), default=None),
        "fin": max((c["le"] for c in lot), default=None),
    }


def avis_bascule(s: dict) -> tuple[bool, str]:
    n_docs, n_auto, n_err = len(s["documents"]), len(s["auto"]), len(s["auto_fautifs"])
    if n_err > ERREURS_TOLEREES:
        return False, (f"PAS ENCORE : {n_err} document(s) auraient été mal rangés sans vérification. "
                       "Envoyer ce bilan et la structure des documents mal lus pour corriger les règles.")
    if n_docs < MIN_DOCUMENTS or n_auto < MIN_AUTOMATIQUES:
        return False, (f"PAS ENCORE : pas assez de recul ({n_docs}/{MIN_DOCUMENTS} documents vérifiés, "
                       f"{n_auto}/{MIN_AUTOMATIQUES} qui auraient été rangés seuls). Aucune erreur pour l'instant.")
    return True, ("OUI : aucune erreur sur les documents qui auraient été rangés seuls. "
                  "Le classement automatique peut être activé (validation_systematique = false) ; "
                  "les documents douteux continueront d'arriver dans la fenêtre.")


# Depuis cette version, « sûr » veut dire : patient déjà validé ET lu par les règles.
PALIER_SUR = "2027.01.01.2"


def _cle_version(v: str | None) -> tuple:
    return tuple(int(x) for x in (v or "0").split(".") if x.isdigit())


def avis_rangement(corrections: list[dict]) -> tuple[bool, str]:
    """Peut-on ranger d'un coup les documents en attente jugés sûrs ?
    Même critère que la bascule, sur toutes les versions depuis PALIER_SUR."""
    lot = [dict(c, version="cumul") for c in corrections
           if _cle_version(c["version"]) >= _cle_version(PALIER_SUR)]
    return avis_bascule(statistiques(lot, "cumul"))


def bilan_texte(corrections: list[dict], version: str = __version__) -> str:
    s = statistiques(corrections, version)
    docs = s["documents"]
    l = [f"BILAN DE LECTURE (anonyme) — règles version {version}"]
    if s["debut"]:
        l.append(f"Période : du {s['debut'][:10]} au {s['fin'][:10]}")
    if s["anciennes_versions"]:
        l.append(f"({s['anciennes_versions']} vérification(s) faites avec une version précédente, non comptées)")
    l.append("")
    if not s["total"]:
        l.append("Aucun document vérifié depuis la dernière mise à jour.")
        return "\n".join(l)

    tous = docs + s["illisibles"]
    l.append(f"Vérifiés : {s['total']} — ordonnances {sum(c['type_final'] == cl.ORDONNANCE for c in tous)}, "
             f"mutuelles {sum(c['type_final'] == cl.MUTUELLE for c in tous)}, "
             f"pas des documents {len(s['rejetes'])}, doublons {len(s['doublons'])}")
    if s["illisibles"]:
        l.append(f"Illisibles ou sans nom (NON LISIBLE) : {len(s['illisibles'])} — non comptés ci-dessous")
    l.append(f"Nom de fichier proposé exact, sans retouche : {_pct(sum(c['exact'] for c in docs), len(docs))}")
    for t, titre in ((cl.ORDONNANCE, "  ordonnances"), (cl.MUTUELLE, "  mutuelles")):
        lot = [c for c in docs if c["type_final"] == t]
        if lot:
            l.append(f"{titre} : {_pct(sum(c['exact'] for c in lot), len(lot))}")

    erreurs = Counter(e for c in docs for e in c["erreurs"])
    if erreurs:
        l += ["", "Corrections faites :"]
        l += [f"  {n:>3} × {ERREURS[e]}" for e, n in erreurs.most_common()]

    if s["rejetes"]:
        par_type = Counter(c["type_propose"] or "type inconnu" for c in s["rejetes"])
        l += ["", "Photos retenues à tort (pas des documents) : "
              + ", ".join(f"{n} lue(s) comme {t}" for t, n in par_type.items())]

    if s["doublons"] or any(c["doublon_signale"] for c in docs):
        l += ["", f"Doublons : {len(s['doublons'])} supprimé(s), dont "
              f"{sum(c['doublon_signale'] for c in s['doublons'])} signalé(s) par l'application ; "
              f"{sum(1 for c in s['documents'] if c['doublon_signale'])} signalé(s) à tort"]

    lot_motifs = s["documents"] + s["rejetes"]
    motifs = Counter(m for c in lot_motifs for m in set(c["motifs"]))
    if motifs:
        l += ["", "Raisons de doute les plus fréquentes (et part des propositions quand même justes) :"]
        for m, n in motifs.most_common(10):
            avec = [c for c in lot_motifs if m in c["motifs"] and c["type_final"] != "rejete"]
            justes = sum(1 for c in avec if c["exact"])
            noms = sum(1 for c in avec if not set(c["erreurs"]) & _ERREURS_NOM)
            l.append(f"  {n:>3} × {m} — {100 * justes // n} % justes"
                     + (f" (nom et prénom justes : {100 * noms // len(avec)} %)" if avec else ""))

    l += ["", f"Si le classement automatique avait été activé : {len(s['auto'])} document(s) "
          f"sur {s['total']} auraient été rangés sans vérification, "
          f"dont {len(s['auto_fautifs'])} avec une erreur."]
    _, avis = avis_bascule(s)
    l += [f"Passer en automatique ? {avis}", "",
          "Limite : les photos écartées d'office (pas un document) ne sont pas comptées ;",
          "un document oublié de cette façon reste visible seulement sur le téléphone."]
    return "\n".join(l)


def _echantillon(lot: list[dict], maximum: int) -> list[dict]:
    """D'abord les documents qui auraient été rangés seuls avec une erreur (les plus
    graves), puis un document par type d'erreur à tour de rôle, les plus récents d'abord."""
    graves = [c for c in reversed(lot) if c["auto_possible"]][:maximum // 2]
    groupes: dict[str, list[dict]] = {}
    for c in reversed(lot):
        if c not in graves:
            cle = (c["type_final"], tuple(c["erreurs"]))
            groupes.setdefault(str(cle), []).append(c)
    choisis = list(graves)
    while len(choisis) < maximum and any(groupes.values()):
        for g in groupes.values():
            if g and len(choisis) < maximum:
                choisis.append(g.pop(0))
    return choisis


def structures_texte(corrections: list[dict], version: str = __version__, maximum: int = 30) -> str:
    """Mise en page anonyme (squelette) d'un échantillon varié de documents mal lus."""
    lot = [c for c in corrections if c["version"] == version and c["squelette"]
           and c["type_final"] != "doublon" and not (c["exact"] and c["type_final"] != "rejete")]
    if not lot:
        return "Aucun document mal lu à transmettre."
    lot = _echantillon(lot, maximum)
    blocs = [f"STRUCTURE DES DOCUMENTS MAL LUS (anonyme) — règles version {version}",
             "Noms, dates et chiffres sont remplacés : Xxx / XXX / xxx et 9.", ""]
    for i, c in enumerate(lot, 1):
        if c["type_final"] == "rejete":
            entete = f"proposé {c['type_propose'] or '?'} — en fait pas un document"
        else:
            entete = (f"proposé {c['type_propose'] or '?'} — en fait {c['type_final']} — "
                      + (", ".join(ERREURS[e] for e in c["erreurs"]) or "exact"))
        if c["auto_possible"]:
            entete += " — AURAIT ÉTÉ RANGÉ SEUL"
        blocs.append(f"=== Document {i} : {entete}")
        blocs += json.loads(c["squelette"])
        blocs.append("")
    return "\n".join(blocs)
