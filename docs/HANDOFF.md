# Relais Claude ↔ Codex

## Dernier relais
- Date et agent : 2026-12-17, Claude.
- Branche / commit : `feat/phase1-static-engine`, v0.6.0. Pas de PR.
- Tâche et statut : itération 0.6 (architecture compatible temps réel : profiler, découpler, anticiper). Mesures : [[BENCHMARKS]] 0.6.0, options GPU : [[GPU-OPTIONS]].
- Fichiers clés : `core/profiling.py` (PROFILER), `tools/profile_video.py`, `video/protector.py` (file d'anticipation `pending`, `drain`, `propagate_back`), `ocr/incremental.py` (prototype désactivé), `ocr/rapidocr_backend.py` (`detect_boxes`, réglages explicites), `render/text_renderer.py` (largeur bornée, cache de calques).
- Commandes et résultats : `.venv\Scripts\python -m pytest tests` → 90 passed ; `tools\profile_video.py VIDEO` ; `tools\benchmark_video.py --intervals 4` → 0 fuite.
- Prochaine action exacte :
  1. Prototype de capture Windows en direct (Windows Graphics Capture ou DXGI, licence à vérifier avant installation) avec trois boucles : capture → file bornée, détection/OCR asynchrone, composition à cadence fixe ; mesurer la latence réelle, jeu lancé.
  2. Rendu : ne pas recalculer style/masque/fond d'un pseudo bien suivi (réutiliser le calque et un fond estimé), viser < 5 ms par région.
  3. OCR : tester CUDA EP dans un venv séparé (accord requis : ~1-2 Go) ; reprendre l'OCR incrémental seulement pour les HUD fixes.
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
