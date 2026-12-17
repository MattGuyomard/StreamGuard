# Relais Claude ↔ Codex

## Dernier relais
- Date et agent : 2026-12-17, Claude.
- Branche / commit : `feat/phase1-static-engine`, v0.7.0. Pas de PR.
- Tâche et statut : itération 0.7 (sécurité du PC, grand public, matériel, CUDA, capture, direct). Règles permanentes : [[REQUIREMENTS]]. Mesures : [[BENCHMARKS]] 0.7.0. Installation : [[PACKAGING]].
- Fichiers clés : `system/hardware.py`, `system/backends.py`, `live/engine.py`, `tools/live_run.py`.
- Environnements : `.venv` (produit, DirectML, dxcam) ; `.venv-cuda` (expérience CUDA isolée, non versionnée, supprimable).
- Commandes et résultats : `.venv\Scripts\python -m pytest tests` → 97 passed ; `tools\live_run.py replay VIDEO OUT.mp4 --delay 3 --max-gap 2`.
- Prochaine action exacte :
  1. Direct : analyse ≥ 5/s (OCR sur régions + détection seule à cadence élevée, ou modèle plus léger), suivi entre deux analyses dans la boucle de sortie, rendu d'alias par calques suivis ; mesurer avec un jeu lancé.
  2. Interface grand public : écran principal (jeu, « Activer la protection », état, arrêt), réglages avancés cachés, guide OBS.
  3. Build *onedir* de test (PyInstaller) + Inno Setup : taille, démarrage, analyse Windows Defender.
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
