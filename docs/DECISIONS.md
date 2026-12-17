# Journal des décisions

| ID | Décision | Statut | Motif |
|---|---|---|---|
| D001 | Traitement local sans API payante | Adoptée | Coût et confidentialité |
| D002 | Modifier seulement le flux diffusé | Adoptée | Préserver le jeu et éviter les modifications intrusives |
| D003 | Claude Code + Codex, Skills locales sans plugin | Adoptée | Préférence utilisateur |
| D004 | Obsidian dans docs/ | Adoptée | Mémoire partagée en Markdown |
| D005 | Python/PySide6, OCR local | Adoptée (2026-12-17) | Implémenté et testé en phase 1, voir D008-D010 |
| D006 | Masquage opaque de secours | Adoptée | Confidentialité prioritaire |
| D007 | OBS par sortie dédiée avant plugin natif | Proposée | Prototype simple, transport à mesurer |

| D008 | Python 3.12.10 (installé par l'utilisateur via `py install 3.12`), venv `.venv` | Adoptée | Seul Python présent : 3.15, sans roue onnxruntime. 3.12-3.14 acceptés par `setup.bat` |
| D009 | OCR : RapidOCR 3.10 + modèles PP-OCRv6 small ONNX embarqués, ONNX Runtime CPU | Adoptée | Comparaison sur critères (seul RapidOCR a été mesuré) : PaddleOCR (paddlepaddle lourd, roues Windows/Python limitées), EasyOCR (PyTorch ~2 Go), Tesseract (installation système, faible sur fonds de jeu). Apache-2.0, hors ligne, boîtes par mot via CTC. GPU (CUDA/DirectML) reporté : mesurer d'abord |
| D010 | Interface PySide6-Essentials (sans WebEngine/Addons) | Adoptée | Natif, LGPL, ~4x plus léger que PySide6 complet |
| D011 | Style estimé depuis les pixels : fond robuste (plan), k-means 2 classes, contour vs ombre par recouvrement décalé, police par similarité de masque sur le texte OCR connu | Adoptée | Explicable, rapide, testable sur vérité terrain ; aucune identification exacte revendiquée |
| D012 | Reconstruction : uniforme → couleur ; dégradé → plan ; texturé → clonage de patch voisin (jamais depuis un autre texte), sinon Telea + grain | Adoptée | Telea seul laisse des traînées visibles ; modèles génératifs non justifiés pour la phase 1 |
| D013 | Relecture OCR de chaque zone remplacée ; original lisible → bloc opaque | Adoptée | Filet de sécurité mesurable ; coût ≈ 100-250 ms par zone en CPU, à optimiser en phase 2 |
| D014 | Alias : HMAC(clé de session aléatoire, pseudo normalisé) → numéro ; alias générés aléatoires | Adoptée | Cohérence de session sans stocker ni dériver les pseudos |
| D015 | Masque de suppression = boîte OCR élargie ∪ glyphes dilatés | Adoptée | Confidentialité avant esthétique : tout le cadre est reconstruit, pas seulement les traits |
| D016 | Rendu à l'intérieur de la zone nettoyée : condensation horizontale (≥ 0,8) puis réduction (≥ 0,6) | Adoptée | Ne pas toucher l'interface voisine ; `fitted=false` signalé dans le diagnostic |
| D017 | Licence du produit non choisie (champ retiré de pyproject) | Ouverte | Décision utilisateur ; obligations LGPL de Qt à intégrer |
| D018 | Branche `feat/phase1-static-engine`, identité Git fournie par l'utilisateur et réglée pour ce dépôt seulement, push autorisé vers MattGuyomard/StreamGuard | Adoptée (2026-12-17) | Accord explicite de l'utilisateur |
| D019 | Vidéo : OCR sur keyframes toutes les K images (défaut 4) + suivi par template bidirectionnel dans un tampon borné de K images | Adoptée (2026-12-17) | OCR ≈ 250 ms/image : impossible sur chaque image ; le suivi arrière masque un texte apparu entre deux keyframes dès sa première image. Coût : latence de K images |
| D020 | Coupe = distance de Bhattacharyya d'histogrammes HSV > 0,3 ou changement de résolution ; invalide pistes et cache de police | Adoptée | Simple, mesurable ; seuil à revoir sur vraies vidéos |
| D021 | Relecture OCR des zones remplacées sur les keyframes seulement ; audit OCR complet disponible à part | Adoptée | La relecture à chaque image coûtait ≈ 0,5 s/image ; l'audit garde un contrôle image par image hors chemin critique |
| D022 | Piste perdue → zone gardée en bloc opaque jusqu'à la keyframe suivante | Adoptée | Confidentialité avant esthétique (images « secours ») |
| D023 | Sortie MP4 `mp4v` sans audio | Adoptée (provisoire) | Codec disponible dans OpenCV sans dépendance ; l'audio peut contenir des pseudos : hors périmètre, signalé dans l'UI |
| D024 | OCR en résolution native (`max_side_len` 4096 au lieu de 2000) | Adoptée (2026-12-17) | Sur la vidéo réelle 1440p, la réduction à 2000 px faisait perdre les panneaux de classement (19 → 33 boîtes lues), coût +37 % |
| D025 | Signal de mise en page : colonne de ≥ 3 mots suivis d'un score = pseudos (catégorie joueur, 0,92) | Adoptée | Les règles de texte ne reconnaissent pas un pseudo simple sans chiffre ni majuscule interne ; un classement est reconnaissable par sa structure. Faux positifs acceptés (panneaux de stats) |
| D026 | Pseudos trouvés par la structure appris en mémoire (jamais écrits), reconnus ensuite par le texte (variantes OCR, tronqués « Nom... », @noms) ; pré-analyse hors ligne de toute la vidéo | Adoptée | L'OCR rate un pseudo d'une image à l'autre ; la pré-analyse masque un pseudo dès sa première apparition. Impossible en direct (phase 3 : apprentissage progressif seulement) |
| D027 | Suivi : interpolation entre deux keyframes quand le même texte est lu aux deux ; fenêtre de recherche 4 h ; pseudo non relu mais suivi gardé au plus 2 keyframes | Adoptée | Caméra ≈ 40 px/image : la fenêtre 1,5 h décrochait et les blocs de secours tombaient à côté. Corrélation de phase globale essayée et rejetée (dominée par l'interface fixe) |
| D028 | Zones de pseudos tracées par l'utilisateur (relatives à l'image) : tout mot avec une lettre y est un pseudo ; option OCR limité aux zones | Adoptée | Contrôle manuel simple pour un classement fixe, et ≈ 6x plus rapide en OCR |

Pour toute nouvelle décision : date, contexte, options, choix, conséquences, preuves, statut. Les choix proposés peuvent évoluer après mesure.
