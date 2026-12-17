# Registre des dépendances et licences

Vérifié le 2026-12-17 sur les métadonnées des paquets installés. Versions exactes testées : `requirements.lock.txt`. Aucune dépendance n'appelle un service payant ; le traitement est entièrement local.

| Composant | Version testée | Licence | Rôle | Remarques redistribution |
|---|---|---|---|---|
| Python | 3.12.10 | PSF | runtime | 3.15 exclu : pas de roue onnxruntime |
| numpy | 2.5.5 | BSD-3-Clause (+ composants 0BSD/MIT/Zlib/CC0) | calcul | permissive |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | image, inpainting | permissive |
| pillow | 13.0.0 | MIT-CMU | rendu FreeType | permissive |
| onnxruntime-directml (Windows) | 1.24.4 | MIT | inférence OCR, GPU DirectML + CPU | permissive ; DirectML fait partie de Windows. Autres OS : `onnxruntime` (MIT) |
| rapidocr | 3.10.1 | Apache-2.0 | pipeline OCR | dépend aussi de requests, omegaconf, shapely, pyclipper (permissives) |
| Modèles PP-OCRv6 det/rec small + cls mobile v2 (ONNX) | inclus dans la roue rapidocr | Apache-2.0 (PaddleOCR) | détection / reconnaissance | embarqués, pas de téléchargement à l'exécution |
| PySide6-Essentials / shiboken6 | 6.12.1 | LGPL-3.0 / GPL | interface | LGPL : lier dynamiquement, permettre le remplacement de Qt, fournir la licence ; à revoir avant distribution commerciale |
| dxcam | 0.3.0 | MIT | capture d'écran en direct (Desktop Duplication de Windows) | permissive ; code inspecté (pas de réseau ; installe un gestionnaire SIGTERM pour libérer la capture) |
| comtypes | 1.5.0 | MIT | appels COM pour dxcam | permissive |
| onnxruntime-gpu + nvidia-* (CUDA 13, cuDNN 9) | 1.32.0 | MIT ; licences NVIDIA | **expérience isolée** dans `.venv-cuda` (2,1 Go), hors produit | voir [[PACKAGING]] |
| pytest | 9.2.0 | MIT | tests (dev) | non distribué |

## Polices
- Aucune police n'est embarquée pour l'instant (`assets/fonts/` vide).
- Les polices Windows installées (Arial, Segoe UI, Verdana, Tahoma, Calibri, Consolas, Impact, etc.) sont **utilisées localement** pour le rendu, jamais copiées ni redistribuées.
- Aucune police de jeu n'est extraite. Prochaine étape : ajouter des polices SIL OFL (ex. Inter, Noto Sans, une police pixel) dans `assets/fonts/` avec leur licence.

## Réseau
- `rapidocr` sait télécharger d'autres modèles (modelscope) si on le configure ainsi ; StreamGuard utilise les modèles embarqués. Test `test_ocr_runs_without_network` : OCR fonctionnel avec toutes les connexions refusées.
- Téléchargements uniquement à l'installation (`setup.bat` → PyPI).
