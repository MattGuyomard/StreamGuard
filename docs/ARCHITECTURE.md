# Architecture

> [!info] État au 2026-12-17
> Implémenté : moteur **image statique** (phase 1), Test Lab, **vidéo hors ligne** (phase 2, Video Lab) avec composition par sprites (0.4.0). Capture directe, OBS : non implémentés. Le moteur n'importe jamais Qt ; l'interface n'appelle le moteur que par `StaticImagePipeline`.

## Flux phase 1

```mermaid
flowchart TD
  A[Image importée] --> B[OCR local RapidOCR / PP-OCRv6 ONNX]
  B --> C[Mots + lignes + suggestions de catégorie]
  C --> D[Sélection utilisateur ou zone tracée]
  D --> E[Analyse du style]
  E --> F[Masque de suppression conservateur]
  F --> G{Fond}
  G -->|uniforme| G1[remplissage couleur]
  G -->|dégradé| G2[modèle plan]
  G -->|texturé| G3[clonage de patch voisin / Telea + grain]
  G1 & G2 & G3 --> H{Résidu de texte ?}
  H -->|oui| X[Bloc opaque]
  H -->|non| I[Rendu du remplacement]
  I --> J{Relecture OCR : original lisible ?}
  J -->|oui| X
  J -->|non| K[Zone protégée]
  E & F & I -->|exception| X
  D -->|zone hors image / frame invalide| S[Écran neutre : toute la sortie]
```

Aucun chemin ne renvoie l'image brute comme résultat protégé ; seule l'absence volontaire de sélection donne l'état `no_selection`, affiché comme tel.

## Modules (`src/streamguard/`)
| Module | Rôle | Fichiers |
|---|---|---|
| core | géométrie, types (`TextRegion`, `OcrResult`), erreurs explicites | `core/*.py` |
| ocr | interface `OcrBackend` remplaçable ; backend RapidOCR (mots via CTC) | `ocr/base.py`, `ocr/rapidocr_backend.py` |
| classification | règles explicables (pseudos déclarés, coordonnées, IP, serveurs, codes) ; suggestions seulement | `classification/rules.py` |
| style | modèle de fond robuste, masque de glyphes, couleurs, contour, ombre, hauteur d'encre, graisse, angle ; police proche | `style/analyzer.py`, `style/fonts.py` |
| reconstruction | masque conservateur, uniforme / plan / clonage de patch / Telea+grain, contrôle de résidu | `reconstruction/inpaint.py` |
| render | rendu Pillow FreeType (couleur, contour, ombre, rotation), ajustement à la zone | `render/text_renderer.py` |
| anonymize | alias de session (HMAC + clé aléatoire, aucun pseudo stocké en clair) | `anonymize/aliases.py` |
| privacy | états `RegionStatus` / `OutputState`, écran neutre | `privacy/failsafe.py` |
| pipeline | orchestration statique, mesures par étape, vérification anti-fuite | `pipeline/static_pipeline.py` |
| io | import/export Unicode-safe | `io/images.py` |
| config | JSON versionné (`schema_version`), refus des versions futures | `config.py` |
| testing | fixtures synthétiques déterministes avec vérité terrain | `testing/synthetic.py` |
| app | PySide6 : fenêtre, Test Lab, vues, thème, tâches hors thread GUI | `app/*.py` |

Modules prévus non créés (phases suivantes) : capture, tracking, video pipeline, output/OBS, profiles. Ils se brancheront sur `OcrBackend`, `StyleAnalyzer`, `Reconstructor`, `TextRenderer` et l'état fail-closed existants.

## Invariants testés
- Pixels hors zones déclarées (`ProtectionResult.modified_mask`) strictement identiques.
- Un remplacement qui laisse l'original lisible (relecture OCR) passe en bloc opaque.
- Exception dans une zone connue → bloc opaque de la zone ; frame invalide ou zone introuvable → écran neutre.
- La reconstruction ne clone jamais une zone contenant un autre texte détecté (évite de dupliquer un autre pseudo).
- L'OCR fonctionne avec toutes les connexions réseau refusées.

## Choix techniques
Voir [[DECISIONS]] D008 à D016 et [[DEPENDENCIES]]. Mesures : [[BENCHMARKS]]. Tests : [[TESTING]].

## Phase 2 : vidéo hors ligne (`src/streamguard/video/`)
```
VideoFileSource (OpenCV/FFmpeg, Frame immuable : id, pts monotone)
  → tampon borné de K images (chunk entre deux keyframes OCR)
  → keyframe toutes les K images + à chaque coupe (Bhattacharyya HSV > 0,3 ou changement de taille)
  → détections (pseudos déclarés / catégories, seuil) sur les keyframes a et b
  → suivi TemplateTracker (TM_CCOEFF_NORMED) a→avant et b→arrière dans le chunk
  → fusion : zone suivie, sinon zone gardée opaque jusqu'à la keyframe suivante (avant) / 1 image de marge (arrière)
  → StaticImagePipeline.protect(known_regions, font_hint, verify=keyframe seulement)
  → VideoFileSink (mp4v, sans audio) + FrameStats par image → VideoReport
```
- Échec OCR d'une keyframe → tout le chunk en écran neutre (`BLOCKED`). Exception de rendu → bloc opaque, sinon écran neutre. Mode d'urgence → écran neutre immédiat.
- Cache de police par texte hors keyframes, vidé à chaque coupe (B006).
- `video/audit.py` : relecture OCR de chaque image de la sortie (recherche de fuites, utilisée par le Video Lab et les tests).
- UI : `app/video_lab.py` (import, règles, protection vers un nouveau fichier, lecture image par image côte à côte, état par image, audit, rapport). La source n'est jamais écrasée.
- Détection (0.3.0) : règles texte + **mise en page** (`classification/layout.py`, colonnes de classement) + zones de pseudos ; les pseudos trouvés par la structure sont **appris en mémoire** et reconnus ensuite par le texte. `prescan()` fait une première passe hors ligne. Entre keyframes : interpolation si le texte est lu aux deux, sinon suivi (fenêtre 4 h) ; un pseudo non relu mais suivi est reporté au plus 2 keyframes.
- Le texte visible moins de K images entre deux keyframes peut ne jamais être détecté (L009). Pas de temps réel (≈ 2-6 i/s en 480×270, [[BENCHMARKS]]).

## 0.4.0 : rendu une fois, composition à chaque image

Inspiré des filtres de réalité augmentée (détecter rarement, suivre et composer à chaque image), sans modèle génératif ([[RESEARCH-SCENE-TEXT]], D030–D036).

```mermaid
flowchart TD
  F[Image] --> M{Mouvement > 5 ou keyframe K ?}
  M -->|oui| O[OCR plein cadre + relecture x2 des petits textes]
  M -->|non| T[Suivi / interpolation]
  O --> D[Détections : règles, mise en page, zones, noms appris]
  T --> D
  D --> S{Sprite vérifié et pixels d'origine identiques ?}
  S -->|oui| C[Recoller le sprite : quelques ms, image identique]
  S -->|non| P[Chemin complet : style partagé par colonne, masque des traits, fond, rendu]
  P --> V{Keyframe ?}
  V -->|oui| VB[Relecture OCR groupée]
  VB -->|lisible| X[Bloc opaque]
  VB -->|non lisible| N[Nouveau sprite en cache]
  V -->|non| OUT[Sortie]
  C & N & X --> OUT
```

- `video/sprites.py` : `SpriteCache` (LRU 256, âge 600 images, vidé à chaque coupe). Clé = texte lu ; validité = pixels d'origine. Aucun sprite n'est créé sans relecture OCR réussie.
- `VideoProtector._column_fonts` : une police et une taille par colonne de pseudos.
- `reconstruction/inpaint.build_removal_mask` : traits seulement sur fond texturé.
- `StaticImagePipeline._verify_batch` : une relecture par groupe de zones.
- Compositing CPU (numpy). Le passage GPU (textures, DirectML pour l'OCR) est prévu avec la capture directe (phase 3).

## 0.7.0 : architecture produit (cible)
```
Jeu (intact) ──► Capture Windows (WGC/DXGI, sans injection) ──► file bornée ──► composition à cadence fixe ──► sortie protégée ──► OBS
                                      │                                  ▲
                                      └──► détection/OCR asynchrone ─────┘ (régions + identités, horodatées)
Matériel détecté (CPU, GPU, RAM, VRAM, moteurs) ──► sélection du moteur + mode (Performance / Équilibré / Qualité) ──► budgets
Arrêt immédiat : un drapeau partagé arrête capture, inférence et sortie ; la sortie passe à l'écran neutre, jamais à l'image brute.
```
- `system/hardware.py` : inventaire du matériel sans droits administrateur (DXGI pour les GPU et la VRAM, API Windows pour la RAM, fournisseurs ONNX Runtime réellement chargeables).
- `system/backends.py` : ordre de préférence des moteurs selon le matériel et le mode ; un moteur n'est retenu qu'après un essai réel de chargement.
- `live/` : prototype de capture en direct (boucles découplées, files bornées, arrêt immédiat).
- Packaging : voir [[PACKAGING]].
