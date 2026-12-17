# Relais Claude ↔ Codex

## Dernier relais — Codex vers Claude, 17 décembre 2026

Branche `codex/streamguard-v0.8`, créée depuis `482ca9d`. Changements locaux non commités à préserver. Lire [[VALIDATION-0.8.0]], [[AUDIT-0.7.0]] et les décisions D053–D058. La phase 3 reste expérimentale. Aucune diffusion publique, aucun composant natif ni installation.

1. Reproduire les deux scénarios de `tools/validate_live.py` et le rejeu privé. Les zones de la fixture ne constituent pas un profil du jeu. Mesurer les appels ORT réels, le débit utile après déduplication et la proportion de zones occultées. Les compteurs du backend comptent des appels logiques.
2. Priorité au détecteur seul sur annotations locales de l’extrait. Couvrir les panneaux mobiles, les pseudos de moins de 12 px et l’ouverture du menu. Comparer les résolutions et la séparation HUD/décor avant de changer les seuils. Ne pas assouplir la couverture pour augmenter artificiellement les FPS.
3. Découpler l’arrivée des boîtes protectrices et celle des plaques vérifiées. Aujourd’hui `live/analyzer.py` renvoie les deux ensemble. Le premier résultat attend encore les relectures et le rendu. Tester une publication progressive par identifiant de scène et de frame, sans retirer une protection en attente.
4. Étendre `live/coverage.py` à plusieurs plans et à un vrai suivi persistant. Ajouter des annotations indépendantes sur le clip privé sans enregistrer de noms. Prévoir une heure de charge avec un consommateur interruptible avant OBS. Ne pas activer l’OCR incrémental par défaut.
5. Contrôler la silhouette des masques, la taille typographique et les pertes d’interface sous mouvement. Les résultats actuels ne permettent aucune promesse de compatibilité. Le consommateur fichier peut bloquer sur son écriture et l’inférence native en cours peut terminer après arrêt.

Tests exécutés avec `.venv\Scripts\python.exe -m pytest tests -q --tb=short`. Compléter par les commandes de [[VALIDATION-0.8.0]]. L’environnement CUDA séparé est conservé. Ne rien installer pour reprendre ces essais.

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
