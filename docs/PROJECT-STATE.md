# État du projet

- Phase 3 expérimentale, version 0.8.4, branche `codex/streamguard-v0.8`. Références : 0.8.3 `0a46eb6`, 0.8.2 `b470437`.
- [[VALIDATION-0.8.4]] : ordonnancement OCR, restitution des textes confirmés, mémoire durcie. Textes intacts : Roblox 11–14 %, Rob Run 26 %, séquence indépendante 74–78 %. Images neutres < 20 % sur A et B. Aucune fuite lisible sur les zones contrôlées.
- Validation du direct refusée. Voir [[HANDOFF]].

## Obsidian Sync
Désactivé par l'utilisateur le 2026-12-17 (`docs/.obsidian/core-plugins.json` : `"sync": false`, vérifié).

## Journal
### 2026-12-18 — Claude (0.8.4)
- Revue de l'utilisateur sur `0a46eb6` traitée par mesures. D073–D079. Référence 0.8.3 remesurée dans un arbre détaché. `pytest tests` → 167 passed. Aucune dépendance ajoutée, aucun modèle téléchargé.

### 2026-12-18 — Claude (0.8.3)
- Reprise du travail de Codex. D068–D072. Référence 0.8.2 remesurée avant modification. `pytest tests` → 139 passed. Deux passages par extrait + scènes synthétiques, [[VALIDATION-0.8.3]]. Aucune dépendance ajoutée.

### 2026-12-18 — Codex (0.8.2)
- 134 tests réussis en 129,61 s. D064–D067. Annotations, motifs des écrans neutres, détection des cellules manquantes, confirmation contextuelle de l’interface et suivi local des panneaux. Aucun changement de dépendance.

### 2026-12-18 — Codex (0.8.1)
- 123 tests réussis en 121,69 s. D059 à D063. PP-OCRv6 indépendant, reconnaissance asynchrone, suivi et masquage complémentaire. [[VALIDATION-0.8.1]] contient le protocole et les réserves.

### 2026-12-17 — Codex (0.8.0)
- D053 à D058. Profilage, vérification des providers et essais de rejeu exclusivement locaux. Rendu CPU par fenêtres. Suivi et reconnaissance directe par zones calibrées. Validation générale refusée.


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
