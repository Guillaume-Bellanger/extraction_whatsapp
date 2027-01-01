# Classement des ordonnances et mutuelles reçues par WhatsApp

Application Windows 11 destinée à une infirmière libérale. Les photos et PDF postés dans le
groupe WhatsApp du cabinet arrivent sur le PC. L'application les trie, les convertit en PDF,
les renomme et les range.

| Type | Nom du fichier |
|---|---|
| Ordonnance | `NOM_PRENOM_AAAA-MM-JJ.pdf` (sans prénom : `NOM_MME_…` / `NOM_M_…`) |
| Mutuelle | `NOM_PRENOM_AAAA.pdf` (année de la période de validité) |

En cas de doute, le document va dans `A_VERIFIER` : on préfère demander que se tromper.

Doublons :

| Cas | Détection | Traitement |
|---|---|---|
| Même fichier | empreinte SHA-256 | ignoré |
| Même image recompressée par WhatsApp | empreinte visuelle (dHash) **et** texte quasi identique | ignoré |
| Autre photo du même document | même nom proposé et texte très proche | à vérifier |
| Deux documents différents, même patient, même jour | même nom, texte différent | classé avec le suffixe `_2` |

Femmes mariées : le fichier porte le **nom d'usage** seul, même quand le nom de naissance est
indiqué (« Madame MERCIER née LAMBERT Suzanne » → `MERCIER_SUZANNE_2026-12-28.pdf`).
Date d'une ordonnance : la date imprimée par le médecin (« Ville, le … », « Le 28-12-2026 10.30 »).

## Reprise de l'historique

Double-clic sur `C:\GestionPatients\Application\reprendre_historique.bat` (date de départ :
01/01/2024 ; une autre date peut être passée en argument, ex. `reprendre_historique.bat 2025-01-01`).
Les fichiers reçus depuis cette date et encore présents dans `Entree` sont lus ; ordonnances et
mutuelles arrivent dans la fenêtre de validation au fur et à mesure, les transmissions sont
rangées directement. Plusieurs heures possibles : laisser le PC allumé et branché.
Avancement : menu de l'icône, ligne « Lecture en cours : N / total ».
Les fichiers déjà traités (journal) ne sont jamais relus.

### Tout ranger sans validation

Double-clic sur `C:\GestionPatients\Application\classer_sans_validation.bat` : **tous** les
documents encore en attente sont rangés d'un coup, sans vérification, dans
`Documents\Ordonnances\AAAA\` ou `Documents\Mutuelles\AAAA\`, sous le nom proposé suivi de
« (non vérifié) ». Nom ou date non lus : `A_RENOMMER_<date de réception>`. Type inconnu :
`Documents\Historique non trié\AAAA\`. Rien n'est supprimé. Ces documents ne servent pas de
référence pour reconnaître les patients ; les documents reçus ensuite passent par la validation.

### Remettre en validation

`remettre_en_validation.bat` annule `classer_sans_validation.bat` : les documents rangés
« (non vérifié) », « A_RENOMMER » ou dans « Historique non trié » reviennent dans la fenêtre.
Ils sont relus depuis la photo d'origine (long : plusieurs secondes par document) ; si le
rangement automatique est activé, les documents sûrs sont rangés, les autres attendent la
validation. Un fichier renommé ou déplacé à la main entre-temps est laissé où il est.

### Rangement automatique des documents sûrs

Double-clic sur `activer_rangement_auto.bat` (revenir en arrière : `activer_rangement_auto.bat non`).
Un document est « sûr » quand son patient a déjà été validé et que tout a été lu sans doute ;
il est alors rangé sans passer par la fenêtre et noté dans
`Historique\ranges_sans_verification.txt`. Les autres documents restent à valider.

## Rangement par année

Ordonnances et mutuelles sont rangées dans un sous-dossier par année (année de l'ordonnance,
année de validité de la mutuelle). Transmissions : année de réception. Les fichiers posés directement dans
`Ordonnances`, `Mutuelles` ou `Transmissions` (anciens classements, dépôts à la main) y sont
déplacés à chaque vérification.

## Patients déjà validés

Chaque patient validé une fois (nom + prénom) est reconnu ensuite dans le texte des
nouveaux documents, même sans « Madame » ni « Nom : ». Dès qu'elle valide un patient,
ses autres documents en attente reçoivent la bonne proposition.
Classement automatique : seulement pour un patient déjà validé, lu par les règles ou, pour une
ordonnance, reconnu dans le texte (choix de l'infirmière : nom et prénom justes 101 fois sur
101). Il faut aussi une date sûre et, pour une ordonnance, la mention « ordonnance »,
« prescription » ou un soin infirmier.
Bouton « Ranger d'un coup les N documents sûrs » (fenêtre de validation) : apparaît quand le
bilan cumulé depuis la version 2027.01.01.2 compte au moins 50 documents vérifiés, 20 « sûrs »
et aucune erreur parmi eux. Liste des documents rangés ainsi : Historique\ranges_sans_verification.txt.
À la mise à jour, les documents déjà en attente sont relus (plusieurs secondes chacun).

## État du projet

- [x] Spécification
- [x] Synchronisation téléphone → PC (Syncthing-Fork, en sens unique)
- [x] Outil de test OCR (v2 : doublons, diagnostic, export anonymisé) — résultats v2 attendus
- [x] **Application** : surveillance du dossier, PDF, rangement, doublons, fenêtre de validation,
      icône et notifications, lancement au démarrage
- [x] Suivi anonyme des corrections, bilan et critère de passage en automatique
- [x] Mise à jour en un double-clic (`mettre_a_jour.bat`)
- [ ] Réglage de la lecture avec les bilans de corrections (puis classement automatique)
- [ ] Sauvegarde chiffrée sur disque USB
- [ ] Reprise de tout l'historique **depuis le 01/01/2024** (ordonnances, mutuelles, transmissions),
      après la bascule en automatique : aucun classement manuel antérieur, donc pas de doublon à
      éviter. Lecture en une ou plusieurs nuits ; seuls les documents douteux passent par la fenêtre.
      **D'ici là, ne pas supprimer les anciennes photos de `Entree`** : ce sont elles qui seront reprises.

## Installation de l'application

1. Python installé (voir « Outil de test » ci-dessous).
2. Dépôt téléchargé (**Code → Download ZIP**) et dézippé n'importe où, par exemple dans Téléchargements.
3. Double-clic sur **`installer.bat`** dans le dossier dézippé. Il :
   - arrête l'application si elle tourne déjà ;
   - copie le programme dans `C:\GestionPatients\Application` (sans photo ni PDF) ;
   - prépare Python et les composants ;
   - crée `C:\GestionPatients\` (Entree, Documents, Historique) ;
   - lance l'application à chaque ouverture de session ;
   - crée le raccourci **« Documents a verifier »** sur le Bureau.
4. Dans Syncthing, deux partages du téléphone (« Envoyer uniquement ») vers le PC (« Réception seulement ») :
   - `…/WhatsApp/Media/WhatsApp Images` → `C:\GestionPatients\Entree\WhatsApp Images`
   - `…/WhatsApp/Media/WhatsApp Documents` → `C:\GestionPatients\Entree\WhatsApp Documents`

   WhatsApp ne classe pas par conversation : les médias de toutes les conversations arrivent,
   y compris `Private` (groupes dont la « visibilité des médias » est désactivée, comme celui du
   cabinet) et `Sent`. L'application trie par le contenu ; rien n'est jamais supprimé du téléphone.

Le dossier dézippé peut ensuite être supprimé.

### Mise à jour

1. Télécharger la nouvelle version (**Code → Download ZIP** ; le dépôt est privé : être connecté
   à GitHub, ou télécharger sur un autre PC et copier le ZIP par clé USB).
2. Dézipper, puis double-clic sur **`mettre_a_jour.bat`**.

L'application est fermée proprement (elle finit le fichier en cours), le programme est remplacé,
les composants sont mis à jour, puis elle redémarre. **Rien n'est perdu** : documents, documents
en attente, journal, suivi des corrections et réglages restent dans `C:\GestionPatients`.
La première fois, si l'application installée est une version sans commande d'arrêt, elle est
arrêtée de force au bout de 20 secondes.

Seuls les fichiers reçus **à partir du jour de l'installation** sont traités (réglage
`traiter_depuis` dans `C:\GestionPatients\config.json`).

### Utilisation au quotidien

- L'application tourne en arrière-plan : icône bleue près de l'horloge.
- Elle regarde les nouveaux fichiers :
  - **à l'ouverture du PC**, après un démarrage comme après une sortie de veille ou de veille
    prolongée, avec **3 minutes de délai** le temps que Syncthing recopie les photos
    (réglages `verifier_a_l_ouverture`, `delai_apres_ouverture_minutes`) ;
  - **chaque jour à 19:00** si le PC est allumé (`heure_verification`, vide pour désactiver) ;
  - à la demande : menu de l'icône « Vérifier les nouveaux fichiers maintenant ».
- Après chaque vérification, s'il reste des documents à valider (nouveaux ou laissés « plus tard »),
  une notification s'affiche (« Document à vérifier »), **sans aucun nom**.
- Ne pas déplacer ni renommer à la main les fichiers de `A_VERIFIER` : passer par la fenêtre.
- Clic sur l'icône (ou sur le raccourci du Bureau) : la fenêtre montre la photo et le nom proposé.
  **Entrée** pour valider, ou corriger les champs avant. **Échap** pour plus tard.
- Boutons : « Ni ordonnance ni mutuelle : supprimer », et « C'est un doublon » quand l'application
  pense avoir déjà reçu le document.

Tant que la lecture n'est pas assez fiable, **tout passe par cette fenêtre** (réglage
`validation_systematique`). Rien n'est rangé sous un nom que personne n'a vu.

### Suivi des corrections et passage en automatique

Chaque validation dans la fenêtre est comparée à ce que l'application avait proposé :
type, nom, prénom (ou Madame/Monsieur), date ou année. Seul **le fait que c'était juste ou faux**
est noté (table `corrections` du journal), jamais les valeurs. Pour un document mal lu, on garde
aussi sa mise en page anonyme (noms → `Xxx`, chiffres → `9`).

Menu de l'icône **« Bilan de lecture (anonyme) »** :
- « Copier le bilan » : taux de noms exacts, erreurs les plus fréquentes, raisons de doute ;
- « Copier la structure des documents mal lus » : pour corriger les règles de lecture.

Les deux peuvent être envoyés par e-mail : ni nom de patient, ni date de soin.
(En ligne de commande : `python -m gestion_patients --bilan` ou `--structures`.)

Le bilan indique ce qui se serait passé en classement automatique, et dit **« OUI »** quand :
au moins **50 documents** vérifiés et **20** qui auraient été rangés seuls, **sans aucune erreur**
parmi ces derniers (mauvais nom, ou photo rangée alors que ce n'était pas un document).
On passe alors `validation_systematique` à `false` dans `config.json` : les documents sûrs sont
rangés seuls, les douteux continuent d'arriver dans la fenêtre.

Après une mise à jour des règles, double-cliquer sur **`reevaluer.bat`**
(dans `C:\GestionPatients\Application`) : les ordonnances et mutuelles déjà validées sont relues
avec les nouvelles règles, et un bilan anonyme est écrit dans
`C:\GestionPatients\Historique\reevaluation.txt`. Résultat optimiste (règles corrigées à partir de
ces mêmes documents) : la vraie mesure reste le bilan des nouveaux documents.

Les statistiques sont comptées **par version** des règles (`gestion_patients/__init__.py`) :
après une mise à jour, le compteur repart de zéro pour mesurer la nouvelle version.

Limite : une photo écartée d'office comme « pas un document » ne passe pas par la fenêtre.
Un vrai document oublié de cette façon n'est pas compté (il reste visible sur le téléphone).

### Ce que fait l'application de chaque fichier reçu

| Fichier | Traitement |
|---|---|
| Photo privée (pas un document) | supprimée d'Entree, **rien n'est conservé** |
| Même fichier déjà reçu | supprimé d'Entree |
| Même image recompressée | doublon : supprimé d'Entree |
| Ordonnance ou mutuelle | original archivé dans `Documents\Originaux`, PDF dans `A_VERIFIER`, fenêtre de validation |
| Après validation | PDF rangé dans `Ordonnances` ou `Mutuelles`, **jamais d'écrasement** (`_2`, `_3`…) |
| Nom commençant par `TRANSMISSIONS` (PDF du groupe) | copié **tel quel** dans `Documents\Transmissions`, sous son nom d'origine, sans validation (`_2` si le nom existe déjà ; même fichier reçu deux fois : gardé une fois) |

D'autres règles du même genre s'ajoutent dans `config.json`, réglage `classer_par_nom`
(début du nom → sous-dossier de `Documents`, majuscules et accents indifférents) :

```json
"classer_par_nom": { "TRANSMISSIONS": "Transmissions" }
```

Le journal (`Historique\journal.db`) ne contient aucun texte de document. Le journal technique
(`Historique\application.log`) ne contient aucun nom de patient.

## Architecture

```
Samsung (WhatsApp, téléchargement auto des médias)
  Android/media/com.whatsapp/WhatsApp/Media/{WhatsApp Images, WhatsApp Documents}
        │ Syncthing-Fork « Envoyer uniquement »
        ▼
PC : C:\GestionPatients\Entree   (« Recevoir uniquement », HORS OneDrive)
        │ application en arrière-plan
        ▼
  lecture (PDF texte ou OCR local) → tri → extraction → PDF → rangement
  C:\GestionPatients\Documents\{Ordonnances, Mutuelles, A_VERIFIER}
```

Tout reste sur le PC : aucune image ni aucun texte n'est envoyé à un service en ligne.
Le moteur OCR (RapidOCR, modèles PP-OCRv6) télécharge ses modèles (~30 Mo) au premier lancement,
puis fonctionne hors ligne.

## Code

| Fichier | Rôle |
|---|---|
| `gestion_patients/ocr.py` | lecture des images et PDF (OCR local, texte des PDF numériques) |
| `gestion_patients/classification.py` | ordonnance / mutuelle / autre, par faisceau d'indices |
| `gestion_patients/extraction.py` | patient, date « Ville, le … », année de validité |
| `gestion_patients/nommage.py` | nom de fichier, jamais d'écrasement |
| `gestion_patients/analyse.py` | enchaînement et décision : classé / à vérifier / ignoré |
| `gestion_patients/doublons.py` | doublons : fichier identique, image recompressée, autre photo du même document |
| `gestion_patients/anonymisation.py` | « squelette » anonyme d'un document (mise en page sans noms ni chiffres) |
| `gestion_patients/config.py` | emplacements et réglages (`config.json`) |
| `gestion_patients/journal.py` | journal SQLite : fichiers vus, documents en attente, patients connus |
| `gestion_patients/pdf.py` | conversion en PDF, déplacement sans écrasement |
| `gestion_patients/traitement.py` | traitement d'un fichier reçu, validation, rejet |
| `gestion_patients/fenetre.py` | fenêtre de validation (Tkinter) |
| `gestion_patients/reevaluation.py` | réévaluation des documents validés avec les règles actuelles |
| `gestion_patients/suivi.py` | suivi anonyme des corrections, bilan, critère de passage en automatique |
| `gestion_patients/application.py` | arrière-plan : surveillance, icône, notifications, instance unique |
| `outil_test.py` | outil de test : rapport HTML local, lecture seule |
| `installer.bat` | installation (ou mise à jour) dans `C:\GestionPatients\Application`, lancement au démarrage |
| `reevaluer.bat` | relit les documents déjà validés avec les règles actuelles (bilan anonyme) |
| `mettre_a_jour.bat` | mise à jour depuis un ZIP dézippé (appelle `installer.bat`) |
| `arreter_application.ps1` | arrêt propre de l'application avant installation |

## Outil de test (étape actuelle)

But : mesurer sur les vrais documents, **sans qu'aucune donnée ne quitte le PC**, combien sont
correctement reconnus et nommés.

L'outil **lit seulement** : il ne modifie, ne déplace et ne supprime aucun fichier.

### Installation (une seule fois)

1. Installer **Python 3.13** : clic droit sur Démarrer → **Terminal**, puis
   `winget install Python.Python.3.13`. Fermer le Terminal ensuite.
2. Télécharger ce dépôt (bouton vert **Code → Download ZIP**) et le dézipper, par exemple dans
   `C:\GestionPatients\Application`. **Pas dans OneDrive.**

### Lancement

Double-cliquer sur **`lancer_test.bat`**, puis répondre aux trois questions :

- dossier à analyser : celui où Syncthing dépose les photos ;
- date de début : par exemple la date d'il y a un mois, pour limiter le nombre de photos ;
- nombre maximum : 200 par défaut.

Le premier lancement installe les composants (quelques minutes). L'analyse prend ensuite
environ 2 à 5 secondes par photo. Le rapport s'ouvre tout seul dans le navigateur.

### Remplir le rapport

1. Pour chaque document détecté : cocher son **vrai type**, puis si le **nom proposé est exactement juste**.
2. Dans **Fichiers ignorés** : cocher seulement ceux qui étaient en fait une ordonnance ou une mutuelle.
3. Pour les **doublons** signalés : indiquer si c'est vraiment le même document.
4. Cliquer sur **Copier le résumé anonyme** : ce texte ne contient que des chiffres, il peut être partagé.
5. Cliquer sur **Export de structure**, relire, puis copier : la mise en page des documents mal lus,
   où chaque mot spécifique devient `Xxx` / `XXX` et chaque chiffre `9`.

Les réponses sont mémorisées dans le navigateur si on ferme la page.

> ⚠️ Le rapport contient des données patients (images, noms). Ne pas l'envoyer, ne pas le mettre
> dans OneDrive, le supprimer à la fin du test (`C:\GestionPatients\rapport_test`).

## Développement

```bash
pip install -r requirements.txt pytest
python -m pytest
```

Les tests n'utilisent que du texte avec des noms fictifs. **Ne jamais committer de document réel**
(le `.gitignore` exclut images, PDF et rapports).
