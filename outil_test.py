"""Outil de test : analyse un dossier de photos/PDF WhatsApp et produit un rapport HTML local.

Il NE MODIFIE, NE DÉPLACE et NE SUPPRIME AUCUN fichier : il lit seulement.
Le rapport contient des données patients : il reste sur le PC (hors OneDrive),
et doit être supprimé une fois le test terminé. Seul le « résumé anonyme »
(des pourcentages) peut être partagé.

Usage :
    python outil_test.py "C:\\GestionPatients\\Entree" --depuis 2026-11-01
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import os
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

from gestion_patients.analyse import A_VERIFIER, CLASSE, ERREUR, IGNORE, Resultat, analyser, decider
from gestion_patients.ocr import EXTENSIONS_ACCEPTEES, MoteurOCR, charger_pages
from gestion_patients.texte import normaliser

NOM_WHATSAPP = re.compile(r"-(20\d{6})-WA\d+", re.IGNORECASE)  # IMG-20261130-WA0012.jpg


def date_reception(chemin: Path) -> date:
    m = NOM_WHATSAPP.search(chemin.name)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d").date()
        except ValueError:
            pass
    return date.fromtimestamp(chemin.stat().st_mtime)


def lister(dossier: Path, depuis: date | None, maximum: int | None) -> list[Path]:
    fichiers = [p for p in dossier.rglob("*")
                if p.is_file() and p.suffix.lower() in EXTENSIONS_ACCEPTEES
                and not p.name.startswith(".")
                and ".stfolder" not in p.parts and ".stversions" not in p.parts]
    if depuis:
        fichiers = [p for p in fichiers if date_reception(p) >= depuis]
    fichiers.sort(key=lambda p: (date_reception(p), p.name), reverse=True)
    return fichiers[:maximum] if maximum else fichiers


def miniature(chemin: Path, cote: int) -> str:
    try:
        img = charger_pages(chemin)[0]
        img.thumbnail((cote, cote))
        tampon = io.BytesIO()
        img.save(tampon, "JPEG", quality=75)
        return "data:image/jpeg;base64," + base64.b64encode(tampon.getvalue()).decode()
    except Exception:
        return ""


def avertir_onedrive(*chemins: Path) -> None:
    for c in chemins:
        if "onedrive" in str(c.resolve()).lower():
            print(f"\n  ATTENTION : {c} est dans OneDrive.\n"
                  "  Tout ce qui s'y trouve est envoyé sur les serveurs de Microsoft.\n"
                  "  Pour des documents patients, utilisez un dossier hors OneDrive,\n"
                  "  par exemple C:\\GestionPatients\\.\n")


# ------------------------------------------------------------------ rapport

LIBELLES_STATUT = {CLASSE: "Classé automatiquement", A_VERIFIER: "À vérifier",
                   IGNORE: "Ignoré (pas un document)", ERREUR: "Erreur de lecture"}


def e(s) -> str:
    return html.escape("" if s is None else str(s))


def carte_document(i: int, r: Resultat) -> str:
    champs = []
    if r.type == "ordonnance":
        champs.append(("Date de prescription", r.date.strftime("%d/%m/%Y") if r.date else "—"))
    else:
        champs.append(("Année de validité", r.annee or "—"))
    champs[0:0] = [("Nom", r.nom or "—"), ("Prénom", r.prenom or (r.civilite and f"({r.civilite})") or "—")]
    if len(r.candidats) > 1:
        champs.append(("Bénéficiaires lus", " / ".join(r.candidats)))
    lignes_champs = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in champs)
    raisons = "".join(f"<li>{e(x)}</li>" for x in r.raisons)
    return f"""
<article class="doc" data-i="{i}" data-type="{e(r.type)}" data-statut="{e(r.statut)}">
  <a class="vignette" href="{e(r.chemin.as_uri())}" target="_blank" title="Ouvrir le fichier d'origine">
    <img loading="lazy" src="{miniature(r.chemin, 900)}" alt="">
  </a>
  <div class="infos">
    <div class="entete">
      <span class="badge {e(r.statut)}">{e(LIBELLES_STATUT[r.statut])}</span>
      <span class="type">{e(r.type.capitalize())}</span>
      <span class="discret">{e(r.chemin.name)} · {r.duree:.1f} s</span>
    </div>
    <p class="propose">{e(r.nom_propose) if r.nom_propose else '<em>aucun nom proposé</em>'}</p>
    <table>{lignes_champs}</table>
    {f'<ul class="raisons">{raisons}</ul>' if raisons else ''}
    <fieldset>
      <legend>Vrai type du document</legend>
      <label><input type="radio" name="t{i}" value="ordonnance">Ordonnance</label>
      <label><input type="radio" name="t{i}" value="mutuelle">Mutuelle</label>
      <label><input type="radio" name="t{i}" value="autre">Autre chose</label>
    </fieldset>
    <fieldset class="q-nom">
      <legend>Le nom proposé est-il exactement juste ?</legend>
      <label><input type="radio" name="n{i}" value="oui">Oui</label>
      <label><input type="radio" name="n{i}" value="non">Non</label>
      <label><input type="radio" name="n{i}" value="sans">Pas de nom proposé</label>
    </fieldset>
    <details><summary>Texte lu ({len(r.lignes)} lignes)</summary><pre>{e(chr(10).join(r.lignes))}</pre></details>
  </div>
</article>"""


def carte_ignoree(i: int, r: Resultat) -> str:
    return f"""
<label class="ignore" data-i="{i}" data-statut="{e(r.statut)}" title="{e(r.chemin.name)}">
  <img loading="lazy" src="{miniature(r.chemin, 260)}" alt="">
  <span><input type="checkbox" name="m{i}">C'était une ordonnance ou une mutuelle</span>
</label>"""


def generer_rapport(resultats: list[Resultat], sortie: Path, dossier: Path, duree_totale: float) -> Path:
    docs = [(i, r) for i, r in enumerate(resultats) if r.statut in (CLASSE, A_VERIFIER, ERREUR)]
    ignores = [(i, r) for i, r in enumerate(resultats) if r.statut == IGNORE]
    stats = {
        "fichiers": len(resultats),
        "classes": sum(r.statut == CLASSE for r in resultats),
        "a_verifier": sum(r.statut == A_VERIFIER for r in resultats),
        "ignores": len(ignores),
        "erreurs": sum(r.statut == ERREUR for r in resultats),
        "ordonnances": sum(r.type == "ordonnance" for r in resultats),
        "mutuelles": sum(r.type == "mutuelle" for r in resultats),
        "duree_moyenne": round(duree_totale / max(1, len(resultats)), 1),
        "raisons": {},
    }
    for r in resultats:
        for x in r.raisons:
            cle = re.sub(r"\d+", "N", x)
            stats["raisons"][cle] = stats["raisons"].get(cle, 0) + 1
    ident = datetime.now().strftime("%Y%m%d-%H%M%S")
    page = MODELE.format(
        ident=ident,
        date=datetime.now().strftime("%d/%m/%Y %H:%M"),
        dossier=e(dossier),
        stats_json=json.dumps(stats, ensure_ascii=False),
        n_docs=len(docs),
        n_ignores=len(ignores),
        docs="".join(carte_document(i, r) for i, r in docs) or "<p>Aucun document détecté.</p>",
        ignores="".join(carte_ignoree(i, r) for i, r in ignores) or "<p>Aucun fichier ignoré.</p>",
    )
    sortie.mkdir(parents=True, exist_ok=True)
    fichier = sortie / f"rapport_test_{ident}.html"
    fichier.write_text(page, encoding="utf-8")
    return fichier


MODELE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rapport de test OCR</title>
<style>
:root {{ --fond:#f6f7f9; --carte:#fff; --texte:#1d2430; --discret:#667085; --bord:#d9dde4;
  --vert:#1f7a4d; --vert-f:#e5f4ec; --orange:#a35a00; --orange-f:#fdf0dc; --gris-f:#eef0f3; --rouge:#b42318; --rouge-f:#fde8e7;
  --accent:#2557d6; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--fond); color:var(--texte); font:15px/1.45 system-ui,"Segoe UI",sans-serif; }}
main {{ max-width:1100px; margin:0 auto; padding:24px 16px 80px; }}
h1 {{ font-size:22px; margin:0 0 4px; }} h2 {{ font-size:18px; margin:36px 0 12px; }}
.discret {{ color:var(--discret); font-size:13px; }}
.alerte {{ background:var(--rouge-f); color:var(--rouge); border-radius:8px; padding:10px 14px; margin:16px 0; }}
.consigne {{ background:var(--carte); border:1px solid var(--bord); border-radius:8px; padding:12px 16px; }}
.consigne ol {{ margin:6px 0 0; padding-left:20px; }}
#resume {{ position:sticky; top:0; z-index:2; background:var(--carte); border:1px solid var(--bord); border-radius:8px;
  padding:12px 16px; margin:16px 0; display:flex; flex-wrap:wrap; gap:8px 24px; align-items:center; }}
#resume b {{ font-size:18px; }}
button {{ font:inherit; background:var(--accent); color:#fff; border:0; border-radius:6px; padding:8px 14px; cursor:pointer; }}
.doc {{ display:grid; grid-template-columns:minmax(0,320px) minmax(0,1fr); gap:16px; background:var(--carte);
  border:1px solid var(--bord); border-radius:8px; padding:14px; margin-bottom:14px; }}
.doc.repondu {{ border-color:var(--vert); }}
.vignette img {{ width:100%; border-radius:6px; border:1px solid var(--bord); }}
.entete {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; }}
.badge {{ border-radius:999px; padding:2px 10px; font-size:13px; font-weight:600; }}
.badge.classe {{ background:var(--vert-f); color:var(--vert); }}
.badge.a_verifier {{ background:var(--orange-f); color:var(--orange); }}
.badge.erreur {{ background:var(--rouge-f); color:var(--rouge); }}
.type {{ font-weight:600; }}
.propose {{ font-family:Consolas,monospace; font-size:15px; background:var(--gris-f); padding:6px 10px; border-radius:6px; word-break:break-all; }}
table {{ border-collapse:collapse; margin:6px 0; }} th {{ text-align:left; color:var(--discret); font-weight:500; padding:2px 14px 2px 0; }}
.raisons {{ color:var(--orange); margin:6px 0; padding-left:18px; }}
fieldset {{ border:1px solid var(--bord); border-radius:6px; margin:8px 0; padding:6px 10px; }}
legend {{ font-size:13px; color:var(--discret); }}
fieldset label {{ margin-right:14px; white-space:nowrap; cursor:pointer; }}
input {{ margin-right:5px; }}
details pre {{ white-space:pre-wrap; font-size:12px; background:var(--gris-f); padding:8px; border-radius:6px; max-height:260px; overflow:auto; }}
.grille {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:10px; }}
.ignore {{ background:var(--carte); border:1px solid var(--bord); border-radius:8px; padding:6px; font-size:12px; cursor:pointer; }}
.ignore img {{ width:100%; height:150px; object-fit:cover; border-radius:4px; display:block; margin-bottom:4px; }}
.ignore:has(input:checked) {{ border-color:var(--rouge); background:var(--rouge-f); }}
@media (max-width:700px) {{ .doc {{ grid-template-columns:1fr; }} }}
</style></head>
<body><main>
<h1>Rapport de test : lecture des ordonnances et mutuelles</h1>
<p class="discret">Généré le {date} · dossier analysé : {dossier}</p>
<p class="alerte"><b>Contient des données patients.</b> Ne pas envoyer ce fichier, ne pas le mettre dans OneDrive.
Supprimez-le une fois le test terminé. Seul le résumé anonyme (bouton ci-dessous) peut être partagé.</p>
<div class="consigne"><b>Ce qu'il faut faire</b>
<ol><li>Pour chaque document détecté : cochez son vrai type, puis si le nom proposé est exactement juste.</li>
<li>Dans « Fichiers ignorés », cochez seulement ceux qui étaient en fait une ordonnance ou une mutuelle.</li>
<li>Cliquez sur « Copier le résumé anonyme » et collez-le dans la conversation.</li></ol></div>

<div id="resume">
  <span>Documents vérifiés : <b id="r-avancement">0</b></span>
  <span>Type juste : <b id="r-type">–</b></span>
  <span>Nom juste : <b id="r-nom">–</b></span>
  <span>Ratés : <b id="r-rates">0</b></span>
  <button type="button" id="copier">Copier le résumé anonyme</button>
  <span id="copie-ok" class="discret"></span>
</div>

<h2>Documents détectés ({n_docs})</h2>
{docs}
<h2>Fichiers ignorés ({n_ignores})</h2>
<p class="discret">Photos sans rapport avec une ordonnance ou une mutuelle, selon l'outil.</p>
<div class="grille">{ignores}</div>
</main>
<script>
const STATS = {stats_json};
const CLE = "rapport-ocr-{ident}";
const docs = [...document.querySelectorAll(".doc")];
const ignores = [...document.querySelectorAll(".ignore")];
function val(nom) {{ const x = document.querySelector(`input[name="${{nom}}"]:checked`); return x ? x.value : null; }}
function pct(a, b) {{ return b ? Math.round(100 * a / b) + " % (" + a + "/" + b + ")" : "–"; }}
function calculer() {{
  let repondus = 0, typeOk = 0, typeRep = 0, nomOk = 0, nomRep = 0;
  const parStatut = {{}};
  for (const d of docs) {{
    const i = d.dataset.i, t = val("t" + i), n = val("n" + i);
    if (t) {{ typeRep++; if (t === d.dataset.type) typeOk++; }}
    if (n && t !== "autre") {{ nomRep++; if (n === "oui") nomOk++; }}
    const ok = t && (t === "autre" || n);
    d.classList.toggle("repondu", !!ok);
    if (ok) {{
      repondus++;
      const s = d.dataset.statut;
      parStatut[s] = parStatut[s] || {{ total: 0, nom_juste: 0, faux_positif: 0 }};
      parStatut[s].total++;
      if (t === "autre") parStatut[s].faux_positif++;
      else if (n === "oui") parStatut[s].nom_juste++;
    }}
  }}
  const rates = ignores.filter(x => x.querySelector("input").checked).length;
  document.getElementById("r-avancement").textContent = repondus + " / " + docs.length;
  document.getElementById("r-type").textContent = pct(typeOk, typeRep);
  document.getElementById("r-nom").textContent = pct(nomOk, nomRep);
  document.getElementById("r-rates").textContent = rates;
  return {{ repondus, typeOk, typeRep, nomOk, nomRep, rates, parStatut }};
}}
function sauver() {{
  try {{
    const etat = {{}};
    document.querySelectorAll("input:checked").forEach(x => etat[x.name] = x.type === "checkbox" ? true : x.value);
    localStorage.setItem(CLE, JSON.stringify(etat));
  }} catch (_) {{}}
}}
function restaurer() {{
  try {{
    const etat = JSON.parse(localStorage.getItem(CLE) || "{{}}");
    for (const [nom, v] of Object.entries(etat)) {{
      const x = v === true ? document.querySelector(`input[name="${{nom}}"]`)
                           : document.querySelector(`input[name="${{nom}}"][value="${{v}}"]`);
      if (x) x.checked = true;
    }}
  }} catch (_) {{}}
}}
document.addEventListener("change", () => {{ calculer(); sauver(); }});
document.getElementById("copier").addEventListener("click", async () => {{
  const c = calculer();
  const s = STATS;
  const lignes = [
    "RÉSUMÉ ANONYME DU TEST OCR",
    `Fichiers analysés : ${{s.fichiers}} (temps moyen ${{s.duree_moyenne}} s)`,
    `Détectés : ${{s.ordonnances}} ordonnances, ${{s.mutuelles}} mutuelles`,
    `Décision outil : ${{s.classes}} classés auto, ${{s.a_verifier}} à vérifier, ${{s.ignores}} ignorés, ${{s.erreurs}} erreurs`,
    `Vérifiés à la main : ${{c.repondus}}/${{docs.length}}`,
    `Type juste : ${{pct(c.typeOk, c.typeRep)}}`,
    `Nom proposé juste : ${{pct(c.nomOk, c.nomRep)}}`,
    ...Object.entries(c.parStatut).map(([k, v]) => `  - ${{k}} : ${{v.total}} vérifiés, ${{v.nom_juste}} noms justes, ${{v.faux_positif}} n'étaient pas des documents`),
    `Ordonnances/mutuelles ratées (dans les ignorés) : ${{c.rates}}/${{ignores.length}}`,
    "Motifs de vérification :",
    ...Object.entries(s.raisons).map(([k, v]) => `  - ${{k}} : ${{v}}`),
  ];
  const texte = lignes.join("\\n");
  try {{ await navigator.clipboard.writeText(texte); document.getElementById("copie-ok").textContent = "Copié."; }}
  catch (_) {{ prompt("Copiez ce texte :", texte); }}
}});
restaurer(); calculer();
</script>
</body></html>
"""


# ------------------------------------------------------------------ programme


def main() -> int:
    ap = argparse.ArgumentParser(description="Teste la lecture des ordonnances et mutuelles (lecture seule).")
    ap.add_argument("dossier", type=Path, help="dossier où arrivent les photos WhatsApp (sous-dossiers inclus)")
    ap.add_argument("--depuis", default="", help="ne traiter que les fichiers reçus depuis cette date (AAAA-MM-JJ)")
    ap.add_argument("--max", type=int, default=0, help="nombre maximum de fichiers (les plus récents)")
    defaut = Path(r"C:\GestionPatients\rapport_test") if os.name == "nt" else Path("rapport_test")
    ap.add_argument("--sortie", type=Path, default=defaut, help=f"dossier du rapport (défaut : {defaut})")
    a = ap.parse_args()
    a.dossier = a.dossier.expanduser().resolve()

    if not a.dossier.is_dir():
        print(f"Dossier introuvable : {a.dossier}")
        return 1
    depuis = None
    if a.depuis.strip():
        try:
            depuis = date.fromisoformat(a.depuis.strip())
        except ValueError:
            print("Date invalide, format attendu : AAAA-MM-JJ (ex. 2026-11-01)")
            return 1
    avertir_onedrive(a.dossier, a.sortie)

    fichiers = lister(a.dossier, depuis, a.max or None)
    if not fichiers:
        print("Aucune photo ni PDF à analyser avec ces critères.")
        return 1
    print(f"{len(fichiers)} fichier(s) à analyser. Chargement du moteur de lecture…")
    print("(au tout premier lancement, téléchargement des modèles : ~30 Mo)")
    moteur = MoteurOCR()

    resultats: list[Resultat] = []
    connus: set[str] = set()
    debut = time.perf_counter()
    for n, chemin in enumerate(fichiers, 1):
        r = analyser(chemin, moteur, connus)
        if r.type == "ordonnance" and r.nom and r.prenom:
            connus.add(normaliser(f"{r.nom} {r.prenom}"))
        resultats.append(r)
        print(f"  [{n}/{len(fichiers)}] {chemin.name} → {LIBELLES_STATUT[r.statut]} ({r.duree:.1f} s)")
    duree = time.perf_counter() - debut

    # Seconde passe (sans relire les images) : les patients trouvés sur les ordonnances
    # permettent de choisir le bon bénéficiaire sur une carte de mutuelle familiale.
    for i, r in enumerate(resultats):
        if r.type == "mutuelle" and len(r.candidats) > 1 and connus:
            r2 = Resultat(chemin=r.chemin, empreinte=r.empreinte, source=r.source,
                          duree=r.duree, lignes=r.lignes)
            resultats[i] = decider(r2, connus)

    rapport = generer_rapport(resultats, a.sortie, a.dossier, duree)
    print(f"\nRapport créé : {rapport}")
    print("Ouvrez-le dans le navigateur, cochez les réponses, puis copiez le résumé anonyme.")
    if os.name == "nt":
        os.startfile(rapport)  # type: ignore[attr-defined]
    return 0


if __name__ == "__main__":
    sys.exit(main())
