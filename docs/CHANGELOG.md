# Changelog

## 0.8.4 — 2026-12-18 — ordonnancement et interfaces
- Diagnostic par témoin (`tools/diagnose_public.py`) : la starvation de l'OCR, pas la classification, était la cause principale des pertes de textes ordinaires.
- Ordonnanceur persistant par région, lots OCR de 12 lignes, threads OpenCV limités (CPU environ 7,9 → 5,4 cœurs), association des régions par recouvrement, restitution des textes confirmés sur décor mouvant, mémoire d'interface corrigée et durcie, groupes graphiques (D073–D079).
- Textes intacts : Roblox 3,7 → 11–14 %, Rob Run 14,8 → 26 %, séquence indépendante 5,4 → 74–78 %. Alias sur pseudo annoté de Roblox 3,75 → 7,2–9,0 i/s. Aucune fuite lisible. Régression : sorties expirées sur la séquence indépendante. Détails : [[VALIDATION-0.8.4]].
- 28 tests de sécurité ciblés, README mis à jour.

## 0.8.3 — 2026-12-18 — qualité du flux protégé
- Compensation des mouvements de caméra et du décor par flux optique dense (D068) : images neutres 50,9 → 12–14 % (Roblox) et 45,4 → 3–4 % (Rob Run), sans changer les seuils des garde-fous ni les critères d’évaluation.
- Mémoire d’interface, consensus temporel des phrases d’instruction et restitution des pixels confirmés publics (D069–D071) : textes ordinaires intacts sur Rob Run 2,7 → 14 % de tous les témoins ; inchangé sur Roblox.
- Préparation anticipée pendant le délai de sortie (D072). Alias sur pseudo annoté : 1,9 → 2,6–3,0 i/s (Roblox), 8,5 → 12,9–13,3 i/s (Rob Run). Aucune exposition intacte. Coût CPU +2 à 3 cœurs. Détails : [[VALIDATION-0.8.3]].
- 3 tests de la 0.8.2 adaptés à la tolérance de compression (changements au-dessus du seuil, intention conservée), 5 nouveaux tests (mouvement, mémoire, consensus). 139 tests.

## 0.8.2 — 2026-12-18 — fiabilité expérimentale
- Causes de blocage par image, événements locaux et trace bornée. Suivi des panneaux limité à leur voisinage.
- Masquage des cellules de tableau manquantes, indicateur de statut, confirmation de commandes et de barres d’actions répétées.
- Annotations visuelles indépendantes des prédictions, comparaison de huit stratégies et résultats dans [[VALIDATION-0.8.2]]. Limites importantes sur la préservation des textes ordinaires et les mouvements.

## 0.8.1 — 2026-12-18 — détection progressive expérimentale
- Référence 0.8.0 conservée au commit `8baba57`. Détection PP-OCRv6 indépendante, normalisation optimisée et propositions morphologiques complémentaires.
- Protection provisoire, reconnaissance asynchrone par lots adaptés au fournisseur, suivi et réemploi borné des plaques vérifiées. Restauration très restrictive des compteurs.
- Bancs locaux sans persistance des captures. [[VALIDATION-0.8.1]] détaille les pertes d’interface, la neutralisation en mouvement et les limites du contrôle des fuites.

## 0.8.0 — 2026-12-17 — prototype de phase 3
- Branche dédiée, audit [[AUDIT-0.7.0]], résultats et restrictions [[VALIDATION-0.8.0]].
- Vérification OCR en échec fermée, décision temporelle atomique, masquage local des changements, neutralisation et budgets surveillés.
- Fournisseur ONNX explicite, reconnaissance des lignes par lots, conservation des premières lectures, reconstruction locale et réemploi des gris.
- Suivi vidéo dans le circuit rapide, alias sur plaques opaques vérifiées, outils de mesure des tenseurs et du débit utile. Aucun changement de dépendances.

## 0.7.0 — 2026-12-17 — sécurité du PC, matériel, direct (prototype)
- Exigences permanentes : sécurité du PC et produit grand public ([[REQUIREMENTS]], D047).
- `system/hardware.py` : CPU, RAM, GPU et VRAM (DXGI), moteurs présents, sans droits administrateur. `system/backends.py` : essai réel de chaque moteur, choix selon le fabricant, modes Performance / Équilibré / Qualité (D048).
- CUDA mesuré en environnement isolé : gain modeste, DirectML reste le défaut (D049).
- Capture d'écran dxcam (D050) ; moteur en direct à trois boucles, files bornées, arrêt immédiat, écran neutre en cas de doute, `tools/live_run.py` (D051). Non viable en l'état : voir [[BENCHMARKS]].
- Étude d'installation grand public : [[PACKAGING]] (D052).
- 97 tests.

## 0.6.0 — 2026-12-17 — vers une architecture temps réel (mesurer d'abord)
- Profileur par étape (`core/profiling.py`) et `tools/profile_video.py` (timings seulement, aucun texte écrit) : OCR ≈ 53 % du temps, rendu CPU par région ≈ 25-32 %, suivi ≈ 2 %, décodage/encodage ≈ 1-2 %.
- Tampon d'anticipation (30 images par défaut) : un pseudo lu pour la première fois à l'image N est suivi en arrière (homographie du panneau, boîtes revérifiées) et caché sur les images précédentes du tampon (D043).
- OCR incrémental (détection seule + reconnaissance des lignes changées) : prototype mesuré moins bon, désactivé par défaut (D044).
- Alias limités à la largeur du texte d'origine (plus de débordement sur les boutons) ; cache des calques d'alias (D045).
- Bugs corrigés : RapidOCR garde les derniers réglages d'appel (B014) ; outils de benchmark avec `onnxruntime-directml` (B015).
- Options GPU comparées : [[GPU-OPTIONS]].
- Vraie vidéo : couples pseudo×image lisibles 27 → 17, images touchées 11 → 8 ; débit 0,73 → 0,56 i/s ; mémoire 1,1 → 1,6 Go. 90 tests.

## 0.5.0 — 2026-12-17 — compréhension de l'interface, identité, GPU
- Diagnostic Free Rewards : le mot « and » avait été appris comme pseudo par la pré-analyse et remplacé dans tout le panneau. Apprentissage filtré : mots d'interface, fragments et mots courts en majuscules refusés, mot ordinaire confirmé deux fois (D037).
- OCR sur GPU via DirectML (`onnxruntime-directml`, MIT) : ×3,3 sur une image 1440p, mêmes boîtes (D038).
- Identité persistante : variantes et lectures partielles OCR d'un pseudo = un seul alias, chiffres différents = joueurs différents ; carte de joueur : nom affiché et @id liés (« Joueur 12 » / « @Joueur12 ») (D039).
- Validation du rendu : alias bornés à leur ligne (fini les chevauchements nom/@id), taille réduite si besoin (D040).
- Panneaux 3D : suivi plan par homographie (LK + contrôle avant-arrière + RANSAC), chaque boîte revérifiée (D041).
- Motifs répétés : dans une colonne de pseudos, un mot lu en morceaux ou illisible est un nom ; en-têtes exclus ; style de colonne stable dans le temps (D042).
- Vraie vidéo : couples pseudo×image lisibles 41 → 27, mots d'interface conservés 88,7 % → 99,4 %, débit 0,35 → 0,73 i/s. 86 tests.

## 0.4.0 — 2026-12-17 — fiabilité et rendu « natif »
- Caméra rapide : OCR de chaque image en mouvement (D029) ; images répétées réutilisées.
- Cache de sprites vérifiés : remplacement rendu une fois puis recollé tant que les pixels d'origine sont identiques, aucun scintillement (`video/sprites.py`, D030).
- Effacement au niveau des traits sur fond texturé (D031) ; style (police, taille) partagé par colonne de pseudos (D032).
- Vérification OCR groupée : keyframes ≈ 5x plus rapides (D033) ; relecture ×2 des petits textes lointains (D034) ; panneaux qui glissent gardés en bloc (D035).
- Recherche Scene Text Editing / polices / inpainting avec licences : [[RESEARCH-SCENE-TEXT]] (D036).
- Vraie vidéo : couples pseudo×image lisibles 176 → 41 (source 1 540, −97 %). 78 tests.

## 0.3.0 — 2026-12-17 — premier test sur une vraie vidéo
- Détection par mise en page des classements (`classification/layout.py`), apprentissage des pseudos en mémoire, @noms, noms tronqués et variantes OCR.
- Pré-analyse hors ligne (`VideoProtector.prescan`), report des pseudos non relus, interpolation entre keyframes, fenêtre de suivi élargie.
- Zones de pseudos tracées dans le Video Lab + OCR limité aux zones ; alias élargis sur l'espace libre.
- OCR en résolution native jusqu'en 4K ; règles des quantités de jeu ; audit plus strict sur les noms courts.
- 72 tests. Résultat sur l'extrait réel : [[GAME-PROFILES]].

## 0.2.0 — 2026-12-17 — vidéo hors ligne (phase 2)
- `streamguard.video` : sources/sorties vidéo (OpenCV/FFmpeg, MP4 sans audio), images immuables avec identifiant et horodatage, tampon borné.
- OCR sur keyframes (toutes les K images et aux coupes) + suivi bidirectionnel ; détection de coupe et de changement de résolution ; zones perdues gardées en bloc opaque ; OCR en échec → écran neutre ; mode d'urgence.
- Audit OCR image par image de la sortie (recherche de fuites).
- Video Lab (PySide6) : import, règles, protection vers un nouveau fichier, annulation, lecture image par image côte à côte, état par image, audit, rapport.
- `tools/benchmark_video.py` ; 58 tests ([[TESTING]]) ; mesures dans [[BENCHMARKS]].

## 0.1.0 — 2026-12-17 — moteur statique (phase 1)
- Moteur image indépendant de l'UI : OCR local RapidOCR (mots + lignes), suggestions de catégories, analyse de style (couleurs, contour, ombre, hauteur, graisse, angle, police proche), suppression et reconstruction du fond (uniforme, dégradé, clonage de patch, Telea + grain), rendu du remplacement, alias de session, relecture OCR anti-fuite, secours opaque et écran neutre.
- Test Lab PySide6 : import, détections cliquables, zones tracées à la main, modes de remplacement, avant/après, export, diagnostic par zone avec mesures réelles.
- setup.bat, launch.bat, run_tests.bat, benchmark.bat, python -m streamguard.selfcheck.
- 49 tests automatisés ; benchmark synthétique (voir [[BENCHMARKS]]).
- Docs : registre des Skills corrigé (15 uniques x 2 copies), [[DEPENDENCIES]] créé.

## 0.0.1 — préparation
- Starter Kit : instructions Claude/Codex, coffre Obsidian et registre des Skills.
- Aucun moteur, modèle ou intégration OBS implémenté.
- Aucun résultat de performance ou compatibilité revendiqué.
