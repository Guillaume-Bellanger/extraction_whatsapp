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

## État du projet

- [x] Spécification
- [x] Synchronisation téléphone → PC (Syncthing-Fork, en sens unique)
- [x] Outil de test OCR (v2 : doublons, diagnostic, export anonymisé) — résultats v2 attendus
- [x] **Application** : surveillance du dossier, PDF, rangement, doublons, fenêtre de validation,
      icône et notifications, lancement au démarrage
- [ ] Réglage de la lecture avec les résultats du test v2 (puis classement automatique)
- [ ] Sauvegarde chiffrée sur disque USB

## Installation de l'application

1. Python installé (voir « Outil de test » ci-dessous).
2. Dossier du dépôt dézippé dans `C:\GestionPatients\Application` (**hors OneDrive**).
3. Double-clic sur **`installer.bat`**. Il :
   - prépare Python et les composants ;
   - crée `C:\GestionPatients\` (Entree, Documents, Historique) ;
   - lance l'application à chaque ouverture de session ;
   - crée le raccourci **« Documents a verifier »** sur le Bureau.
4. Dans Syncthing sur le PC, faire recevoir les photos WhatsApp dans `C:\GestionPatients\Entree`.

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

### Ce que fait l'application de chaque fichier reçu

| Fichier | Traitement |
|---|---|
| Photo privée (pas un document) | supprimée d'Entree, **rien n'est conservé** |
| Même fichier déjà reçu | supprimé d'Entree |
| Même image recompressée | doublon : supprimé d'Entree |
| Ordonnance ou mutuelle | original archivé dans `Documents\Originaux`, PDF dans `A_VERIFIER`, fenêtre de validation |
| Après validation | PDF rangé dans `Ordonnances` ou `Mutuelles`, **jamais d'écrasement** (`_2`, `_3`…) |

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
| `gestion_patients/application.py` | arrière-plan : surveillance, icône, notifications, instance unique |
| `outil_test.py` | outil de test : rapport HTML local, lecture seule |
| `installer.bat` | installation et lancement au démarrage |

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
