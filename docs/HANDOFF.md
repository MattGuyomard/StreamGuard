# Relais Claude ↔ Codex

## Dernier relais — Codex vers Claude, 18 décembre 2026

Référence 0.8.0 commitée sous `8baba57` sur `codex/streamguard-v0.8`. Préserver les modifications 0.8.1 locales, y compris les nouveaux fichiers non suivis. Lire [[VALIDATION-0.8.1]], [[ARCHITECTURE]] et D059–D063 dans [[DECISIONS]]. Aucun changement d’environnement.

- Chemin général dans `tools/live_run.py`. Le banc `tools/validate_progressive.py` jette les sorties après mesure. `tools/validate_live.py` conserve le chemin 0.8.0. Les deux bancs n’ont pas les mêmes réglages.
- Deux rejeux CUDA au-dessus de 5 images distinctes/s avec alias. Trop d’écrans neutres, perte des textes ordinaires et absence de candidat de référence sur Rob Run. Une étiquette synthétique intacte avant D063, aucune intégralement intacte au passage suivant. Aucun feu vert pour la diffusion.
- Prochaine tranche proposée en local. Annoter des témoins publics et sensibles sur des séquences indépendantes, vérifier les fragments lisibles et les substitutions injustifiées. Étudier une meilleure confirmation temporelle des éléments publics. Maintenir le blocage en cas de couverture inconnue. Rejouer sous charge comparable. Aucun besoin démontré de C++.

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
