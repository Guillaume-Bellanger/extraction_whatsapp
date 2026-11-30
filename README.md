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
- [ ] **Outil de test OCR** ← étape actuelle
- [ ] Application de classement (surveillance du dossier, PDF, rangement, notifications, fenêtre de validation)
- [ ] Sauvegarde chiffrée sur disque USB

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
| `outil_test.py` | outil de test : rapport HTML local, lecture seule |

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
