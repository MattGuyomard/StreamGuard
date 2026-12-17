# Relais Claude ↔ Codex

## Dernier relais
- Date et agent : 2026-12-17, Claude.
- Branche / commit : `feat/phase1-static-engine`, v0.4.0. Pas de PR.
- Tâche et statut : fiabilité sur la vraie vidéo puis rendu « natif » (demande de l'utilisateur : Scene Text Editing, cache de textures, composition). Pseudos lisibles 1 540 → 41 couples (−97 %). Recherche : [[RESEARCH-SCENE-TEXT]].
- Fichiers clés : `video/sprites.py` (nouveau), `video/protector.py` (mouvement, doublons, colonnes, sprites, petits textes, blocs arrière), `pipeline/static_pipeline.py` (`_verify_batch`, `keep_font_size`, `zone`), `reconstruction/inpaint.py` (masque de traits), `style/analyzer.py`, `ocr/rapidocr_backend.py` (`weak`).
- Commandes et résultats : `.venv\Scripts\python -m pytest tests` → 78 passed. Scripts de mesure sur la vraie vidéo hors dépôt.
- Prochaine action exacte :
  1. Vitesse : onnxruntime-directml (GPU) pour l'OCR, détecteur plus léger, flot optique entre deux OCR (L019).
  2. Un seul alias pour les variantes OCR d'un même pseudo ; chevauchements du menu People (L018).
  3. Premières images en rotation rapide ; puis phase 3 (capture Windows, compositing GPU des sprites).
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
