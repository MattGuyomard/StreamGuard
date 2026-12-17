# Benchmarks

Ne jamais renseigner de chiffres inventés. Chaque ligne cite la commande et le fichier de résultat (`benchmarks/results/`, non versionné).

## 2026-12-17 — moteur statique, fixtures synthétiques
- Commande : `.\benchmark.bat --samples 40` (`tools/benchmark_static.py`), fichier `static_20261217_005042.json`.
- Machine : Windows 11 (10.0.26300), CPU AMD64 Family 25 Model 33 (12 threads logiques), 32 Go RAM, GPU RTX 3060 **non utilisé** (ONNX Runtime CPU).
- Versions : Python 3.12.10, rapidocr 3.10.1, onnxruntime 1.32.0, opencv 5.1.0.95, numpy 2.5.5, pillow 13.0.0 ; 19 polices système candidates.
- Corpus : 40 images 640×240, 80 pseudos fictifs, 4 fonds (uni, dégradé, texture bruitée, panneau sombre sur texture), contour ou ombre sur 2/3 des textes. Généré par le même code que les tests : **risque de sur-apprentissage**, ce n'est pas une mesure sur des jeux.

| Fond | Pseudos détectés | Fuites après protection | Erreur couleur (RGB) | Erreur hauteur (px) | Contour / ombre corrects | Police exacte | MAE fond reconstruit | OCR p50 | Protection p50 |
|---|---|---|---|---|---|---|---|---|---|
| uni | 20/20 | 0/20 | 0,0 | 0,0 | 100 % / 100 % | 85 % | 0,0 | 305 ms | 539 ms |
| dégradé | 20/20 | 0/20 | 0,0 | 0,05 | 100 % / 100 % | 80 % | 0,01 | 284 ms | 556 ms |
| texture | 20/20 | 0/20 | 1,9 | 0,25 | 95 % / 95 % | 90 % | 25,4 | 283 ms | 519 ms |
| panneau | 20/20 | 0/20 | 0,0 | 0,05 | 85 % / 85 % | 80 % | 10,4 | 289 ms | 549 ms |
| **total** | **80/80** | **0/80** | 0,47 | 0,09 | 95 % / 95 % | 84 % | 9,0 | 292 ms (p95 411) | 539 ms (p95 739) |

Autres : chargement OCR 1,08 s ; aucun secours opaque déclenché ; alias relus par l'OCR dans 100 % des images ; 0 image avec pixel modifié hors zone déclarée.

Lecture : le temps de protection inclut une relecture OCR par zone (≈ 2 zones par image). La MAE « texture » est élevée par nature : le clonage recrée une texture plausible, pas les pixels exacts. Zéro fuite sur ce corpus fini ne garantit rien sur d'autres images.

## 2026-12-17 — moteur vidéo hors ligne, clip synthétique
`.\benchmark.bat` exécute aussi `tools\benchmark_video.py` (ou directement : `.venv\Scripts\python tools\benchmark_video.py`). Résultat : `benchmarks/results/video_20261217_011414.json`.
Clip : 96 images 480×270 à 30 i/s, 3 pseudos fictifs, fond texturé défilant, une coupe (image 60), apparition et disparition entre keyframes. Machine : AMD64 Family 25 Model 33, Windows 11, Python 3.12.10, CPU uniquement.

| K (OCR toutes les K images) | Débit | Passes OCR | Latence ajoutée (tampon) | Protégées / secours / bloquées | Images perdues | Fuites OCR (96 images) | Mémoire pic |
|---|---|---|---|---|---|---|---|
| 2 | 2,02 i/s | 50 | +67 ms | 94 / 2 / 0 | 0 | 0 | 454 Mo |
| 4 | 3,61 i/s | 26 | +133 ms | 92 / 4 / 0 | 0 | 0 | 461 Mo |
| 8 | 6,26 i/s | 15 | +267 ms | 92 / 4 / 0 | 0 | 0 | 464 Mo |

Temps par étape (K=4, ms p50 / p95) : OCR 251 / 282 ; suivi 1,7 / 1,9 ; protection 33 / 788 (le p95 = keyframes avec relecture OCR) ; total par image 34 / 790.
Lecture : le goulot est l'OCR + la relecture sur keyframes. 60 i/s n'est pas atteint (≈ 10-30x trop lent). Avec K=8, un texte de moins de 8 images peut échapper à la détection (L009). Zéro fuite sur ce clip ne garantit rien sur de vraies vidéos.

## Protocole (phases suivantes)
Comparer jeu + OBS de référence avec jeu + OBS + moteur. Même scénario, résolution, encodeur et durée ; noter warm-up, versions, paramètres et unité. Mesurer séparément OCR, suivi, rendu et délai de bout en bout avec horodatage monotone. Répéter et consigner la dispersion. 60 FPS signifie une cadence de 16,67 ms par frame, pas nécessairement une latence totale de 16,67 ms si le pipeline est asynchrone.
