# StreamGuard

Protection locale contre le stream sniping : StreamGuard modifie uniquement l'image destinée aux viewers (pseudos remplacés par « Joueur 01 », « <Joueur> »…, dans un style proche de l'original). Le jeu n'est jamais lu, injecté ni modifié.

> **État : prototype expérimental (version 0.8.4).** Deux parties existent :
> - le **Test Lab** (image statique) : vous choisissez quoi protéger sur une capture importée ;
> - un **moteur en direct expérimental** : rejeu d'une vidéo ou capture de l'écran principal, avec un retard de sortie d'environ 0,7 s, la protection progressive des textes détectés, la compensation des mouvements de caméra et des alias sur les pseudos reconnus. Il s'utilise pour l'instant en ligne de commande (voir « Moteur en direct ») et ne diffuse rien.
>
> Pas encore d'interface finale, d'installateur ni de sortie OBS intégrée. **Aucun jeu n'est déclaré compatible.** Les mesures publiées (`docs/VALIDATION-0.8.4.md`) portent sur deux vidéos de développement et des séquences synthétiques. Dans le doute, le moteur masque : une zone inconnue est couverte, et l'image entière est neutralisée si la protection ne peut pas être garantie.

## Installation (Windows)
Prérequis : Python 3.12 (3.13 ou 3.14 acceptés ; 3.15 pas encore supporté par ONNX Runtime). Si besoin, pour votre utilisateur seulement :
```powershell
py install 3.12
```
Puis, dans le dossier du projet :
```powershell
.\setup.bat
```
Le script crée `.venv`, installe les versions testées (`requirements.lock.txt`), crée `config\streamguard.json` et vérifie les prérequis. Aucun réglage système n'est modifié. Les modèles OCR (PP-OCRv6, Apache-2.0) sont inclus dans le paquet `rapidocr` : rien n'est téléchargé à l'exécution.

## Lancer
```powershell
.\launch.bat
```
Optionnel : `.\launch.bat C:\chemin\capture.png` ouvre directement une image.

## Utiliser le Test Lab
1. **Importer une image…** : l'OCR local se lance automatiquement.
2. Cocher les textes à protéger (ou cliquer sur leur boîte). Les pointillés ambre sont des suggestions ; « Pseudos connus » permet de les déclarer (gardés en mémoire seulement).
3. **Tracer une zone** si l'OCR a manqué un texte.
4. Choisir le remplacement : Joueur 01…, <Joueur>, Anonyme, alias généré, texte personnalisé, masquage opaque.
5. **Protéger la sélection**, puis comparer dans **Avant / après** (glisser depuis la gauche).
6. Lire le **Diagnostic** : méthode, couleurs, police proche, relecture OCR (« passed » = l'original n'est plus lu par l'OCR), temps mesurés.
7. **Exporter l'image protégée…** : seul le résultat protégé est exporté.

## Moteur en direct (expérimental, ligne de commande)
Rejouer une vidéo au rythme réel et écrire la version protégée (rien n'est envoyé ni diffusé) :
```powershell
.venv\Scripts\python tools\live_run.py replay C:\chemin\video.mp4 C:\chemin\protegee.mp4 --delay 0.65 --max-gap 0.5
```
Mesurer sur l'écran principal pendant 15 s (images de sortie jetées, statistiques seulement) :
```powershell
.venv\Scripts\python tools\live_run.py screen --seconds 15
```
Le flux original reste privé : seule la sortie protégée est écrite. Les textes lus ne sont jamais affichés ni enregistrés.

## Tests et mesures
```powershell
.\run_tests.bat
```
```powershell
.\benchmark.bat --samples 40
```

## Documentation
Le coffre Obsidian est dans `docs/` : commencer par `docs/PROJECT-HUB.md`. Limites connues : `docs/BUGS.md`. Licences : `docs/DEPENDENCIES.md`.

## Ce que StreamGuard ne garantit pas
Une sortie sans fuite sur nos tests ne garantit pas l'absence de fuite sur d'autres images : décors, icônes, voix et textes non sélectionnés peuvent encore révéler des informations. Vérifiez toujours un enregistrement local avant de diffuser.
