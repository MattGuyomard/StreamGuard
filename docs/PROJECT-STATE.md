# État du projet

- Phase active : **1 — moteur statique**, MVP livré sur la branche `feat/phase1-static-engine` (commitée et poussée, voir [[HANDOFF]]).
- Code : moteur image complet + Test Lab PySide6 (`src/streamguard/`), ≈ 3 600 lignes avec tests et outils.
- Tests : 49/49 réussis le 2026-12-17 (`.\run_tests.bat`). Benchmark synthétique : 80/80 pseudos détectés, 0 fuite, voir [[BENCHMARKS]].
- Jeux : **aucun testé**. Aucune compatibilité revendiquée ([[GAME-PROFILES]]).
- Environnement : Python 3.12.10 (per-user, `py install 3.12`), `.venv` dans le projet, dépendances figées dans `requirements.lock.txt`.
- Prochain jalon : valider le MVP sur de vraies captures de jeux (fournies par l'utilisateur, hors Git), puis phase 2 (vidéo).
- Blocages : aucun technique. Décisions utilisateur ouvertes : licence du produit (D017).

## Obsidian Sync
Désactivé par l'utilisateur le 2026-12-17 (`docs/.obsidian/core-plugins.json` : `"sync": false`, vérifié).

## Journal
### 2026-12-17 — Claude (phase 0 et phase 1)
- Branche `feat/phase1-static-engine` créée depuis `main` (sans commit). Aucun push.
- Phase 0 : vérifié la correction des chemins `project-memory` (deux copies identiques) et `README.md` en UTF-8 ; registre des Skills corrigé ; Python 3.15 seul présent → Python 3.12.10 installé pour l'utilisateur via le gestionnaire officiel (`py install 3.12`, lancé dans le terminal). Le gestionnaire d'installation Python s'est mis à jour (26.5) lors d'un `py list --online`.
- Phase 1 : voir [[CHANGELOG]] 0.1.0 et [[ARCHITECTURE]]. Décisions D008-D018 dans [[DECISIONS]].
- Skills utilisées : voir [[SKILLS-REGISTRY]] (journal).
- Commandes : `.\setup.bat` (OK, selfcheck OK), `.\run_tests.bat` (49 passed), `.\benchmark.bat --samples 40`, lancement réel du Test Lab sous Windows (import, OCR, protection : état « protected »).
- Note Git : un `git reset` a retiré du stage la version UTF-16 de `README.md` (le fichier de travail UTF-8 est intact) ; tout le dépôt est non suivi en attendant le premier commit.

### 2026-12-16 — Claude (audit environnement)
- 15 Skills natives identiques dans `.claude/` et `.agents/` ; 4 dépôts externes ; chemins `project-memory` corrigés ; `README.md` réencodé en UTF-8.
