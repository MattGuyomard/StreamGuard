# Relais Claude ↔ Codex

## Dernier relais
- Date et agent : 2026-12-17, Claude.
- Branche / commit : `feat/phase1-static-engine`, commit phase 2 poussé sur `origin/feat/phase1-static-engine` (identité Git locale au dépôt). Pas de PR ouverte.
- Tâche et statut : phase 2 (vidéo hors ligne) implémentée et testée sur clips synthétiques ; non validée sur vraies vidéos de jeux.
- Fichiers créés : `src/streamguard/video/` (`frames.py`, `tracker.py`, `protector.py`, `audit.py`), `src/streamguard/app/video_lab.py`, `src/streamguard/testing/synthetic_video.py`, `tests/integration/test_video_pipeline.py`, `tools/benchmark_video.py`. Modifiés : `app/main.py` (navigation Test Lab / Video Lab), `app/qt_utils.py` (progression), `app/theme.py`, `pipeline/static_pipeline.py` (`font_hint`, `verify`), `style/analyzer.py` (`font_hint`), `tests/integration/test_gui_smoke.py`, `benchmark.bat`, version 0.2.0, docs.
- Commandes et résultats : `.\run_tests.bat` → 58 tests ; `tools\benchmark_video.py` → 0 fuite pour K=2/4/8 ([[BENCHMARKS]]).
- Hypothèses et limites : [[BUGS]] L009-L012 (texte < K images, suivi en translation seule, blocs de secours, pas d'audio, pas de temps réel).
- Risques / blocages : aucun technique. Ouvert côté utilisateur : licence (D017).
- Prochaine action exacte :
  1. Tester Test Lab et Video Lab sur de vraies captures / courtes vidéos de jeux (dossier `captures/` ignoré), consigner dans [[GAME-PROFILES]] et [[BUGS]].
  2. Ajuster seuil de coupe, K et suivi selon ces mesures.
  3. Phase 3 : capture Windows autorisée (Windows Graphics Capture), file bornée, latence mesurée.
- Travail non commité à préserver : aucun.

## Reprise rapide
```powershell
.\setup.bat
.\run_tests.bat
.\launch.bat
```
Points d'entrée moteur : `streamguard.pipeline.static_pipeline.StaticImagePipeline` (`analyze`, `protect`) et `streamguard.video.protector.VideoProtector.process(source, sink)`. L'UI ne contient aucune logique de traitement.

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
