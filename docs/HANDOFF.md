# Relais Claude ↔ Codex

## Dernier relais — Codex vers Claude, 18 décembre 2026

Branche `codex/streamguard-v0.8`. Référence 0.8.1 sous `bc343a1`. Lire [[VALIDATION-0.8.2]], les décisions D064–D067 et la dernière section de [[ARCHITECTURE]]. Garder les vidéos privées hors Git.

- Pour reproduire les contrôles, utiliser `tools/validate_progressive.py --truth A` ou `--truth B` avec le bon original, le nombre d’images et le fournisseur indiqués dans la note. Ajouter `--trace` pour identifier les images neutres. Les zones de `tools/visual_truth.py` servent exclusivement à l’évaluation.
- Aucun mode à 960 retenu. Les écrans neutres viennent principalement du changement dense. Ne pas diminuer le seuil de sécurité pour les faire disparaître. Le comptage historique des plaques surestime les remplacements pertinents.
- Priorités expérimentales suivantes proposées sans engager de nouvelle phase. Étendre l’annotation humaine des apparitions brèves, des noms flottants et des contrôles ordinaires sur d’autres extraits. Vérifier les faux positifs de la barre d’actions et de la pastille de statut. Exiger une preuve de couverture avant de modifier le traitement du mouvement. Aucun feu vert OBS.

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
