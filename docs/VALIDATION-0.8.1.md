# Validation expérimentale 0.8.1 — 18 décembre 2026

Branche `codex/streamguard-v0.8`. Référence 0.8.0 enregistrée au commit `8baba57`, 110 tests réussis en 148,44 s avant modifications. Même PC Windows, Ryzen 5 5600X, RTX 3060, environnements locaux existants. Deux originaux à 30 Hz fournis par l’utilisateur, référence Roblox A (220 images) et Rob Run B (377 images). Rejeux en 1920 × 1080 sans coordonnées, noms, fichiers de profil ni apprentissage préalable. Deux décors synthétiques indépendants complètent ces clips. Aucune certification de jeu.

## Détecteur seul avant optimisation du prétraitement

DirectML, 10 images réparties sur chaque extrait. Médianes en ms. Accord géométrique avec les boîtes de la passe 1920, sans reconnaissance. Au moins 70 % de la zone de référence couverte par une boîte de surface au plus six fois supérieure. Plusieurs candidats peuvent correspondre à une même détection. Le sous-ensemble petit mesure au plus 14 px de haut. Les mesures d’accord ne constituent pas une vérité terrain.

| Tenseur H × W, lot 1, 3 canaux | A ms | A /665 | A petits /109 | B ms | B /283 | B petits /16 |
|---|---:|---:|---:|---:|---:|---:|
| 352 × 640 | 39,2 | 153 | 0 | 35,4 | 62 | 0 |
| 544 × 960 | 58,7 | 233 | 4 | 51,0 | 113 | 0 |
| 704 × 1280 | 93,1 | 385 | 16 | 68,0 | 178 | 2 |
| 896 × 1600 | 115,8 | 457 | 20 | 93,8 | 232 | 10 |
| 1088 × 1920 | 172,3 | 665 | 109 | 125,4 | 283 | 16 |
| 960 + 1920 | 183,4 | 665 | 109 | 169,3 | 283 | 16 |
| 960 + deux recadrages dynamiques de largeur 768 au plus | 151,0 | 260 | 10 | 157,9 | 120 | 1 |
| Contours seuls | 7,1 | 56 | 5 | 8,0 | 17 | 2 |
| 960 + contours | 66,1 | 265 | 9 | 73,4 | 122 | 2 |

P95 de la passe 1920, 215 ms sur A et 146,4 ms sur B. Les recadrages supplémentaires produisent des hauteurs de 256 à 736 px. Le banc dynamique compare des échantillons espacés et utilise la dernière image comme prédécesseur de la première. Il teste la charge et la couverture des propositions, sans reproduire une trajectoire continue.

Sur les 54 étiquettes synthétiques annotées de course et d’arène, 40 petites, rappel de 31/54 et 19/40 à 640, 46/54 et 33/40 à 960, 48/54 et 35/40 à 1920. Contours seuls 46/54, 35/40. Le plein cadre reste nécessaire et insuffisant. Les contours seuls ne sont pas retenus, aucune dépendance ou poids supplémentaire installé.

La table de normalisation calcule les 256 valeurs possibles de chaque canal avec la fonction du modèle. Sur 20 entrées réelles de 1920 × 1088, égalité bit à bit avec le prétraitement RapidOCR. Avant/après sur A, 73,27 → 7,45 ms. Sur B, 72,27 → 7,65 ms. Les résultats, mesurés sous charge, portent exclusivement sur la préparation du tenseur.

## Reconnaissance seule

60 recadrages par vidéo, six lignes hautes par image. Temps cumulé divisé par le nombre de lignes, en ms, orientation comprise. La confiance OCR ne donne pas une précision annotée.

| Fournisseur | A individuel / 3 / 6 | B individuel / 3 / 6 | Choix |
|---|---|---|---|
| DirectML | 17,90 / 28,99 / 17,21 | 11,00 / 26,50 / 15,21 | 1 pour la latence initiale |
| CUDA | 16,48 / 25,67 / 15,69 | 12,84 / 7,35 / 6,24 | 6 |
| CPU | 18,38 / 17,88 / 18,63 | 13,56 / 13,18 / 15,56 | 3 |

Le premier essai DirectML simultané a provoqué une erreur ONNX. Les appels GPU sont désormais sérialisés pour ce fournisseur. Un essai avec détection GPU et lecture CPU a saturé davantage le CPU (jusqu’à 7,9 cœurs, 2,72 i/s sur B avec CUDA sous charge). En isolant la détection DirectML, libérer le propriétaire des sessions avant la fin de l’inférence a aussi provoqué une violation d’accès native. Le détecteur garde maintenant une référence forte. Le scénario isolé repasse sur trois images.

## Reproduction locale

```powershell
$a = (Get-ChildItem *011940.mp4).FullName
$b = (Get-ChildItem *181229.mp4).FullName
$py = '.venv\Scripts\python.exe'
$cu = '.venv-cuda\Scripts\python.exe'
& $py tools/measure_presence.py --video $a --compare-inputs
& $py tools/measure_presence.py --video $b --compare-inputs
& $py tools/measure_lines.py DmlExecutionProvider $a $b
& $py tools/measure_lines.py CPUExecutionProvider $a $b
& $cu tools/measure_lines.py CUDAExecutionProvider $a $b
& $cu tools/validate_progressive.py --provider CUDAExecutionProvider --video $a --count 220 --audit
& $cu tools/validate_progressive.py --provider CUDAExecutionProvider --video $b --count 377 --audit
& $py tools/validate_progressive.py --video $a --count 220
& $py tools/validate_progressive.py --video $b --count 377
& $cu tools/validate_progressive.py --provider CUDAExecutionProvider --scene race --count 120
& $cu tools/validate_progressive.py --provider CUDAExecutionProvider --scene arena --count 120
& $py -m pytest tests -q --tb=short
```

Les commandes actuelles utilisent le prétraitement optimisé. Les essais de détection initiaux précèdent cette optimisation. Le banc de rejeu mesure dans un consommateur mémoire, sans encodeur ni OBS. Les taux incluent la vidange du retard de 650 ms, sans le préchauffage ni l’audit après rejeu. Les compteurs de reconnaissance incluent les vérifications, une inférence pouvant regrouper plusieurs lignes. L’utilisation GPU est celle de la carte entière échantillonnée par nvidia-smi, sans attribution exclusive à StreamGuard. Les mesures de mémoire sont des pics de processus en Mo, la VRAM est échantillonnée par DXGI.

## Rejeu complet avec PP-OCRv6 seul pour la présence

Le débit avec alias compte les images de sortie distinctes par empreinte, contenant au moins une plaque vérifiée. Le reste de l'image peut comporter des masques ou des erreurs. Les colonnes masques seuls et neutres comptent toutes les sorties, y compris les doublons.

| Source | Capture = sortie/s | Détection/s | OCR/s | Avec alias distinctes/s | Masques seuls | Neutres | Délai p50/p95/p99 ms |
|---|---:|---:|---:|---:|---:|---:|---|
| A CUDA | 27,42 | 7,60 | 10,22 | 41 / 8,02 = 5,11 | 32 | 147/220 | 685/898/974 |
| B CUDA | 28,49 | 9,22 | 7,71 | 70 / 13,23 = 5,29 | 77 | 230/377 | 673/737/787 |
| A DirectML | 26,78 | 4,87 | 11,56 | 3,53 | 23 | 168/220 | 670/895/966 |
| B DirectML | 28,51 | 5,97 | 12,48 | 0,98 | 81 | 283/377 | 664/697/728 |
| Course CUDA | 24,13 | 9,25 | 3,62 | 9,85 | 60 | 0/120 | 806/1002/1015 |
| Arène CUDA | 23,55 | 8,83 | 6,67 | 1,37 | 108 | 5/120 | 931/1153/1167 |

| Source | Cœurs CPU moyens | GPU % | RAM Mo | VRAM Mo | File Mo |
|---|---:|---:|---:|---:|---:|
| A CUDA | 4,01 | 68,6 | 2067 | 1426 | 187 |
| B CUDA | 3,93 | 71,7 | 2293 | 1560 | 193 |
| A DirectML | 3,60 | 68,0 | 1064 | 835 | 187 |
| B DirectML | 3,61 | 65,5 | 1000 | 854 | 143 |
| Course CUDA | 3,03 | 74,5 | 1876 | 1426 | 180 |
| Arène CUDA | 2,92 | 79,1 | 1870 | 1426 | 212 |

Aucune perte de file ni erreur signalée. Cinq expirations sur l’arène. Les mesures précédentes CUDA donnaient 4,07 et 6,12 i/s avant la dernière optimisation de composition, et 2,08 et 1,73 sous forte charge GPU. La variabilité exclut toute promesse de 5 i/s soutenues.

Sur six sorties non neutres distinctes par vidéo CUDA, 0 correspondance OCR sur 75 couples candidat-image pour A. Sur B aucun candidat de référence, donc résultat indéterminé. Les contrôles d’interface classés ordinaires sont absents à la relecture dans 182/182 cas sur A et 32/32 sur B. C’est un indice fort de surmasquage. Ni les faux positifs ni les fuites réelles ne peuvent être chiffrés exhaustivement sans annotations humaines indépendantes. Les deux tests utilisent le même moteur de lecture.

Sur la course, 0/519 rectangles sensibles inchangés et score modifié sur 95/98 images uniques non neutres. Sur l’arène, **1/594 rectangle sensible entièrement inchangé**, score modifié sur 109/113. Une modification partielle peut laisser un texte lisible.

## Comparaison historique

[[VALIDATION-0.8.0]] sur A, DirectML et retard de 2 s, donnait 0 i/s distincte avec alias, 219/220 neutres, 23,25 captures/s, 0,32 analyse/s et 6,76 appels OCR/s. Délai 2024/2036/2045 ms, 2,41 cœurs, 1224 Mo RAM et 1039 Mo VRAM. Les différences de tampon, de charge et de fournisseur empêchent d’attribuer tous les gains à l’algorithme. Aucune référence historique sur B. Les résultats calibrés de 0.8.0 ne sont pas comparables.

## Résultats finaux avec protection complémentaire D063

La régression de l’arène a motivé une passe exhaustive de 120 images. Avec la marge de masquage, PP-OCRv6 manque totalement trois étiquettes et partiellement trois autres sur 630. L’ajout de contours Sobel ne corrige aucun de ces six cas. La fermeture horizontale après extraction des traits fins clairs et sombres sépare mieux le texte des lignes du décor. La commande `& $py tools/measure_presence.py --strokes` mesure la couverture totale d’un rectangle annoté par une proposition avec marge. Course et arène donnent chacune 630/630, dont 480/480 petits. Temps p50/p95/p99 en ms de 12,94/20,64/43,86 et 12,92/18,32/19,99. Les deux décors partagent le même générateur de glyphes. Cette mesure ne prédit pas le rappel sur des polices inconnues.

| Source | Capture = sortie/s | Détection/s | OCR/s | Avec alias distinctes/s | Alias total (distinct) | Masques seuls | Neutres | Délai p50/p95/p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| A CUDA | 27,18 | 9,27 | 18,53 | **6,42** | 52 (52) | 38 | 130/220 | 687/1021/1102 |
| B CUDA | 28,51 | 11,95 | 10,59 | **8,85** | 118 (117) | 70 | 189/377 | 672/711/728 |
| A DirectML | 27,50 | 6,50 | 29,87 | 6,25 | 50 (50) | 21 | 149/220 | 674/832/880 |
| B DirectML | 28,48 | 7,02 | 21,38 | 2,87 | 38 (38) | 79 | 260/377 | 668/704/737 |
| Course CUDA | 25,74 | 14,16 | 8,58 | 19,52 | 92 (91) | 28 | 0/120 | 704/739/747 |
| Arène CUDA | 25,07 | 12,75 | 11,70 | 4,39 | 21 (21) | 99 | 0/120 | 734/928/938 |

| Source | Analyse p50/p95 ms | Cœurs CPU | GPU % | RAM Mo | VRAM Mo | File Mo | Surface opaque moyenne¹ |
|---|---|---:|---:|---:|---:|---:|---:|
| A CUDA | 97/135 | 5,00 | 46,4 | 2182 | 1426 | 212 | 18,1 % |
| B CUDA | 78/100 | 4,96 | 52,2 | 2390 | 1560 | 137 | 12,5 % |
| A DirectML | 144/172 | 4,61 | 30,2 | 1069 | 835 | 168 | 22,0 % |
| B DirectML | 131/174 | 4,20 | 33,2 | 1020 | 892 | 149 | 15,4 % |
| Course CUDA | 61/67 | 3,87 | 49,3 | 1992 | 1426 | 137 | 42,6 % |
| Arène CUDA | 64/79 | 3,85 | 45,6 | 2005 | 1426 | 168 | 34,0 % |

¹ Fraction des pixels de couleur exacte du masque sur les sorties non neutres distinctes. Les plaques d’alias et les pixels naturellement de cette couleur peuvent biaiser cet indicateur.

Aucune erreur ni perte de file. Sur A CUDA, une expiration et 129 neutralisations pour mouvement. Sur B CUDA, 189 neutralisations pour mouvement. L’occupation GPU globale nettement inférieure empêche d’attribuer l’accélération au filtre additionnel. Un seul passage complet de cette configuration par fournisseur. Les valeurs sont des mesures de rejeu court en mémoire. Le chemin interactif `live_run.py` conserve ses propres valeurs par défaut de retard et d’intervalle.

### Contrôle de confidentialité et de qualité

- CUDA, six images par extrait. A donne 0 correspondance sur 65 couples candidat-image. B ne fournit aucun candidat de référence. Les 170 et 32 contrôles ordinaires respectifs ne sont plus relus. Impossible de valider les identités substituées ou de conclure à zéro fuite. La relecture des plaques vérifie le texte généré, pas la pertinence de remplacer la région.
- Course et arène donnent 0 rectangle sensible intégralement inchangé sur 615 et 630 respectivement. Le témoin de score public est modifié dans 90/117 et 103/120 images distinctes non neutres. Le surmasquage reste majeur. Une comparaison de pixels ne détecte pas toute divulgation partielle.
- Palier de débit atteint ponctuellement sur les deux extraits CUDA. **Validation produit refusée**. Avant de viser 15 Hz, annoter indépendamment les apparitions, disparitions, scènes en rotation et textes publics de jeux distincts. Mesurer par image le rappel, les fuites lisibles, la précision des remplacements et la continuité d’identité, puis répéter sous charge contrôlée. Les deux vidéos fournies et les scènes artificielles ne suffisent pas à établir une compatibilité inter-jeux.

## Vérifications finales

`.venv\Scripts\python.exe -m pytest tests -q --tb=short` donne 123 tests réussis en 121,69 s, dont les 13 cas de `tests/unit/test_progressive.py`. Compilation `-m compileall -q src tools tests` et contrôle `git diff --check` sur les chemins modifiés sans erreur. Aucune installation. La référence Git reste la 0.8.0.
