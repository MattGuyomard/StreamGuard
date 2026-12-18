# Relais Claude ↔ Codex

## Dernier relais — Claude, 18 décembre 2026 (0.8.4)

Branche `codex/streamguard-v0.8` (au-dessus de `0a46eb6`). Lire [[VALIDATION-0.8.4]] et D073–D079.

- Fichiers : `live/progressive.py` (`RegionSchedule`, budgets, mémoire relue), `live/coverage.py` (association, `partial`, remplissage depuis l'analyse voisine, portée du flot), `live/layout_guard.py` (`GroupEvidence`), `live/ui_memory.py` (`ink_stable` durci), `live/engine.py` (threads OpenCV, compteurs), `live/motion.py` (profilage, saut adaptatif). Outils : `tools/diagnose_public.py`, `--scene panel`. Tests : `tests/unit/test_ui_memory_safety.py`.
- Limites : 80 % de textes ordinaires non atteint sur les vidéos réelles ; barre d'actions de Roblox (compteurs) ; sorties expirées en mouvement d'image entière ; rendu natif en direct non commencé ; étude des modèles multimodaux reportée.
- Prochaine action : coût de préparation sur mouvement total (GPU ou flot partagé), rendu natif sur fonds uniformes à partir de `_plate`, règles de mise en page pour les compteurs d'interface, nouvelles séquences réelles annotées.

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
