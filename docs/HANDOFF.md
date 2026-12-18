# Relais Claude ↔ Codex

## Dernier relais — Claude → Codex, 18 décembre 2026 (0.8.4)

- **Branche / commit** : `codex/streamguard-v0.8`, `b3f9c97` (intermédiaire `7a982e7`), au-dessus de `0a46eb6` (0.8.3). Poussée sur `origin` avec l'accord de l'utilisateur, **sans fusion avec `main`**. L'utilisateur a demandé d'arrêter le développement pour le moment : ne reprendre que sur sa demande.
- **Tâche et statut** : revue de l'utilisateur sur `0a46eb6` traitée par mesures. Terminé, sans validation du direct (refusée). Lire [[VALIDATION-0.8.4]] et D073–D079.
- **Fichiers modifiés** :
  - `live/progressive.py` : `RegionSchedule` (horloge persistante par région, deux budgets), lots de 12, relecture de la mémoire (D075), compteurs `job_*` et `ocr_ms_*` ;
  - `live/coverage.py` : association par recouvrement, `Decision.partial`, remplissage depuis l'analyse voisine, portée du flot (`_carry_from_public_only`) ;
  - `live/layout_guard.py` : `GroupEvidence` ; `live/ui_memory.py` : `ink_stable` durci (D078) ;
  - `live/engine.py` : threads OpenCV (D074), compteurs `inline_*` et `recognition_replaced` ; `live/motion.py` : profilage par étape, saut adaptatif, cartes en virgule fixe ; `ocr/rapidocr_backend.py` : lots jusqu'à 24 ;
  - outils : `tools/diagnose_public.py` (cause par témoin), `--scene panel` (séquence indépendante), compteurs additifs `ui_legible` et `private_legible` dans `visual_truth.py` (anciens critères inchangés) ;
  - tests : `tests/unit/test_ui_memory_safety.py` (28 cas) ; un test de `test_reliability.py` adapté à `partial` (aucun pixel courant non vérifié).
- **Commandes et résultats** : `.venv\Scripts\python -m pytest tests -q` → 167 passed. Mesures CUDA en deux passages, avec la référence `0a46eb6` remesurée dans un arbre détaché : voir le tableau de [[VALIDATION-0.8.4]].
- **Hypothèses et limites** :
  - 80 % de textes ordinaires non atteint sur les vidéos réelles (Roblox 11–14 %, Rob Run 26 %) ;
  - barre d'actions de Roblox (surtout des compteurs) ;
  - rendu natif en direct non commencé ; modèles multimodaux non étudiés, rien de téléchargé ;
  - fortes variations d'un passage à l'autre selon la charge CPU : toujours mesurer au moins deux fois.
- **Risques** :
  - régression de la séquence `panel` : 13–17 % de sorties expirées quand toute l'image bouge (préparation saturée avec 2 threads OpenCV) ;
  - risque résiduel D077 : une rangée fixe de pseudos en mots simples ;
  - risque résiduel D070 : un pseudo en mot simple dans une phrase stable.
- **Prochaine action exacte, si l'utilisateur relance** : réduire le coût de préparation sur un mouvement total (flot partagé entre images voisines ou GPU) pour supprimer la régression `panel` sans relâcher les seuils. Ensuite : rendu natif sur fonds uniformes à partir de `_plate`, puis de nouvelles séquences réelles annotées.
- **Travail non commité à préserver** : aucun. Les vidéos de test restent hors de Git, à la racine (ignorées).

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
