# Architecture

> [!info] État au 2026-12-17
> Implémenté : moteur **image statique** (phase 1) et Test Lab. Vidéo, capture, OBS : non implémentés. Le moteur n'importe jamais Qt ; l'interface n'appelle le moteur que par `StaticImagePipeline`.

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
