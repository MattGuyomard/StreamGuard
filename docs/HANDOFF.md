# Relais Claude ↔ Codex

## Dernier relais
- Date et agent : 2026-12-17, Claude.
- Branche / commit : `feat/phase1-static-engine`, v0.5.0. Pas de PR.
- Tâche et statut : itération 0.5 (compréhension de l'interface, identité persistante, rendu validé, panneaux 3D, GPU). Mesures : [[BENCHMARKS]] 0.5.0.
- Fichiers clés : `classification/rules.py` (`learnable`, consensus, fragments), `anonymize/aliases.py` (`skeleton`, `same_player`, `link`), `video/protector.py` (`_bounds`, `_link_cards`, `_column_members`, `_column_fonts`, `_planar_forward`), `video/tracker.py` (`PlanarTracker`), `ocr/rapidocr_backend.py` (DirectML), `render/text_renderer.py` (hauteur bornée).
- Commandes et résultats : `.venv\Scripts\python -m pytest tests` → 86 passed. Scripts de mesure sur la vraie vidéo hors dépôt.
- Prochaine action exacte :
  1. Premières images en rotation rapide (la majorité des fuites restantes).
  2. Vitesse : rendu/effacement GPU et boucles découplées (OCR asynchrone), OCR limité aux régions changées (L021).
  3. Alias long contre bouton « + » des cartes ; lignes très déformées (L020). Puis phase 3 (capture Windows).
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
