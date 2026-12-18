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

## 0.8.0 — deux circuits et contrat de publication

- Capture privée BGR immuable. File de sortie limitée à 256 images et 768 Mio par défaut, dernière image pour analyse, aucune attente d’inférence dans la capture. Un redimensionnement interrompt le direct et demande une nouvelle calibration.
- Circuit intelligent dans `live/analyzer.py`. En général, réutilisation de la classification vidéo. Pour un profil de lignes horizontales explicitement localisées, orientation et reconnaissance seules par lots de six, masquage inconditionnel des emplacements. L’identité de session détermine l’alias. Une analyse du style fournit une couleur de fond uniforme, puis une plaque entièrement régénérée est relue. En cas de doute la plaque reste opaque. Ne jamais présenter le profil comme une protection générale.
- Circuit rapide dans `live/coverage.py`. Instantané sous verrou, contrôle des deux distances et du couple identifiant/image. Une analyse exacte peut être utilisée seule. Entre deux analyses, les différences BGR natives sont étendues en cellules opaques. Au-delà de 65 % de couverture, écran neutre. HUD ancré, menu et panneau suivis par LK aller-retour et homographie, gabarits pour les flottants. Le suivi ajoute des masques sans en retirer. Le type est choisi par appelant, sans identification automatique des plans.
- Les états CLEAR, MASKED, REPLACED et BLOCKED décrivent la décision pour le périmètre analysé. Une absence de texte sur une image analysée peut rester un faux négatif. Une scène inconnue en mouvement entraîne encore beaucoup de blocages.
- Ressources séparées en direct. Alias de session, style recalculé sur modification du recadrage, couche RGBA indexée par texte et style (512 entrées, 64 Mio), fond plat et tuile vérifiée invalidés au moindre changement des pixels ou dimensions. Pose et masque redéfinis à chaque publication. En différé, le sprite complet (256 entrées, 128 Mio) dépend toujours du fond. Les masques locaux et les surfaces de reconstruction restent temporaires. Le profil de production ne réduit pas la résolution OCR.
- Budget partagé de 1 536 Mio pour file et historique direct, avec historique plafonné à 256 analyses. Échéance de publication par défaut au délai + 500 ms. Surveillance toutes les 500 ms du pic de mémoire résidente Windows et du segment local DXGI du processus, seuils 3 Gio et 2 Gio. Mesure DXGI facultative selon pilote, nœud 0. Arrêt après franchissement détecté, aucune réservation matérielle. En différé, tampon dimensionné sur 1 Gio estimé pour BGR + gris et 120 images d’anticipation au plus. Les rapports conservent 4 096 éléments récents et les totaux de sortie.
- Un arrêt explicite abandonne le tampon. Les destinations interactives doivent fournir `neutralize()` qui ferme la publication et interrompt une écriture en cours. Un fichier synchrone termine son écriture et reçoit une image neutre. La fin normale d’un rejeu respecte les échéances. Un appel ONNX natif en cours peut terminer en arrière-plan.
- Frontière native proposée après mesure. Remplacer les tableaux de capture et de composition par des poignées de textures D3D11 privées et une surface protégée distincte. Préserver le contrat d’identité, les budgets, la décision et la neutralisation. Aucun composant natif ajouté.

Voir [[AUDIT-0.7.0]] et [[VALIDATION-0.8.0]].

## 0.8.1 — détection de texte sans profil

Le chemin général de `tools/live_run.py` instancie `ProgressiveAnalyzer`. Le moteur 0.8 calibré reste accessible aux bancs de comparaison. Aucun accès au processus du jeu.

1. `ocr/presence.py` utilise uniquement la session de détection PP-OCRv6. La table de normalisation dérive des 256 octets possibles et des paramètres du modèle. La mémoire NCHW est réutilisée par un seul producteur. La résolution du direct suit celle de la capture, arrondie au multiple de 32. Les autres échelles restent expérimentales. Une ouverture et une fermeture morphologiques isolent aussi les traits fins sur fonds clairs ou foncés. Seules les propositions non couvertes par les marges existantes sont ajoutées. Ces indices seuls ne peuvent pas autoriser la publication.
2. `LiveEngine` publie les coordonnées avant toute lecture. Chaque détection devient une protection provisoire. Sans boîte exploitable sur une image non calibrée, la couverture est inconnue. Le moteur bloque. Avec des boîtes, toute la région détectée reste occultée pendant les calculs. Une détection partielle peut néanmoins manquer un nom.
3. Un worker de reconnaissance reçoit la dernière analyse disponible, une seule requête en attente. L’ancien travail non commencé est remplacé, les masques déjà publiés subsistent. Les lignes sont priorisées par nouveauté, incertitude et structure tabulaire. Limite de 18 lignes et budget souple de 115 ms entre lots. Orientation et reconnaissance seules, sans nouvelle détection. Verrou autour de l’inférence DirectML après erreur sous concurrence. CUDA emploie les sessions distinctes.
4. États par région dans `live/coverage.py` et `live/progressive.py`. Un résultat incertain, périmé ou non traité conserve le masque. Un compteur public très structuré doit être relu deux fois à ≥ 0,99 en 500 ms, même contenu, mêmes coordonnées et même empreinte des pixels. Seule l’image analysée elle-même peut en bénéficier. Une étiquette numérique seule reste occultée. Les propositions de pseudo issues des règles ou de la structure peuvent être des faux positifs.
5. Le fond des alias est intégralement synthétique. Un alias compact est essayé sur les petites régions, puis relu avant affichage. Les mises à jour sont atomiques sous verrou, pour la même instance de frame et les mêmes boîtes, avant prise en charge par la sortie. Les tuiles doivent être immuables et respecter le budget. La reconnaissance ne reçoit jamais la surface de sortie.
6. Sur les images intermédiaires, les pixels modifiés sont toujours couverts par cellules. HUD fixe, groupes alignés suivis par LK aller-retour et homographie, gabarits pour les éléments isolés. Le regroupement est géométrique et peut confondre menu et panneau 3D. Une ancienne plaque vérifiée peut recouvrir un masque après redétection et confirmation locale. Quatre analyses antérieures au maximum sur 450 ms, pistes de 600 ms sans renouvellement par prédiction, 64 pistes et 64 tuiles en cache. Les anciennes plaques ne restituent jamais un fond source.

Les budgets, l’arrêt, le contrôle des deux distances et les écrans de secours de la 0.8 restent en place. Voir [[VALIDATION-0.8.1]].

## 0.8.2 — fiabilité sur vidéo non calibrée

- `LiveStats.reasons` compte une cause par sortie neutre. `trace` conserve les 4096 derniers couples numéro et cause. Les pertes de file, erreurs terminales, changements locaux et suivis perdus restent des événements distincts. `ProgressiveAnalyzer.counts` détaille les boîtes nouvelles ou déplacées, les incertitudes et les erreurs de lecture. Une saturation peut supprimer une image avant toute publication.
- `layout_guard.missing_cells` recherche un pas vertical répété avec colonne adjacente remplie. Il peut seulement ajouter des masques. La pastille verte à gauche d’une ligne sert à prioriser une lecture et à proposer un alias sur une chaîne compatible. Elle ne permet jamais de déclarer une zone publique.
- La 0.8.1 gardait même les régions classées non sensibles opaques, sauf compteurs très contraints. Les seules lectures du lot prioritaire ne couvraient pas les commandes. Désormais, quelques places sont réservées aux bords d’interface. `PublicEvidence` exige deux lectures récentes à géométrie proche, des expressions structurées ou une barre d’au moins trois commandes distinctes. Les mots isolés ne suffisent pas. Une mention légale complète peut corriger une classification générique de message. Les décisions des deux analyses encadrantes et les pixels exacts des trois images doivent concorder pour conserver une zone publique intermédiaire. Les masques voisins restent prioritaires.
- Le mode automatique traite les panneaux sur une fenêtre locale avec marge et regroupe les pixels modifiés en cellules de 24 px au maximum. Le test BGR intégral, le halo, les masques des deux analyses, les seuils de 65 %, les délais et les budgets restent actifs. Aucun remplissage du flux par répétition d’anciennes images.
- Le banc reçoit les rectangles effectivement composés, sans accès à la surface brute par le consommateur. Les originaux nécessaires au contrôle sont décodés séparément après le rejeu. Voir [[VALIDATION-0.8.2]].

## 0.8.3 — compensation de mouvement et mémoire d’interface
```
analyse (détection) ──► Analysis (régions, états ; mémoire d’interface appliquée)
            │                         ▲
            ▼                         │ reconnaissance : lectures, consensus, UiMemory
 file d’images ──► préparation ×3 : decide → motion (flux DIS, résidu, transport) → base
                                  │ clé de géométrie / clé complète
                                  ▼
 sortie à échéance : decide → réutilise base ou motion si clé identique → plaques → publication
```
- `live/motion.py` : alignement dense, comparaison en place (tolérance 6) et le long du flux (extrêmes 2×2, tolérance 12), correction d’éclairage en second passage, transport des régions.
- `live/ui_memory.py` : `UiMemory` (régions publiques confirmées, invalidation par glyphes) et `Consensus` (phrases d’instruction).
- `coverage.motion` / `coverage.base` / `coverage.compose` : résidu, pixels protégés, plaques. Voir [[VALIDATION-0.8.3]].

## 0.8.4 — ordonnancement et restitution
- `ProgressiveAnalyzer.refine` : `RegionSchedule` (horloge persistante par région), deux budgets intercalés, lots de 12 ; `GroupEvidence` après `PublicEvidence`.
- `decide` : paires confirmées par recouvrement → `Decision.partial` (opaque puis pixels identiques, reste depuis l'analyse la plus proche).
- `motion` renvoie aussi la portée maximale du flot ; `base` n'autorise la restitution sous un masque transporté que si seules des régions publiques sont à portée.
- `LiveEngine.run` fixe le nombre de threads OpenCV (D074). Voir [[VALIDATION-0.8.4]].
