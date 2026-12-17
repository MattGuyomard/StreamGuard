---
tags: [recherche, rendu, architecture]
date: 2026-12-17
---
# Recherche : édition de texte de scène et rendu natif

> [!info] Objet
> Évaluer si le Scene Text Editing (STE), la génération de polices et le rendu temps réel façon réalité augmentée peuvent rendre le remplacement indiscernable d'un mode streamer natif, sans casser les contraintes du projet. Liens : [[ARCHITECTURE]], [[DECISIONS]] (D029–D033), [[BENCHMARKS]], [[ROADMAP]].

## 1. Architecture cible demandée et état réel

| Étape | Rôle | État dans StreamGuard |
|---|---|---|
| 1 Détecter le pseudo | OCR + règles + mise en page | Implémenté (RapidOCR PP-OCRv6, `classification/`) |
| 2 Isoler les caractères au pixel | segmentation des traits | Implémenté : `StyleAnalysis.ink_mask` (remplissage) et `foreground_mask` (remplissage + contour + ombre), modèle de fond robuste. **Nouveau** : l'effacement suit les traits sur fond texturé (D031) |
| 3 Analyser le style | police, couleur, taille, contour, ombre, angle | Implémenté (`style/analyzer.py`, police la plus proche dans la bibliothèque locale). **Nouveau** : style partagé par colonne (D032) |
| 4 Générer une texture transparente | alias rendu dans le style | Implémenté (Pillow FreeType, RGBA) mais refait à chaque image |
| 5 Garder la texture en mémoire | cache | **Nouveau** : cache de sprites vérifiés (D030) |
| 6 Suivre le texte | position, taille, transformations | Implémenté pour la translation (template + interpolation) ; échelle/rotation : non |
| 7 Reconstruire le fond | inpainting local | Implémenté (uniforme / plan / clonage de patch / Telea + grain) |
| 8 Composer à chaque image (GPU) | compositing | CPU (numpy) ; le recollage d'un sprite coûte quelques ms ; GPU non fait |
| 9 Régénérer seulement si nécessaire | invalidation | **Nouveau** : sprite réutilisé uniquement si les pixels d'origine sont identiques ; sinon chemin complet (qui garde ses replis opaques) |

L'architecture demandée est donc très proche de l'existante : le manque réel était le **cache** (étapes 5, 8, 9), la **cohérence entre pseudos** et l'**effacement trop large** sur fonds texturés. Les étapes 1–3 et 7 n'avaient pas besoin d'un modèle génératif.

## 2. Technologies examinées (licences vérifiées le 2026-12-17)

| Projet | Ce qu'il fait | Licence code / poids | Verdict pour StreamGuard |
|---|---|---|---|
| SRNet (youdao-ai) | STE : remplace un mot en gardant le style (réseau génératif) | **GPL-3.0** (dépôt) | Écarté : GPL incompatible avec une commercialisation fermée ; pas de poids officiels ; TensorFlow 1 |
| STEFANN | génère des caractères dans le style d'origine | Apache-2.0 (code) | Référence seulement : modifie lettre par lettre, résolution faible, lent ; notre alias est rendu avec une vraie police, plus net |
| EraseNet | suppression de texte de scène | MIT (code) | Idée reprise : masque de traits + reconstruction locale. Modèle non intégré : poids entraînés sur photos (SCUT-EnsText), pas sur des HUD |
| ProPainter | inpainting vidéo temporel | licence S-Lab non commerciale | Écarté (licence, lenteur) |
| FontDiffuser | génération de police one-shot (diffusion) | **non commercial** (recherche) | Écarté |
| DiffSTE, FLUX-Text, AnyText | STE par diffusion | DiffSTE MIT ; FLUX-Text dépend d'une base FLUX (Dev non commercial) | Écartés pour le direct : plusieurs secondes par mot sur GPU, résultats non déterministes (scintillement), VRAM de plusieurs Go |
| MI-GAN (Picsart) | inpainting léger « mobile » | MIT code **et** poids (LICENSE-WEIGHTS lu) ; export ONNX fourni | **Candidat** pour les fonds texturés complexes (panneaux 3D) si le clonage de patch ne suffit pas. Jeux d'entraînement Places2/FFHQ : conditions propres à vérifier avant distribution |
| LaMa (big-lama) | inpainting de grande qualité | Apache-2.0 (miroirs, non vérifié sur le dépôt officiel) | Trop lourd pour 60 i/s ; éventuellement hors ligne |
| SAM 2 | segmentation + suivi avec mémoire | Apache-2.0 (code et poids) | Plus tard : mode apprentissage sur jeux inconnus (repérer un panneau entier). Trop lourd pour le direct |
| OpenCV flot optique | suivi de pixels | Apache-2.0, déjà installé | À intégrer dans la phase vitesse (suivi entre deux OCR) |
| MediaPipe | graphe temps réel détecter rarement / suivre / rendre | Apache-2.0 | Référence d'architecture, pas de dépendance |

Sources : dépôts GitHub [SRNet](https://github.com/youdao-ai/SRNet), [STEFANN](https://github.com/prasunroy/stefann), [EraseNet](https://github.com/lcy0604/EraseNet/blob/master/LICENSE), [FontDiffuser](https://github.com/yeungchenwa/FontDiffuser), [DiffSTE](https://github.com/UCSB-NLP-Chang/DiffSTE), [FLUX-Text](https://arxiv.org/abs/2505.03329), [MI-GAN](https://github.com/Picsart-AI-Research/MI-GAN), [SAM 2](https://github.com/facebookresearch/sam2), [big-lama (miroir)](https://huggingface.co/smartywu/big-lama/raw/main/README.md).

**Conclusion.** Les modèles génératifs de STE sont soit non commerciaux (GPL, recherche), soit trop lents et instables pour 60 i/s. Pour des interfaces de jeu (texte plat, net, souvent sur panneau), une **vraie police rendue** dans le style mesuré est plus nette et parfaitement stable d'une image à l'autre. Le gain réel vient de l'ingénierie temps réel : cache, cohérence, masques fins, GPU.

## 3. Prototypes et mesures (cette machine, CPU seul)

### 3.1 Coût actuel (vidéo réelle 1440p, keyframe)
Mesure `breakdown` sur 2 images du classement : la **relecture OCR de vérification** représente ≈ 86–88 % du temps de protection d'une keyframe (6,5 s sur 7,6 s pour 8 pseudos ; 17,4 s sur 19,8 s pour 26). Sans elle : ≈ 75 ms par pseudo (style ≈ 25, masque ≈ 13, fond ≈ 18, rendu ≈ 15 ms ; machine chargée).

### 3.2 Cache de sprites vérifiés (D030)
`video/sprites.py`. Un sprite = pixels d'origine de la zone, pixels protégés, masque des pixels modifiés. Créé seulement après une relecture OCR réussie. Réutilisé si, à la position suivie (±2 px), les pixels d'origine diffèrent de moins de 4 en moyenne et 28 au 99e centile. Invalidation : contenu différent, coupe, âge (600 images), capacité LRU (256).
- Classement statique (test synthétique, bruit ±1) : 32 réutilisations sur 32 possibles, sortie identique d'une image à l'autre, aucune fuite.
- Un sprite ne s'applique pas à un texte posé sur un fond qui bouge (panneau 3D) : chemin complet, comme avant.

### 3.3 Style partagé par colonne (D032)
Image 73 de la vidéo réelle (classement de 8 pseudos) : choix de police par pseudo = **8 polices différentes** ; vote par colonne = **1 police et 1 taille** pour tout le classement. Visuellement : lignes homogènes comme dans un vrai mode streamer.

### 3.4 Effacement au niveau des traits (D031)
Fixtures synthétiques texturées avec fond propre connu (`maskcmp`) :

| Masque | Textes | Erreur moyenne vs fond propre | Pixels refaits dans la boîte | Fuites OCR |
|---|---|---|---|---|
| Rectangle (avant) | 80 | 17,4 | 98 % | 0 |
| Traits, marge 0,15 h | 80 | 11,6 | 75 % | 0 |
| Traits, marge 0,08 h | 80 | 10,4 | 60 % | **10** |
| Traits, marge 0,20 h (retenu) | 120 (autres graines) | 13,2 | 82 % | 0 |
| Traits, marge 0,12 h | 120 | 10,6 | 68 % | 0 (2 rejets résidu) |

Marge 0,20 h retenue : la marge 0,08 h laisse fuir l'anticrénelage ; 0,20 h garde une sécurité. Les fonds uniformes et dégradés gardent le rectangle (remplissage exact, aucune différence visible).

## 4. Ce qui reste (par gain attendu)
1. **Vérification groupée** : une seule relecture OCR sur l'union des zones au lieu d'une par pseudo (≈ 87 % du temps des keyframes).
2. **GPU** : onnxruntime-directml pour l'OCR ; compositing des sprites sur GPU en direct (phase 3).
3. **Flot optique** (Lucas-Kanade) pour suivre les coins des lettres entre deux OCR, y compris l'échelle.
4. **MI-GAN ONNX** pour les panneaux 3D texturés, si le clonage de patch montre ses limites (benchmark à faire).
5. Polices libres supplémentaires proches des polices de jeux courantes (licences OFL), sans extraire les polices des jeux.
