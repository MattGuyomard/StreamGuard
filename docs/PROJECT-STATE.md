# État du projet

- Phase active : **3 — direct (prototype)**, v0.7.0 sur `feat/phase1-static-engine` : exigences sécurité du PC et grand public ([[REQUIREMENTS]]), détection du matériel, choix du moteur, capture d'écran, moteur en direct non viable en l'état ([[BENCHMARKS]]), étude d'installation ([[PACKAGING]]).
- Code : moteur image + moteur vidéo (`src/streamguard/video/`), Test Lab et Video Lab PySide6.
- Tests : 97 tests (`.\run_tests.bat`), voir [[TESTING]]. Benchmarks synthétiques : image 80/80 détectés, 0 fuite ; vidéo 0 fuite sur 96 images, 2-6 i/s en 480×270 selon K ([[BENCHMARKS]]).
- Jeux : un extrait Roblox de 7 s testé : pseudos lisibles 1 540 → 17 couples (0.6.0), pas zéro. Aucune compatibilité revendiquée ([[GAME-PROFILES]]).
- Environnement : Python 3.12.10 (per-user, `py install 3.12`), `.venv` dans le projet, dépendances figées dans `requirements.lock.txt`.
- Prochain jalon : valider image et vidéo sur de vraies captures / vidéos de jeux (fournies par l'utilisateur, hors Git), puis phase 3 (capture directe Windows).
- Blocages : aucun technique. Décisions utilisateur ouvertes : licence du produit (D017).

## Obsidian Sync
Désactivé par l'utilisateur le 2026-12-17 (`docs/.obsidian/core-plugins.json` : `"sync": false`, vérifié).

## Journal
### 2026-12-17 — Claude (0.7.0)
- Exigences permanentes de l'utilisateur (D047). Matériel et moteurs (D048), CUDA isolé dans `.venv-cuda` (D049, 2,1 Go, hors Git), dxcam (D050), moteur en direct (D051), plan d'installation (D052). Commandes : `pytest tests` → 97 passed ; `tools/live_run.py replay` (3 réglages, audit) ; banc CUDA/DirectML/CPU.

### 2026-12-17 — Claude (0.6.0)
- Profilage par étape, tampon d'anticipation (D043), OCR incrémental mesuré et désactivé (D044), alias bornés en largeur et cache (D045), orientation OCR gardée (D046), bugs B014-B015, limite L022. Commandes : `pytest tests` → 90 passed ; vraie vidéo : 17 couples lisibles (27 en 0.5.0), 0,56 i/s ; synthétique : 0 fuite.

### 2026-12-17 — Claude (0.5.0)
- Défauts de la 0.4.0 diagnostiqués sur les données (raison de chaque détection) : « and » appris comme pseudo (Free Rewards), boîtes nom/@id qui se chevauchent (People), variantes OCR. Décisions D037-D042, bugs B012-B013, limites L020-L021. Commandes : `pytest tests` → 86 passed ; vidéo réelle : 27 couples lisibles (41 en 0.4.0), 0,73 i/s.

### 2026-12-17 — Claude (fiabilité, rendu natif)
- Fuites restantes analysées (rotations rapides, petits textes, menu animé) et réduites ; recherche STE/polices/inpainting avec licences ; sprites vérifiés, masques de traits, style par colonne, vérification groupée. Décisions D029-D036, limites L018-L019. Commandes : `pytest tests` → 78 passed ; vidéo réelle : 41 couples lisibles (176 avant).

### 2026-12-17 — Claude (vraie vidéo)
- Extrait Roblox fourni par l'utilisateur (hors Git). Constats et correctifs : OCR natif, mise en page des classements, apprentissage des pseudos, pré-analyse, suivi. Décisions D024-D028, limites L013-L017, bugs B008-B011.

### 2026-12-17 — Claude (phase 2)
- Moteur vidéo hors ligne, Video Lab, audit OCR, `tools/benchmark_video.py`. Décisions D019-D023, limites L009-L012, bugs B006-B007. Voir [[CHANGELOG]] 0.2.0.
- Commandes : `.\run_tests.bat` (58 tests), `tools\benchmark_video.py` (K=2/4/8 : 0 fuite, 2,0/3,6/6,3 i/s).

### 2026-12-17 — Claude (phase 0 et phase 1)
- Branche `feat/phase1-static-engine` créée depuis `main` (sans commit). Aucun push.
- Phase 0 : vérifié la correction des chemins `project-memory` (deux copies identiques) et `README.md` en UTF-8 ; registre des Skills corrigé ; Python 3.15 seul présent → Python 3.12.10 installé pour l'utilisateur via le gestionnaire officiel (`py install 3.12`, lancé dans le terminal). Le gestionnaire d'installation Python s'est mis à jour (26.5) lors d'un `py list --online`.
- Phase 1 : voir [[CHANGELOG]] 0.1.0 et [[ARCHITECTURE]]. Décisions D008-D018 dans [[DECISIONS]].
- Skills utilisées : voir [[SKILLS-REGISTRY]] (journal).
- Commandes : `.\setup.bat` (OK, selfcheck OK), `.\run_tests.bat` (49 passed), `.\benchmark.bat --samples 40`, lancement réel du Test Lab sous Windows (import, OCR, protection : état « protected »).
- Note Git : un `git reset` a retiré du stage la version UTF-16 de `README.md` (le fichier de travail UTF-8 est intact) ; tout le dépôt est non suivi en attendant le premier commit.

### 2026-12-16 — Claude (audit environnement)
- 15 Skills natives identiques dans `.claude/` et `.agents/` ; 4 dépôts externes ; chemins `project-memory` corrigés ; `README.md` réencodé en UTF-8.
