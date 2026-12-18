# Roadmap

| Phase | Livrable | Porte de validation | État |
|---|---|---|---|
| 0 | Environnement et règles | Skills trouvées, outils vérifiés, prompt approuvé | Fait (2026-12-17) |
| 1 | Image statique | OCR réel, remplacement esthétique, export et tests | MVP livré ; validation sur captures réelles à faire |
| 2 | Vidéo hors ligne | Suivi stable, tests de fuite et rapport | Livré ; 1 vraie vidéo : −97 % de pseudos lisibles (0.4.0), restes connus ; composition par sprites |
| 3 | Capture directe | Capture autorisée, latence mesurée, erreurs sûres | Prototype 0.8, général bloqué, voir [[VALIDATION-0.8.0]] |
| 4 | OBS | Enregistrement local protégé, transitions testées | À faire |
| 5 | Généralisation | Profils, calibration, jeux inconnus et limites documentées | À faire |
| 6 | Optimisation | Comparaison mesurée et non-régression | À faire |
| 7 | Distribution | UI finalisée, installateur, licences, documentation | À faire |

Ne pas lancer les phases suivantes en parallèle avant d'avoir validé le moteur précédent, sauf travaux indépendants explicitement approuvés. Le Master Prompt du 2026-12-16 fixe ces phases ; l'utilisateur valide la porte de chaque phase.

## Jalons de la phase 3 après audit

1. 5 i/s utiles à 1080p sur profils de lignes fixes, puis sur corpus annoté en mouvement. Écarter doublons, plaques neutres et masques sans alias. Le premier scénario est démontré dans [[VALIDATION-0.8.0]]. Le second reste ouvert.
2. 15 i/s avec redétection locale des nouveaux textes, suivi multi-plans, stabilité d’identité et préservation de l’interface. Mesurer les faux positifs sur scènes animées.
3. 30 i/s après profilage des transferts et prototype D3D11 si le calcul le justifie. Vérifier les interruptions de capture et la latence sous contention.
4. 60 i/s sur une heure avec jeu et OBS en enregistrement local, rapport p50/p95/p99, RAM, VRAM, pertes et impact sur le jeu. Aucun lancement public automatique.

## Révision du 18 décembre — v0.8.1

La détection publie maintenant les protections sans attendre la reconnaissance. [[VALIDATION-0.8.1]] distingue les images avec alias vérifié par OCR et les véritables informations sensibles. Le palier de débit brut avec alias a été franchi sur les deux extraits avec CUDA, y compris après ajout de la détection morphologique complémentaire, sans certification de la qualité. Avant tout objectif de 15 Hz, annoter des régions sensibles et des témoins d’interface sur chaque jeu, réduire les occultations injustifiées et vérifier les transitions de caméra. Préserver la protection des textes fugaces et le blocage si la couverture est inconnue.

## Révision du 18 décembre — v0.8.2

Première mesure indépendante sur les zones annotées de deux extraits dans [[VALIDATION-0.8.2]]. Le critère de 20 % de neutres et la préservation des textes ordinaires restent en échec. Poursuivre la fiabilité et l’évaluation de la couverture locale avant d’augmenter la fréquence cible.
