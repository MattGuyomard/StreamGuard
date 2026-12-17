# Bugs et risques

## Limitations connues (2026-12-17, phase 1)
| ID | Limitation | Gravité | Statut |
|---|---|---|---|
| L001 | Fonds texturés près d'autres textes ou de bords : le clonage est refusé, repli Telea + grain qui laisse des traînées verticales visibles | Esthétique | Ouvert |
| L002 | Boîtes de mots OCR approximatives (alignement CTC) : marge horizontale de 0,2 × hauteur ajoutée ; un caractère isolé hors boîte reste possible | Confidentialité (atténuée par la relecture OCR) | Ouvert |
| L003 | Police : choix parmi 19 polices système, aucune police pixel ou stylisée ; similarité ≠ identification | Esthétique | Ouvert |
| L004 | Classification par règles : pas de compréhension de l'interface ; suggestions à confirmer | Fonctionnel | Attendu (phase 5) |
| L005 | La relecture OCR ne détecte une fuite que si l'OCR la lit : une fuite illisible pour l'OCR mais lisible par un humain reste possible | Confidentialité | Ouvert |
| L006 | Coûts CPU : OCR ≈ 0,3 s, protection ≈ 0,5 s pour 2 zones (640×240). Incompatible temps réel en l'état | Performance | Phase 2/6 |
| L007 | Perspective, texte courbe, rotation forte non gérés (angle de la boîte seulement) | Esthétique | Ouvert |
| L008 | Zones manuelles sans texte connu : pas de relecture possible (`skipped_no_text`), police par défaut | Fonctionnel | Ouvert |

## Bugs corrigés pendant le développement
| ID | Reproduction | Correctif | Test de régression |
|---|---|---|---|
| B001 | Fond en dégradé pris pour uniforme → rectangle plus sombre visible | Modèle de fond robuste (exclusion d'aberrations) + pente du plan | `test_gradient_and_texture_background_kinds`, benchmark MAE dégradé 0,01 |
| B002 | Le clonage de patch copiait un autre texte (un autre pseudo dupliqué) | Zones de texte connues interdites comme source + rejet des patches trop structurés | `test_reconstruction_never_clones_other_text` |
| B003 | Hauteur d'encre surestimée sur texture → alias trop grand | Masque restreint aux pixels proches de la couleur du texte | benchmark erreur hauteur 0,25 px (texture) |
| B004 | Mode de remplacement renvoyé en `str` par Qt → `AttributeError` → sortie bloquée | Conversion explicite `ReplacementMode(...)` | `test_gui_smoke.py` |
| B005 | Désinstaller `PySide6`/`Addons` cassait les DLL partagées d'Essentials | Réinstallation forcée d'Essentials ; lock ne contient qu'Essentials | `setup.bat` + selfcheck |

## Risques
| Risque | Mitigation | Statut |
|---|---|---|
| Fuite d'une frame (vidéo) | Tampon, invalidation, masquage de secours, tests annotés | Phase 2 |
| Impact sur le jeu | Mesures comparatives, files bornées | Phase 3 |
| Mauvaise source OBS | Surface distincte, test d'enregistrement | Phase 4 |
