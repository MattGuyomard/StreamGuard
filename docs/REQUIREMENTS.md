# Cahier des charges

## Produit
Application Windows qui protège le flux de streaming sans modifier le jeu ou l'affichage du joueur. Priorité initiale : anonymisation de pseudos, remplacement cohérent (ex. Joueur 01), style proche de l'original. À terme : cartes, serveur, coordonnées et autres zones sensibles définies par profils.

## Exigences de l'utilisateur, 2026-12-17 (itération 0.7) — permanentes
### Sécurité du PC (développement et usage)
- Interdits : overclocking, modification du BIOS, désactivation de Windows Defender ou des protections Windows, modification automatique des pilotes graphiques, modification des processus des jeux, contournement des anti-triche, service système intrusif.
- Registre : aucune modification sans autorisation explicite. Droits administrateur : seulement si c'est justifié (l'installateur par utilisateur n'en demande pas).
- Dépendances : sources vérifiées (PyPI, éditeurs officiels), licence et provenance vérifiées, scripts tiers jamais exécutés sans lecture, environnements isolés (venv du projet) plutôt qu'installations globales. Toute modification importante du système : demander en expliquant pourquoi.
- Moteur : gestion propre des ressources et des erreurs, **arrêt immédiat** possible à tout moment (bouton et raccourci), protection fermée en cas d'échec.

### Produit grand public
- L'utilisateur final n'utilise jamais de terminal, n'installe ni Python ni CUDA, n'utilise pas Git, ne télécharge pas de modèle, ne choisit aucune bibliothèque, ne modifie aucun fichier de configuration, ne compile rien.
- Installateur `StreamGuardSetup.exe` : installation guidée, raccourcis Bureau et menu Démarrer, dépendances automatiques, désinstallation propre, vérification du matériel, messages d'erreur compréhensibles. Composants embarqués : licences vérifiées.
- Détection automatique : processeur, carte graphique, RAM, VRAM, moteurs d'accélération réellement disponibles. Choix automatique du moteur (CUDA, TensorRT, DirectML, OpenVINO, CPU…). Pas d'architecture réservée à une RTX 3060 ; runtimes GPU installés de façon conditionnelle plutôt que tous embarqués.
- Trois modes : **Performance**, **Équilibré**, **Qualité maximale**, avec adaptation automatique aux capacités (qualité adaptative, ordonnancement dynamique de l'inférence, budgets GPU/VRAM/CPU, température si accessible, résolution adaptative). La confidentialité n'est **jamais** réduite en silence : mode de secours ou message clair « configuration insuffisante ».
- Parcours : installer → lancer le jeu → ouvrir StreamGuard → choisir le jeu si besoin (détection automatique si possible) → **Activer la protection** → connecter OBS avec un guide. Réglages avancés cachés, jamais nécessaires à un débutant.
- OBS : configuration guidée proche d'un clic, détection des erreurs quand c'est possible, avertissement si OBS risque de capturer le jeu original ou l'aperçu privé, jamais de diffusion publique démarrée automatiquement.

## Fonctionnalités
- Import d'image et de vidéo, aperçu original privé et protégé séparés, puis capture en direct et sortie OBS distincte.
- Détection OCR locale, classification contextuelle, sélection manuelle de zones, profils par jeu/résolution/interface, suivi temporel.
- Estimation couleur, taille, police autorisée proche, contour, ombre, alignement ; reconstruction du fond. Remplacement opaque de secours en cas d'incertitude.
- Interface PySide6 proposée : sources, protections, aperçu, profils, état, diagnostic et mesures ; aucune sortie brute vers OBS.
- Mode debug privé, journaux expurgés ; aucune télémétrie. Modèles locaux et licences documentées.

## Acceptation
- Phase 1 : une image de test annotée est effectivement anonymisée ; le reste reste identique hors zone de traitement, la sortie est exportable et les erreurs sont explicites.
- Phase 2 : aucune fuite observée sur les séquences annotées, y compris apparition/disparition de texte, coupe, arrêt et erreurs simulées ; rapport de qualité et de latence.
- Phase 3/4 : source capturable, prévisualisation stable, enregistrement OBS hors ligne du seul flux protégé ; vérifier image par image les cas critiques, changement de scène, redimensionnement, fermeture et perte de capture.
- Cible 1080p60 sur configuration de référence à définir ; rapporter FPS réels, p50/p95/p99, latence, pertes, CPU/GPU/RAM. 1440p et 4K sont des objectifs ultérieurs.
- Compatibilité universelle = ambition de capture + adaptation, pas une promesse de reconnaissance parfaite. Les profils non validés sont signalés expérimentalement. Ne pas déclarer la protection absolue ; décors et audio peuvent encore divulguer des informations.

## Critères du MVP statique (Master Prompt §28) — état au 2026-12-17
| Critère | État | Preuve |
|---|---|---|
| L'application démarre réellement | Vérifié | lancement Windows réel + test_gui_smoke.py |
| Import d'une image | Vérifié | Test Lab, io/images.py |
| L'OCR détecte de vrais textes | Vérifié (synthétique) | 80/80 pseudos détectés, [[BENCHMARKS]] |
| Régions visualisables | Vérifié | boîtes cliquables dans le Test Lab |
| Sélection d'un texte à anonymiser | Vérifié | clic ou case à cocher, zone tracée à la main |
| Texte original supprimé ou recouvert | Vérifié | 0 fuite à la relecture OCR sur 80 cas |
| Remplacement réellement rendu | Vérifié | alias relus par l'OCR dans 100 % des images |
| Couleurs et tailles estimées depuis l'image | Vérifié (synthétique) | erreur couleur 0,47 ; hauteur 0,09 px |
| Secours opaque | Vérifié | mode masque + tests d'injection |
| Autres régions préservées | Vérifié | 0 pixel modifié hors zone déclarée |
| Export | Vérifié | bouton d'export, test GUI |
| Tests automatisés exécutés | Vérifié | 49/49 |
| Limitations documentées | Fait | [[BUGS]] |
| Aucun service IA payant | Vérifié | dépendances locales, OCR sans réseau testé |
| Plusieurs captures de jeux distincts | **Non fait** | aucune capture réelle disponible |
