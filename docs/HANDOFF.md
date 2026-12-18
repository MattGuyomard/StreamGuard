# Relais Claude ↔ Codex

## Dernier relais — Claude, 18 décembre 2026 (0.8.3)

Branche `codex/streamguard-v0.8`, version 0.8.3 (au-dessus de `b470437`). Lire [[VALIDATION-0.8.3]] et D068–D072.

- Fichiers : `live/motion.py` (nouveau), `live/ui_memory.py` (nouveau), `live/coverage.py` (`motion`, `base`, `compose`, tolérance de libération), `live/engine.py` (préparation anticipée), `live/progressive.py` (mémoire, consensus). Tests : `tests/unit/test_motion.py`, ajouts dans `test_progressive.py`, 3 tests adaptés à la tolérance.
- Commandes : voir « Reproduction » de [[VALIDATION-0.8.3]]. `pytest tests` → 139 passed.
- Limites : CPU +2 à 3 cœurs (l’analyse ralentit sur Roblox), barre d’actions en mots isolés toujours masquée, deux vidéos de développement seulement.
- Prochaine action : réduire le coût de `compensate_pooled` (flux partagé entre images voisines, ou calcul GPU), règle de mise en page prudente pour les barres d’actions, extraits inédits annotés (pseudos flottants, apparitions fugitives, rotations rapides, changements de scène).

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
