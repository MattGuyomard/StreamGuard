# Relais Claude ↔ Codex

## Dernier relais
- Date et agent : 2026-12-17, Claude.
- Branche / commit : `feat/phase1-static-engine`, premier commit poussé sur `origin/feat/phase1-static-engine` (identité Git locale au dépôt).
- Tâche et statut : phase 0 terminée ; phase 1 (MVP statique) implémentée, testée sur fixtures synthétiques, non validée sur captures de jeux réels.
- Fichiers créés : `pyproject.toml`, `requirements*.txt`, `requirements.lock.txt`, `setup.bat`, `launch.bat`, `run_tests.bat`, `benchmark.bat`, `src/streamguard/**`, `tests/**`, `tools/benchmark_static.py`, `assets/fonts/` (vide), `docs/DEPENDENCIES.md`. Modifiés : `.gitignore`, docs (`ARCHITECTURE`, `BENCHMARKS`, `BUGS`, `CHANGELOG`, `DECISIONS`, `GAME-PROFILES`, `HANDOFF`, `PROJECT-HUB`, `PROJECT-STATE`, `REQUIREMENTS`, `ROADMAP`, `SKILLS-REGISTRY`, `TESTING`), `README.md`. Générés, ignorés : `.venv/`, `config/streamguard.json`, `logs/`, `benchmarks/results/`.
- Commandes et résultats : `.\setup.bat` → selfcheck OK ; `.\run_tests.bat` → 49 passed (~20 s) ; `.\benchmark.bat --samples 40` → 80/80 détectés, 0 fuite ([[BENCHMARKS]]).
- Hypothèses et limites : [[BUGS]] L001-L008. Python 3.12 requis (3.15 sans onnxruntime). Polices système Windows utilisées localement.
- Risques / blocages : aucun technique. Ouvert côté utilisateur : licence (D017). Obsidian Sync désactivé.
- Prochaine action exacte :
  1. Fait : commit et push de la branche.
  2. Tester le Test Lab sur 5-10 vraies captures de jeux différents (hors Git, dossier `captures/` ignoré), noter dans [[GAME-PROFILES]] et [[BUGS]].
  3. Corriger L001/L002 si les captures réelles le montrent, puis démarrer la phase 2 (vidéo : identifiants de frame, suivi, invalidation, mesures).
- Travail non commité à préserver : aucun.

## Reprise rapide
```powershell
.\setup.bat
.\run_tests.bat
.\launch.bat
```
Point d'entrée moteur : `streamguard.pipeline.static_pipeline.StaticImagePipeline` (`analyze`, `protect`). L'UI ne contient aucune logique de traitement.

## Modèle de relais
- Date et agent :
- Branche / commit :
- Tâche et statut :
- Fichiers modifiés :
- Commandes exécutées et résultats :
- Hypothèses et limites :
- Risques / blocages :
- Prochaine action exacte :
- Travail non commité à préserver :
