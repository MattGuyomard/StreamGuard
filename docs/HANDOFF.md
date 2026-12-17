# Relais Claude ↔ Codex

## Dernier relais
- Date et agent : 2026-12-17, Claude.
- Branche / commit : `feat/phase1-static-engine`, v0.3.0 poussée (identité Git locale au dépôt). Pas de PR.
- Tâche et statut : premier test sur une vraie vidéo de jeu (Roblox, 7 s, fournie par l'utilisateur, à la racine du projet, ignorée par Git). Pseudos lisibles par l'OCR −89 % ; restes documentés ([[GAME-PROFILES]], L013-L017).
- Fichiers clés : `classification/layout.py` (classements), `classification/rules.py` (apprentissage, @noms, quantités), `video/protector.py` (zones, pré-analyse, report, interpolation), `video/tracker.py`, `video/audit.py`, `ocr/rapidocr_backend.py` + `config.py` (`max_side_len`), `app/video_lab.py`, `app/canvas.py`.
- Commandes et résultats : `.\run_tests.bat` → 72 passed. Les scripts de mesure sur la vraie vidéo sont restés hors dépôt (ils manipulent des pseudos réels en mémoire).
- Prochaine action exacte :
  1. Petits textes 3D : OCR par tuiles agrandies sur les régions de panneaux détectées (L013), mesurer le coût.
  2. Panneaux qui glissent : détecter le mouvement d'un panneau d'interface et masquer toute sa surface pendant l'animation (L014).
  3. Police unique par colonne de classement (L017), puis phase 3 (capture Windows).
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
