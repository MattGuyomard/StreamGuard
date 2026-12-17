# Profils de jeux

> [!warning] 2026-12-17 : un seul extrait réel testé, aucun jeu compatible
> Un extrait de 7 s d'un jeu Roblox a été traité (ci-dessous). Ce n'est pas une compatibilité : des pseudos restent lisibles sur certaines images.

## Roblox, expérience de type simulateur (extrait utilisateur, 2026-12-17)
- Source : enregistrement fourni par l'utilisateur, 2554×1432, 30 i/s, 220 images, gardé hors Git (`/*.mp4` ignoré). Aucun pseudo réel n'est consigné ici.
- Pseudos présents : classement des joueurs en overlay (nom + 2 scores), panneaux de classement 3D dans le décor (rang + nom + score, en perspective, texte 11-18 px, caméra rapide), menu « People » (nom affiché tronqué + @nom).
- Réglages : K=4, seuil 0,9, détection par mise en page, pré-analyse, OCR natif (max 4096).
- Résultat (audit OCR une image sur deux, 32 pseudos de référence lus en mémoire) : couples pseudo×image lisibles 1 540 dans la source → 176 après protection (−89 %) ; images avec au moins un pseudo lisible 97/110 → 57/110. Overlay : correct sauf l'animation d'ouverture du menu (image 164). Restes : panneaux 3D lointains (texte < 12 px), premières images avant 2 lectures, panneaux qui glissent.
- Débit : 0,45 i/s (OCR plein cadre ≈ 1,5 s par keyframe, protection p50 0,55 s) + pré-analyse 44 s. Mémoire pic 1,2 Go.
- Verdict : **non compatible**. Utilisable pour tester ; ne pas diffuser une sortie sans relecture.

| Jeu candidat | Cas à tester | Statut |
|---|---|---|
| Minecraft | Pseudos pixelisés et mobiles | Non testé |
| Valorant | Tableau des scores et interface | Non testé |
| Rust | Textes sur arrière-plans complexes | Non testé |
| World of Warcraft | Interfaces denses et couleurs | Non testé |

Chaque profil doit préciser version, résolution, échelle UI, langue, régions, classe de texte, style, paramètres de confiance, comportement de secours et preuve de test. Utiliser des captures autorisées et anonymisées. Ne pas contourner les restrictions de capture.
