# Stratégie de tests

## Lancer
```powershell
.\run_tests.bat            # tout (≈ 20 s) : unitaires + intégration OCR réel + GUI offscreen
.\run_tests.bat -m "not ocr"   # sans OCR (≈ 1 s)
```

## Suite actuelle (2026-12-17 : 72 tests)
| Fichier | Couvre |
|---|---|
| `tests/unit/test_style_analyzer.py` | couleur, fond uniforme/dégradé/texturé, contour, ombre, hauteur, police, zone vide |
| `tests/unit/test_reconstruction_render.py` | masque couvre tous les pixels du texte, fond restauré, pixels hors masque intacts, bloc opaque, rendu couleur et ajustement |
| `tests/unit/test_aliases.py` | Joueur 01/02 stables, modes, alias non dérivés du pseudo, pas de pseudo en clair |
| `tests/unit/test_classifier.py` | pseudo déclaré, coordonnées, IP/serveur, codes, mots courants |
| `tests/unit/test_failsafe_config.py` | écran neutre, config versionnée (aller-retour, version future refusée) |
| `tests/integration/test_static_pipeline.py` | 8 fixtures (4 fonds) : détection, remplacement, **aucune fuite à la relecture OCR**, pixels hors zone intacts ; texte personnalisé lisible ; masque opaque ; injection d'un rendu qui fuit → opaque ; exception de rendu → opaque ; OCR indisponible + zone manuelle ; frame invalide → écran neutre ; zone hors image → bloqué ; aucune sélection signalée ; pas de clonage d'un autre pseudo ; OCR sans réseau |
| `tests/integration/test_gui_smoke.py` | Test Lab (Qt offscreen) : import → OCR → sélection → protection → export ; Video Lab : import MP4 → protection vers fichier → navigation image → audit sans fuite |
| `tests/unit/test_layout.py` | colonnes de classement (en-têtes exclus, rangs, perspective, scores mal lus, croissance de colonne), phrases avec nombres ignorées |
| `tests/unit/test_audit.py` | noms courts : mot exact ; noms longs : comparaison tolérante |
| `tests/integration/test_video_pipeline.py` | clip synthétique annoté : ordre et horodatages, tampon borné, **aucune fuite OCR sur chaque image**, texte apparu entre keyframes masqué dès sa 1re image, coupe sans masque périmé, états et métriques, OCR en échec → images bloquées, changement de résolution, mode d'urgence ; classement synthétique : zone de pseudos (avec/sans OCR limité), mise en page sans zone, pré-analyse qui masque un pseudo avant que le classement le révèle |

## Non couvert / non exécuté
- Aucune capture de jeu réel : aucun jeu n'est vérifié (voir [[GAME-PROFILES]]).
- Vidéo : un seul extrait réel (Roblox, 7 s, hors Git, mesuré à la main, voir [[GAME-PROFILES]]) ; scintillement non mesuré. Perte de capture, file saturée, redémarrage moteur : phase 3.
- Polices pixel, texte en perspective, très petits textes (< 12 px), non-latins : non mesurés.


Utiliser d'abord des fixtures synthétiques avec pseudos fictifs, annotations de zones et vérité terrain. Garder les captures privées hors Git. Tester les fonctions isolées (géométrie, OCR adapter, masques, rendu, état fail-closed), puis intégration image/vidéo, puis capture et OBS. Pytest proposé ; ne pas remplacer les tests réels par des mocks de l'intégralité du pipeline.

| Cas | Vérification |
|---|---|
| Texte statique sur fond uni et complexe | rappel/précision, lisibilité, pixels hors masque inchangés |
| Textes mobiles, apparition et disparition | aucune fuite observée sur zones annotées, scintillement mesuré |
| Police inconnue et faible confiance | remplacement proche ou masque opaque explicite |
| OCR indisponible, exception, file saturée | aucun fallback brut, sortie de secours |
| Coupe, changement de résolution, perte de source | invalidation des résultats obsolètes et protection |
| OBS local | enregistrer uniquement la source protégée, vérifier transitions et frames critiques |

## Mesures
Rappel de détection et taux de faux positifs sur vérité terrain ; nombre de frames avec fuite / nombre de frames annotées ; comparaison visuelle de style ; FPS et latence. Zéro fuite observée sur un corpus ne prouve pas une protection universelle. Tester hors live public avant toute utilisation réelle. Vérifier séparément audio et indices visuels non textuels ; hors périmètre initial.
