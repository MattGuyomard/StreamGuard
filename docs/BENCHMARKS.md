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

## 2026-12-17 — 0.4.0 : vraie vidéo Roblox 1440p et prototypes de rendu
CPU seul, cette machine. Détails et protocole : [[RESEARCH-SCENE-TEXT]].

| Version | Couples pseudo×image lisibles (110 images auditées) | Images avec un pseudo lisible | Débit | Protection p50 / p95 |
|---|---|---|---|---|
| Source | 1 540 | 97 | — | — |
| 0.3.0 | 176 | 57 | 0,45 i/s | 0,55 / 9,1 s |
| 0.4.0 | **41** | **19** | 0,35 i/s (111 keyframes / 220) | 0,9 / 3,8 s |

| Mesure ciblée | Avant | Après |
|---|---|---|
| Keyframe réelle, 8 pseudos (protection + relecture) | 7,6 s | 1,5 s (vérification groupée) |
| Keyframe réelle, 26 pseudos | 19,8 s | 4,3 s |
| Polices choisies pour un classement de 8 lignes | 8 | 1 (style par colonne) |
| Erreur de fond vs fond propre, fixtures texturées (80 textes) | 17,4 (boîte) | 11,6 (traits 0,15 h) ; 13,2 sur 120 autres textes (traits 0,20 h, retenu) ; 0 fuite |
| HUD statique, réutilisation de sprites (test synthétique) | — | 32/32, sortie identique d'une image à l'autre |
| Vraie vidéo : sprites réutilisés | — | 1 491 réutilisations, 4 046 non réutilisables (décor 3D en mouvement) |

## 2026-12-17 — 0.5.0 : même vidéo, même audit, comparaison à 0.4.0
RTX 3060 (DirectML pour l'OCR), Ryzen 5 5600X. K=4, score minimal 0,9. Audit OCR d'une image sur deux (110 images) avec les 32 pseudos de référence (non consignés). Scripts hors dépôt.

| Mesure | 0.4.0 | 0.5.0 |
|---|---|---|
| Couples pseudo×image lisibles | 41 | **27** |
| Images avec un pseudo lisible | 19 | **11** |
| Pseudos distincts encore lisibles au moins une fois | 16 | 13 |
| Mots d'interface conservés (faux positifs inverses, 2 518 lectures) | 88,7 % | **99,4 %** |
| Images en secours (bloc opaque sur au moins une zone) | — | 96 / 220 |
| Débit hors ligne | 0,35 i/s | **0,73 i/s** |
| Temps par image p50 / p95 / p99 | — | 0,67 / 1,69 / 2,51 s |
| OCR keyframe p50 / p95 / p99 | — | 1,17 / 1,77 / 1,88 s |
| Suivi p50 / p95 | — | 26 / 80 ms |
| Protection (effacement + rendu + relecture) p50 / p95 | 0,9 / 3,8 s | 0,6 / 1,6 s |
| Mémoire du processus | — | 1,1 Go |

| Mesure ciblée | CPU | GPU (DirectML) |
|---|---|---|
| OCR image entière 1440p, p50 (6 images) | 1 821 ms | 558 ms (mêmes 494 boîtes) |
| OCR d'un recadrage, p50 | 384 ms | 142 ms |

Constats : les fuites restantes sont surtout dans les 6 premières images (panneau qui entre en rotation rapide) et sur des lignes très petites ou floues. 60 i/s reste loin : la keyframe (OCR + rendu + relecture) domine.

## Protocole (phases suivantes)
Comparer jeu + OBS de référence avec jeu + OBS + moteur. Même scénario, résolution, encodeur et durée ; noter warm-up, versions, paramètres et unité. Mesurer séparément OCR, suivi, rendu et délai de bout en bout avec horodatage monotone. Répéter et consigner la dispersion. 60 FPS signifie une cadence de 16,67 ms par frame, pas nécessairement une latence totale de 16,67 ms si le pipeline est asynchrone.
