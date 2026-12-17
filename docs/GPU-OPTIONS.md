---
tags: [performance, gpu, decision]
updated: 2026-12-17
---
# Options GPU pour StreamGuard (RTX 3060, Windows 11)

Comparaison demandée pour l'itération 0.6. **Mesuré** = mesuré sur cette machine ; **documenté** = d'après la documentation officielle, non mesuré ici. Rien n'a été installé sans justification : seul `onnxruntime-directml` l'est (D038).

| Option | Statut ici | Compatibilité | Installation | Précision | Performance | Avis |
|---|---|---|---|---|---|---|
| ONNX Runtime + DirectML | **Installé, mesuré** | Tout GPU DirectX 12 (NVIDIA, AMD, Intel), Windows 10+ | Une roue pip (MIT), rien de système | Mêmes 494 boîtes que le CPU sur 6 images 1440p | OCR image entière p50 1 821 → 558 ms (×3,3) ; recadrage 384 → 142 ms | Retenu par défaut. DirectML est en « sustained engineering » chez Microsoft : supporté, sans nouvelles fonctions ; la suite est Windows ML |
| ONNX Runtime + CUDA EP | Documenté | NVIDIA seulement | `onnxruntime-gpu[cuda,cudnn]` : ~1-2 Go de DLL CUDA/cuDNN via pip ; versions couplées (ORT ≤ 1.26 : CUDA 12.x + cuDNN 9 ; ORT ≥ 1.27 : CUDA 13) | Identique attendue (FP32) | Probablement meilleur que DirectML sur NVIDIA, à mesurer | Candidat n° 1 si l'OCR redevient le goulot ; à tester dans un venv séparé, avec accord (gros téléchargement) |
| ONNX Runtime + TensorRT EP | Documenté | NVIDIA seulement | TensorRT en plus de CUDA ; compilation de moteurs par GPU et par forme d'entrée (minutes au premier lancement) | FP16/INT8 à valider | Le plus rapide en général sur NVIDIA | Plus tard : les formes d'entrée variables de l'OCR (recadrages) multiplient les moteurs |
| OpenCV CUDA (cv2.cuda) | Documenté | NVIDIA | Pas de roue officielle pip avec CUDA sous Windows : compilation d'OpenCV | — | Suivi, redimensionnements, flot optique | Non : coût d'installation élevé, et le suivi ne pèse que ~2 % (profil 0.6) |
| Composition Direct3D 11/12 | Documenté | Tout GPU | Code natif (C++ ou liaisons) | Identique (même image) | Évite les copies GPU→CPU en capture directe | Pertinent en phase 3 (capture Windows Graphics Capture → texture → composition → OBS) |
| FP16 (modèles OCR) | Documenté | DirectML/CUDA/TensorRT | Conversion des modèles ONNX | Risque de perte de lecture sur petits textes : à mesurer contre la vérité terrain | ~×1,5-2 attendu sur l'inférence | À tester sur les fixtures avant tout usage |
| Quantification INT8 | Documenté | CPU surtout ; TensorRT | Calibration | Risque plus élevé sur les pseudos (caractères rares) | Gain surtout CPU | Non prioritaire : la confidentialité passe avant |

## Ce que dit le profil (0.6)
Sur la vraie vidéo, avec DirectML : OCR ≈ 52 % du temps (dont détection 21 %, reconnaissance 21 %, orientation 8 %), rendu CPU par région ≈ 32 %, suivi 2 %, décodage/encodage 2 %. Le GPU n'est donc plus le seul levier : le rendu par région (fond, texte, masque) sur CPU pèse autant que l'inférence. Voir [[BENCHMARKS]].

## Partage du GPU avec le jeu
Non mesuré pour l'instant (aucun jeu lancé pendant les mesures). À mesurer en phase 3 avec le jeu en cours : temps d'inférence, images par seconde du jeu, VRAM.

## Sources
- [DirectML (Microsoft Learn)](https://learn.microsoft.com/windows/ai/directml) et [Windows ML : fournisseurs d'exécution](https://learn.microsoft.com/en-in/windows/ai/new-windows-ml/supported-execution-providers)
- [ONNX Runtime : CUDA Execution Provider](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html) et [installation](https://onnxruntime.ai/docs/install/)
