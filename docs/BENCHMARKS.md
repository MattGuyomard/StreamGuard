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

## 2026-12-17 — 0.6.0 : profil par étape et tampon d'anticipation
Même vidéo, même audit (110 images), RTX 3060 DirectML, K=4. Profil : `tools/profile_video.py` (les étapes `ocr.*` sont incluses dans `kf.*` et `verify.ocr`). Les temps absolus varient selon la charge de la machine (OCR p50 de 173 à 282 ms par appel entre deux passages) : comparer les parts plutôt que les secondes.

| Étape (profil sur 0.5 + profileur) | Part du temps | p50 | p95 |
|---|---|---|---|
| OCR total (détection 21 %, reconnaissance 21 %, orientation 8 %) | 52 % | 173 ms/appel | 732 ms |
| dont lecture image entière des keyframes | 23 % | 645 ms | 868 ms |
| dont relecture ×2 des petits textes | 13 % | 413 ms | 741 ms |
| dont vérification après remplacement | 16 % | 159 ms | 263 ms |
| Rendu par région à chaque image : fond 11 %, texte 10 %, masque 8 %, style 4 % | 32 % | 2-8 ms/région | 11-24 ms |
| Suivi (gabarit + homographie) | 2 % | 4 ms/bloc | 264 ms |
| Décodage + encodage | 2 % | 5 + 18 ms | 6 + 26 ms |
| Détection de changement / coupe | 1 % | 18 ms | 20 ms |

En 0.6.0, le suivi arrière du tampon ajoute 11,5 % (p50 0,7 s par keyframe qui découvre un nouveau pseudo).

| Variante (même vidéo) | Couples lisibles | Images touchées | Mots d'interface conservés | Débit | Mémoire |
|---|---|---|---|---|---|
| 0.5.0 | 27 | 11 | 99,4 % | 0,73 i/s | 1,1 Go |
| + tampon v1 (gabarit) | 27 | 11 | 99,3 % | 0,61 i/s | 1,6 Go |
| + tampon v2 (homographie) | 18 | 9 | 99,2 % | 0,50 i/s | 1,6 Go |
| OCR incrémental seul (sans tampon) | 83 | 37 | 68,7 % | 0,38 i/s | 1,1 Go |
| **0.6.0** (tampon v2, alias bornés, cache) | **17** | **8** | 99,3 % | 0,56 i/s | 1,6 Go |

Synthétique (`tools/benchmark_video.py --intervals 4`, 480×270, 96 images) : 0 fuite, 0 image perdue, 1,91 i/s, 95 protégées / 1 dégradée, mémoire 601 Mo. La latence affichée (+133 ms) ne compte pas le tampon d'anticipation (+30 images).

Paliers temps réel (5/10/15/30/60 i/s) : aucun atteint, 0,56 i/s hors ligne en 1440p. Rien n'est revendiqué.

## 2026-12-17 — 0.7.0 : CUDA contre DirectML, moteur en direct
Moteurs d'inférence, mêmes 6 images 1440p de la vidéo (2 passages) et même recadrage (10 passages), après préchauffage :

| Moteur | Image entière p50 / p95 | Recadrage p50 | Lignes lues (6 images) |
|---|---|---|---|
| CPU (Ryzen 5 5600X) | 1 611 / 1 911 ms | 384 ms | 494 |
| DirectML (RTX 3060) | 619 / 682 ms | 142 ms | 494 (lectures identiques au CPU) |
| CUDA 13 + cuDNN 9 (RTX 3060) | 572 / 655 ms | 101 ms | 495 (lectures légèrement différentes) |

Moteur en direct (`tools/live_run.py replay`, vidéo rejouée à sa cadence, sortie masquée en opaque) :

| Réglage | Capture | Analyse | Délai de sortie p50 / p95 | Images neutres | Images avec un pseudo lisible | Mots d'interface conservés |
|---|---|---|---|---|---|---|
| délai 1,5 s, écart max 1 s | 22,9 i/s | 0,62/s (1,35 s) | 2,1 / 2,3 s | 64 % | 14 / 103 | 29,5 % |
| délai 3 s, écart max 2 s | 22,4 i/s | 0,71/s (1,28 s) | 3,0 / 3,2 s | 17 % | 38 / 110 | 74,2 % |
| idem + garde-fou de mouvement | 19,6 i/s | 0,62/s (1,38 s) | 3,7 / 3,9 s | 56 % | 5 / 97 | 43,4 % |

Lecture : avec une analyse toutes les ~1,5 s, une caméra rapide déplace les pseudos entre deux analyses ; seul l'écran neutre les cache, au prix de la moitié des images. Le direct demande une analyse d'au moins 5/s et un suivi entre analyses. Impact sur un jeu en cours : non mesuré (aucun jeu lancé). La capture plafonne à ~20-23 i/s en 1440p pendant l'analyse (décodage + copie CPU).

## Protocole (phases suivantes)
Comparer jeu + OBS de référence avec jeu + OBS + moteur. Même scénario, résolution, encodeur et durée ; noter warm-up, versions, paramètres et unité. Mesurer séparément OCR, suivi, rendu et délai de bout en bout avec horodatage monotone. Répéter et consigner la dispersion. 60 FPS signifie une cadence de 16,67 ms par frame, pas nécessairement une latence totale de 16,67 ms si le pipeline est asynchrone.

## 2026-12-17 — 0.8.0, phase 3 expérimentale

Protocole, commandes, essais écartés, consommation et contrôles dans [[VALIDATION-0.8.0]]. Sur 60 images synthétiques à deux emplacements calibrés en 1080p, 9,56 i/s utiles avec alias stable et 8,75 i/s avec nom variable. Sur 220 images réelles redimensionnées en 1080p, délai 2 s, 219 neutres et aucune avec alias lors du dernier essai. Débit hors ligne sur les 12 premières images natives sans prélecture inchangé à 0,37 i/s malgré la réduction des coûts du rendu. Pas de validation générale.

## 2026-12-18 — 0.8.1, détection progressive

[[VALIDATION-0.8.1]] regroupe les mesures de tenseurs, de rappel synthétique, d’accord réel, de lecture par lots et de rejeu 1080p. Sur les deux vidéos, 6,42 et 8,85 images distinctes/s avec alias sur CUDA, 6,25 et 2,87 sur DirectML au dernier passage. La référence 0.8.0 donnait zéro sur le premier extrait. Les variations de charge, les retards de sortie différents et les erreurs de classification empêchent toute extrapolation. Plus de la moitié des images restent neutres sur les deux vidéos. Validation du direct refusée.

## 2026-12-18 — 0.8.2, fiabilité

[[VALIDATION-0.8.2]] compare la référence `bc343a1` et deux passages CUDA avec les mêmes témoins visuels. Écrans neutres de 50,9 à 52,7 % sur A et de 43,8 à 48,0 % sur B. Les débits sur pseudos annotés sont de 2,23 à 2,87 et de 7,69 à 7,70 images/s. Le nombre d’alias quelconques reste plus élevé. Voir les limites de l’échantillon avant toute interprétation.

## 2026-12-18 — 0.8.3 : qualité du flux protégé
Rejeu CUDA 30 Hz, retard 650 ms, mêmes annotations que la 0.8.2 ; détail et colonnes dans [[VALIDATION-0.8.3]].

| Extrait | Version | Neutres | Alias/s | Pseudo annoté/s | UI intacte (tous témoins) | Retard p50/p99 ms | Cœurs |
|---|---|---|---:|---:|---|---|---:|
| Roblox | 0.8.2 | 50,9 % | 7,5 | 1,9 | 4,9 % | 710/916 | 5,2 |
| Roblox | 0.8.3 | 12–14 % | 12,7–13,5 | 2,6–3,0 | 3,1–4,9 % | 692–696/976–1008 | 7,1–7,2 |
| Rob Run | 0.8.2 | 45,4 % | 12,5 | 8,5 | 2,7 % | 678/768 | 5,4 |
| Rob Run | 0.8.3 | 3–4 % | 17,9–19,1 | 12,9–13,3 | 13,6–14,5 % | 707–709/873–967 | 7,5–7,6 |

Coût isolé de la compensation (1080p, un passage) : ~28 ms ; sous charge ~80–95 ms par image, absorbé par 3 processus de préparation.

## 2026-12-18 — 0.8.4 : ordonnancement et interfaces
Même session, même machine, référence `0a46eb6` dans un arbre détaché ; détail dans [[VALIDATION-0.8.4]].

| Extrait | Version | Neutres | UI intacte | UI lisible | Pseudo annoté/s | Retard p50/p99 ms | Cœurs |
|---|---|---|---|---|---:|---|---:|
| Roblox | 0.8.3 | 13,6 % | 3,7 % | 3,9 % | 3,75 | 732/1076 | 7,9 |
| Roblox | 0.8.4 | 11,8–12,7 % | 11,2–13,8 % | 17,8–21,9 % | 7,2–9,0 | 785–805/1090–1175 | 5,2–5,5 |
| Rob Run | 0.8.3 | 2,9 % | 14,8 % | 14,8 % | 13,9 | 720/871 | 8,1 |
| Rob Run | 0.8.4 | 2,7–4,0 % | 25,9 % | 40,0–40,6 % | 12,4–15,4 | 713–718/928–1052 | 5,4–5,5 |
| Panel (indép.) | 0.8.3 | 0 % | 5,4 % | 5,4 % | — | 857/1104 | 7,8 |
| Panel (indép.) | 0.8.4 | 12,7–17 % | 74–78 % | 74–78 % | — | 963–1123/1224–1250 | 4,5–4,6 |

Reconnaissance isolée (CUDA, 1 034 lignes réelles) : 228 lignes/s en lot de 6, 264 en lot de 12, 325 en lot de 24. Compensation isolée : environ 36 ms par image avec 12 threads, 44 ms avec 1 thread.
