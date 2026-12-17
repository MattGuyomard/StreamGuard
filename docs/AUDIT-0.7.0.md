# Audit indépendant du 17 décembre 2026

Référence figée au commit `482ca9d` de `feat/phase1-static-engine`. Lecture du moteur, des bancs, des tests et des décisions. Deux reproductions isolées en mémoire. Les mesures de la 0.7 et des versions antérieures sont celles de [[BENCHMARKS]]. Les mesures ultérieures figurent dans [[VALIDATION-0.8.0]].

## Diagnostic

Le moteur statique est réutilisable. Le chemin hors ligne relit les petits caractères, suit les blocs puis reconstruit chaque zone. Le direct ne reprend que la détection et traite les positions extrêmes sans estimer la trajectoire. Les 0,56 i/s hors ligne et 0,62 analyse/s en rejeu mesurent des tâches différentes. Le profil de la 0.5 instrumentée (52 % OCR, 32 % rendu) donnerait un plafond théorique de ×6,25 même si ces deux postes devenaient gratuits à travail restant constant. Une sortie à 60 Hz exige une autre organisation.

## Risques à traiter en premier

| Référence dans la 0.7 | Observation |
|---|---|
| P0.1 · pipeline/static_pipeline.py 267–279 | Exception OCR de vérification reproduite, région inchangée et statut REPLACED malgré unavailable. |
| P0.2 · live/engine.py 181–194 | Délai futur de 2,3 s accepté avec un maximum de 1 s, reproduit. |
| P0.3 · live/engine.py 222–262 | Deux lectures du registre sous des verrous séparés. Une liste vide confond absence de décision et absence de texte. |
| P0.4 · live/engine.py 247–255 | Une moyenne sur 160 × 90 peut ignorer un texte transitoire et sanctionner une rotation du décor. |
| P0.5 · live/engine.py 205–291 | Arrêt avec vidange de file, attente de 30 s par thread, absence de neutralisation explicite. |
| tools/live_run.py 52–57 et ocr/rapidocr_backend.py 47–64 | Choix CUDA réduit à un booléen ne configurant que DirectML. |

## Analyse des coûts

- RapidOCR 3.10.1 utilise PP-OCRv6 small pour détection et reconnaissance. L’orientation est conservée selon D046. La configuration globale à 4096 laisse le détecteur appliquer un minimum de 736 sur le petit côté. Vérifier les dimensions au niveau des appels ONNX. [Configuration amont](https://raw.githubusercontent.com/RapidAI/RapidOCR/v3.10.1/python/rapidocr/config.yaml).
- `video/protector.py:225–269` peut lancer cinq lectures avant vérification. La seconde lecture peut supprimer une bonne lecture. `ocr/incremental.py:103–185` redétecte les lignes connues, puis peut reprendre la page complète. La translation globale résiste mal aux rotations et aux plans multiples.
- Les calques RGBA et les objets de police sont bien mis en cache. Les sprites BGR dépendent du fond et essaient jusqu’à 25 placements. Aucun atlas de glyphes GPU. Les copies complètes dans `protector.py:674`, `static_pipeline.py:150`, `inpaint.py:85,185` et `text_renderer.py:139` multiplient le travail par le nombre de régions. À 1440p, deux copies BGR par alias sur 26 alias représentent environ 575 Mo de données copiées par image, estimation hors lectures et masques.
- Le tampon direct est borné en nombre. Trois secondes à 1440p60 représentent déjà 1,99 Go BGR. Statistiques, historique incrémental et bloc de doublons peuvent croître sans limite. Le tampon arrière de 30 images ajoute une seconde à 30 Hz, en plus du bloc courant et du calcul.
- Les résultats d’un audit basé sur le même OCR sont corrélés aux erreurs du détecteur. Ajouter des annotations indépendantes, vérifier les premières images, les coupes, les réapparitions et le texte non sensible.

## Choix et faisabilité

Conserver Python, les règles de classification, les alias, le suivi LK aller-retour, les homographies et les tests. Dissocier surveillance/composition et reconnaissance asynchrone comme dans les filtres AR. Préférer un premier module C++ D3D11 si la mesure des copies le justifie. Rust est une alternative de gestion mémoire, D3D12 un candidat pour DirectML. Aucun gain prouvé d’une réécriture. Évaluer les shaders et [I/O Binding](https://onnxruntime.ai/docs/performance/tune-performance/iobinding.html) après mesure des transferts. Respecter la [sérialisation des sessions DirectML](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html).

[ONNX Runtime](https://github.com/microsoft/onnxruntime) est MIT. [RapidOCR](https://github.com/RapidAI/RapidOCR), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) et [MediaPipe](https://github.com/google-ai-edge/mediapipe) sont Apache-2.0. Vérifier séparément les artefacts distribués et les conditions des runtimes [CUDA](https://docs.nvidia.com/cuda/eula/index.html) et [TensorRT](https://docs.nvidia.com/deeplearning/tensorrt/latest/reference/sla.html). Pas de nouvelle dépendance recommandée.

Jalons de sortie utile à 5, 15, 30 et 60 i/s, budgets respectifs 200, 66,7, 33,3 et 16,7 ms. Commencer par des profils explicitement calibrés. Un pseudo inédit peut être indiscernable d’un mot d’interface, et les pixels cachés par des glyphes opaques ne sont pas récupérables exactement. La compatibilité universelle et une commercialisation du prototype direct restent injustifiées.
