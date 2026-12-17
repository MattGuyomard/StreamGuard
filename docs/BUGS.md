# Bugs et risques

## Limitations connues (2026-12-17, phase 1)
| ID | Limitation | Gravité | Statut |
|---|---|---|---|
| L001 | Fonds texturés près d'autres textes ou de bords : le clonage est refusé, repli Telea + grain qui laisse des traînées verticales visibles | Esthétique | Corrigé en 0.5.0 (D039, D040) ; reste : un alias long peut toucher le bouton « + » d'une carte |
| L002 | Boîtes de mots OCR approximatives (alignement CTC) : marge horizontale de 0,2 × hauteur ajoutée ; un caractère isolé hors boîte reste possible | Confidentialité (atténuée par la relecture OCR) | Ouvert |
| L003 | Police : choix parmi 19 polices système, aucune police pixel ou stylisée ; similarité ≠ identification | Esthétique | Ouvert |
| L004 | Classification par règles : pas de compréhension de l'interface ; suggestions à confirmer | Fonctionnel | Attendu (phase 5) |
| L005 | La relecture OCR ne détecte une fuite que si l'OCR la lit : une fuite illisible pour l'OCR mais lisible par un humain reste possible | Confidentialité | Ouvert |
| L006 | Coûts CPU : OCR ≈ 0,3 s, protection ≈ 0,5 s pour 2 zones (640×240). Incompatible temps réel en l'état | Performance | Phase 2/6 |
| L007 | Perspective, texte courbe, rotation forte non gérés (angle de la boîte seulement) | Esthétique | Ouvert |
| L008 | Zones manuelles sans texte connu : pas de relecture possible (`skipped_no_text`), police par défaut | Fonctionnel | Ouvert |
| L009 | Vidéo : un texte visible moins de K images entre deux keyframes peut ne jamais être détecté | Confidentialité | Ouvert (réduire K, phase 3/6) |
| L010 | Suivi par translation seule : pas d'échelle, rotation ni perspective ; piste perdue → bloc opaque | Esthétique | Ouvert |
| L011 | Quand un texte disparaît, le bloc opaque reste jusqu'à la keyframe suivante (images « secours ») | Esthétique | Attendu |
| L012 | Vidéo sans audio en sortie ; débit ≈ 2-6 i/s en 480×270 CPU, pas de temps réel | Fonctionnel / performance | Phase 3/6 |
| L013 | Vraie vidéo : panneaux 3D lointains (texte < 12 px, perspective) partiellement lus par l'OCR, donc partiellement masqués | Confidentialité | Réduit (D034 relecture ×2) |
| L014 | Panneau d'interface qui glisse (animation d'ouverture) : blocs au mauvais endroit pendant 1-2 images | Confidentialité | Ouvert |
| L015 | Signal de mise en page : pseudos en plusieurs mots ne gardent que le dernier mot ; panneaux de statistiques masqués à tort | Esthétique / confidentialité | Ouvert |
| L016 | Pré-analyse = deux passes OCR ; impossible en direct | Performance | Attendu |
| L017 | Alias de taille et graisse variables d'une ligne à l'autre (police estimée par mot) | Esthétique | Corrigé pour les colonnes (D032) |
| L018 | Variantes OCR d'un même pseudo reçoivent des alias différents (« Joueur 156 » / « Joueur 230 ») ; alias qui se chevauchent sur les cartes du menu People | Esthétique | Ouvert |
| L019 | OCR de chaque image pendant les mouvements rapides : 0,35 i/s sur CPU en 1440p | Performance | Réduit en 0.5.0 : 0,73 i/s (GPU DirectML) ; 60 i/s non atteint |
| L020 | Une ligne de classement très déformée (lue en morceaux mélangés) peut donner un alias partiellement dessiné | Esthétique | Ouvert |
| L021 | Le GPU n'accélère que l'OCR ; effacement, rendu et relecture restent sur CPU (≈ 0,6-1,6 s par keyframe) | Performance | Ouvert (rendu GPU, boucles découplées) |
| L022 | Le tampon d'anticipation ajoute 1 s de latence (30 images à 30 i/s) et ~0,5 Go en 1440p ; son suivi arrière coûte ~0,7 s par keyframe concernée | Performance | Ouvert (asynchrone en direct, profondeur réglable) |

## Bugs corrigés pendant le développement
| ID | Reproduction | Correctif | Test de régression |
|---|---|---|---|
| B001 | Fond en dégradé pris pour uniforme → rectangle plus sombre visible | Modèle de fond robuste (exclusion d'aberrations) + pente du plan | `test_gradient_and_texture_background_kinds`, benchmark MAE dégradé 0,01 |
| B002 | Le clonage de patch copiait un autre texte (un autre pseudo dupliqué) | Zones de texte connues interdites comme source + rejet des patches trop structurés | `test_reconstruction_never_clones_other_text` |
| B003 | Hauteur d'encre surestimée sur texture → alias trop grand | Masque restreint aux pixels proches de la couleur du texte | benchmark erreur hauteur 0,25 px (texture) |
| B004 | Mode de remplacement renvoyé en `str` par Qt → `AttributeError` → sortie bloquée | Conversion explicite `ReplacementMode(...)` | `test_gui_smoke.py` |
| B005 | Désinstaller `PySide6`/`Addons` cassait les DLL partagées d'Essentials | Réinstallation forcée d'Essentials ; lock ne contient qu'Essentials | `setup.bat` + selfcheck |
| B006 | Vidéo : le cache de police d'un texte était réutilisé après une coupe → mauvaise police en scène B | Keyframes sans indice (rafraîchissent le cache), cache vidé à la coupe | vérification visuelle + `test_scene_cut_detected_and_no_stale_mask` |
| B007 | Bouton « Protéger » : `clicked(bool)` passait `False` comme chemin de sortie → aucune action | Slot via lambda | `test_video_lab_end_to_end` |
| B008 | Quantités de jeu (« 46.8No », « 100.05QnDe », « 2d 18h ») prises pour des pseudos, « 307,167 » pour des coordonnées | Règles quantités, nombres groupés, durées | `test_game_quantities_and_grouped_numbers_are_not_names_or_coordinates` |
| B009 | OCR plein cadre réduit à 2000 px : petits textes 1440p perdus | `max_side_len` 4096 (D024) | mesure sur l'extrait réel |
| B010 | Suivi décroché par une caméra rapide → bloc de secours à côté du pseudo, alias géant sur boîte élargie | Fenêtre 4 h, interpolation, boîte incertaine masquée (D027) | tests vidéo + extrait réel |
| B011 | Audit : un nom court de 4 lettres détecté dans « Settings » (correspondance floue sur nom court) | Noms ≤ 4 caractères : mot exact | `test_short_names_need_an_exact_word_long_names_are_fuzzy` |

| B012 | « and », « Auto », « YOU », « party », « use » appris comme pseudos par la pré-analyse, puis remplacés partout (panneau Free Rewards) | Apprentissage filtré (D037) | 0.5.0 |
| B013 | Nom affiché et @id d'une carte People : boîtes OCR qui se chevauchent, deux alias dessinés l'un sur l'autre | Bornes par ligne + cartes liées (D039, D040) | 0.5.0 |
| B014 | RapidOCR garde les réglages du dernier appel : après une détection seule, la lecture suivante ne reconnaissait plus rien (OCR « en échec », images bloquées) | Réglages explicites à chaque appel | 0.6.0 |
| B015 | `benchmark_video.py` / `benchmark_static.py` cherchaient le paquet `onnxruntime` (remplacé par `onnxruntime-directml`) | Versions lues sans échec | 0.6.0 |

## Risques
| Risque | Mitigation | Statut |
|---|---|---|
| Fuite d'une frame (vidéo) | Tampon, suivi arrière, invalidation à la coupe, masquage de secours, audit OCR par image | Atténué (synthétique), à valider sur vraies vidéos |
| Impact sur le jeu | Mesures comparatives, files bornées | Phase 3 |
| Mauvaise source OBS | Surface distincte, test d'enregistrement | Phase 4 |
